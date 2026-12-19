"""Regression tests for problems found while checking every feature end to end."""
import hashlib
import html as html_module
import re
from datetime import timedelta

from resfix import create_app
from resfix.extensions import db
from resfix.models import MaintenanceRequest, Notification, Residence, Status, StatusChange, User, utcnow
from resfix.services.workflow import assign, change_status, create_request

from .conftest import login


def _request(world, priority="medium"):
    req = create_request(world["student"], title="Tap leaking", description="The basin tap drips all night long.",
                         category_id=world["plumbing"].id, priority=priority, residence_id=world["res"].id,
                         room_id=world["rooms"][0].id)
    db.session.commit()
    return req


def _notes(user):
    return [n.message for n in Notification.query.filter_by(user_id=user.id).order_by(Notification.id)]


def test_renaming_a_residence_to_an_existing_name_is_refused_not_a_crash(client, world):
    db.session.add(Residence(name="Berea Heights", code="BER", campus="Steve Biko"))
    db.session.commit()
    login(client, "admin@example.com")
    resp = client.post(f"/admin/residences/{world['res'].id}",
                       data={"res-name": "berea heights", "res-code": "XYZ", "res-campus": "X", "res-submit": "1"})
    assert resp.status_code == 200 and b"already exists" in resp.data
    resp = client.post(f"/admin/residences/{world['res'].id}",
                       data={"res-name": "Ritson House", "res-code": "RIT", "res-campus": "New campus",
                             "res-submit": "1"})
    assert resp.status_code == 302 and db.session.get(Residence, world["res"].id).campus == "New campus"


def test_deactivating_a_technician_returns_their_open_jobs_to_the_queue(client, world):
    req = _request(world)
    assign(req, world["plumber"], world["admin"])
    change_status(req, Status.IN_PROGRESS, world["plumber"])
    db.session.commit()
    login(client, "admin@example.com")
    resp = client.post(f"/admin/users/{world['plumber'].id}", data={"role": "technician", "skills": []})
    assert resp.status_code == 302
    req = db.session.get(MaintenanceRequest, req.id)
    assert req.status == Status.SUBMITTED and req.assigned_to_id is None and req.assigned_at is None
    last = StatusChange.query.filter_by(request_id=req.id).order_by(StatusChange.id.desc()).first()
    assert last.from_status == Status.IN_PROGRESS and "no longer available" in last.note
    assert any("needs a technician again" in m for m in _notes(world["admin"]))


def test_technician_gets_one_notification_when_the_resident_cancels_or_confirms(client, world):
    req = _request(world)
    assign(req, world["plumber"], world["admin"])
    db.session.commit()
    login(client, "student@example.com")
    client.post(f"/requests/{req.id}/cancel", data={"reason": "Fixed it myself"})
    cancelled = [m for m in _notes(world["plumber"]) if req.reference in m and "cancel" in m]
    assert cancelled == [f"{req.reference} was cancelled by the resident."]

    req2 = _request(world)
    assign(req2, world["plumber"], world["admin"])
    change_status(req2, Status.RESOLVED, world["plumber"])
    db.session.commit()
    before = len(_notes(world["plumber"]))
    client.post(f"/requests/{req2.id}/confirm", data={"rating": "5"})
    assert _notes(world["plumber"])[before:] == [f"{req2.reference} was confirmed fixed and rated 5/5."]


def test_unassigning_tells_the_technician(client, world):
    req = _request(world)
    assign(req, world["plumber"], world["admin"])
    db.session.commit()
    login(client, "admin@example.com")
    client.post(f"/requests/{req.id}/status", data={"status": "submitted", "note": ""})
    assert f"{req.reference} was taken off your job list." in _notes(world["plumber"])


def test_api_comment_notifies_like_the_web_form(client, world):
    req = _request(world)
    assign(req, world["plumber"], world["admin"])
    world["plumber"].api_token_hash = hashlib.sha256(b"tok-123").hexdigest()
    db.session.commit()
    resp = client.post(f"/api/v1/requests/{req.id}/comments", json={"body": "Coming at 2pm"},
                       headers={"Authorization": "Bearer tok-123"})
    assert resp.status_code == 201
    assert any("replied on" in m and "Coming at 2pm" in m for m in _notes(world["student"]))


def test_notification_for_a_reassigned_job_does_not_end_in_403(client, world):
    req = _request(world)
    assign(req, world["plumber"], world["admin"])
    assign(req, world["sparky"], world["admin"])
    db.session.commit()
    note = Notification.query.filter_by(user_id=world["plumber"].id).first()
    login(client, "plumber@example.com")
    resp = client.get(f"/notifications/{note.id}/open")
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/notifications")


def test_no_open_redirect_through_the_referer_header(client, world):
    login(client, "admin@example.com")
    resp = client.post("/admin/requests/bulk-assign", data={}, headers={"Referer": "https://evil.example/phish"})
    assert resp.headers["Location"] == "/admin/"
    resp = client.post("/admin/requests/bulk-assign", data={},
                       headers={"Referer": "http://localhost/admin/requests?status=open"})
    assert resp.headers["Location"] == "/admin/requests?status=open"


def test_admin_can_set_a_temporary_password(client, world):
    login(client, "admin@example.com")
    resp = client.post(f"/admin/users/{world['student'].id}/password", follow_redirects=True)
    text = resp.get_data(as_text=True)
    temporary = text.split("Temporary password for Lindiwe Test: ")[1].split(" ")[0]
    other = client.application.test_client()
    assert login(other, "student@example.com", temporary).status_code == 302


def test_form_patterns_are_valid_for_modern_browsers(client, world):
    # Browsers compile pattern="" with the regex "v" flag, where a bare "-" at the end
    # of a character class is a syntax error and the whole rule is silently dropped.
    login(client, "admin@example.com")
    pages = ["/admin/residences", "/admin/categories", "/profile"]
    for page in pages:
        html = html_module.unescape(client.get(page).get_data(as_text=True))
        for pattern in re.findall(r'pattern="([^"]*)"', html):
            for cls in re.findall(r"\[([^\]]*)\]", pattern):
                assert not re.search(r"(?<!\\)-$", cls), f"{page}: {pattern}"


def test_forgot_page_explains_when_email_is_not_set_up(client, world):
    assert b"Email isn't set up on this server" in client.get("/auth/forgot").data


def test_resolved_requests_close_by_themselves_without_an_admin(tmp_path):
    app = create_app("testing", {"AUTO_HOUSEKEEPING": True, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.create_all()
        from resfix.models import Category, Room

        from .conftest import make_user
        res = Residence(name="R", code="R", campus="C")
        room = Room(residence=res, number="1")
        cat = Category(name="Plumbing", icon="droplet")
        db.session.add_all([res, room, cat])
        db.session.commit()
        student = make_user(room=room)
        tech = make_user("technician", skills=[cat])
        req = create_request(student, title="Tap leaking", description="The basin tap drips all night long.",
                             category_id=cat.id, priority="low", residence_id=res.id, room_id=room.id)
        assign(req, tech, None)
        change_status(req, Status.RESOLVED, tech)
        req.resolved_at = utcnow() - timedelta(days=8)
        db.session.commit()
        app.test_client().get("/help")  # any page view runs the hourly clean-up
        assert db.session.get(MaintenanceRequest, req.id).status == Status.CLOSED
        db.drop_all()


def test_old_database_gets_the_photo_column(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    app = create_app("testing", {"SQLALCHEMY_DATABASE_URI": url, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        db.session.execute(db.text("ALTER TABLE attachments DROP COLUMN data"))
        db.session.commit()
    app = create_app("testing", {"SQLALCHEMY_DATABASE_URI": url, "UPLOAD_FOLDER": str(tmp_path)})
    with app.app_context():
        columns = {c["name"] for c in db.inspect(db.engine).get_columns("attachments")}
        assert "data" in columns
        assert User.query.count() == 0
        db.engine.dispose()


def test_housekeeping_command_works_outside_a_web_request(app, world):
    req = _request(world)
    with app.test_request_context():
        assign(req, world["plumber"], world["admin"])
        change_status(req, Status.RESOLVED, world["plumber"])
    req.resolved_at = utcnow() - timedelta(days=8)
    db.session.commit()
    result = app.test_cli_runner().invoke(args=["housekeeping"])
    assert result.exit_code == 0 and "Closed 1 request(s)." in result.output
    assert db.session.get(MaintenanceRequest, req.id).status == Status.CLOSED
    assert Notification.query.filter_by(user_id=world["student"].id, link=f"/requests/{req.id}").count() >= 1
