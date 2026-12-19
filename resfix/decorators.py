"""Role-based access control."""
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, request
from flask_login import current_user, login_required


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def can_view_request(user, req):
    if user.is_admin:
        return True
    if user.is_technician:
        return req.assigned_to_id == user.id
    return req.requester_id == user.id


def safe_referrer(fallback):
    """The page the user came from, but only if it is on this site (no open redirects via the Referer header)."""
    ref = request.referrer
    if ref:
        parts = urlsplit(ref)
        if parts.netloc == request.host and parts.scheme in ("http", "https"):
            return parts.path + (f"?{parts.query}" if parts.query else "")
    return fallback
