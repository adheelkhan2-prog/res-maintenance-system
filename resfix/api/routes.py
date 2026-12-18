"""REST API (JSON) under /api/v1.

Authentication: either the browser session (then unsafe methods must send the X-CSRFToken header,
which static/js/app.js does) or a personal API token from the profile page sent as
`Authorization: Bearer <token>`. Errors come back as JSON with a matching HTTP status code.
See docs/API.md for examples.
"""
import hashlib

from flask import Blueprint, g, jsonify, request, url_for
from flask_login import current_user
from flask_wtf.csrf import ValidationError, validate_csrf

from ..extensions import csrf, db
from ..models import Category, Comment, MaintenanceRequest, Notification, Priority, Residence, Role, Room, Status, User
from ..services import reports
from ..services.audit import log_action
from ..services.workflow import WorkflowError, assign, change_status, create_request
from ..tickets.routes import filtered_requests

bp = Blueprint("api", __name__)
csrf.exempt(bp)


class ApiError(Exception):
    def __init__(self, status, message, details=None):
        super().__init__(message)
        self.status, self.message, self.details = status, message, details


@bp.errorhandler(ApiError)
def handle_api_error(err):
    body = {"error": err.message}
    if err.details:
        body["details"] = err.details
    return jsonify(body), err.status


@bp.before_request
def authenticate():
    g.api_user = None
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        token_hash = hashlib.sha256(header[7:].strip().encode()).hexdigest()
        user = User.query.filter_by(api_token_hash=token_hash).first()
        if user is None or not user.is_active_account:
            raise ApiError(401, "Invalid API token.")
        g.api_user = user
        return
    if current_user.is_authenticated:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            try:
                validate_csrf(request.headers.get("X-CSRFToken", ""))
            except ValidationError:
                raise ApiError(400, "Missing or invalid X-CSRFToken header.")
        g.api_user = current_user._get_current_object()
        return
    if request.endpoint in ("api.index",):
        return
    raise ApiError(401, "Sign in or send an API token: Authorization: Bearer <token>.")


def user():
    return g.api_user


def require_role(*roles):
    if user().role not in roles:
        raise ApiError(403, "Your role can't do that.")


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "Send a JSON object with Content-Type: application/json.")
    return data


def visible(req):
    u = user()
    return u.is_admin or (u.is_technician and req.assigned_to_id == u.id) or req.requester_id == u.id


def get_request_or_404(request_id):
    req = db.session.get(MaintenanceRequest, request_id)
    if req is None or not visible(req):
        raise ApiError(404, "Request not found.")
    return req


def iso(dt):
    return dt.isoformat() + "Z" if dt else None


def serialise(req, full=False):
    data = {
        "id": req.id, "reference": req.reference, "title": req.title, "status": req.status,
        "status_label": req.status_label, "priority": req.priority, "category": req.category.name,
        "category_id": req.category_id, "location": req.location_label, "residence_id": req.residence_id,
        "room_id": req.room_id, "assigned_to": req.assignee.full_name if req.assignee else None,
        "assigned_to_id": req.assigned_to_id, "created_at": iso(req.created_at), "updated_at": iso(req.updated_at),
        "due_at": iso(req.due_at), "resolved_at": iso(req.resolved_at), "overdue": req.is_overdue,
        "url": url_for("tickets.detail", request_id=req.id, _external=True),
    }
    if full:
        staff = not user().is_student
        data.update({
            "description": req.description, "permission_to_enter": req.permission_to_enter,
            "availability": req.availability,
            "requested_by": req.requester.full_name if req.requester else None,
            "history": [{"from": h.from_status, "to": h.to_status, "note": h.note, "at": iso(h.created_at),
                         "by": h.user.full_name if h.user else "System"} for h in req.history],
            "comments": [comment_json(c) for c in req.comments if staff or not c.is_internal],
            "photos": [url_for("tickets.photo", attachment_id=a.id, _external=True) for a in req.attachments],
            "feedback": {"rating": req.feedback.rating, "comment": req.feedback.comment} if req.feedback else None,
        })
    return data


def comment_json(c):
    return {"id": c.id, "body": c.body, "internal": c.is_internal, "at": iso(c.created_at),
            "author": c.author.full_name if c.author else "Former user"}


@bp.route("/")
def index():
    return jsonify({
        "name": "ResFix maintenance request API", "version": 1,
        "endpoints": {
            "GET /api/v1/me": "your account", "GET /api/v1/requests": "list requests you can see",
            "POST /api/v1/requests": "submit a request (residents)", "GET /api/v1/requests/<id>": "one request",
            "PUT /api/v1/requests/<id>": "update a request", "DELETE /api/v1/requests/<id>": "cancel / delete",
            "GET|POST /api/v1/requests/<id>/comments": "messages", "GET /api/v1/categories": "fault categories",
            "GET /api/v1/residences": "residences", "GET /api/v1/residences/<id>/rooms": "rooms",
            "GET /api/v1/notifications": "your notifications", "POST /api/v1/notifications/read": "mark read",
            "GET /api/v1/stats": "dashboard numbers (admins)",
        },
    })


@bp.route("/me")
def me():
    u = user()
    return jsonify({"id": u.id, "name": u.full_name, "email": u.email, "role": u.role,
                    "room": u.room.label if u.room else None, "room_id": u.room_id})


@bp.route("/requests", methods=["GET"])
def list_requests():
    u = user()
    query = MaintenanceRequest.query
    if u.is_student:
        query = query.filter_by(requester_id=u.id)
    elif u.is_technician:
        query = query.filter_by(assigned_to_id=u.id)
    page = request.args.get("page", 1, type=int)
    per_page = min(max(request.args.get("per_page", 20, type=int), 1), 100)
    result = filtered_requests(query).paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({"items": [serialise(r) for r in result.items], "page": result.page, "pages": result.pages,
                    "total": result.total})


@bp.route("/requests", methods=["POST"])
def create():
    require_role(Role.STUDENT)
    u = user()
    data = body()
    errors = {}
    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()
    priority = data.get("priority", Priority.MEDIUM)
    category_id = data.get("category_id")
    if not 5 <= len(title) <= 120:
        errors["title"] = "5 to 120 characters."
    if not 15 <= len(description) <= 2000:
        errors["description"] = "15 to 2000 characters."
    if priority not in Priority.ALL:
        errors["priority"] = f"One of {', '.join(Priority.ALL)}."
    if not isinstance(category_id, int) or db.session.get(Category, category_id) is None:
        errors["category_id"] = "A valid category id (see GET /api/v1/categories)."
    if u.room is None:
        errors["room"] = "Set your room on your profile first."
    common_area = str(data.get("location_detail", "") or "").strip()[:160]
    if errors:
        raise ApiError(422, "Validation failed.", errors)
    try:
        req = create_request(u, title=title, description=description, category_id=category_id, priority=priority,
                             residence_id=u.room.residence_id, room_id=None if common_area else u.room_id,
                             location_detail=common_area or None,
                             permission_to_enter=bool(data.get("permission_to_enter")),
                             availability=str(data.get("availability", "") or "")[:160])
    except WorkflowError as exc:
        raise ApiError(422, str(exc))
    db.session.commit()
    response = jsonify(serialise(req, full=True))
    response.status_code = 201
    response.headers["Location"] = url_for("api.get_one", request_id=req.id)
    return response


@bp.route("/requests/<int:request_id>", methods=["GET"])
def get_one(request_id):
    return jsonify(serialise(get_request_or_404(request_id), full=True))


@bp.route("/requests/<int:request_id>", methods=["PUT", "PATCH"])
def update(request_id):
    req = get_request_or_404(request_id)
    u = user()
    data = body()
    allowed = {"title", "description"} if u.is_student else {"status", "note"}
    if u.is_admin:
        allowed |= {"priority", "assigned_to_id"}
    unknown = set(data) - allowed
    if unknown:
        raise ApiError(422, "These fields can't be changed by you.", {f: "not allowed" for f in sorted(unknown)})
    try:
        if u.is_student:
            if req.status != Status.SUBMITTED:
                raise ApiError(409, "Only requests that haven't been assigned yet can be edited.")
            if "title" in data:
                if not 5 <= len(str(data["title"]).strip()) <= 120:
                    raise ApiError(422, "Validation failed.", {"title": "5 to 120 characters."})
                req.title = str(data["title"]).strip()
            if "description" in data:
                if not 15 <= len(str(data["description"]).strip()) <= 2000:
                    raise ApiError(422, "Validation failed.", {"description": "15 to 2000 characters."})
                req.description = str(data["description"]).strip()
            log_action("request.edit", req, user=u)
        if "priority" in data:
            if data["priority"] not in Priority.ALL:
                raise ApiError(422, "Validation failed.", {"priority": f"One of {', '.join(Priority.ALL)}."})
            req.priority = data["priority"]
            req.set_due_date()
            log_action("request.priority", req, req.priority, user=u)
        if "assigned_to_id" in data:
            assign(req, db.session.get(User, data["assigned_to_id"]) if isinstance(data["assigned_to_id"], int)
                   else None, u)
        if "status" in data:
            if u.is_technician and data["status"] not in (Status.IN_PROGRESS, Status.ON_HOLD, Status.RESOLVED):
                raise ApiError(403, "Technicians can set in_progress, on_hold or resolved.")
            change_status(req, data["status"], u, str(data.get("note", "") or "")[:500] or None)
    except WorkflowError as exc:
        db.session.rollback()
        raise ApiError(409, str(exc))
    db.session.commit()
    return jsonify(serialise(req, full=True))


@bp.route("/requests/<int:request_id>", methods=["DELETE"])
def delete(request_id):
    req = get_request_or_404(request_id)
    u = user()
    if u.is_admin and req.status == Status.CANCELLED:
        log_action("request.delete", req, req.reference, user=u)
        db.session.delete(req)
        db.session.commit()
        return "", 204
    if req.requester_id == u.id:
        if req.status not in (Status.SUBMITTED, Status.ASSIGNED):
            raise ApiError(409, "Work has started; the request can no longer be cancelled.")
        change_status(req, Status.CANCELLED, u, "Cancelled by resident (API)")
        db.session.commit()
        return jsonify(serialise(req))
    if u.is_admin:
        raise ApiError(409, "Cancel the request before deleting it.")
    raise ApiError(403, "Only the resident who reported it can cancel this request.")


@bp.route("/requests/<int:request_id>/comments", methods=["GET"])
def comments(request_id):
    req = get_request_or_404(request_id)
    staff = not user().is_student
    return jsonify([comment_json(c) for c in req.comments if staff or not c.is_internal])


@bp.route("/requests/<int:request_id>/comments", methods=["POST"])
def add_comment(request_id):
    req = get_request_or_404(request_id)
    data = body()
    text = str(data.get("body", "")).strip()
    if not 1 <= len(text) <= 1000:
        raise ApiError(422, "Validation failed.", {"body": "1 to 1000 characters."})
    c = Comment(request=req, author_id=user().id, body=text,
                is_internal=bool(data.get("internal")) and not user().is_student)
    db.session.add(c)
    log_action("request.comment", req, "api", user=user())
    db.session.commit()
    return jsonify(comment_json(c)), 201


@bp.route("/categories")
def categories():
    return jsonify([{"id": c.id, "name": c.name, "icon": c.icon, "description": c.description}
                    for c in Category.query.filter_by(is_active=True).order_by(Category.name)])


@bp.route("/residences")
def residences():
    return jsonify([{"id": r.id, "name": r.name, "code": r.code, "campus": r.campus, "rooms": len(r.rooms)}
                    for r in Residence.query.filter_by(is_active=True).order_by(Residence.name)])


@bp.route("/residences/<int:residence_id>/rooms")
def rooms(residence_id):
    if db.session.get(Residence, residence_id) is None:
        raise ApiError(404, "Residence not found.")
    return jsonify([{"id": r.id, "number": r.number, "block": r.block, "floor": r.floor}
                    for r in Room.query.filter_by(residence_id=residence_id).order_by(Room.number)])


@bp.route("/notifications")
def notifications():
    items = (Notification.query.filter_by(user_id=user().id).order_by(Notification.created_at.desc())
             .limit(10).all())
    return jsonify({"unread": user().unread_count,
                    "items": [{"id": n.id, "message": n.message, "read": n.is_read, "at": iso(n.created_at),
                               "url": url_for("main.open_notification", note_id=n.id)} for n in items]})


@bp.route("/notifications/read", methods=["POST"])
def notifications_read():
    Notification.query.filter_by(user_id=user().id, is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"unread": 0})


@bp.route("/stats")
def stats():
    require_role(Role.ADMIN)
    return jsonify({"summary": reports.summary(), "by_status": reports.by_status(),
                    "by_category": reports.by_category(), "by_residence": reports.by_residence(),
                    "trend": reports.trend(30)})


@bp.route("/<path:anything>")
def not_found(anything):
    raise ApiError(404, "No such endpoint. See GET /api/v1/.")

