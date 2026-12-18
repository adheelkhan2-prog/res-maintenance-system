"""Command-line tasks: `flask --app wsgi <command>`."""
import click

from .extensions import db
from .models import Role, User, utcnow
from .validators import password_problem


def register(app):
    @app.cli.command("init-db")
    def init_db():
        """Create the database tables."""
        db.create_all()
        click.echo("Tables created.")

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Drop all data first.")
    def seed_cmd(reset):
        """Load demo residences, users and request history."""
        from .seed import seed
        if reset:
            db.drop_all()
            db.create_all()
        elif User.query.first() is not None:
            raise click.ClickException("The database already has data. Use --reset to start over.")
        counts = seed()
        click.echo(f"Seeded {counts['users']} users and {counts['requests']} requests. "
                   "Sign in as admin@resfix.local / Password123")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--first-name", prompt=True)
    @click.option("--last-name", prompt=True)
    @click.password_option()
    def create_admin(email, first_name, last_name, password):
        """Create an administrator account (for a fresh production database)."""
        problem = password_problem(password)
        if problem:
            raise click.ClickException(problem)
        if User.query.filter_by(email=email.lower()).first():
            raise click.ClickException("That email is already registered.")
        user = User(email=email.lower(), first_name=first_name, last_name=last_name, role=Role.ADMIN,
                    consent_at=utcnow())
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrator {email} created.")

    @app.cli.command("housekeeping")
    def housekeeping():
        """Close resolved requests nobody confirmed (run daily, e.g. as a cron job)."""
        from .services.workflow import auto_close_resolved
        n = auto_close_resolved()
        db.session.commit()
        click.echo(f"Closed {n} request(s).")
