"""Maintenance requests: residents submit and track them; staff act on them from the same detail page."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..decorators import can_view_request, roles_required
from ..extensions import db
from ..models import (
    Attachment,
    Category,
    Comment,
    Feedback,
    MaintenanceRequest,
    Priority,
    Role,
    Status,
    User,
    WorkLog,
    utcnow,
)
from ..services.audit import log_action
from ..services.notify import notify, notify_admins
from ..services.uploads import UploadError, delete_file, save_photo
from ..services.workflow import (
    WorkflowError,
    assign,
    change_status,
    create_request,
    find_duplicates,
    reopen,
    suggest_technician,
)
from .forms import (
    AssignForm,
    CancelForm,
    CommentForm,
    FeedbackForm,
    PhotoForm,
    PriorityForm,
    ReopenForm,
    RequestForm,
    StatusForm,
    WorkLogForm,
)

bp = Blueprint("tickets", __name__)


def get_visible_request(request_id):
    req = db.session.get(MaintenanceRequest, request_id)
    if req is None:
        abort(404)
    if not can_view_request(current_user, req):
        abort(403)
    return req


def filtered_requests(query):
    """Shared search / filter / sort used by the resident, technician and admin lists."""
    args = request.args
    if args.get("status") == "open":
        query = query.filter(MaintenanceRequest.status.in_(Status.OPEN))
    elif args.get("status") == "overdue":
        query = query.filter(MaintenanceRequest.status.in_(Status.OPEN), MaintenanceRequest.due_at < utcnow())
    elif args.get("status") in Status.ALL:
        query = query.filter(MaintenanceRequest.status == args["status"])
    if args.get("priority") in Priority.ALL:
        query = query.filter(MaintenanceRequest.priority == args["priority"])
    if args.get("category", type=int):
        query = query.filter(MaintenanceRequest.category_id == args.get("category", type=int))
    if args.get("residence", type=int):
        query = query.filter(MaintenanceRequest.residence_id == args.get("residence", type=int))
    if args.get("technician") == "none":
        query = query.filter(MaintenanceRequest.assigned_to_id.is_(None))
    elif args.get("technician", type=int):
        query = query.filter(MaintenanceRequest.assigned_to_id == args.get("technician", type=int))
    q = (args.get("q") or "").strip()[:80]
    if q:
        like = f"%{q}%"
        query = query.filter(or_(MaintenanceRequest.reference.ilike(like), MaintenanceRequest.title.ilike(like),
                                 MaintenanceRequest.description.ilike(like)))
    sort = args.get("sort", "newest")
    order = {
        "newest": MaintenanceRequest.created_at.desc(),
        "oldest": MaintenanceRequest.created_at.asc(),
        "due": MaintenanceRequest.due_at.asc(),
        "updated": MaintenanceRequest.updated_at.desc(),
    }.get(sort, MaintenanceRequest.created_at.desc())
    if sort == "priority":
        from sqlalchemy import case
        order = case({p: i for i, p in enumerate(reversed(Priority.ALL))}, value=MaintenanceRequest.priority)
    return query.order_by(order, MaintenanceRequest.id.desc())


@bp.route("/")
@roles_required(Role.STUDENT)
def my_requests():
    page = request.args.get("page", 1, type=int)
    query = filtered_requests(MaintenanceRequest.query.filter_by(requester_id=current_user.id))
    items = query.paginate(page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False)
    return render_template("tickets/list.html", items=items, categories=Category.query.order_by(Category.name).all())


@bp.route("/new", methods=["GET", "POST"])
@roles_required(Role.STUDENT)
def new():
    if current_user.room is None:
        flash("Add your residence and room to your profile before reporting a fault.", "warning")
        return redirect(url_for("main.profile"))
    form = RequestForm()
    categories = Category.query.filter_by(is_active=True).order_by(Category.name).all()
    form.category_id.choices = [(0, "Choose a category")] + [(c.id, c.name) for c in categories]
    if request.method == "GET" and request.args.get("category", type=int):
        form.category_id.data = request.args.get("category", type=int)
    duplicates = []

    if form.validate_on_submit():
        photos = [f for f in (form.photos.data or []) if f and f.filename]
        room = current_user.room
        in_room = form.location_type.data == "room"
        if not in_room and not form.location_detail.data:
            form.location_detail.errors.append("Say which shared area the fault is in.")
        elif len(photos) > current_app.config["MAX_PHOTOS_PER_REQUEST"]:
            form.photos.errors.append("You can attach up to 3 photos.")
        else:
            duplicates = find_duplicates(room.residence_id, room.id if in_room else None, form.category_id.data)
            if not in_room:  # shared areas: same category in the same residence and same area wording
                detail = form.location_detail.data.lower()
                duplicates = [d for d in duplicates if d.room_id is None and d.location_detail
                              and d.location_detail.lower() == detail]
            if duplicates and not form.confirm_duplicate.data:
                flash("There is already an open request like this one. Check below before submitting.", "warning")
            else:
                try:
                    req = create_request(
                        current_user, title=form.title.data, description=form.description.data,
                        category_id=form.category_id.data, priority=form.priority.data,
                        residence_id=room.residence_id, room_id=room.id if in_room else None,
                        location_detail=None if in_room else form.location_detail.data,
                        permission_to_enter=form.permission_to_enter.data, availability=form.availability.data)
                    for photo in photos:
                        db.session.add(save_photo(photo, req, current_user))
                    if req.priority == Priority.EMERGENCY:
                        tech = suggest_technician(req)
                        if tech is not None:  # emergencies go straight to a technician
                            assign(req, tech, None, "Emergency: assigned automatically")
                    db.session.commit()
                except (UploadError, WorkflowError) as exc:
                    db.session.rollback()
                    form.photos.errors.append(str(exc))
                    return render_template("tickets/new.html", form=form, duplicates=duplicates,
                                           categories=categories), 400
                flash(f"Request {req.reference} submitted. We'll keep you posted here and by email.", "success")
                return redirect(url_for("tickets.detail", request_id=req.id))
    status = 400 if request.method == "POST" else 200
    return render_template("tickets/new.html", form=form, duplicates=duplicates, categories=categories), status


@bp.route("/<int:request_id>")
@login_required
def detail(request_id):
    req = get_visible_request(request_id)
    staff = not current_user.is_student
    comments = [c for c in req.comments if staff or not c.is_internal]
    ctx = {"req": req, "comments": comments, "comment_form": CommentForm(), "photo_form": PhotoForm()}
    if current_user.is_admin or (current_user.is_technician and req.assigned_to_id == current_user.id):
        status_form = StatusForm()
        preferred = [Status.IN_PROGRESS, Status.RESOLVED, Status.ON_HOLD, Status.CLOSED, Status.ASSIGNED,
                     Status.SUBMITTED, Status.CANCELLED]  # most likely next step first
        allowed = sorted(Status.TRANSITIONS[req.status], key=preferred.index)
        if current_user.is_technician:
            allowed = [s for s in allowed if s in (Status.IN_PROGRESS, Status.ON_HOLD, Status.RESOLVED)]
        status_form.status.choices = [(s, Status.LABELS[s]) for s in allowed]
        ctx.update(status_form=status_form, worklog_form=WorkLogForm())
    if current_user.is_admin:
        assign_form = AssignForm()
        techs = User.query.filter_by(role=Role.TECHNICIAN, is_active_account=True).order_by(User.first_name).all()
        assign_form.technician_id.choices = [(0, "Choose a technician")] + [
            (t.id, f"{t.full_name} ({t.open_job_count} open"
                   + (", skilled" if req.category in t.skills else "") + ")") for t in techs]
        suggestion = suggest_technician(req) if req.is_open else None
        if suggestion is not None:
            assign_form.technician_id.data = suggestion.id
        priority_form = PriorityForm(priority=req.priority)
        ctx.update(assign_form=assign_form, priority_form=priority_form, suggestion=suggestion)
    if current_user.id == req.requester_id:
        ctx.update(feedback_form=FeedbackForm(), reopen_form=ReopenForm(), cancel_form=CancelForm())
    return render_template("tickets/detail.html", **ctx)


@bp.route("/<int:request_id>/comment", methods=["POST"])
@login_required
def comment(request_id):
    req = get_visible_request(request_id)
    form = CommentForm()
    if form.validate_on_submit():
        internal = bool(form.is_internal.data) and not current_user.is_student
        db.session.add(Comment(request=req, author_id=current_user.id, body=form.body.data, is_internal=internal))
        req.updated_at = utcnow()
        if not internal:
            if current_user.id == req.requester_id:
                if req.assignee is not None:
                    notify(req.assignee, f"New message from the resident on {req.reference}.", req,
                           email_subject=f"Message on {req.reference}")
                else:
                    notify_admins(f"New message from the resident on {req.reference}.", req)
            elif req.requester is not None:
                notify(req.requester, f"{current_user.full_name} replied on {req.reference}: {form.body.data[:120]}",
                       req, email_subject=f"New message on {req.reference}")
        log_action("request.comment", req, "internal" if internal else "public")
        db.session.commit()
        flash("Message added.", "success")
    else:
        flash("Write a message first (up to 1000 characters).", "danger")
    return redirect(url_for("tickets.detail", request_id=req.id) + "#messages")


@bp.route("/<int:request_id>/photo", methods=["POST"])
@login_required
def add_photo(request_id):
    req = get_visible_request(request_id)
    form = PhotoForm()
    if not form.validate_on_submit():
        flash("Choose a photo to upload.", "danger")
    elif len(req.attachments) >= current_app.config["MAX_PHOTOS_PER_REQUEST"] + 3:
        flash("This request already has the maximum number of photos.", "warning")
    else:
        try:
            db.session.add(save_photo(form.photo.data, req, current_user))
            log_action("request.photo", req)
            db.session.commit()
            flash("Photo added.", "success")
        except UploadError as exc:
            flash(str(exc), "danger")
    return redirect(url_for("tickets.detail", request_id=req.id) + "#photos")


@bp.route("/photos/<int:attachment_id>")
@login_required
def photo(attachment_id):
    att = db.session.get(Attachment, attachment_id) or abort(404)
    if not can_view_request(current_user, att.request):
        abort(403)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], att.stored_name, mimetype=att.mime_type,
                               max_age=0)


@bp.route("/photos/<int:attachment_id>/delete", methods=["POST"])
@login_required
def delete_photo(attachment_id):
    att = db.session.get(Attachment, attachment_id) or abort(404)
    if not (current_user.is_admin or att.uploaded_by_id == current_user.id):
        abort(403)
    request_id = att.request_id
    delete_file(att.stored_name)
    db.session.delete(att)
    log_action("request.photo_delete", att.request)
    db.session.commit()
    flash("Photo removed.", "info")
    return redirect(url_for("tickets.detail", request_id=request_id) + "#photos")


# --- resident actions ---------------------------------------------------------

def _own_request(request_id):
    req = get_visible_request(request_id)
    if req.requester_id != current_user.id:
        abort(403)
    return req


@bp.route("/<int:request_id>/cancel", methods=["POST"])
@login_required
def cancel(request_id):
    req = _own_request(request_id)
    form = CancelForm()
    if form.validate_on_submit():
        if req.status not in (Status.SUBMITTED, Status.ASSIGNED):
            flash("Work has already started on this request, so it can't be cancelled. Send a message instead.",
                  "warning")
        else:
            change_status(req, Status.CANCELLED, current_user, form.reason.data or "Cancelled by resident")
            if req.assignee is not None:
                notify(req.assignee, f"{req.reference} was cancelled by the resident.", req, email=False)
            db.session.commit()
            flash("Request cancelled.", "info")
    return redirect(url_for("tickets.detail", request_id=req.id))


@bp.route("/<int:request_id>/confirm", methods=["POST"])
@login_required
def confirm(request_id):
    req = _own_request(request_id)
    form = FeedbackForm()
    if req.status != Status.RESOLVED:
        flash("Only resolved requests can be confirmed.", "warning")
    elif form.validate_on_submit():
        if req.feedback is None:
            db.session.add(Feedback(request=req, rating=form.rating.data, comment=form.comment.data or None))
        change_status(req, Status.CLOSED, current_user, f"Confirmed fixed by resident ({form.rating.data}/5)")
        if req.assignee is not None:
            notify(req.assignee, f"{req.reference} was confirmed fixed and rated {form.rating.data}/5.", req,
                   email=False)
        db.session.commit()
        flash("Thanks for the feedback. The request is closed.", "success")
    else:
        flash("Choose a rating from 1 to 5.", "danger")
    return redirect(url_for("tickets.detail", request_id=req.id))


@bp.route("/<int:request_id>/reopen", methods=["POST"])
@login_required
def reopen_request(request_id):
    req = _own_request(request_id)
    form = ReopenForm()
    if form.validate_on_submit():
        try:
            reopen(req, current_user, form.reason.data)
            db.session.commit()
            flash("Request re-opened. The technician has been told.", "info")
        except WorkflowError as exc:
            flash(str(exc), "warning")
    else:
        flash("Tell us what is still wrong.", "danger")
    return redirect(url_for("tickets.detail", request_id=req.id))


# --- staff actions --------------------------------------------------------------

@bp.route("/<int:request_id>/status", methods=["POST"])
@roles_required(Role.TECHNICIAN, Role.ADMIN)
def update_status(request_id):
    req = get_visible_request(request_id)
    form = StatusForm()
    form.status.choices = [(s, Status.LABELS[s]) for s in Status.ALL]
    if form.validate_on_submit():
        new_status = form.status.data
        if current_user.is_technician and new_status not in (Status.IN_PROGRESS, Status.ON_HOLD, Status.RESOLVED):
            abort(403)
        try:
            change_status(req, new_status, current_user, form.note.data)
            db.session.commit()
            flash(f"Status changed to {Status.LABELS[new_status].lower()}.", "success")
        except WorkflowError as exc:
            db.session.rollback()
            flash(str(exc), "warning")
    return redirect(url_for("tickets.detail", request_id=req.id))


@bp.route("/<int:request_id>/assign", methods=["POST"])
@roles_required(Role.ADMIN)
def assign_request(request_id):
    req = get_visible_request(request_id)
    form = AssignForm()
    form.technician_id.choices = [(u.id, u.full_name) for u in User.query.filter_by(role=Role.TECHNICIAN)]
    if form.validate_on_submit():
        try:
            assign(req, db.session.get(User, form.technician_id.data), current_user, form.note.data)
            db.session.commit()
            flash(f"Assigned to {req.assignee.full_name}.", "success")
        except WorkflowError as exc:
            db.session.rollback()
            flash(str(exc), "warning")
    else:
        flash("Choose a technician.", "danger")
    return redirect(request.form.get("back") if (request.form.get("back") or "").startswith("/admin")
                    else url_for("tickets.detail", request_id=req.id))


@bp.route("/<int:request_id>/priority", methods=["POST"])
@roles_required(Role.ADMIN)
def set_priority(request_id):
    req = get_visible_request(request_id)
    form = PriorityForm()
    if form.validate_on_submit() and form.priority.data != req.priority:
        old = req.priority_label
        req.priority = form.priority.data
        req.set_due_date()
        log_action("request.priority", req, f"{old} -> {req.priority_label}")
        db.session.add(Comment(request=req, author_id=current_user.id, is_internal=True,
                               body=f"Priority changed from {old} to {req.priority_label}."))
        db.session.commit()
        flash(f"Priority set to {req.priority_label}. New due date applied.", "success")
    return redirect(url_for("tickets.detail", request_id=req.id))


@bp.route("/<int:request_id>/worklog", methods=["POST"])
@roles_required(Role.TECHNICIAN, Role.ADMIN)
def add_worklog(request_id):
    req = get_visible_request(request_id)
    form = WorkLogForm()
    if form.validate_on_submit():
        db.session.add(WorkLog(request=req, technician_id=current_user.id, minutes=form.minutes.data,
                               parts_used=form.parts_used.data or None, cost=form.cost.data or 0,
                               note=form.note.data or None))
        log_action("request.worklog", req, f"{form.minutes.data} min")
        db.session.commit()
        flash("Work logged.", "success")
    else:
        flash("Check the work log: minutes must be between 0 and 1440 and the cost can't be negative.", "danger")
    return redirect(url_for("tickets.detail", request_id=req.id) + "#work")


@bp.route("/<int:request_id>/print")
@login_required
def print_view(request_id):
    req = get_visible_request(request_id)
    if current_user.is_student:
        abort(403)
    return render_template("tickets/print.html", req=req)

