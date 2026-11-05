import os
import re
import tempfile
import stripe
import unicodedata
from typing import Any

import pandas as pd
from io import BytesIO
from datetime import datetime
from PIL import Image
from flask import Blueprint, request, jsonify, render_template, redirect, url_for, flash, current_app, send_file, session
from flask.typing import ResponseReturnValue
from flask_login import login_required, current_user

from app.db.models import db
from app.db import models as db_models
from app.services import file_validator
from app.services.branding_loader import BrandingLoader
from app.routes.auth import is_generic_domain
from app.routes.utils import get_active_school, get_active_school_id

subscription_bp = Blueprint('subscription', __name__)

stripe.api_key = os.environ.get('STRIPE_SECRET_KEY')

# Duplicated from app/routes/auth.py rather than shared -- this codebase already
# re-declares stripe.api_key per route module instead of centralizing, and a
# 3-line dict doesn't warrant introducing a shared constants module for it.
TIER_PRICE_IDS = {
    1: os.environ.get('STRIPE_TIER_1_PRICE_ID', ''),
    2: os.environ.get('STRIPE_TIER_2_PRICE_ID', ''),
    3: os.environ.get('STRIPE_TIER_3_PRICE_ID', ''),
}

# Image upload constraints shared across logo and pfp endpoints
LOGO_MAX_BYTES = 10 * 1024 * 1024
LOGO_ALLOWED_EXT = {'png', 'jpg', 'jpeg'}

# Required columns and their expected types for uploaded roster files
ROSTER_REQUIRED_COLUMNS = {
    'Trackman ID': 'string',
    'First Name': 'string',
    'Last Name': 'string',
    'Birthday': 'string',
    'Height': 'string',
    'Weight': 'numeric'
}


# ── Page ─────────────────────────────────────────────────────────────────────

def _admin_access(active_school: db_models.School) -> tuple[bool, bool]:
    """(has_access, is_master_acting) for subscription-page admin gates.

    has_access is true for the school's admin_email holder (the original, permanent
    mechanism -- kept as an unconditional fallback so a school can never end up
    locked out of subscription management), anyone promoted to role == 'admin'
    via the team-member table below, or a master currently acting as this school.
    """
    is_master_acting = current_user.role == 'master' and 'master_school_id' in session
    has_access = is_master_acting or current_user.role == 'admin' or current_user.email == active_school.admin_email
    return has_access, is_master_acting


@subscription_bp.route('/subscription')
@login_required
def subscription_page() -> ResponseReturnValue:
    """Render the subscription/billing management page, admin only (or master, acting as this school)."""
    active_school = get_active_school()
    has_access, is_master_acting = _admin_access(active_school)

    if not has_access:
        flash('You do not have permission to access that page.', 'danger')
        return redirect(url_for('pages.dashboard'))

    branding = BrandingLoader.get_branding(active_school.id)
    logo_path = f"/storage/schools/{active_school.id}/assets/logo.png"

    # Fetch up to 12 most recent invoices from Stripe for the billing history table
    invoices: list[dict[str, Any]] = []
    if active_school.stripe_customer_id:
        try:
            result = stripe.Invoice.list(customer=active_school.stripe_customer_id, limit=12)
            invoices = [{
                'date': datetime.fromtimestamp(inv.created).strftime('%B %d, %Y'),
                'amount': f"${inv.amount_paid / 100:.2f}",
                'status': inv.status,
                'pdf_url': inv.invoice_pdf
            } for inv in result.data]
        except Exception as e:
            current_app.logger.error(f"Error fetching invoices: {e}")

    users = db_models.User.query.filter_by(school_id=active_school.id).order_by(db_models.User.first_name).all()

    return render_template(
        'subscription.html', branding=branding, logo_path=logo_path, invoices=invoices,
        masquerading=is_master_acting, active_school=active_school, school_users=users,
        invites=db_models.SchoolInvite.query.filter_by(school_id=active_school.id).order_by(db_models.SchoolInvite.email).all(),
        invites_enabled=is_generic_domain(active_school.admin_email),
    )


# ── Subscription management ───────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/cancel', methods=['POST'])
@login_required
def cancel_subscription() -> ResponseReturnValue:
    """Cancel the school's subscription at the end of the current billing period."""
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    # Accounts without a Stripe subscription ID are permanent and cannot be cancelled here
    if not active_school.stripe_subscription_id:
        return jsonify({'message': 'This is a permanent subscription and cannot be cancelled.', 'permanent': True}), 200
    if not has_access:
        return jsonify({'error': 'Only the school administrator can cancel the subscription.'}), 403
    try:
        # cancel_at_period_end keeps access active until the billing period expires
        stripe.Subscription.modify(active_school.stripe_subscription_id, cancel_at_period_end=True)
        active_school.stripe_subscription_status = 'canceled'
        db.session.commit()
        return jsonify({'message': 'Subscription cancelled successfully.'}), 200
    except Exception as e:
        current_app.logger.error(f"Error cancelling subscription: {e}")
        return jsonify({'error': 'Failed to cancel subscription.'}), 500


@subscription_bp.route('/api/subscription/start', methods=['POST'])
@login_required
def start_subscription() -> ResponseReturnValue:
    """Reactivate a pending-cancellation subscription, or start Stripe checkout for a new one."""
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    if not has_access:
        return jsonify({'error': 'Only the school administrator can manage the subscription.'}), 403
    try:
        # If the subscription is still alive but pending cancellation, just undo it
        if active_school.stripe_subscription_id:
            sub = stripe.Subscription.retrieve(active_school.stripe_subscription_id)
            if sub.status in ('active', 'trialing') and sub.cancel_at_period_end:
                stripe.Subscription.modify(active_school.stripe_subscription_id, cancel_at_period_end=False)
                active_school.stripe_subscription_status = sub.status
                db.session.commit()
                return jsonify({'reactivated': True, 'message': 'Subscription reactivated successfully.'}), 200

        # Subscription is truly gone — open a new Stripe checkout session at the
        # school's existing tier (no re-selection on resubscribe)
        checkout_session = stripe.checkout.Session.create(
            line_items=[{'price': TIER_PRICE_IDS[active_school.tier], 'quantity': 1}],
            mode='subscription',
            ui_mode='embedded',
            return_url=f'{request.host_url}return?session_id={{CHECKOUT_SESSION_ID}}',
            customer=active_school.stripe_customer_id or None,  # type: ignore[arg-type]  # stripe stub marks these NotRequired[str]; None omits the field at the API layer
            customer_email=None if active_school.stripe_customer_id else active_school.admin_email,  # type: ignore[arg-type]
            metadata={'school_id': str(active_school.id)}
        )
        return jsonify({'client_secret': checkout_session.client_secret}), 200
    except Exception as e:
        current_app.logger.error(f"Error starting subscription: {e}")
        return jsonify({'error': 'Failed to start subscription.'}), 500


@subscription_bp.route('/api/subscription/change-tier', methods=['POST'])
@login_required
def change_tier() -> ResponseReturnValue:
    """Self-serve switch between Tier 1 and Tier 2, prorated immediately. Tier 3 is
    master-only (granted once a custom report is built for the school) and never
    reachable from here in either direction."""
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    if not has_access:
        return jsonify({'error': 'Only the school administrator can change the plan.'}), 403
    if active_school.tier not in (1, 2):
        return jsonify({'error': 'Contact us to change your plan.'}), 400
    if not active_school.is_active or not active_school.stripe_subscription_id:
        return jsonify({'error': 'No active subscription to change.'}), 400

    data = request.get_json() or {}
    new_tier = data.get('tier')
    if new_tier not in (1, 2) or new_tier == active_school.tier:
        return jsonify({'error': 'Invalid plan selection.'}), 400

    try:
        # A subscription created through this app's checkout always has exactly one
        # line item (single price, quantity 1), so swapping that item's price is safe
        sub = stripe.Subscription.retrieve(active_school.stripe_subscription_id)
        item_id = sub['items']['data'][0]['id']
        stripe.Subscription.modify(
            active_school.stripe_subscription_id,
            items=[{'id': item_id, 'price': TIER_PRICE_IDS[new_tier]}],
            # always_invoice (not the create_prorations default) so the prorated
            # difference is actually billed now, not left pending until the next
            # yearly renewal
            proration_behavior='always_invoice',
        )
        active_school.tier = new_tier
        db.session.commit()
        return jsonify({'message': f'Plan changed to Tier {new_tier}.'}), 200
    except Exception as e:
        current_app.logger.error(f"Error changing tier: {e}")
        return jsonify({'error': 'Failed to change plan.'}), 500


# ── School settings ───────────────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/settings', methods=['POST'])
@login_required
def update_subscription_settings() -> ResponseReturnValue:
    """Update the school's admin email, admin only."""
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    if not has_access:
        return jsonify({'error': 'Only the admin can update school settings.'}), 403
    data = request.get_json()
    new_email = data.get('admin_email', '').strip()
    if not new_email or '@' not in new_email:
        return jsonify({'error': 'Invalid email address.'}), 400
    try:
        active_school.admin_email = new_email
        db.session.commit()
        return jsonify({'message': 'Settings updated successfully.'}), 200
    except Exception as e:
        current_app.logger.error(f"Error updating school settings: {e}")
        return jsonify({'error': 'Failed to update settings.'}), 500


@subscription_bp.route('/api/subscription/rebrand', methods=['POST'])
@login_required
def rebrand_subscription() -> ResponseReturnValue:
    """Update the school's brand colors, validating the four required hex tokens."""
    data = request.get_json()
    colors = data.get('colors', {})

    error = BrandingLoader.validate_colors(colors)
    if error:
        return jsonify({'error': error}), 400

    try:
        school_id = get_active_school_id()
        branding = BrandingLoader.get_branding(school_id)
        branding['colors'].update(colors)
        BrandingLoader.update_branding(school_id, branding)
        return jsonify({'message': 'Branding updated successfully.'}), 200
    except Exception as e:
        current_app.logger.error(f"Error updating branding: {e}")
        return jsonify({'error': 'Failed to update branding.'}), 500


# ── Team members ─────────────────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/users/<int:user_id>/role', methods=['POST'])
@login_required
def update_user_role(user_id: int) -> ResponseReturnValue:
    """Promote/demote a school member between 'member' and 'admin'.

    Admin-only. Scoped to the active school (never touches another tenant's users).
    Master accounts are provisioned CLI-only and can't be granted or changed here.
    """
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    if not has_access:
        return jsonify({'error': 'Only an admin can manage team members.'}), 403

    data = request.get_json()
    new_role = data.get('role')
    if new_role not in ('member', 'admin'):
        return jsonify({'error': 'Invalid role.'}), 400

    user = db_models.User.query.filter_by(id=user_id, school_id=active_school.id).first()
    if not user:
        return jsonify({'error': 'User not found.'}), 404
    if user.role == 'master':
        return jsonify({'error': 'Master accounts are managed separately.'}), 400

    try:
        user.role = new_role
        db.session.commit()
        return jsonify({'message': 'Role updated successfully.'}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating user role: {e}")
        return jsonify({'error': 'Failed to update role.'}), 500


@subscription_bp.route('/api/subscription/invites', methods=['POST'])
@login_required
def add_invite() -> ResponseReturnValue:
    """Pre-approve an email to sign up to a school whose admin uses a generic mailbox. Admin-only."""
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    if not has_access:
        return jsonify({'error': 'Only an admin can invite members.'}), 403
    if not is_generic_domain(active_school.admin_email):
        return jsonify({'error': 'Invites are only needed for organizations on a generic email domain.'}), 400

    email = (request.get_json().get('email') or '').strip().lower()
    if '@' not in email:
        return jsonify({'error': 'Invalid email address.'}), 400
    if db_models.User.query.filter(db.func.lower(db_models.User.email) == email).first():
        return jsonify({'error': 'That email already has an account.'}), 400
    if db_models.SchoolInvite.query.filter_by(email=email).first():
        return jsonify({'error': 'That email is already invited.'}), 400

    db.session.add(db_models.SchoolInvite(school_id=active_school.id, email=email))
    db.session.commit()
    return jsonify({'message': 'Invite added. They can now create an account.'}), 200


@subscription_bp.route('/api/subscription/invites/<int:invite_id>', methods=['DELETE'])
@login_required
def delete_invite(invite_id: int) -> ResponseReturnValue:
    """Revoke a pending invite. Admin-only, scoped to the active school."""
    active_school = get_active_school()
    has_access, _ = _admin_access(active_school)
    if not has_access:
        return jsonify({'error': 'Only an admin can manage invites.'}), 403
    invite = db_models.SchoolInvite.query.filter_by(id=invite_id, school_id=active_school.id).first()
    if not invite:
        return jsonify({'error': 'Invite not found.'}), 404
    db.session.delete(invite)
    db.session.commit()
    return jsonify({'message': 'Invite removed.'}), 200


# ── Branding PDF preview ─────────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/preview-pdf', methods=['GET'])
@login_required
def preview_branding_pdf() -> ResponseReturnValue:
    """Render a sample PDF using the school's current branding, for the settings preview."""
    from app.services.report_lab_generator import PDF_Generator

    school_id = get_active_school_id()
    branding = BrandingLoader.get_branding(school_id)
    gen = PDF_Generator(school_id, branding)

    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
        tmp_path = f.name

    try:
        gen.generate_color_preview(tmp_path)
        with open(tmp_path, 'rb') as f:
            pdf_bytes = BytesIO(f.read())
    except Exception as e:
        current_app.logger.error(f"Error generating branding preview: {e}")
        return jsonify({'error': 'Failed to generate preview.'}), 500
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass

    pdf_bytes.seek(0)
    return send_file(pdf_bytes, mimetype='application/pdf', download_name='branding_preview.pdf')


# ── Logo upload ───────────────────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/logo', methods=['POST'])
@login_required
def upload_logo() -> ResponseReturnValue:
    """Upload and normalize the school's logo to PNG."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided.'}), 400
    file = request.files['file']
    if not file.filename:
        return jsonify({'error': 'No file selected.'}), 400

    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in LOGO_ALLOWED_EXT:
        return jsonify({'error': 'File must be a PNG or JPG.'}), 400
    file.seek(0, 2)
    if file.tell() > LOGO_MAX_BYTES:
        return jsonify({'error': 'File too large. Maximum size is 10 MB.'}), 400
    file.seek(0)

    # Pillow validates the file is a real image and normalises it to RGBA PNG
    try:
        img = Image.open(file).convert('RGBA')
    except Exception:
        return jsonify({'error': 'Invalid or corrupt image file.'}), 400

    try:
        school_id = get_active_school_id()
        assets_dir = os.path.join(current_app.config['STORAGE'], 'schools', str(school_id), 'assets')
        os.makedirs(assets_dir, exist_ok=True)
        img.save(os.path.join(assets_dir, 'logo.png'), 'PNG')
        return jsonify({'message': 'Logo uploaded successfully.', 'logo_url': f'/storage/schools/{school_id}/assets/logo.png'}), 200
    except Exception as e:
        current_app.logger.error(f"Error saving logo: {e}")
        return jsonify({'error': 'Failed to save logo.'}), 500


# ── Roster helpers ───────────────────────────────────────────────────────────

def _upsert_roster_rows(rows: list[dict[Any, Any]], school_id: int) -> None:
    """Create or update a Pitcher per roster row, keyed by Trackman ID; rows without one are skipped."""
    for row in rows:
        trackman_id = str(row.get('Trackman ID', '')).strip()
        if not trackman_id:
            continue
        first  = str(row.get('First Name', '')).strip()
        last   = str(row.get('Last Name',  '')).strip()
        name   = f'{first} {last}'.strip()
        height = str(row.get('Height', '')).strip() or None
        weight = str(row.get('Weight', '')).strip() or None
        birthdate = None
        bday_str = str(row.get('Birthday', '')).strip()
        if bday_str:
            try:
                birthdate = pd.to_datetime(bday_str).date()
            except Exception:
                pass
        pitcher = db_models.Pitcher.query.filter_by(
            trackman_id=trackman_id, school_id=school_id
        ).first()
        if pitcher:
            if name:
                pitcher.name = name
            pitcher.birthdate = birthdate
            pitcher.height    = height
            pitcher.weight    = weight
        else:
            db.session.add(db_models.Pitcher(
                school_id=school_id,
                trackman_id=trackman_id,
                name=name,
                birthdate=birthdate,
                height=height,
                weight=weight,
            ))


# ── Roster ────────────────────────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/roster', methods=['GET'])
@login_required
def get_roster() -> ResponseReturnValue:
    """List the school's roster as display rows for the roster editor table."""
    pitchers = db_models.Pitcher.query.filter_by(school_id=get_active_school_id()).all()
    roster: list[dict[str, Any]] = []
    for p in pitchers:
        parts = (p.name or '').split(' ', 1)
        roster.append({
            'Trackman ID': p.trackman_id or '',
            'First Name':  parts[0] if parts else '',
            'Last Name':   parts[1] if len(parts) > 1 else '',
            'Birthday':    p.birthdate.isoformat() if p.birthdate else '',
            'Height':      p.height or '',
            'Weight':      p.weight or '',
        })
    columns = ['Trackman ID', 'First Name', 'Last Name', 'Birthday', 'Height', 'Weight']
    return jsonify({'roster': roster, 'columns': columns}), 200


@subscription_bp.route('/api/subscription/roster', methods=['PUT'])
@login_required
def save_roster() -> ResponseReturnValue:
    """Save roster rows edited directly in the roster table."""
    data = request.get_json()
    rows = data.get('rows', [])
    try:
        _upsert_roster_rows(rows, get_active_school_id())
        db.session.commit()
        return jsonify({'message': 'Roster saved successfully.'}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error saving roster: {e}")
        return jsonify({'error': 'Failed to save roster.'}), 500


@subscription_bp.route('/api/subscription/roster', methods=['POST'])
@login_required
def upload_roster() -> ResponseReturnValue:
    """Upload a roster file (CSV/XLSX), validate it, and upsert every row as a Pitcher."""
    from werkzeug.utils import secure_filename
    from app.routes.utils import get_school_directories

    school_temp_folder, _ = get_school_directories()

    if 'file' not in request.files:
        return jsonify({'error': 'No file part in the request'}), 400
    file = request.files['file']
    if not file.filename:
        return jsonify({'error': 'No selected file'}), 400

    filename = secure_filename(file.filename)
    filepath = os.path.join(school_temp_folder, f'{current_user.id}_roster_{filename}')
    file.save(filepath)

    if filepath.endswith('.csv'):
        df = pd.read_csv(filepath)[list(ROSTER_REQUIRED_COLUMNS.keys())]
    elif filepath.endswith(('.xlsx', '.xls')):
        df = pd.read_excel(filepath)[list(ROSTER_REQUIRED_COLUMNS.keys())]
    else:
        try:
            os.remove(filepath)
        except Exception:
            pass
        return jsonify({'error': 'Unsupported file format. Please provide a .csv, .xlsx, or .xls file.'}), 400

    is_valid, result = file_validator.validate_uploaded_file(
        source_df=df, file=file, filepath=filepath,
        required_columns=list(ROSTER_REQUIRED_COLUMNS.keys()),
        column_types=ROSTER_REQUIRED_COLUMNS
    )

    if not is_valid:
        try:
            os.remove(filepath)
        except Exception:
            pass
        return jsonify({'error': result}), 400

    try:
        _upsert_roster_rows(df.fillna('').to_dict(orient='records'), get_active_school_id())
        db.session.commit()
        os.remove(filepath)
        return jsonify({'message': 'Roster uploaded successfully.'}), 200
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error saving roster to DB: {e}")
        try:
            os.remove(filepath)
        except Exception:
            pass
        return jsonify({'error': 'Failed to save roster.'}), 500


# ── Player profile pictures ───────────────────────────────────────────────────

@subscription_bp.route('/api/subscription/roster/pfp/<player_id>', methods=['POST'])
@login_required
def upload_player_pfp(player_id: str) -> ResponseReturnValue:
    """Upload and normalize one player's profile picture to PNG."""
    if not re.match(r'^[\w\-]+$', player_id):
        return jsonify({'error': 'Invalid player ID.'}), 400
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided.'}), 400
    file = request.files['file']
    if not file.filename:
        return jsonify({'error': 'No file selected.'}), 400

    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in LOGO_ALLOWED_EXT:
        return jsonify({'error': 'File must be a PNG or JPG.'}), 400
    file.seek(0, 2)
    if file.tell() > LOGO_MAX_BYTES:
        return jsonify({'error': 'File too large. Maximum size is 10 MB.'}), 400
    file.seek(0)

    try:
        img = Image.open(file).convert('RGBA')
    except Exception:
        return jsonify({'error': 'Invalid or corrupt image file.'}), 400

    try:
        school_id = get_active_school_id()
        player_dir = os.path.join(current_app.config['STORAGE'], 'schools', str(school_id), 'assets', 'players', player_id)
        os.makedirs(player_dir, exist_ok=True)
        img.save(os.path.join(player_dir, 'pfp.png'), 'PNG')
        return jsonify({'message': 'Profile picture uploaded successfully.', 'pfp_url': f'/storage/schools/{school_id}/assets/players/{player_id}/pfp.png'}), 200
    except Exception as e:
        current_app.logger.error(f"Error saving player pfp: {e}")
        return jsonify({'error': 'Failed to save profile picture.'}), 500


@subscription_bp.route('/api/subscription/roster/pfp/bulk', methods=['POST'])
@login_required
def upload_player_pfp_bulk() -> ResponseReturnValue:
    """Match a batch of uploaded photos to roster players by normalized filename, and save each pfp."""
    def normalize(s: str) -> str:
        # Strip diacritics and non-alpha characters so "Martínez" matches "martinez"
        s = unicodedata.normalize('NFD', str(s).lower())
        s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
        return re.sub(r'[^a-z]', '', s)

    files = request.files.getlist('files')
    if not files:
        return jsonify({'error': 'No files provided.'}), 400

    school_id = get_active_school_id()
    pitchers = db_models.Pitcher.query.filter_by(school_id=school_id).all()
    if not pitchers:
        return jsonify({'error': 'No roster found. Please upload a roster first.'}), 400

    name_to_id: dict[str, str] = {}
    for p in pitchers:
        parts = (p.name or '').split(' ', 1)
        first = normalize(parts[0] if parts else '')
        last  = normalize(parts[1] if len(parts) > 1 else '')
        player_id = str(p.trackman_id or '').strip()
        if first and last and player_id:
            name_to_id[first + last] = player_id
            name_to_id[last + first] = player_id

    matched, unmatched = [], []
    for file in files:
        if not file.filename:
            continue

        ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
        if ext not in LOGO_ALLOWED_EXT:
            unmatched.append(file.filename)
            continue

        # Strip path separators from webkitdirectory uploads (e.g. "HEADSHOTS/6_OwensCarter.jpg")
        basename = file.filename.replace('\\', '/').split('/')[-1]
        stem = normalize(os.path.splitext(basename)[0])
        matched_player_id = name_to_id.get(stem)
        if not matched_player_id:
            unmatched.append(file.filename)
            continue

        file.seek(0, 2)
        too_large = file.tell() > LOGO_MAX_BYTES
        file.seek(0)
        if too_large:
            unmatched.append(file.filename)
            continue

        try:
            img = Image.open(file).convert('RGBA')
            player_dir = os.path.join(current_app.config['STORAGE'], 'schools', str(school_id), 'assets', 'players', matched_player_id)
            os.makedirs(player_dir, exist_ok=True)
            img.save(os.path.join(player_dir, 'pfp.png'), 'PNG')
            matched.append(file.filename)
        except Exception as e:
            print(f"!!! PFP SAVE ERROR {file.filename}: {type(e).__name__}: {e}")
            unmatched.append(file.filename)

    return jsonify({
        'message': f'Matched {len(matched)} of {len(matched) + len(unmatched)} photos.',
        'matched': matched,
        'unmatched': unmatched
    }), 200
