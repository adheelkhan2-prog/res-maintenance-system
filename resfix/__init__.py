"""ResFix: Res/Room Maintenance Request System.

create_app() is the application factory: it loads the config, binds the extensions, registers the
blueprints (one per area of the site) and creates the tables on first run.
"""
import logging
import os
import time

from flask import Flask, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import CONFIGS
from .extensions import bcrypt, csrf, db, login_manager


def create_app(config_name=None, overrides=None):
    config_name = config_name or os.environ.get("FLASK_ENV_NAME") or (
        "production" if os.environ.get("RENDER") or os.environ.get("PYTHONANYWHERE_DOMAIN") else "development")
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(CONFIGS[config_name])
    app.config.update(overrides or {})
    if config_name == "production" and app.config["SECRET_KEY"] == "dev-only-change-me":
        raise RuntimeError("Set the SECRET_KEY environment variable before running in production.")

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    logging.basicConfig(level=logging.INFO)

    db.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    from .admin.routes import bp as admin_bp
    from .api.routes import bp as api_bp
    from .auth.routes import bp as auth_bp
    from .main.routes import bp as main_bp
    from .tech.routes import bp as tech_bp
    from .tickets.routes import bp as tickets_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(tickets_bp, url_prefix="/requests")
    app.register_blueprint(tech_bp, url_prefix="/technician")
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(api_bp, url_prefix="/api/v1")

    from . import cli, template_helpers
    template_helpers.register(app)
    cli.register(app)
    _register_security(app)
    _register_errors(app)
    _register_housekeeping(app)

    with app.app_context():
        _prepare_database(seed=os.environ.get("SEED_DEMO_DATA", "").lower() in {"1", "true", "yes"})

    return app


def _register_housekeeping(app):
    """Run the daily clean-up (auto-close of unconfirmed fixes) from normal traffic, so it needs no cron job."""
    state = {"next": 0.0}

    @app.before_request
    def housekeeping():
        if not app.config.get("AUTO_HOUSEKEEPING") or request.endpoint in (None, "static", "main.health"):
            return
        now = time.monotonic()
        if now < state["next"]:
            return
        state["next"] = now + 3600
        from .services.workflow import auto_close_resolved
        try:
            closed = auto_close_resolved()
            db.session.commit()
            if closed:
                app.logger.info("Housekeeping closed %s unconfirmed request(s)", closed)
        except Exception:  # never let clean-up break the page the person asked for
            db.session.rollback()
            app.logger.exception("Housekeeping failed")


def _add_missing_columns():
    """Small forward-only upgrade for databases created by an earlier version (create_all never alters tables)."""
    columns = {c["name"] for c in db.inspect(db.engine).get_columns("attachments")}
    if "data" not in columns:
        blob = "BYTEA" if db.engine.dialect.name == "postgresql" else "BLOB"
        db.session.execute(db.text(f"ALTER TABLE attachments ADD COLUMN data {blob}"))
        db.session.commit()


def _prepare_database(seed=False):
    """Create the tables (and demo data if asked) once, even when several gunicorn workers start together."""
    postgres = db.engine.dialect.name == "postgresql"
    if postgres:  # other workers wait here until the first one is done
        db.session.execute(db.text("SELECT pg_advisory_lock(7310)"))
    try:
        db.create_all()
        _add_missing_columns()
        if seed:
            from .seed import seed_if_empty
            seed_if_empty()
    finally:
        if postgres:
            db.session.execute(db.text("SELECT pg_advisory_unlock(7310)"))
            db.session.commit()


@login_manager.user_loader
def load_user(user_id):
    from .models import User
    return db.session.get(User, int(user_id))


def _register_security(app):
    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
            "font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
        )
        if request.is_secure:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if request.endpoint and not request.endpoint.startswith("static"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response


def _register_errors(app):
    from flask import jsonify

    def wants_json():
        return request.path.startswith("/api/")

    def handler(code, title, message):
        def handle(error):
            if wants_json():
                return jsonify(error=title, message=getattr(error, "description", message)), code
            return render_template("errors/error.html", code=code, title=title, message=message), code
        return handle

    app.register_error_handler(400, handler(400, "Bad request", "Something in that request wasn't right."))
    app.register_error_handler(403, handler(403, "Not allowed", "You don't have access to that page."))
    app.register_error_handler(404, handler(404, "Not found", "We couldn't find that page."))
    app.register_error_handler(405, handler(405, "Method not allowed", "That action isn't allowed here."))
    app.register_error_handler(413, handler(413, "Too large", "Photos must be smaller than 5 MB in total."))
    app.register_error_handler(429, handler(429, "Too many attempts", "Please wait a moment and try again."))
    app.register_error_handler(500, handler(500, "Something went wrong",
                                            "An unexpected error happened. It has been logged."))

    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        if wants_json():
            return jsonify(error="CSRF token missing or invalid", message=error.description), 400
        return render_template("errors/error.html", code=400, title="Form expired",
                               message="The form expired. Go back, refresh the page and try again."), 400
