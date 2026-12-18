"""Unit tests: model rules, SLA, passwords and validators."""
from datetime import timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from resfix.extensions import db
from resfix.models import MaintenanceRequest, Priority, Status, utcnow
from resfix.validators import password_problem


def test_password_is_hashed_with_bcrypt(world):
    user = world["student"]
    assert user.password_hash.startswith("$2b$")
    assert "Password123" not in user.password_hash
    assert user.check_password("Password123")
    assert not user.check_password("password123")


@pytest.mark.parametrize("pw, ok", [("short1A", False), ("alllowercase1", False), ("NoDigitsHere", False),
                                    ("Good1Password", True)])
def test_password_rules(pw, ok):
    assert (password_problem(pw) is None) is ok


@pytest.mark.parametrize("priority, hours", [("low", 168), ("medium", 72), ("high", 24), ("emergency", 4)])
def test_due_date_follows_sla(world, priority, hours):
    created = utcnow()
    req = MaintenanceRequest(priority=priority, created_at=created)
    req.set_due_date()
    assert req.due_at - created == timedelta(hours=hours)


def test_overdue_only_while_open(world):
    req = MaintenanceRequest(priority=Priority.HIGH, status=Status.ASSIGNED, due_at=utcnow() - timedelta(hours=1))
    assert req.is_overdue
    req.status = Status.RESOLVED
    assert not req.is_overdue


def test_status_transitions():
    req = MaintenanceRequest(status=Status.SUBMITTED)
    assert req.can_move_to(Status.ASSIGNED)
    assert not req.can_move_to(Status.RESOLVED)
    req.status = Status.CLOSED
    assert not any(req.can_move_to(s) for s in Status.ALL)


def test_room_numbers_are_unique_per_residence(world):
    from resfix.models import Room
    db.session.add(Room(residence=world["res"], number="101"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_invalid_priority_rejected_by_database(world):
    req = MaintenanceRequest(title="x", description="y", category_id=world["plumbing"].id, priority="whenever",
                             residence_id=world["res"].id, requester_id=world["student"].id)
    db.session.add(req)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
