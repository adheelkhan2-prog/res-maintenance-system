"""Unit tests for the request life-cycle service."""
from datetime import timedelta

import pytest

from resfix.extensions import db
from resfix.models import AuditLog, Notification, Status, utcnow
from resfix.services.workflow import (
    WorkflowError,
    assign,
    auto_close_resolved,
    change_status,
    create_request,
    find_duplicates,
    reopen,
    suggest_technician,
)


def new_request(world, **kw):
    args = dict(title="Tap leaking", description="The basin tap drips all the time.",
                category_id=world["plumbing"].id, priority="medium", residence_id=world["res"].id,
                room_id=world["rooms"][0].id)
    args.update(kw)
    req = create_request(world["student"], **args)
    db.session.commit()
    return req


def test_create_sets_reference_due_date_history_and_notifies(app, world):
    with app.test_request_context():
        req = new_request(world)
    assert req.reference == f"MR-{req.created_at.year}-{req.id:05d}"
    assert req.status == Status.SUBMITTED
    assert req.due_at > req.created_at
    assert [h.to_status for h in req.history] == [Status.SUBMITTED]
    assert Notification.query.filter_by(user_id=world["student"].id).count() == 1
    assert Notification.query.filter_by(user_id=world["admin"].id).count() == 1
    assert AuditLog.query.filter_by(action="request.create").count() == 1


def test_full_lifecycle(app, world):
    with app.test_request_context():
        req = new_request(world)
        assign(req, world["plumber"], world["admin"])
        assert req.status == Status.ASSIGNED and req.assigned_at
        change_status(req, Status.IN_PROGRESS, world["plumber"])
        assert req.started_at
        with pytest.raises(WorkflowError):
            change_status(req, Status.ON_HOLD, world["plumber"])  # needs a reason
        change_status(req, Status.ON_HOLD, world["plumber"], "Waiting for a washer")
        change_status(req, Status.RESOLVED, world["plumber"], "Replaced the washer")
        assert req.resolved_at and req.resolution_hours is not None
        change_status(req, Status.CLOSED, world["student"])
        db.session.commit()
    assert [h.to_status for h in req.history] == ["submitted", "assigned", "in_progress", "on_hold", "resolved",
                                                  "closed"]


def test_cannot_skip_steps(app, world):
    with app.test_request_context():
        req = new_request(world)
        with pytest.raises(WorkflowError):
            change_status(req, Status.RESOLVED, world["admin"])
        with pytest.raises(WorkflowError):
            assign(req, world["student"], world["admin"])  # residents are not technicians


def test_reopen_resets_deadline(app, world):
    with app.test_request_context():
        req = new_request(world)
        assign(req, world["plumber"], world["admin"])
        change_status(req, Status.RESOLVED, world["plumber"])
        with pytest.raises(WorkflowError):
            reopen(req, world["student"], "")
        reopen(req, world["student"], "Still dripping")
        assert req.status == Status.ASSIGNED
        assert req.reopen_count == 1
        assert req.resolved_at is None
        assert req.due_at > utcnow()


def test_suggest_prefers_skilled_least_busy(app, world):
    with app.test_request_context():
        first = new_request(world)
        assert suggest_technician(first) == world["plumber"]
        sparky_job = new_request(world, category_id=world["electrical"].id)
        assert suggest_technician(sparky_job) == world["sparky"]


def test_duplicates_found_for_same_room_and_category(app, world):
    with app.test_request_context():
        req = new_request(world)
        assert find_duplicates(world["res"].id, world["rooms"][0].id, world["plumbing"].id) == [req]
        assert find_duplicates(world["res"].id, world["rooms"][1].id, world["plumbing"].id) == []
        assert find_duplicates(world["res"].id, world["rooms"][0].id, world["electrical"].id) == []


def test_auto_close_after_seven_days(app, world):
    with app.test_request_context():
        req = new_request(world)
        assign(req, world["plumber"], world["admin"])
        change_status(req, Status.RESOLVED, world["plumber"])
        req.resolved_at = utcnow() - timedelta(days=8)
        assert auto_close_resolved() == 1
        assert req.status == Status.CLOSED
