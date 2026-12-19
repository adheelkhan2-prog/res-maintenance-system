"""Functional tests: the whole journey through the web pages, for every role."""
import os

from resfix.extensions import db
from resfix.models import Attachment, Feedback, MaintenanceRequest, Notification, Status, WorkLog

from .conftest import PNG, login, photo_file, submit_request


def test_student_submits_request_with_photo(client, world, app):
    login(client, "student@example.com")
    resp = submit_request(client, world["plumbing"], photos=[photo_file()])
    assert resp.status_code == 302
    req = MaintenanceRequest.query.one()
    assert req.room == world["rooms"][0] and req.requester == world["student"]
    assert req.permission_to_enter and req.availability == "After 14:00"
    att = Attachment.query.one()
    assert att.mime_type == "image/png" and att.stored_name != "leak.png"
    # kept in the database, so it survives restarts on hosts without a persistent disk
    assert att.data == PNG and not os.listdir(app.config["UPLOAD_FOLDER"])
    page = client.get(resp.headers["Location"])
    assert b"Shower drain blocked" in page.data and req.reference.encode() in page.data
    photo = client.get(f"/requests/photos/{att.id}")
    assert photo.status_code == 200 and photo.mimetype == "image/png" and photo.data == PNG


def test_validation_errors_keep_the_form(client, world):
    login(client, "student@example.com")
    assert submit_request(client, world["plumbing"], title="abc").status_code == 400
    assert submit_request(client, world["plumbing"], location_type="common", location_detail="").status_code == 400
    assert MaintenanceRequest.query.count() == 0


def test_fake_image_rejected(client, world):
    login(client, "student@example.com")
    resp = submit_request(client, world["plumbing"], photos=[photo_file("evil.png", b"<script>alert(1)</script>")])
    assert resp.status_code == 400 and b"not a valid image" in resp.data
    assert MaintenanceRequest.query.count() == 0
    resp = submit_request(client, world["plumbing"], photos=[photo_file("run.exe")])
    assert resp.status_code == 400


def test_duplicate_warning_then_confirm(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    resp = submit_request(client, world["plumbing"])
    assert b"already an open request" in resp.data
    assert MaintenanceRequest.query.count() == 1
    submit_request(client, world["plumbing"], confirm_duplicate="y")
    assert MaintenanceRequest.query.count() == 2


def test_shared_area_request(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"], location_type="common", location_detail="2nd floor kitchen")
    req = MaintenanceRequest.query.one()
    assert req.room is None and req.location_detail == "2nd floor kitchen"


def test_emergency_is_assigned_automatically(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"], priority="emergency")
    req = MaintenanceRequest.query.one()
    assert req.status == Status.ASSIGNED and req.assignee == world["plumber"]


def test_residents_only_see_their_own_requests(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    req = MaintenanceRequest.query.one()
    att_id = None
    client.post("/auth/logout")
    login(client, "other@example.com")
    assert client.get(f"/requests/{req.id}").status_code == 403
    assert b"Shower drain" not in client.get("/requests/").data
    client.post("/auth/logout")
    login(client, "plumber@example.com")  # not assigned to this job yet
    assert client.get(f"/requests/{req.id}").status_code == 403
    assert att_id is None


def test_end_to_end_lifecycle(client, world):
    # resident reports
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    req = MaintenanceRequest.query.one()
    client.post("/auth/logout")

    # admin assigns
    login(client, "admin@example.com")
    detail = client.get(f"/requests/{req.id}")
    assert b"Suggested" in detail.data and b"Thabo" in detail.data
    client.post(f"/requests/{req.id}/assign", data={"technician_id": world["plumber"].id, "note": "Bring a snake"})
    assert req.status == Status.ASSIGNED and req.assignee == world["plumber"]
    client.post(f"/requests/{req.id}/comment", data={"body": "Resident has asked twice", "is_internal": "y"})
    client.post("/auth/logout")

    # technician works on it
    login(client, "plumber@example.com")
    assert b"Shower drain blocked" in client.get("/technician/jobs").data
    client.post(f"/requests/{req.id}/status", data={"status": "in_progress", "note": "On my way"})
    client.post(f"/requests/{req.id}/worklog", data={"minutes": 45, "parts_used": "Drain snake", "cost": "0",
                                                     "note": "Cleared"})
    assert WorkLog.query.one().minutes == 45
    # technicians can't close or cancel
    assert client.post(f"/requests/{req.id}/status", data={"status": "closed"}).status_code == 403
    client.post(f"/requests/{req.id}/status", data={"status": "resolved", "note": "Drain cleared"})
    assert req.status == Status.RESOLVED
    client.post("/auth/logout")

    # resident sees updates (not the internal note), confirms and rates
    login(client, "student@example.com")
    page = client.get(f"/requests/{req.id}")
    assert b"Is it fixed?" in page.data
    assert b"Resident has asked twice" not in page.data
    assert Notification.query.filter_by(user_id=world["student"].id).count() >= 4
    client.post(f"/requests/{req.id}/confirm", data={"rating": 5, "comment": "Thanks!"})
    assert req.status == Status.CLOSED and Feedback.query.one().rating == 5


def test_resident_reopens_and_cancels(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    req = MaintenanceRequest.query.one()
    req.status, req.assignee = Status.RESOLVED, world["plumber"]
    db.session.commit()
    client.post(f"/requests/{req.id}/reopen", data={"reason": "Still blocked"})
    assert req.status == Status.ASSIGNED and req.reopen_count == 1

    submit_request(client, world["electrical"], title="Light broken in room")
    second = MaintenanceRequest.query.filter_by(category_id=world["electrical"].id).one()
    client.post(f"/requests/{second.id}/cancel", data={"reason": "Fixed itself"})
    assert second.status == Status.CANCELLED


def test_cannot_cancel_after_work_started(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    req = MaintenanceRequest.query.one()
    req.status, req.assignee = Status.IN_PROGRESS, world["plumber"]
    db.session.commit()
    client.post(f"/requests/{req.id}/cancel", data={})
    assert req.status == Status.IN_PROGRESS


def test_admin_changes_priority_and_due_date(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"], priority="low")
    req = MaintenanceRequest.query.one()
    old_due = req.due_at
    client.post("/auth/logout")
    login(client, "admin@example.com")
    client.post(f"/requests/{req.id}/priority", data={"priority": "high"})
    assert req.priority == "high" and req.due_at < old_due


def test_filters_search_and_csv_export(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    submit_request(client, world["electrical"], title="=HYPERLINK(evil)", description="Formula injection attempt here")
    client.post("/auth/logout")
    login(client, "admin@example.com")
    assert b"Shower drain" in client.get("/admin/requests?q=shower").data
    assert b"Shower drain" not in client.get(f"/admin/requests?category={world['electrical'].id}").data
    assert client.get("/admin/requests?status=overdue&sort=priority").status_code == 200
    csv = client.get("/admin/requests/export.csv")
    assert csv.mimetype == "text/csv"
    text = csv.data.decode()
    assert text.splitlines()[0].startswith("Reference,Title")
    assert "'=HYPERLINK(evil)" in text  # neutralised for Excel


def test_bulk_assign(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    submit_request(client, world["electrical"], title="Plug sparks next to desk")
    client.post("/auth/logout")
    login(client, "admin@example.com")
    ids = [r.id for r in MaintenanceRequest.query.all()]
    client.post("/admin/requests/bulk-assign", data={"request_ids": ids})
    assignees = {r.category.name: r.assignee.full_name for r in MaintenanceRequest.query.all()}
    assert assignees == {"Plumbing": world["plumber"].full_name, "Electrical": world["sparky"].full_name}


def test_xss_is_escaped(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"], description="<script>alert('x')</script> tap is broken")
    req = MaintenanceRequest.query.one()
    page = client.get(f"/requests/{req.id}").data
    assert b"<script>alert" not in page and b"&lt;script&gt;" in page


def test_dashboard_and_notifications(client, world):
    login(client, "student@example.com")
    submit_request(client, world["plumbing"])
    assert b"Recent activity" in client.get("/dashboard").data
    assert b"We received your request" in client.get("/notifications").data
    client.post("/notifications/read-all")
    assert Notification.query.filter_by(user_id=world["student"].id, is_read=False).count() == 0
