"""The life of a maintenance request: submit, assign, work, resolve, close (or re-open).

Every change goes through here so the timeline, notifications, SLA dates and audit trail stay
consistent whether the change came from a web page or the REST API.
"""
from datetime import timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import (
    Category,
    Comment,
    MaintenanceRequest,
    Priority,
    Role,
    Status,
    StatusChange,
    User,
    technician_skills,
    utcnow,
)
from .audit import log_action
from .notify import notify, notify_admins

AUTO_CLOSE_DAYS = 7


class WorkflowError(ValueError):
    pass


def make_reference(req):
    return f"MR-{req.created_at.year}-{req.id:05d}"


def find_duplicates(residence_id, room_id, category_id, exclude_id=None):
    """Open requests for the same fault in the same place: shown as a warning before submitting."""
    query = MaintenanceRequest.query.filter(
        MaintenanceRequest.residence_id == residence_id,
        MaintenanceRequest.category_id == category_id,
        MaintenanceRequest.status.in_(Status.OPEN),
    )
    if room_id:
        query = query.filter(MaintenanceRequest.room_id == room_id)
    if exclude_id:
        query = query.filter(MaintenanceRequest.id != exclude_id)
    return query.order_by(MaintenanceRequest.created_at.desc()).all()


def suggest_technician(req):
    """Least-busy active technician skilled in the request's category (any technician if none is)."""
    open_jobs = (
        db.session.query(MaintenanceRequest.assigned_to_id, func.count(MaintenanceRequest.id).label("n"))
        .filter(MaintenanceRequest.status.in_(Status.OPEN))
        .group_by(MaintenanceRequest.assigned_to_id)
        .subquery()
    )
    base = (
        db.session.query(User)
        .outerjoin(open_jobs, open_jobs.c.assigned_to_id == User.id)
        .filter(User.role == Role.TECHNICIAN, User.is_active_account.is_(True))
        .order_by(func.coalesce(open_jobs.c.n, 0), User.id)
    )
    skilled = base.join(technician_skills, technician_skills.c.user_id == User.id).filter(
        technician_skills.c.category_id == req.category_id
    ).first()
    return skilled or base.first()


def _record(req, user, old, new, note=None):
    db.session.add(StatusChange(request=req, user_id=getattr(user, "id", None), from_status=old, to_status=new,
                                note=(note or None) and note[:500]))


def create_request(requester, *, title, description, category_id, priority, residence_id, room_id=None,
                   location_detail=None, permission_to_enter=False, availability=None):
    if priority not in Priority.ALL:
        raise WorkflowError("Unknown priority.")
    category = db.session.get(Category, category_id)
    if category is None or not category.is_active:
        raise WorkflowError("Choose a valid category.")
    req = MaintenanceRequest(
        title=title.strip(), description=description.strip(), category_id=category_id, priority=priority,
        status=Status.SUBMITTED, residence_id=residence_id, room_id=room_id,
        location_detail=(location_detail or "").strip() or None, requester=requester,
        permission_to_enter=bool(permission_to_enter), availability=(availability or "").strip() or None,
        created_at=utcnow(),
    )
    req.set_due_date()
    db.session.add(req)
    db.session.flush()  # get an id for the reference number
    req.reference = make_reference(req)
    _record(req, requester, None, Status.SUBMITTED, "Request submitted")
    log_action("request.create", req, f"{req.reference} {req.priority}", user=requester)

    notify(requester, f"We received your request {req.reference}: {req.title}.", req,
           email_subject=f"Request {req.reference} received")
    urgent = " URGENT" if req.priority == Priority.EMERGENCY else ""
    notify_admins(f"New{urgent} request {req.reference} ({req.category.name}) at {req.location_label}.", req,
                  email_subject=f"New{urgent} request {req.reference}" if req.priority in (
                      Priority.HIGH, Priority.EMERGENCY) else None)
    return req


def assign(req, technician, by_user, note=None):
    if technician is None or technician.role != Role.TECHNICIAN or not technician.is_active_account:
        raise WorkflowError("Choose an active technician.")
    if not req.is_open:
        raise WorkflowError("Only open requests can be assigned.")
    old = req.status
    previous = req.assignee
    req.assigned_to_id = technician.id
    req.assignee = technician
    req.assigned_at = utcnow()
    if req.status == Status.SUBMITTED:
        req.status = Status.ASSIGNED
    text = f"Assigned to {technician.full_name}" + (f": {note}" if note else "")
    _record(req, by_user, old, req.status, text)
    log_action("request.assign", req, f"{req.reference} -> {technician.email}", user=by_user)

    notify(technician, f"New job {req.reference}: {req.title} ({req.priority_label}) at {req.location_label}.",
           req, email_subject=f"New job {req.reference}")
    if previous is not None and previous.id != technician.id:
        notify(previous, f"{req.reference} was reassigned to {technician.full_name}.", req, email=False)
    if req.requester is not None:
        notify(req.requester, f"{technician.full_name} has been assigned to your request {req.reference}.", req,
               email_subject=f"Request {req.reference} assigned")
    return req


def change_status(req, new_status, by_user, note=None, assignee_message=None):
    """assignee_message replaces the technician's generic "is now ..." notification (or None for the default)."""
    if new_status not in Status.ALL:
        raise WorkflowError("Unknown status.")
    if new_status == req.status:
        raise WorkflowError("The request already has that status.")
    if not req.can_move_to(new_status):
        raise WorkflowError(f"A request that is {req.status_label.lower()} can't be set to "
                            f"{Status.LABELS[new_status].lower()}.")
    if new_status in (Status.IN_PROGRESS, Status.ON_HOLD, Status.RESOLVED) and req.assigned_to_id is None:
        raise WorkflowError("Assign a technician first.")
    if new_status == Status.ON_HOLD and not (note or "").strip():
        raise WorkflowError("Say why the job is on hold (for example: waiting for parts).")

    old = req.status
    now = utcnow()
    assignee = req.assignee  # before an unassign clears it, so the technician still hears about it
    req.status = new_status
    if new_status == Status.IN_PROGRESS and req.started_at is None:
        req.started_at = now
    elif new_status == Status.RESOLVED:
        req.resolved_at = now
    elif new_status in (Status.CLOSED, Status.CANCELLED):
        req.closed_at = now
    elif new_status == Status.SUBMITTED:  # unassigned by an admin
        req.assigned_to_id = None
        req.assignee = None
        req.assigned_at = None
    _record(req, by_user, old, new_status, note)
    log_action("request.status", req, f"{req.reference} {old} -> {new_status}", user=by_user)

    label = Status.LABELS[new_status].lower()
    if req.requester is not None and (by_user is None or req.requester.id != by_user.id):
        message = f"Your request {req.reference} is now {label}."
        if new_status == Status.RESOLVED:
            message += " Please confirm the fix and rate the service, or re-open it if it isn't fixed."
        if note:
            message += f" Note: {note}"
        notify(req.requester, message, req, email_subject=f"Request {req.reference} {label}")
    if assignee is not None and (by_user is None or assignee.id != by_user.id):
        if new_status == Status.SUBMITTED:
            text = f"{req.reference} was taken off your job list."
        else:
            text = assignee_message or f"{req.reference} is now {label}."
        notify(assignee, text, req, email=False)
    return req


def return_to_queue(req, by_user, reason):
    """Put an open job back in the unassigned queue (its technician left or was deactivated)."""
    if not req.is_open or req.assigned_to_id is None:
        return req
    old = req.status
    req.status = Status.SUBMITTED
    req.assigned_to_id = None
    req.assignee = None
    req.assigned_at = None
    _record(req, by_user, old, Status.SUBMITTED, reason)
    log_action("request.unassign", req, f"{req.reference}: {reason}", user=by_user)
    notify_admins(f"{req.reference} needs a technician again: {reason}.", req)
    return req


def post_comment(req, author, body, internal=False):
    """A message on a request (web form or API). Public messages notify the other side."""
    internal = bool(internal) and not author.is_student
    comment = Comment(request=req, author_id=author.id, body=body, is_internal=internal)
    db.session.add(comment)
    req.updated_at = utcnow()
    if not internal:
        if author.id == req.requester_id:
            if req.assignee is not None:
                notify(req.assignee, f"New message from the resident on {req.reference}.", req,
                       email_subject=f"Message on {req.reference}")
            else:
                notify_admins(f"New message from the resident on {req.reference}.", req)
        elif req.requester is not None:
            notify(req.requester, f"{author.full_name} replied on {req.reference}: {body[:120]}", req,
                   email_subject=f"New message on {req.reference}")
    log_action("request.comment", req, "internal" if internal else "public", user=author)
    return comment


def reopen(req, by_user, reason):
    if req.status != Status.RESOLVED:
        raise WorkflowError("Only resolved requests can be re-opened.")
    if not (reason or "").strip():
        raise WorkflowError("Tell us what is still wrong.")
    req.reopen_count += 1
    req.resolved_at = None
    req.set_due_date(utcnow())
    change_status(req, Status.ASSIGNED, by_user, f"Re-opened by resident: {reason}",
                  assignee_message=f"{req.reference} was re-opened by the resident: {reason[:120]}")
    notify_admins(f"{req.reference} was re-opened by the resident.", req)
    return req


def auto_close_resolved(days=AUTO_CLOSE_DAYS):
    """Resolved requests the resident never confirmed are closed after a week."""
    cutoff = utcnow() - timedelta(days=days)
    stale = MaintenanceRequest.query.filter(MaintenanceRequest.status == Status.RESOLVED,
                                            MaintenanceRequest.resolved_at < cutoff).all()
    for req in stale:
        change_status(req, Status.CLOSED, None, f"Closed automatically after {days} days without a reply")
    return len(stale)
