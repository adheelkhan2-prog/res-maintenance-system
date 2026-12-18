"""Functional tests: administration screens."""
import pytest

from resfix.admin.routes import parse_room_numbers
from resfix.extensions import db
from resfix.models import Announcement, Category, MaintenanceRequest, Notification, Residence, Room, Status, User

from .conftest import login, submit_request


def test_parse_room_numbers():
    assert parse_room_numbers("101-103, 110 A12") == ["101", "102", "103", "110", "A12"]
    assert parse_room_numbers("A01-A03") == ["A01", "A02", "A03"]
    with pytest.raises(ValueError):
        parse_room_numbers("10-1")
    with pytest.raises(ValueError):
        parse_room_numbers("1-500")


def test_create_staff_member(client, world):
    login(client, "admin@example.com")
    resp = client.post("/admin/users/new", data={"first_name": "Sipho", "last_name": "Dlamini",
                                                 "email": "sipho@example.com", "role": "technician",
                                                 "skills": [world["plumbing"].id], "password": "Temp1234x"})
    assert resp.status_code == 302
    sipho = User.query.filter_by(email="sipho@example.com").one()
    assert sipho.role == "technician" and sipho.skills == [world["plumbing"]]


def test_last_admin_cannot_be_demoted(client, world):
    login(client, "admin@example.com")
    client.post(f"/admin/users/{world['admin'].id}", data={"role": "student", "is_active_account": "y"})
    assert world["admin"].role == "admin"


def test_demoting_technician_returns_jobs_to_queue(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"], priority="emergency")  # auto-assigned to the plumber
    client.post("/auth/logout")
    login(client, "admin@example.com")
    client.post(f"/admin/users/{world['plumber'].id}", data={"role": "student", "is_active_account": "y"})
    req = MaintenanceRequest.query.one()
    assert req.assignee is None and req.status == Status.SUBMITTED


def test_residence_and_rooms(client, world):
    login(client, "admin@example.com")
    client.post("/admin/residences", data={"name": "Berea Heights", "code": "ber", "campus": "Steve Biko"})
    res = Residence.query.filter_by(code="BER").one()
    client.post(f"/admin/residences/{res.id}", data={"rooms-numbers": "101-105, 101", "rooms-block": "A",
                                                     "rooms-capacity": 2, "rooms-submit": "y"})
    assert Room.query.filter_by(residence_id=res.id).count() == 5
    room = Room.query.filter_by(residence_id=res.id, number="105").one()
    client.post(f"/admin/rooms/{room.id}/delete")
    assert Room.query.filter_by(residence_id=res.id).count() == 4
    # a room with a resident can't be deleted
    client.post(f"/admin/rooms/{world['rooms'][0].id}/delete")
    assert db.session.get(Room, world["rooms"][0].id) is not None


def test_categories(client, world):
    login(client, "admin@example.com")
    client.post("/admin/categories", data={"name": "Gardens", "icon": "tree", "description": "Outside"})
    cat = Category.query.filter_by(name="Gardens").one()
    client.post(f"/admin/categories/{cat.id}/toggle")
    assert cat.is_active is False


def test_announcement_reaches_residents(client, world):
    login(client, "admin@example.com")
    client.post("/admin/announcements", data={"title": "Water off Saturday", "body": "08:00 to 12:00",
                                              "level": "warning", "residence_id": world["res"].id,
                                              "notify_residents": "y"})
    assert Announcement.query.count() == 1
    assert Notification.query.filter(Notification.message.like("Notice:%")).count() == 2
    client.post("/auth/logout")
    login(client, "student@example.com")
    assert b"Water off Saturday" in client.get("/dashboard").data


def test_audit_log_records_actions(client, world):
    login(client, "admin@example.com")
    page = client.get("/admin/audit")
    assert b"auth.login" in page.data


def test_reports_and_dashboard_render_with_data(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    client.post("/auth/logout")
    login(client, "admin@example.com")
    assert b"chart-data" in client.get("/admin/").data
    assert b"Technician performance" in client.get("/admin/reports").data


def test_seed_data_loads(app):
    from resfix.seed import seed
    counts = seed()
    assert counts["requests"] == 140 and counts["users"] > 30
    assert MaintenanceRequest.query.filter_by(status=Status.SUBMITTED, priority="emergency").count() == 0
