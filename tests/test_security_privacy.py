"""Security headers, CSRF and POPIA features."""
import json

from resfix.extensions import db
from resfix.models import AuditLog, MaintenanceRequest, User

from .conftest import login, submit_request


def test_security_headers(client, world):
    resp = client.get("/auth/login")
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert "script-src 'self'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["Cache-Control"] == "no-store"


def test_csrf_protects_forms(app, world):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    resp = client.post("/auth/login", data={"email": "student@example.com", "password": "Password123"})
    assert resp.status_code == 200 and b"CSRF" in resp.data or resp.status_code == 400


def test_session_cookie_is_httponly(client, world):
    resp = login(client, "student@example.com")
    cookie = resp.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_export_my_data(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    resp = client.get("/profile/export")
    assert resp.headers["Content-Disposition"].startswith("attachment")
    data = json.loads(resp.data)
    assert data["account"]["email"] == "student@example.com"
    assert data["requests"][0]["title"] == "Shower drain blocked"


def test_delete_account_anonymises_but_keeps_records(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    resp = client.post("/profile/delete", data={"del-password": "Password123"})
    assert resp.status_code == 302
    user = db.session.get(User, world["student"].id)
    assert user.email.startswith("removed-") and user.student_number is None and user.room is None
    assert not user.is_active_account
    assert MaintenanceRequest.query.count() == 1  # the building's repair history stays
    assert login(client, "student@example.com").status_code == 401


def test_delete_account_needs_password(client, world):
    login(client, "student@example.com")
    client.post("/profile/delete", data={"del-password": "wrong"})
    assert db.session.get(User, world["student"].id).is_active_account


def test_profile_update_and_password_change(client, world):
    login(client, "student@example.com")
    client.post("/profile", data={"first_name": "Lindi", "last_name": "M", "phone": "0821234567",
                                  "residence_id": world["res"].id, "room_id": world["rooms"][2].id,
                                  "notify_email": "", "submit": "y"})
    s = world["student"]
    assert s.first_name == "Lindi" and s.room == world["rooms"][2] and s.notify_email is False
    client.post("/profile/password", data={"pw-current": "Password123", "pw-password": "Another123",
                                           "pw-confirm": "Another123"})
    assert s.check_password("Another123")


def test_api_token_created_and_revoked(client, world):
    login(client, "student@example.com")
    client.post("/profile/api-token")
    assert world["student"].api_token_hash is not None
    client.post("/profile/api-token/revoke")
    assert world["student"].api_token_hash is None


def test_login_is_audited_with_ip(client, world):
    login(client, "student@example.com")
    entry = AuditLog.query.filter_by(action="auth.login").one()
    assert entry.user_id == world["student"].id and entry.ip_address


def test_health_and_error_pages(client):
    assert client.get("/healthz").get_json() == {"status": "ok"}
    assert client.get("/no-such-page").status_code == 404
    assert client.get("/api/v1/requests/1").get_json()["error"]
