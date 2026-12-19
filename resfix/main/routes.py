import hashlib
import json
import secrets

from flask import Blueprint, Response, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user

from ..decorators import can_view_request, safe_referrer
from ..extensions import db
from ..models import MaintenanceRequest, Notification, Residence, Role, Room, Status, User
from ..services import reports
from ..services.audit import log_action
from .forms import DeleteAccountForm, PasswordForm, ProfileForm

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return render_template("main/index.html")


@bp.route("/healthz")
def health():
    db.session.execute(db.text("SELECT 1"))
    return jsonify(status="ok")


@bp.route("/privacy")
def privacy():
    return render_template("main/privacy.html")


@bp.route("/help")
def help_page():
    return render_template("main/help.html")


@bp.route("/dashboard")
@login_required
def dashboard():
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    if current_user.is_technician:
        return redirect(url_for("tech.jobs"))
    mine = MaintenanceRequest.query.filter_by(requester_id=current_user.id)
    counts = {
        "open": mine.filter(MaintenanceRequest.status.in_(Status.OPEN)).count(),
        "awaiting": mine.filter(MaintenanceRequest.status == Status.RESOLVED).count(),
        "closed": mine.filter(MaintenanceRequest.status.in_((Status.CLOSED, Status.CANCELLED))).count(),
    }
    recent = mine.order_by(MaintenanceRequest.updated_at.desc()).limit(5).all()
    awaiting = mine.filter(MaintenanceRequest.status == Status.RESOLVED).all()
    room_history = []
    if current_user.room_id:
        room_history = (MaintenanceRequest.query.filter(MaintenanceRequest.room_id == current_user.room_id,
                                                        MaintenanceRequest.requester_id != current_user.id,
                                                        MaintenanceRequest.status.in_(Status.OPEN))
                        .order_by(MaintenanceRequest.created_at.desc()).limit(5).all())
    return render_template("main/dashboard.html", counts=counts, recent=recent, awaiting=awaiting,
                           room_history=room_history, summary=reports.summary(
                               current_user.room.residence_id if current_user.room else None))


# --- notifications ------------------------------------------------------------

@bp.route("/notifications")
@login_required
def notifications():
    page = request.args.get("page", 1, type=int)
    items = (Notification.query.filter_by(user_id=current_user.id)
             .order_by(Notification.created_at.desc()).paginate(page=page, per_page=20, error_out=False))
    return render_template("main/notifications.html", items=items)


@bp.route("/notifications/<int:note_id>/open")
@login_required
def open_notification(note_id):
    note = Notification.query.filter_by(id=note_id, user_id=current_user.id).first_or_404()
    note.is_read = True
    db.session.commit()
    req = db.session.get(MaintenanceRequest, note.request_id) if note.request_id else None
    if note.request_id and (req is None or not can_view_request(current_user, req)):
        # e.g. the job was reassigned to another technician, or the request was deleted
        flash("You no longer have access to that request.", "info")
        return redirect(url_for("main.notifications"))
    return redirect(note.link or url_for("main.notifications"))


@bp.route("/notifications/read-all", methods=["POST"])
@login_required
def read_all():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify(unread=0)
    return redirect(safe_referrer(url_for("main.notifications")))


# --- profile --------------------------------------------------------------------

@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    form = ProfileForm(obj=current_user)
    pw_form = PasswordForm(prefix="pw")
    delete_form = DeleteAccountForm(prefix="del")
    residences = Residence.query.filter_by(is_active=True).order_by(Residence.name).all()
    form.residence_id.choices = [(0, "No residence")] + [(r.id, r.name) for r in residences]
    if request.method == "GET":
        form.residence_id.data = current_user.room.residence_id if current_user.room else 0
        form.room_id.data = current_user.room_id or 0
    selected = form.residence_id.data or 0
    form.room_id.choices = [(0, "No room")] + [
        (r.id, f"Room {r.number}") for r in Room.query.filter_by(residence_id=selected).order_by(Room.number)]

    if form.submit.data and form.validate_on_submit():
        current_user.first_name = form.first_name.data
        current_user.last_name = form.last_name.data
        current_user.phone = form.phone.data or None
        current_user.notify_email = form.notify_email.data
        room = db.session.get(Room, form.room_id.data) if form.room_id.data else None
        if current_user.is_student:
            if room is None or room.residence_id != form.residence_id.data:
                form.room_id.errors.append("Choose a room in your residence.")
                return render_template("main/profile.html", form=form, pw_form=pw_form, delete_form=delete_form)
            current_user.room = room
        log_action("profile.update", current_user)
        db.session.commit()
        flash("Profile saved.", "success")
        return redirect(url_for("main.profile"))
    return render_template("main/profile.html", form=form, pw_form=pw_form, delete_form=delete_form)


@bp.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    pw_form = PasswordForm(prefix="pw")
    if pw_form.validate_on_submit():
        if not current_user.check_password(pw_form.current.data):
            flash("Your current password is incorrect.", "danger")
        else:
            current_user.set_password(pw_form.password.data)
            log_action("profile.password", current_user)
            db.session.commit()
            flash("Password changed.", "success")
    else:
        for errors in pw_form.errors.values():
            for error in errors:
                flash(error, "danger")
    return redirect(url_for("main.profile"))


@bp.route("/profile/api-token", methods=["POST"])
@login_required
def api_token():
    token = secrets.token_urlsafe(32)
    current_user.api_token_hash = hashlib.sha256(token.encode()).hexdigest()
    log_action("profile.api_token", current_user)
    db.session.commit()
    flash("New API token created. Copy it now: it won't be shown again.", "success")
    session["new_api_token"] = token
    return redirect(url_for("main.profile") + "#api")


@bp.route("/profile/api-token/revoke", methods=["POST"])
@login_required
def revoke_api_token():
    current_user.api_token_hash = None
    log_action("profile.api_token_revoked", current_user)
    db.session.commit()
    flash("API token revoked.", "info")
    return redirect(url_for("main.profile") + "#api")


@bp.route("/profile/export")
@login_required
def export_data():
    """POPIA: a person may ask what personal information is held about them."""
    u = current_user
    data = {
        "account": {
            "student_number": u.student_number, "first_name": u.first_name, "last_name": u.last_name,
            "email": u.email, "phone": u.phone, "role": u.role, "room": u.room.label if u.room else None,
            "created_at": u.created_at.isoformat(), "consent_at": u.consent_at.isoformat() if u.consent_at else None,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "email_notifications": u.notify_email,
        },
        "requests": [{
            "reference": r.reference, "title": r.title, "description": r.description, "category": r.category.name,
            "priority": r.priority, "status": r.status, "location": r.location_label,
            "created_at": r.created_at.isoformat(),
            "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            "comments": [{"body": c.body, "at": c.created_at.isoformat()} for c in r.comments
                         if not c.is_internal and c.author_id == u.id],
            "feedback": {"rating": r.feedback.rating, "comment": r.feedback.comment} if r.feedback else None,
        } for r in u.requests],
        "notifications": [{"message": n.message, "at": n.created_at.isoformat()} for n in u.notifications],
    }
    log_action("profile.export", u)
    db.session.commit()
    return Response(json.dumps(data, indent=2), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=my-resfix-data.json"})


def anonymise(user):
    """Remove personal details but keep the maintenance records (the room's repair history)."""
    user.first_name = "Former"
    user.last_name = "user"
    user.email = f"removed-{user.id}@resfix.invalid"
    user.student_number = None
    user.phone = None
    user.room = None
    user.is_active_account = False
    user.notify_email = False
    user.api_token_hash = None
    user.set_password(secrets.token_urlsafe(32))
    Notification.query.filter_by(user_id=user.id).delete()


@bp.route("/profile/delete", methods=["POST"])
@login_required
def delete_account():
    form = DeleteAccountForm(prefix="del")
    if not form.validate_on_submit() or not current_user.check_password(form.password.data):
        flash("Password incorrect: your account was not deleted.", "danger")
        return redirect(url_for("main.profile"))
    if current_user.is_admin and User.query.filter_by(role=Role.ADMIN, is_active_account=True).count() <= 1:
        flash("You are the only administrator. Make someone else an administrator first.", "warning")
        return redirect(url_for("main.profile"))
    user = current_user._get_current_object()
    log_action("profile.delete", user)
    anonymise(user)
    db.session.commit()
    logout_user()
    session.clear()
    flash("Your account was deleted and your personal details removed.", "info")
    return redirect(url_for("main.index"))


@bp.route("/notifications/count")
@login_required
def notification_count():
    return jsonify(unread=current_user.unread_count)

