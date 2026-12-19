from datetime import timedelta

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from ..extensions import db
from ..models import Residence, Role, Room, User, utcnow
from ..services.audit import log_action
from ..services.email import send_email
from .forms import ForgotForm, LoginForm, RegisterForm, ResetForm

bp = Blueprint("auth", __name__)


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="password-reset")


def make_reset_token(user):
    # Including part of the hash makes the link single-use: it stops working once the password changes.
    return _serializer().dumps({"id": user.id, "h": user.password_hash[-12:]})


def read_reset_token(token, max_age=3600):
    try:
        data = _serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    user = db.session.get(User, data.get("id"))
    if user is None or user.password_hash[-12:] != data.get("h"):
        return None
    return user


def _safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


def residence_choices():
    return [(0, "Choose your residence")] + [
        (r.id, f"{r.name} ({r.campus})") for r in Residence.query.filter_by(is_active=True).order_by(Residence.name)]


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter(db.func.lower(User.email) == form.email.data.strip().lower()).first()
        cfg = current_app.config
        if user is not None and user.is_locked:
            flash("Too many failed attempts. This account is locked for a few minutes; try again later "
                  "or reset your password.", "danger")
            return render_template("auth/login.html", form=form), 429
        if user is None or not user.check_password(form.password.data):
            if user is not None:
                user.failed_logins += 1
                if user.failed_logins >= cfg["MAX_FAILED_LOGINS"]:
                    user.locked_until = utcnow() + timedelta(minutes=cfg["LOCKOUT_MINUTES"])
                    user.failed_logins = 0
                    log_action("auth.locked", user, user=user)
                db.session.commit()
            flash("Email or password is incorrect.", "danger")
            return render_template("auth/login.html", form=form), 401
        if not user.is_active_account:
            flash("This account has been deactivated. Contact the residence office.", "danger")
            return render_template("auth/login.html", form=form), 403

        session.clear()  # new session id on login (prevents session fixation)
        login_user(user, remember=form.remember.data)
        session.permanent = True
        user.failed_logins = 0
        user.locked_until = None
        user.last_login_at = utcnow()
        log_action("auth.login", user, user=user)
        db.session.commit()
        flash(f"Welcome back, {user.first_name}.", "success")
        return redirect(_safe_next(request.args.get("next")) or url_for("main.dashboard"))
    return render_template("auth/login.html", form=form)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    log_action("auth.logout", current_user)
    db.session.commit()
    logout_user()
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.index"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = RegisterForm()
    form.residence_id.choices = residence_choices()
    rooms = Room.query.filter_by(residence_id=form.residence_id.data).order_by(Room.number).all() \
        if form.residence_id.data else []
    form.room_id.choices = [(0, "Choose your room")] + [(r.id, f"Room {r.number}") for r in rooms]

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        room = db.session.get(Room, form.room_id.data)
        errors = False
        if room is None or room.residence_id != form.residence_id.data:
            form.room_id.errors.append("Choose a room in your residence.")
            errors = True
        if User.query.filter(db.func.lower(User.email) == email).first():
            form.email.errors.append("An account with this email already exists.")
            errors = True
        if User.query.filter_by(student_number=form.student_number.data).first():
            form.student_number.errors.append("This student number is already registered.")
            errors = True
        if not errors:
            user = User(student_number=form.student_number.data, first_name=form.first_name.data,
                        last_name=form.last_name.data, email=email, phone=form.phone.data or None,
                        role=Role.STUDENT, room=room, consent_at=utcnow())
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()
            log_action("auth.register", user, user=user)
            db.session.commit()
            session.clear()
            login_user(user)
            flash("Your account is ready. You can report a fault now.", "success")
            return redirect(url_for("main.dashboard"))
    return render_template("auth/register.html", form=form)


@bp.route("/rooms/<int:residence_id>")
def rooms(residence_id):
    """Rooms of a residence, used by the registration and profile forms to fill the room list."""
    rows = Room.query.filter_by(residence_id=residence_id).order_by(Room.number).all()
    return jsonify([{"id": r.id, "label": f"Room {r.number}" + (f" (Block {r.block})" if r.block else "")}
                    for r in rows])


@bp.route("/forgot", methods=["GET", "POST"])
def forgot():
    form = ForgotForm()
    if form.validate_on_submit():
        user = User.query.filter(db.func.lower(User.email) == form.email.data.strip().lower()).first()
        if user is not None and user.is_active_account:
            link = url_for("auth.reset", token=make_reset_token(user), _external=True)
            send_email(user.email, "Reset your password",
                       f"Hi {user.first_name},\n\nUse this link within an hour to choose a new password:\n{link}\n\n"
                       "If you didn't ask for this, you can ignore this email.")
            log_action("auth.reset_requested", user, user=user)
            db.session.commit()
        # Same answer either way so the form can't be used to find out who has an account.
        flash("If that email has an account, a reset link is on its way.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot.html", form=form, mail_enabled=bool(current_app.config["MAIL_SERVER"]))


@bp.route("/reset/<token>", methods=["GET", "POST"])
def reset(token):
    user = read_reset_token(token)
    if user is None:
        flash("That reset link is invalid or has expired. Ask for a new one.", "danger")
        return redirect(url_for("auth.forgot"))
    form = ResetForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.failed_logins = 0
        user.locked_until = None
        log_action("auth.reset_done", user, user=user)
        db.session.commit()
        flash("Password changed. Sign in with your new password.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset.html", form=form)
