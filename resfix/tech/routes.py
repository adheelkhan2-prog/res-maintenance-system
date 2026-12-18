"""Technician area: the job queue."""
from flask import Blueprint, current_app, render_template, request
from flask_login import current_user

from ..decorators import roles_required
from ..models import Category, MaintenanceRequest, Role, Status, utcnow
from ..tickets.routes import filtered_requests

bp = Blueprint("tech", __name__)


@bp.route("/jobs")
@roles_required(Role.TECHNICIAN)
def jobs():
    mine = MaintenanceRequest.query.filter_by(assigned_to_id=current_user.id)
    base = mine if request.args.get("status") else mine.filter(MaintenanceRequest.status.in_(Status.OPEN))
    query = filtered_requests(base)
    if not request.args.get("sort"):  # default: most urgent deadline first
        query = query.order_by(None).order_by(MaintenanceRequest.due_at.asc())
    page = request.args.get("page", 1, type=int)
    items = query.paginate(page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False)
    open_q = mine.filter(MaintenanceRequest.status.in_(Status.OPEN))
    counts = {
        "open": open_q.count(),
        "overdue": open_q.filter(MaintenanceRequest.due_at < utcnow()).count(),
        "in_progress": mine.filter_by(status=Status.IN_PROGRESS).count(),
        "resolved": mine.filter(MaintenanceRequest.resolved_at.isnot(None)).count(),
    }
    ratings = [j.feedback.rating for j in current_user.assigned_requests if j.feedback]
    avg_rating = round(sum(ratings) / len(ratings), 1) if ratings else None
    return render_template("tech/jobs.html", items=items, counts=counts, avg_rating=avg_rating,
                           categories=Category.query.order_by(Category.name).all())
