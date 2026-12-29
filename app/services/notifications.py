import json
import os
import urllib.error
import urllib.request

from flask import current_app, url_for
from markupsafe import escape

from app.db.models import School, TierThreeRequest, User
from app.services.auth import Auth

RESEND_URL = 'https://api.resend.com/emails'
FROM_ADDRESS = 'Stat Line <no-reply@stat-line.app>'
OWNER_ADDRESS = 'thomas@stat-line.app'


def notify_tier3_interest(request: TierThreeRequest) -> None:
    """Stub -- will send mail via the email service once it exists. Logs for now."""
    current_app.logger.info(f"Tier 3 interest: {request.org_name} <{request.contact_email}>")


def send_email(to: str, subject: str, html: str, headers: dict | None = None) -> bool:
    """Send one email through Resend. Logs and returns False on failure -- never raises,
    so a mail outage can't break the request that triggered it."""
    api_key = os.environ.get('RESEND_API_KEY')
    if not api_key:
        current_app.logger.warning(f"RESEND_API_KEY not set; email to {to} not sent")
        return False
    req = urllib.request.Request(
        RESEND_URL,
        data=json.dumps({'from': FROM_ADDRESS, 'to': [to], 'subject': subject, 'html': html,
                         **({'headers': headers} if headers else {})}).encode(),
        # Cloudflare in front of Resend 403s urllib's default User-Agent
        headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json',
                 'User-Agent': 'stat-line/1.0'},
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except urllib.error.HTTPError as e:
        current_app.logger.error(f"Resend rejected email to {to}: {e.code} {e.read().decode(errors='replace')}")
        return False
    except Exception:
        current_app.logger.exception(f"Resend failed for {to}")
        return False


def notify_school_signup(school: School) -> bool:
    """Tell the owner an organization signed up through an emailed signup link."""
    body = (f'<p><strong>{escape(school.name)}</strong> signed up with a signup link (Tier {school.tier}, no payment).</p>'
            f'<p>Admin email: {escape(school.admin_email)}<br>Slug: {escape(school.slug)}<br>'
            f'TrackMan ID: {escape(school.trackman_id)}</p>')
    return send_email(OWNER_ADDRESS, f'New signup: {school.name}', _email_shell(body, 'Stat_Line signup notification'))


def send_verification_email(user: User) -> bool:
    """Email the user a signed, expiring link that marks their address verified."""
    base = current_app.config.get('APP_BASE_URL') or ''
    link = base + url_for('auth.verify_email', token=Auth.verification_token(user.email))
    p = 'style="margin:0 0 16px;font-size:15px;line-height:1.6;"'
    body = (
        f'<h1 style="margin:0 0 16px;font-family:Georgia,serif;font-size:22px;color:{NAVY};">Verify your email</h1>'
        f'<p {p}>Hi {escape(user.first_name)},</p>'
        f'<p {p}>Confirm this address to finish setting up your Stat_Line account.</p>'
        # Table-wrapped link: the button style most email clients (Outlook included) render.
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 24px;"><tr>'
        f'<td style="background:{NAVY};border-radius:4px;border-bottom:3px solid {GOLD};">'
        f'<a href="{link}" style="display:inline-block;padding:12px 28px;font-size:15px;font-weight:bold;'
        'color:#ffffff;text-decoration:none;">Verify email address</a></td></tr></table>'
        f'<p {p}>This link expires in 24 hours.</p>'
        '<p style="margin:0;font-size:13px;line-height:1.5;color:#666666;">Button not working? Paste this link into your browser:<br>'
        f'<a href="{link}" style="color:{NAVY};word-break:break-all;">{link}</a></p>'
    )
    footer = "You received this because this address was used to sign up for Stat_Line. If that wasn't you, you can ignore this email."
    return send_email(user.email, 'Verify your Stat_Line email', _email_shell(body, footer))


def send_password_reset_email(user: User, code: str) -> bool:
    """Email the user their one-time password-reset code."""
    html = (f'<p>Hi {user.first_name},</p>'
            f'<p>Your Stat Line password reset code is <strong style="font-size:20px;letter-spacing:2px">{code}</strong>. '
            f'It expires in 15 minutes. If you did not request this, you can ignore this email.</p>')
    return send_email(user.email, 'Your Stat Line password reset code', html)


# Brand colors from static/css/base.css. Email clients ignore <style> blocks and CSS variables, so the
# shell is a 600px table with inline styles only, and pins a light scheme so dark-mode clients
# don't invert the posts' own text colors.
NAVY, GOLD = '#0B1F3A', '#E8B84B'


def _email_shell(body: str, footer: str) -> str:
    """Wrap an email body (and footer HTML) in the branded Stat_Line layout."""
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light only">'
        '</head>'
        '<body style="margin:0;padding:0;background:#f0eeea;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0eeea;">'
        '<tr><td align="center" style="padding:24px 12px;">'
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" '
        'style="width:100%;max-width:600px;background:#ffffff;border-radius:6px;overflow:hidden;">'
        f'<tr><td style="background:{NAVY};padding:20px 28px;border-bottom:4px solid {GOLD};'
        'font-family:Georgia,serif;font-size:24px;font-weight:bold;letter-spacing:1px;color:#f5f2ed;">'
        f'Stat<span style="color:{GOLD};">_</span>Line</td></tr>'
        '<tr><td style="padding:28px;font-family:Arial,Helvetica,sans-serif;color:#1a1a1a;">'
        f'{body}</td></tr>'
        '<tr><td style="padding:18px 28px;background:#f7f5f1;border-top:1px solid #e3e0da;'
        'font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.5;color:#666666;">'
        f'{footer}</td></tr>'
        '</table></td></tr></table></body></html>'
    )


def send_newsletter_email(email: str, subject: str, html: str) -> bool:
    """Send one newsletter with the recipient's own one-click unsubscribe link (footer + RFC 8058 headers)."""
    base = current_app.config.get('APP_BASE_URL') or ''
    unsub = f"{base}/unsubscribe/{Auth.unsubscribe_token(email)}"
    footer = (f'You are receiving this because you opted in to Stat_Line updates. '
              f'<a href="{unsub}" style="color:#666666;">Unsubscribe</a><br>{os.environ.get("NEWSLETTER_ADDRESS", "")}')
    body = _email_shell(html, footer)
    return send_email(email, subject, body, headers={
        'List-Unsubscribe': f'<{unsub}>',
        'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
    })
