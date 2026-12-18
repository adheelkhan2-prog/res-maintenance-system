"""REST API: methods, status codes, auth (session + token), validation and permissions."""
import hashlib

from resfix.extensions import db
from resfix.models import MaintenanceRequest


def token_for(user):
    token = f"token-{user.id}"
    user.api_token_hash = hashlib.sha256(token.encode()).hexdigest()
    db.session.commit()
    return {"Authorization": f"Bearer {token}"}


def create(client, headers, world, **kw):
    body = {"title": "Light flickers", "description": "The ceiling light flickers all evening.",
            "category_id": world["electrical"].id, "priority": "high"}
    body.update(kw)
    return client.post("/api/v1/requests", json=body, headers=headers)


def test_requires_authentication(client, world):
    assert client.get("/api/v1/requests").status_code == 401
    assert client.get("/api/v1/requests", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/v1/").status_code == 200  # the index is public


def test_crud_with_token(client, world):
    h = token_for(world["student"])
    resp = create(client, h, world)
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["status"] == "submitted" and resp.headers["Location"].endswith(f"/requests/{data['id']}")

    assert client.get("/api/v1/requests", headers=h).get_json()["total"] == 1
    assert client.get(f"/api/v1/requests/{data['id']}", headers=h).get_json()["title"] == "Light flickers"

    resp = client.put(f"/api/v1/requests/{data['id']}", json={"title": "Light flickers badly"}, headers=h)
    assert resp.status_code == 200 and resp.get_json()["title"] == "Light flickers badly"
    assert client.put(f"/api/v1/requests/{data['id']}", json={"status": "closed"}, headers=h).status_code == 422

    assert client.post(f"/api/v1/requests/{data['id']}/comments", json={"body": "Any news?"},
                       headers=h).status_code == 201
    assert len(client.get(f"/api/v1/requests/{data['id']}/comments", headers=h).get_json()) == 1

    resp = client.delete(f"/api/v1/requests/{data['id']}", headers=h)
    assert resp.status_code == 200 and resp.get_json()["status"] == "cancelled"


def test_validation_returns_422_with_details(client, world):
    h = token_for(world["student"])
    resp = create(client, h, world, title="x", priority="asap", category_id=999)
    assert resp.status_code == 422
    assert set(resp.get_json()["details"]) == {"title", "priority", "category_id"}
    assert client.post("/api/v1/requests", data="not json", headers=h).status_code == 400


def test_permissions(client, world):
    student_h = token_for(world["student"])
    rid = create(client, student_h, world).get_json()["id"]
    other_h = token_for(world["other"])
    assert client.get(f"/api/v1/requests/{rid}", headers=other_h).status_code == 404
    tech_h = token_for(world["sparky"])
    assert create(client, tech_h, world).status_code == 403
    assert client.get("/api/v1/stats", headers=student_h).status_code == 403

    admin_h = token_for(world["admin"])
    resp = client.put(f"/api/v1/requests/{rid}", json={"assigned_to_id": world["sparky"].id, "priority": "emergency"},
                      headers=admin_h)
    assert resp.status_code == 200 and resp.get_json()["assigned_to"] == world["sparky"].full_name
    # the technician can now see and progress it, but not close it
    assert client.put(f"/api/v1/requests/{rid}", json={"status": "in_progress"}, headers=tech_h).status_code == 200
    assert client.put(f"/api/v1/requests/{rid}", json={"status": "closed"}, headers=tech_h).status_code == 403
    assert client.put(f"/api/v1/requests/{rid}", json={"status": "submitted"}, headers=tech_h).status_code == 403
    # an invalid transition is a conflict
    assert client.put(f"/api/v1/requests/{rid}", json={"status": "closed"}, headers=admin_h).status_code == 409
    # admins may only delete cancelled requests
    assert client.delete(f"/api/v1/requests/{rid}", headers=admin_h).status_code == 409
    stats = client.get("/api/v1/stats", headers=admin_h).get_json()
    assert stats["summary"]["total"] == 1


def test_admin_deletes_cancelled_request(client, world):
    sh = token_for(world["student"])
    rid = create(client, sh, world).get_json()["id"]
    client.delete(f"/api/v1/requests/{rid}", headers=sh)
    assert client.delete(f"/api/v1/requests/{rid}", headers=token_for(world["admin"])).status_code == 204
    assert db.session.get(MaintenanceRequest, rid) is None


def test_session_auth_needs_csrf_header(app, world):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    login_page = client.get("/auth/login").data.decode()
    import re
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', login_page).group(1)
    client.post("/auth/login", data={"email": "student@example.com", "password": "Password123",
                                     "csrf_token": token})
    assert client.get("/api/v1/me").get_json()["email"] == "student@example.com"
    # Signing in starts a new session, so pages carry a new token (in the csrf-token meta tag).
    # The test fixture keeps one app context open, so drop the token Flask-WTF cached on `g`.
    from flask import g
    g.pop("csrf_token", None)
    token = re.search(r'name="csrf-token" content="([^"]+)"', client.get("/dashboard").data.decode()).group(1)
    assert client.post("/api/v1/notifications/read").status_code == 400
    assert client.post("/api/v1/notifications/read", headers={"X-CSRFToken": token}).status_code == 200


def test_reference_data(client, world):
    h = token_for(world["student"])
    assert [c["name"] for c in client.get("/api/v1/categories", headers=h).get_json()] == ["Electrical", "Plumbing"]
    assert client.get("/api/v1/residences", headers=h).get_json()[0]["rooms"] == 3
    assert len(client.get(f"/api/v1/residences/{world['res'].id}/rooms", headers=h).get_json()) == 3
    assert client.get("/api/v1/residences/999/rooms", headers=h).status_code == 404
    assert client.get("/api/v1/nothing-here", headers=h).status_code == 404
