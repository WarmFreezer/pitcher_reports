# app/cli.py
import os
import click
from flask import Flask, current_app
from flask.cli import with_appcontext

from app.db import models
from app.services import auth, branding_loader
from app.services.report import pitch_order

Auth = auth.Auth
db = models.db
User = models.User
School = models.School
Branding_Loader = branding_loader.BrandingLoader

def register_cli_commands(app: Flask) -> None:
    """Register all `flask <command>` CLI commands on the given app."""
    @app.cli.command("init-db")
    @with_appcontext
    def init_db() -> None:
        """Initialize the database."""
        models.db.create_all()
        click.echo("Database initialized.")

    @app.cli.command("reset-db")
    @with_appcontext
    def reset_db() -> None:
        """Drop all tables and reinitialize the database. WARNING: This deletes all data!"""
        if click.confirm('This will delete all data. Are you sure?'):
            models.db.drop_all()
            models.db.create_all()
            click.echo("Database reset complete.")

    @app.cli.command("seed-pitch-types")
    @with_appcontext
    def seed_pitch_types() -> None:
        """Seed the pitch_types table from the pitch_order dictionary in report.py."""
        added = 0
        for name, abbreviation in pitch_order.items():
            if not models.Pitch_Types.query.filter_by(name=name).first():
                models.db.session.add(models.Pitch_Types(name=name, abbreviation=abbreviation))
                added += 1
        models.db.session.commit()
        click.echo(f"Seeded {added} pitch type(s). ({len(pitch_order) - added} already existed.)")

    @app.cli.command("create-user-func")
    @click.argument("email")
    @click.argument("password")
    @click.option("--first-name", default="User")
    @click.option("--last-name", default="User")
    @click.option("--school-id", default=1, type=int)
    @click.option("--role", default="user")
    @with_appcontext
    def create_user_func(email: str, password: str, first_name: str, last_name: str, school_id: int, role: str) -> None:
        auth.Auth().create_user(email, password, first_name, last_name, school_id, role=role)
        click.echo(f"User {email} created.")

    @app.cli.command("create-school-func")
    @click.argument("name")
    @click.argument("slug")
    @click.argument("primary-color")
    @click.argument("secondary-color")
    @click.argument("tertiary-color")
    @click.argument("accent-color")
    @click.argument("light-color")
    @click.argument("dark-color")
    @with_appcontext
    def create_school_func(name: str, slug: str, primary_color: str, secondary_color: str, tertiary_color: str, accent_color: str, light_color: str, dark_color: str) -> None:
        """Create a new school."""
        school = models.School(name=name, slug=slug)
        models.db.session.add(school)
        models.db.session.commit()
        
        branding_data = {
            'name': name,
            'primary_color': primary_color,
            'secondary_color': secondary_color,
            'tertiary_color': tertiary_color,
            'accent_color': accent_color,
            'light_color': light_color,
            'dark_color': dark_color,
            'logo': 'logo.png'
        }
        
        Branding_Loader.create_school_dir(school.id, branding_data)
        click.echo(f'✓ School "{name}" created!')
        click.echo(f'  Add logo to: storage/schools/{school.id}/logo.png')

    @app.cli.command("list-users")
    @with_appcontext
    def list_users() -> None:
        """List all users."""
        users = models.User.query.all()
        if not users:
            click.echo('No users found')
            return
        
        click.echo('\n=== Users ===')
        for user in users:
            click.echo(f'{user.id}. {user.email} - {user.first_name} {user.last_name} ({user.school.name}) - {user.role}')

    @app.cli.command("list-schools")
    @with_appcontext
    def list_schools() -> None:
        """List all schools."""
        schools = models.School.query.all()
        if not schools:
            click.echo('No schools found')
            return
        
        click.echo('\n=== Schools ===')
        for school in schools:
            click.echo(f'{school.id}. {school.name} ({school.slug})')
            click.echo('No users found')
        
        return
        
    @app.cli.command()
    def create_school() -> None:
        """Interactively create a school (name + slug only, no branding)."""
        name = input("Enter school name: ")
        slug = input("Enter school slug (e.g., myschool): ")

        school = School(name=name, slug=slug)
        db.session.add(school)
        db.session.commit()

        #branding_data = {
        #    'name': name,
        #    'primary_color': input("Enter primary color (hex code, e.g., #009999): "),
        #    'secondary_color': input("Enter secondary color (hex code, e.g., #000000): "),
        #    'logo': 'logo.png'
        #}

        #Branding_Loader.create_school_dir(slug, branding_data)
        print(f"School '{name}' created with slug '{slug}' and branding initialized. Add logo to the school's assets directory.")

    @app.cli.command()
    def create_user() -> None:
        """Interactively create a user, resolving their school by id."""
        email = input("Enter user email: ")
        password = input("Enter user password: ")
        first_name = input("Enter user first name: ")
        last_name = input("Enter user last name: ")
        schools = School.query.all()
        print("\nAvailable Schools:")
        for school in schools:
            print(f"- {school.id}. {school.name} (slug: {school.slug})")

        school_id_input = input("Enter school id for the user: ")
        role = input("Enter user role (student/admin): ")

        try:
            school_id = int(school_id_input)
        except ValueError:
            print(f"'{school_id_input}' is not a valid school id.")
            return

        school = db.session.get(School, school_id)
        if not school:
            print(f"School with id '{school_id}' not found.")
            return

        Auth.create_user(email, password, first_name, last_name, school.id, role)
        print(f"User '{email}' created successfully with role '{role}'.")

    @app.cli.command("create-signup-link")
    @click.argument("emails", nargs=-1, required=True)
    @with_appcontext
    def create_signup_link(emails: tuple[str, ...]) -> None:
        """Print a no-payment Tier 2 organization signup link for each admin email."""
        base = current_app.config['APP_BASE_URL']
        if not base:
            raise click.ClickException("Set APP_BASE_URL first (the links are built from it).")
        for email in emails:
            if '@' not in email:
                raise click.ClickException(f"'{email}' is not an email address.")
            click.echo(f"{email}: {base}/schools/invite/{Auth.school_signup_token(email)}")

    DRY_RUN_ADDRESS = 'thomas@stat-line.app'

    @app.cli.command("send-newsletter")
    @click.argument("campaign_id")
    @click.argument("subject")
    @click.argument("html_file", type=click.Path(exists=True, dir_okay=False))
    @click.option("--limit", default=50, show_default=True, help="Max emails this run (Resend's free tier caps daily sends).")
    @click.option("--dry-run", is_flag=True, help="Send only a test copy to DRY_RUN_ADDRESS, and report who would be emailed; nobody else is mailed.")
    @with_appcontext
    def send_newsletter(campaign_id: str, subject: str, html_file: str, limit: int, dry_run: bool) -> None:
        """Send a newsletter to opted-in, verified users, at most --limit per run.

        Re-run daily with the same CAMPAIGN_ID until it reports 0 remaining: users already
        sent this campaign are skipped, so nobody is mailed twice."""
        from app.services.notifications import send_newsletter_email

        # CAN-SPAM: commercial email must carry a postal address, so refuse to send without one.
        if not os.environ.get('NEWSLETTER_ADDRESS') and not dry_run:
            raise click.ClickException("Set NEWSLETTER_ADDRESS (postal address for the email footer) first.")

        User = models.User
        pending = User.query.filter(
            User.is_active.is_(True),User.email_verified, User.newsletter_opt_in,
            (User.newsletter_last_sent.is_(None)) | (User.newsletter_last_sent != campaign_id),
        )
        total = pending.count()
        batch = pending.order_by(User.id).limit(limit).all()
        with open(html_file, encoding='utf-8') as f:
            html = f.read()
        if dry_run:
            ok = send_newsletter_email(DRY_RUN_ADDRESS, subject, html)
            click.echo(f"Test copy to {DRY_RUN_ADDRESS}: {'sent' if ok else 'FAILED'}. "
                       f"Would send to {len(batch)} of {total} pending recipients.")
            return
        sent = 0
        for user in batch:
            if send_newsletter_email(user.email, subject, html):
                user.newsletter_last_sent = campaign_id
                models.db.session.commit()
                sent += 1
        click.echo(f"Sent {sent}/{len(batch)}. {total - sent} remaining for campaign '{campaign_id}'.")

    @app.cli.command()
    def rebuild_game_index() -> None:
        """Rebuild the game index for all schools."""
        from app.services.game_archive import rebuild_manifest
        from app.db.models import School

        schools = School.query.all()
        for school in schools:
            games_dir = os.path.join(app.config['STORAGE'], 'schools', str(school.id), 'games')
            print(f"Rebuilding game index for school: {school.name} (slug: {school.slug})")
            count = rebuild_manifest(games_dir)

        print("Game index rebuilt successfully.")

    @app.cli.command("migrate-school-storage")
    @with_appcontext
    def migrate_school_storage_cmd() -> None:
        """
        One-time migration: move each school's storage directory from the old
        slug-keyed layout to the id-keyed layout. Idempotent — safe to re-run.
        Run this after deploying the code that reads storage by school.id but
        before dropping the unique constraint on schools.slug (see
        docs/test-plan-slug-migration.md).
        """
        from app.services.storage_migration import migrate_school_storage

        storage_root = current_app.config['STORAGE']
        migrated, skipped = 0, 0
        for school in models.School.query.all():
            if migrate_school_storage(storage_root, school.id, school.slug):
                click.echo(f'✓ Migrated {school.name} (slug: {school.slug}) -> schools/{school.id}')
                migrated += 1
            else:
                skipped += 1

        click.echo(f'Done. {migrated} migrated, {skipped} already up to date or nothing to migrate.')