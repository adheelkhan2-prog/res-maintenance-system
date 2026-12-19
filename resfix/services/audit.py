"""Audit trail: who did what and when (record-keeping and POPIA accountability)."""
from flask import has_request_context, request
from flask_login import current_user

from ..extensions import db
from ..models import AuditLog


def log_action(action, entity=None, details=None, user=None):
    if user is None and has_request_context() and current_user and current_user.is_authenticated:
        user = current_user
    ip = None
    if has_request_context():
        ip = (request.remote_addr or "")[:45]  # ProxyFix has already applied the trusted proxy's X-Forwarded-For
    entry = AuditLog(
        user_id=user.id if user is not None else None,
        action=action,
        entity_type=type(entity).__name__ if entity is not None else None,
        entity_id=getattr(entity, "id", None),
        details=(details or "")[:500] or None,
        ip_address=ip,
    )
    db.session.add(entry)
    return entry
