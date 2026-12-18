"""In-app notifications (the bell in the top bar) plus an optional email copy."""
from flask import url_for

from ..extensions import db
from ..models import Notification, Role, User
from .email import send_email


def notify(user, message, request_obj=None, email_subject=None, email=True):
    if user is None or not user.is_active_account:
        return None
    link = url_for("tickets.detail", request_id=request_obj.id) if request_obj is not None else None
    note = Notification(user_id=user.id, request_id=getattr(request_obj, "id", None), message=message[:255],
                        link=link)
    db.session.add(note)
    if email and user.notify_email and email_subject:
        body = f"Hi {user.first_name},\n\n{message}"
        if link:
            body += f"\n\nView it here: {url_for('tickets.detail', request_id=request_obj.id, _external=True)}"
        send_email(user.email, email_subject, body)
    return note


def notify_admins(message, request_obj=None, email_subject=None):
    for admin in User.query.filter_by(role=Role.ADMIN, is_active_account=True):
        notify(admin, message, request_obj, email_subject)
