"""Role-based access control."""
from functools import wraps

from flask import abort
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
