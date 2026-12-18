"""Jinja filters and globals shared by every template."""
from datetime import UTC, datetime
from urllib.parse import urlencode

from flask import request
from flask_login import current_user

from .models import Announcement, Priority, Role, Status, utcnow


def timeago(dt):
    if dt is None:
        return ""
    delta = utcnow() - dt
    seconds = int(delta.total_seconds())
    future = seconds < 0
    seconds = abs(seconds)
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = seconds // size
            text = f"{n} {unit}{'s' if n != 1 else ''}"
            return f"in {text}" if future else f"{text} ago"
    return "just now"


def localtime(dt, fmt="%d %b %Y, %H:%M"):
    """Times are stored in UTC; residents are in South Africa (UTC+2, no daylight saving)."""
    if dt is None:
        return ""
    from datetime import timedelta
    return (dt.replace(tzinfo=UTC) + timedelta(hours=2)).strftime(fmt)


def register(app):
    app.jinja_env.filters["timeago"] = timeago
    app.jinja_env.filters["localtime"] = localtime

    @app.template_global()
    def url_with(**changes):
        args = request.args.to_dict()
        args.update({k: v for k, v in changes.items()})
        args = {k: v for k, v in args.items() if v not in (None, "")}
        return request.path + ("?" + urlencode(args) if args else "")

    @app.context_processor
    def inject():
        announcements = []
        if current_user.is_authenticated:
            now = utcnow()
            q = Announcement.query.filter(Announcement.starts_at <= now).filter(
                (Announcement.ends_at.is_(None)) | (Announcement.ends_at >= now))
            if current_user.is_student:
                res_id = current_user.room.residence_id if current_user.room else None
                q = q.filter((Announcement.residence_id.is_(None)) | (Announcement.residence_id == res_id))
            announcements = q.order_by(Announcement.created_at.desc()).limit(3).all()
        return {
            "Status": Status, "Priority": Priority, "Role": Role, "now_year": datetime.now().year,
            "current_announcements": announcements,
        }
