"""Admin oversight: dashboard, all requests, people, places, categories, announcements, reports, audit log."""
import re
import secrets
from datetime import timedelta

from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from ..decorators import roles_required, safe_referrer
from ..extensions import db
from ..main.routes import anonymise
from ..models import (
    Announcement,
    AuditLog,
    Category,
    MaintenanceRequest,
    Notification,
    Residence,
    Role,
    Room,
    Status,
    User,
    utcnow,
)
from ..services import reports
from ..services.audit import log_action
from ..services.workflow import WorkflowError, assign, auto_close_resolved, return_to_queue, suggest_technician
from ..tickets.routes import filtered_requests
from .forms import AnnouncementForm, CategoryForm, EditUserForm, ResidenceForm, RoomsForm, StaffForm

bp = Blueprint("admin", __name__)
SAST = timedelta(hours=2)


@bp.before_request
@roles_required(Role.ADMIN)
def guard():
    """Every page in this blueprint is admin-only."""
    return


@bp.route("/")
def dashboard():
    now = utcnow()
    overdue = (MaintenanceRequest.query.filter(MaintenanceRequest.status.in_(Status.OPEN),
                                               MaintenanceRequest.due_at < now)
               .order_by(MaintenanceRequest.due_at).limit(8).all())
    unassigned = (MaintenanceRequest.query.filter_by(status=Status.SUBMITTED)
                  .order_by(MaintenanceRequest.created_at).limit(8).all())
    suggestions = {r.id: suggest_technician(r) for r in unassigned}
    technicians = User.query.filter_by(role=Role.TECHNICIAN, is_active_account=True).order_by(User.first_name).all()
    return render_template("admin/dashboard.html", summary=reports.summary(), overdue=overdue, unassigned=unassigned,
                           suggestions=suggestions, technicians=technicians,
                           chart_data={"status": reports.by_status(), "category": reports.by_category(),
                                       "residence": reports.by_residence(), "trend": reports.trend(30)})


@bp.route("/requests")
def all_requests():
    page = request.args.get("page", 1, type=int)
    query = filtered_requests(MaintenanceRequest.query)
    items = query.paginate(page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False)
    return render_template("admin/requests.html", items=items,
                           categories=Category.query.order_by(Category.name).all(),
                           residences=Residence.query.order_by(Residence.name).all(),
                           technicians=User.query.filter_by(role=Role.TECHNICIAN).order_by(User.first_name).all())


@bp.route("/requests/export.csv")
def export_csv():
    rows = filtered_requests(MaintenanceRequest.query).all()
    log_action("export.csv", details=f"{len(rows)} requests")
    db.session.commit()
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    return Response(reports.requests_csv(rows), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=maintenance-requests-{stamp}.csv"})


@bp.route("/requests/bulk-assign", methods=["POST"])
def bulk_assign():
    """Assign every selected unassigned request to its suggested (or a chosen) technician."""
    ids = [int(i) for i in request.form.getlist("request_ids") if i.isdigit()]
    chosen = request.form.get("technician_id", type=int)
    done = 0
    for req in MaintenanceRequest.query.filter(MaintenanceRequest.id.in_(ids)).all():
        tech = db.session.get(User, chosen) if chosen else suggest_technician(req)
        try:
            assign(req, tech, current_user)
            done += 1
        except WorkflowError:
            continue
    db.session.commit()
    flash(f"Assigned {done} request{'s' if done != 1 else ''}.", "success" if done else "warning")
    return redirect(safe_referrer(url_for("admin.dashboard")))


@bp.route("/reports")
def reports_page():
    return render_template("admin/reports.html", summary=reports.summary(),
                           performance=reports.technician_performance(), hotspots=reports.hotspots(),
                           by_category=reports.by_category(),
                           by_residence=reports.by_residence(), trend=reports.trend(90))


# --- users ------------------------------------------------------------------------

@bp.route("/users")
def users():
    q = (request.args.get("q") or "").strip()[:80]
    role = request.args.get("role")
    query = User.query
    if role in Role.ALL:
        query = query.filter_by(role=role)
    if q:
        like = f"%{q}%"
        query = query.filter(db.or_(User.first_name.ilike(like), User.last_name.ilike(like), User.email.ilike(like),
                                    User.student_number.ilike(like)))
    page = request.args.get("page", 1, type=int)
    items = query.order_by(User.role, User.first_name).paginate(page=page, per_page=25, error_out=False)
    return render_template("admin/users.html", items=items)


@bp.route("/users/new", methods=["GET", "POST"])
def new_staff():
    form = StaffForm()
    form.skills.choices = [(c.id, c.name) for c in Category.query.order_by(Category.name)]
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter(db.func.lower(User.email) == email).first():
            form.email.errors.append("An account with this email already exists.")
        else:
            user = User(first_name=form.first_name.data, last_name=form.last_name.data, email=email,
                        phone=form.phone.data or None, role=form.role.data, consent_at=utcnow())
            user.set_password(form.password.data)
            if user.role == Role.TECHNICIAN:
                user.skills = Category.query.filter(Category.id.in_(form.skills.data or [])).all()
            db.session.add(user)
            db.session.flush()
            log_action("user.create", user, f"{user.email} as {user.role}")
            db.session.commit()
            flash(f"{user.full_name} can now sign in with the temporary password.", "success")
            return redirect(url_for("admin.users"))
    return render_template("admin/user_new.html", form=form)


@bp.route("/users/<int:user_id>", methods=["GET", "POST"])
def edit_user(user_id):
    user = db.session.get(User, user_id) or abort(404)
    form = EditUserForm(obj=user)
    form.skills.choices = [(c.id, c.name) for c in Category.query.order_by(Category.name)]
    if request.method == "GET":
        form.skills.data = [c.id for c in user.skills]
    if form.validate_on_submit():
        last_admin = user.is_admin and User.query.filter_by(role=Role.ADMIN, is_active_account=True).count() <= 1
        if last_admin and (form.role.data != Role.ADMIN or not form.is_active_account.data):
            flash("There must always be at least one active administrator.", "warning")
            return redirect(url_for("admin.edit_user", user_id=user.id))
        changes = []
        if user.role != form.role.data:
            changes.append(f"role {user.role}->{form.role.data}")
        if user.is_active_account != form.is_active_account.data:
            changes.append("activated" if form.is_active_account.data else "deactivated")
        if user.is_technician and (form.role.data != Role.TECHNICIAN or not form.is_active_account.data):
            release_jobs(user, f"{user.full_name} is no longer available")
        user.role = form.role.data
        user.is_active_account = form.is_active_account.data
        user.skills = Category.query.filter(Category.id.in_(form.skills.data or [])).all() \
            if user.role == Role.TECHNICIAN else []
        log_action("user.update", user, ", ".join(changes) or "skills")
        db.session.commit()
        flash("User updated.", "success")
        return redirect(url_for("admin.users"))
    recent = (MaintenanceRequest.query.filter(db.or_(MaintenanceRequest.requester_id == user.id,
                                                     MaintenanceRequest.assigned_to_id == user.id))
              .order_by(MaintenanceRequest.created_at.desc()).limit(10).all())
    return render_template("admin/user_edit.html", user=user, form=form, recent=recent)


@bp.route("/users/<int:user_id>/password", methods=["POST"])
def reset_password(user_id):
    """Set a temporary password, for people who can't use the emailed reset link (or when email isn't set up)."""
    user = db.session.get(User, user_id) or abort(404)
    if not user.is_active_account:
        flash("Activate the account first.", "warning")
        return redirect(url_for("admin.edit_user", user_id=user.id))
    temporary = "Res-" + secrets.token_urlsafe(6) + "7a"
    user.set_password(temporary)
    user.locked_until = None
    user.failed_logins = 0
    log_action("user.password_reset", user)
    db.session.commit()
    flash(f"Temporary password for {user.full_name}: {temporary} (give it to them in person; they can change it "
          "on their profile page).", "success")
    return redirect(url_for("admin.edit_user", user_id=user.id))


@bp.route("/users/<int:user_id>/unlock", methods=["POST"])
def unlock_user(user_id):
    user = db.session.get(User, user_id) or abort(404)
    user.locked_until = None
    user.failed_logins = 0
    log_action("user.unlock", user)
    db.session.commit()
    flash(f"{user.full_name} can sign in again.", "success")
    return redirect(url_for("admin.edit_user", user_id=user.id))


@bp.route("/users/<int:user_id>/anonymise", methods=["POST"])
def anonymise_user(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("Use your profile page to delete your own account.", "warning")
        return redirect(url_for("admin.edit_user", user_id=user.id))
    log_action("user.anonymise", user)
    if user.is_technician:
        release_jobs(user, "the technician's account was removed")
    anonymise(user)
    db.session.commit()
    flash("Personal details removed. The maintenance records are kept without them.", "info")
    return redirect(url_for("admin.users"))


# --- residences and rooms -----------------------------------------------------------

def release_jobs(technician, reason):
    for job in list(technician.assigned_requests):
        return_to_queue(job, current_user, reason)


def parse_room_numbers(text):
    """'101-104, 110, A12' -> ['101', '102', '103', '104', '110', 'A12']"""
    numbers = []
    for part in re.split(r"[,\s]+", text.strip()):
        if not part:
            continue
        m = re.fullmatch(r"([A-Za-z]*)(\d+)-([A-Za-z]*)(\d+)", part)
        if m and m.group(1) == m.group(3):
            start, end = int(m.group(2)), int(m.group(4))
            if end < start or end - start > 200:
                raise ValueError(f"Range {part} is not valid (max 200 rooms at once).")
            width = len(m.group(2))
            numbers += [f"{m.group(1)}{n:0{width}d}" for n in range(start, end + 1)]
        elif re.fullmatch(r"[A-Za-z0-9]{1,20}", part):
            numbers.append(part)
        else:
            raise ValueError(f"'{part}' is not a room number.")
    return list(dict.fromkeys(numbers))


def _residence_is_unique(form, own_id=None):
    clash = Residence.query.filter(db.or_(db.func.lower(Residence.name) == form.name.data.strip().lower(),
                                          db.func.upper(Residence.code) == form.code.data.upper()))
    if own_id is not None:
        clash = clash.filter(Residence.id != own_id)
    if clash.first():
        form.name.errors.append("A residence with this name or code already exists.")
        return False
    return True


@bp.route("/residences", methods=["GET", "POST"])
def residences():
    form = ResidenceForm()
    if form.validate_on_submit():
        if _residence_is_unique(form):
            res = Residence(name=form.name.data, code=form.code.data.upper(), campus=form.campus.data,
                            address=form.address.data or None)
            db.session.add(res)
            db.session.flush()
            log_action("residence.create", res, res.name)
            db.session.commit()
            flash(f"{res.name} added. Now add its rooms.", "success")
            return redirect(url_for("admin.residence", residence_id=res.id))
    rows = Residence.query.order_by(Residence.name).all()
    open_counts = dict(db.session.query(MaintenanceRequest.residence_id, db.func.count())
                       .filter(MaintenanceRequest.status.in_(Status.OPEN))
                       .group_by(MaintenanceRequest.residence_id).all())
    return render_template("admin/residences.html", form=form, residences=rows, open_counts=open_counts)


@bp.route("/residences/<int:residence_id>", methods=["GET", "POST"])
def residence(residence_id):
    res = db.session.get(Residence, residence_id) or abort(404)
    form = ResidenceForm(obj=res, prefix="res")
    rooms_form = RoomsForm(prefix="rooms")
    if form.submit.data and form.validate_on_submit() and _residence_is_unique(form, res.id):
        res.name, res.code, res.campus = form.name.data, form.code.data.upper(), form.campus.data
        res.address = form.address.data or None
        log_action("residence.update", res)
        db.session.commit()
        flash("Residence saved.", "success")
        return redirect(url_for("admin.residence", residence_id=res.id))
    if rooms_form.submit.data and rooms_form.validate_on_submit():
        try:
            numbers = parse_room_numbers(rooms_form.numbers.data)
        except ValueError as exc:
            rooms_form.numbers.errors.append(str(exc))
        else:
            existing = {r.number for r in res.rooms}
            added = [n for n in numbers if n not in existing]
            for n in added:
                db.session.add(Room(residence=res, number=n, block=rooms_form.block.data or None,
                                    floor=rooms_form.floor.data, capacity=rooms_form.capacity.data))
            log_action("rooms.create", res, f"{len(added)} rooms")
            db.session.commit()
            skipped = len(numbers) - len(added)
            flash(f"Added {len(added)} room(s)" + (f", skipped {skipped} that already existed." if skipped else "."),
                  "success")
            return redirect(url_for("admin.residence", residence_id=res.id))
    return render_template("admin/residence.html", res=res, form=form, rooms_form=rooms_form)


@bp.route("/residences/<int:residence_id>/toggle", methods=["POST"])
def toggle_residence(residence_id):
    res = db.session.get(Residence, residence_id) or abort(404)
    res.is_active = not res.is_active
    log_action("residence.toggle", res, "active" if res.is_active else "inactive")
    db.session.commit()
    flash(f"{res.name} is now {'active' if res.is_active else 'hidden from registration'}.", "info")
    return redirect(url_for("admin.residence", residence_id=res.id))


@bp.route("/rooms/<int:room_id>/delete", methods=["POST"])
def delete_room(room_id):
    room = db.session.get(Room, room_id) or abort(404)
    res_id = room.residence_id
    if room.occupants or MaintenanceRequest.query.filter_by(room_id=room.id).first():
        flash(f"Room {room.number} has residents or request history, so it can't be deleted.", "warning")
    else:
        log_action("room.delete", room, room.number)
        db.session.delete(room)
        db.session.commit()
        flash("Room deleted.", "info")
    return redirect(url_for("admin.residence", residence_id=res_id))


# --- categories ------------------------------------------------------------------------

@bp.route("/categories", methods=["GET", "POST"])
def categories():
    form = CategoryForm()
    if form.validate_on_submit():
        if Category.query.filter(db.func.lower(Category.name) == form.name.data.lower()).first():
            form.name.errors.append("That category already exists.")
        else:
            cat = Category(name=form.name.data, icon=form.icon.data, description=form.description.data or None)
            db.session.add(cat)
            db.session.flush()
            log_action("category.create", cat, cat.name)
            db.session.commit()
            flash("Category added.", "success")
            return redirect(url_for("admin.categories"))
    counts = dict(db.session.query(MaintenanceRequest.category_id, db.func.count())
                  .group_by(MaintenanceRequest.category_id).all())
    return render_template("admin/categories.html", form=form, categories=Category.query.order_by(Category.name).all(),
                           counts=counts)


@bp.route("/categories/<int:category_id>/toggle", methods=["POST"])
def toggle_category(category_id):
    cat = db.session.get(Category, category_id) or abort(404)
    cat.is_active = not cat.is_active
    log_action("category.toggle", cat, "active" if cat.is_active else "inactive")
    db.session.commit()
    flash(f"{cat.name} is now {'available' if cat.is_active else 'hidden'} on the request form.", "info")
    return redirect(url_for("admin.categories"))


# --- announcements --------------------------------------------------------------------

@bp.route("/announcements", methods=["GET", "POST"])
def announcements():
    form = AnnouncementForm()
    form.residence_id.choices = [(0, "All residences")] + [(r.id, r.name) for r in
                                                           Residence.query.order_by(Residence.name)]
    if form.validate_on_submit():
        starts = form.starts_at.data - SAST if form.starts_at.data else utcnow()
        ends = form.ends_at.data - SAST if form.ends_at.data else None
        if ends is not None and ends <= starts:
            form.ends_at.errors.append("The end must be after the start.")
        else:
            ann = Announcement(title=form.title.data, body=form.body.data, level=form.level.data,
                               residence_id=form.residence_id.data or None, author_id=current_user.id,
                               starts_at=starts, ends_at=ends)
            db.session.add(ann)
            db.session.flush()
            sent = 0
            if form.notify_residents.data:
                residents = User.query.filter_by(role=Role.STUDENT, is_active_account=True)
                if ann.residence_id:
                    residents = residents.join(Room).filter(Room.residence_id == ann.residence_id)
                for resident in residents:
                    db.session.add(Notification(user_id=resident.id, message=f"Notice: {ann.title}"[:255],
                                                link=url_for("main.dashboard")))
                    sent += 1
            log_action("announcement.create", ann, f"{ann.title} ({sent} notified)")
            db.session.commit()
            flash("Announcement published" + (f" and sent to {sent} residents." if sent else "."), "success")
            return redirect(url_for("admin.announcements"))
    rows = Announcement.query.order_by(Announcement.created_at.desc()).limit(50).all()
    return render_template("admin/announcements.html", form=form, announcements=rows)


@bp.route("/announcements/<int:ann_id>/end", methods=["POST"])
def end_announcement(ann_id):
    ann = db.session.get(Announcement, ann_id) or abort(404)
    ann.ends_at = utcnow()
    log_action("announcement.end", ann)
    db.session.commit()
    flash("Announcement taken down.", "info")
    return redirect(url_for("admin.announcements"))


# --- records -----------------------------------------------------------------------------

@bp.route("/audit")
def audit():
    page = request.args.get("page", 1, type=int)
    query = AuditLog.query
    action = (request.args.get("action") or "").strip()[:40]
    if action:
        query = query.filter(AuditLog.action.ilike(f"{action}%"))
    items = query.order_by(AuditLog.created_at.desc()).paginate(page=page, per_page=40, error_out=False)
    return render_template("admin/audit.html", items=items)


@bp.route("/housekeeping", methods=["POST"])
def housekeeping():
    closed = auto_close_resolved()
    db.session.commit()
    flash(f"Closed {closed} resolved request(s) that residents hadn't confirmed within 7 days.", "info")
    return redirect(url_for("admin.dashboard"))
