"""Functional tests: registration, sign-in, lockout, password reset, access control."""
from resfix.auth.routes import make_reset_token
from resfix.extensions import db
from resfix.models import User

from .conftest import PASSWORD, login


def register(client, world, **overrides):
    data = {"student_number": "22112233", "first_name": "Zanele", "last_name": "Zulu", "email": "zanele@example.com",
            "phone": "071 234 5678", "residence_id": world["res"].id, "room_id": world["rooms"][2].id,
            "password": "Strong1Pass", "confirm": "Strong1Pass", "consent": "y"}
    data.update(overrides)
    return client.post("/auth/register", data=data)


def test_register_creates_student_and_signs_in(client, world):
    resp = register(client, world)
    assert resp.status_code == 302
    user = User.query.filter_by(email="zanele@example.com").one()
    assert user.role == "student" and user.room == world["rooms"][2] and user.consent_at is not None
    assert user.phone == "0712345678"
    assert client.get("/dashboard").status_code == 200


def test_register_requires_consent_strong_password_and_valid_student_number(client, world):
    for bad in ({"consent": ""}, {"password": "weak", "confirm": "weak"}, {"student_number": "12AB"},
                {"confirm": "Different1"}, {"phone": "12345"}, {"email": "not-an-email"}):
        resp = register(client, world, **bad)
        assert resp.status_code == 200, bad
    assert User.query.filter_by(email="zanele@example.com").first() is None


def test_register_rejects_duplicate_email_and_room_from_other_residence(client, world):
    assert b"already exists" in register(client, world, email="student@example.com").data
    from resfix.models import Residence, Room
    other = Residence(name="Other", code="OTH", campus="X")
    room = Room(residence=other, number="1")
    db.session.add_all([other, room])
    db.session.commit()
    assert b"Choose a room in your residence" in register(client, world, room_id=room.id).data


def test_login_and_logout(client, world):
    assert login(client, "student@example.com").status_code == 302
    assert client.get("/requests/").status_code == 200
    client.post("/auth/logout")
    assert client.get("/requests/").status_code == 302  # back to sign-in


def test_wrong_password_and_lockout(client, world, app):
    for _ in range(app.config["MAX_FAILED_LOGINS"]):
        assert login(client, "student@example.com", "Wrong1234").status_code == 401
    assert world["student"].is_locked
    assert login(client, "student@example.com").status_code == 429  # even the right password is refused


def test_deactivated_account_cannot_sign_in(client, world):
    world["student"].is_active_account = False
    db.session.commit()
    assert login(client, "student@example.com").status_code == 403


def test_open_redirect_blocked(client, world):
    resp = client.post("/auth/login?next=//evil.example.com", data={"email": "student@example.com",
                                                                   "password": PASSWORD})
    assert resp.headers["Location"].endswith("/dashboard")


def test_password_reset_flow(client, world, app):
    resp = client.post("/auth/forgot", data={"email": "student@example.com"})
    assert resp.status_code == 302
    with app.test_request_context():
        token = make_reset_token(world["student"])
    assert client.get(f"/auth/reset/{token}").status_code == 200
    resp = client.post(f"/auth/reset/{token}", data={"password": "NewPass123", "confirm": "NewPass123"})
    assert resp.status_code == 302
    assert world["student"].check_password("NewPass123")
    # single use: the token stops working once the password changed
    assert client.get(f"/auth/reset/{token}").status_code == 302
    assert client.get("/auth/reset/garbage").status_code == 302


def test_role_based_access(client, world):
    login(client, "student@example.com")
    assert client.get("/admin/").status_code == 403
    assert client.get("/technician/jobs").status_code == 403
    client.post("/auth/logout")
    login(client, "plumber@example.com")
    assert client.get("/technician/jobs").status_code == 200
    assert client.get("/admin/users").status_code == 403
    assert client.get("/requests/new").status_code == 403
    client.post("/auth/logout")
    login(client, "admin@example.com")
    for url in ("/admin/", "/admin/requests", "/admin/reports", "/admin/users", "/admin/residences",
                "/admin/categories", "/admin/announcements", "/admin/audit", "/admin/users/new"):
        assert client.get(url).status_code == 200, url


def test_anonymous_redirected_to_login(client, world):
    resp = client.get("/admin/")
    assert resp.status_code == 302 and "/auth/login" in resp.headers["Location"]


def test_rooms_endpoint_lists_rooms(client, world):
    data = client.get(f"/auth/rooms/{world['res'].id}").get_json()
    assert [r["label"] for r in data] == ["Room 101 (Block A)", "Room 102 (Block A)", "Room 103 (Block A)"]
