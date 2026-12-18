"""Numbers for the admin dashboard, the reports page, the CSV export and the stats API."""
import csv
import io
from datetime import timedelta

from sqlalchemy import func

from ..extensions import db
from ..models import Category, Feedback, MaintenanceRequest, Residence, Status, User, utcnow


def _avg_hours(rows):
    hours = [(r.resolved_at - r.created_at).total_seconds() / 3600 for r in rows if r.resolved_at]
    return round(sum(hours) / len(hours), 1) if hours else None


def summary(residence_id=None):
    q = MaintenanceRequest.query
    if residence_id:
        q = q.filter(MaintenanceRequest.residence_id == residence_id)
    now = utcnow()
    open_q = q.filter(MaintenanceRequest.status.in_(Status.OPEN))
    resolved = q.filter(MaintenanceRequest.resolved_at.isnot(None)).all()
    within_sla = [r for r in resolved if r.due_at and r.resolved_at <= r.due_at]

    rating_q = db.session.query(func.avg(Feedback.rating), func.count(Feedback.id)).join(MaintenanceRequest)
    if residence_id:
        rating_q = rating_q.filter(MaintenanceRequest.residence_id == residence_id)
    avg_rating, rating_count = rating_q.one()

    return {
        "total": q.count(),
        "open": open_q.count(),
        "unassigned": q.filter(MaintenanceRequest.status == Status.SUBMITTED).count(),
        "overdue": open_q.filter(MaintenanceRequest.due_at < now).count(),
        "emergency_open": open_q.filter(MaintenanceRequest.priority == "emergency").count(),
        "resolved_30d": q.filter(MaintenanceRequest.resolved_at >= now - timedelta(days=30)).count(),
        "avg_resolution_hours": _avg_hours(resolved),
        "sla_percent": round(100 * len(within_sla) / len(resolved)) if resolved else None,
        "avg_rating": round(float(avg_rating), 1) if avg_rating is not None else None,
        "rating_count": rating_count,
    }


def by_status():
    rows = db.session.query(MaintenanceRequest.status, func.count()).group_by(MaintenanceRequest.status).all()
    counts = dict(rows)
    return {Status.LABELS[s]: counts.get(s, 0) for s in Status.ALL}


def by_category():
    rows = (db.session.query(Category.name, func.count(MaintenanceRequest.id))
            .outerjoin(MaintenanceRequest, MaintenanceRequest.category_id == Category.id)
            .group_by(Category.name).order_by(func.count(MaintenanceRequest.id).desc()).all())
    return {name: n for name, n in rows}


def by_residence():
    rows = (db.session.query(Residence.name, func.count(MaintenanceRequest.id))
            .outerjoin(MaintenanceRequest, MaintenanceRequest.residence_id == Residence.id)
            .group_by(Residence.name).order_by(Residence.name).all())
    return {name: n for name, n in rows}


def trend(days=30):
    """Requests opened and resolved per day over the last `days` days."""
    start = (utcnow() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    labels = [(start + timedelta(days=i)).date() for i in range(days)]
    opened = dict.fromkeys(labels, 0)
    resolved = dict.fromkeys(labels, 0)
    for (created,) in db.session.query(MaintenanceRequest.created_at).filter(MaintenanceRequest.created_at >= start):
        opened[created.date()] = opened.get(created.date(), 0) + 1
    for (done,) in db.session.query(MaintenanceRequest.resolved_at).filter(MaintenanceRequest.resolved_at >= start):
        resolved[done.date()] = resolved.get(done.date(), 0) + 1
    return {
        "labels": [d.strftime("%d %b") for d in labels],
        "opened": [opened[d] for d in labels],
        "resolved": [resolved[d] for d in labels],
    }


def technician_performance():
    rows = []
    for tech in User.query.filter_by(role="technician").order_by(User.first_name):
        jobs = tech.assigned_requests
        done = [j for j in jobs if j.resolved_at]
        ratings = [j.feedback.rating for j in jobs if j.feedback]
        rows.append({
            "technician": tech,
            "open": sum(1 for j in jobs if j.is_open),
            "resolved": len(done),
            "avg_hours": _avg_hours(done),
            "avg_rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
            "minutes": sum(j.total_minutes for j in jobs),
        })
    return rows


def hotspots(limit=8):
    """Rooms with the most requests: repeat faults point at something that needs replacing."""
    rows = (db.session.query(MaintenanceRequest.room_id, func.count(MaintenanceRequest.id).label("n"))
            .filter(MaintenanceRequest.room_id.isnot(None))
            .group_by(MaintenanceRequest.room_id).having(func.count(MaintenanceRequest.id) > 1)
            .order_by(func.count(MaintenanceRequest.id).desc()).limit(limit).all())
    from ..models import Room
    return [(db.session.get(Room, room_id), n) for room_id, n in rows]


CSV_COLUMNS = ["Reference", "Title", "Category", "Priority", "Status", "Residence", "Room", "Location detail",
               "Requested by", "Assigned to", "Created", "Due", "Resolved", "Closed", "Hours to resolve",
               "Overdue", "Minutes worked", "Cost (R)", "Rating"]


def requests_csv(requests):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_COLUMNS)

    def fmt(dt):
        return dt.strftime("%Y-%m-%d %H:%M") if dt else ""

    for r in requests:
        writer.writerow([
            r.reference, _safe(r.title), r.category.name, r.priority_label, r.status_label, r.residence.name,
            r.room.number if r.room else "", _safe(r.location_detail or ""),
            r.requester.full_name if r.requester else "(removed)",
            r.assignee.full_name if r.assignee else "", fmt(r.created_at), fmt(r.due_at), fmt(r.resolved_at),
            fmt(r.closed_at), r.resolution_hours if r.resolution_hours is not None else "",
            "yes" if r.is_overdue else "no", r.total_minutes, f"{r.total_cost:.2f}",
            r.feedback.rating if r.feedback else "",
        ])
    return out.getvalue()


def _safe(text):
    """Stop spreadsheet formula injection: a cell starting with = + - @ is run as a formula by Excel."""
    if text and text[0] in "=+-@\t\r":
        return "'" + text
    return text
