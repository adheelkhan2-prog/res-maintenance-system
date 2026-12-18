"""Browser (end-to-end) test: the whole journey in a real Chromium, through the real UI.

Runs the app on a local port with a fresh seeded database, then drives it with Playwright:
register -> report a fault with a photo -> admin assigns -> technician resolves -> resident rates.
It also checks that no page logs a JavaScript or Content-Security-Policy error.

Skipped automatically when Playwright or its browser isn't installed:
    pip install pytest-playwright && playwright install chromium
"""
import os
import threading

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import Error as PlaywrightError  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

from tests.conftest import PNG  # noqa: E402

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def live_server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    from resfix import create_app
    from resfix.extensions import db
    from resfix.seed import seed

    app = create_app("testing", {"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp / 'e2e.db'}",
                                 "UPLOAD_FOLDER": str(tmp / "uploads"), "WTF_CSRF_ENABLED": True,
                                 "BCRYPT_LOG_ROUNDS": 12, "TESTING": False})
    with app.app_context():
        seed()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", tmp
    server.shutdown()
    with app.app_context():
        db.engine.dispose()


@pytest.fixture(scope="module")
def chromium_browser():
    with sync_playwright() as p:
        try:
            exe = os.environ.get("CHROMIUM_PATH") or None
            b = p.chromium.launch(executable_path=exe)
        except PlaywrightError as exc:
            pytest.skip(f"Chromium not available: {exc}")
        yield b
        b.close()


def new_page(browser, errors):
    page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    return page


def sign_in(page, base, email, password="Password123"):
    page.goto(base + "/auth/login")
    page.fill("#email", email)
    page.fill("#password", password)
    page.click("form button[type=submit]")
    page.wait_for_load_state()


def sign_out(page):
    page.click("button[aria-label='Account menu']")
    page.click("text=Sign out")


def test_full_journey(live_server, chromium_browser):
    base, tmp = live_server
    errors = []
    page = new_page(chromium_browser, errors)

    # 1. a new resident registers (the room list is filled in by JavaScript)
    page.goto(base + "/auth/register")
    page.fill("#first_name", "Amahle")
    page.fill("#last_name", "Cele")
    page.fill("#student_number", "22334455")
    page.fill("#email", "amahle@example.com")
    page.select_option("#residence_id", label="Berea Heights (Steve Biko Campus)")
    expect(page.locator("#room_id option")).not_to_have_count(1)
    page.select_option("#room_id", index=3)
    page.fill("#password", "weak")
    page.fill("#confirm", "weak")
    page.check("#consent")
    page.click("form button[type=submit]")
    # client-side validation stops a weak password before it reaches the server
    expect(page.locator(".js-feedback").first).to_be_visible()
    assert page.url.endswith("/auth/register")
    page.fill("#password", "Strong1Pass")
    page.fill("#confirm", "Strong1Pass")
    page.click("form button[type=submit]")
    expect(page.locator("h1")).to_contain_text("Sawubona, Amahle")

    # 2. report a fault with a photo
    photo = tmp / "drain.png"
    photo.write_bytes(PNG)
    page.click("text=Report a fault >> nth=0")
    page.click("label[for^='cat-']:has-text('Plumbing')")
    page.fill("#title", "Basin drain blocked")
    page.fill("#description", "The basin drain is completely blocked and smells.")
    page.click("label:has-text('High')")
    page.set_input_files("#photos", str(photo))
    expect(page.locator("#photo-previews img")).to_have_count(1)
    page.click("button:has-text('Submit request')")
    expect(page.locator(".alert-success")).to_contain_text("submitted")
    reference = page.locator("h1").inner_text()
    assert "Basin drain blocked" in reference
    detail_url = page.url
    expect(page.locator(".photo img")).to_have_count(1)
    sign_out(page)

    # 3. admin assigns the suggested technician from the request page
    sign_in(page, base, "admin@resfix.local")
    expect(page.locator("#chart-trend")).to_be_visible()
    page.goto(detail_url)
    page.click("form[action$='/assign'] button[type=submit]")
    expect(page.locator(".alert-success")).to_contain_text("Assigned to")
    assignee = page.locator(".alert-success").inner_text().split("Assigned to ")[1].rstrip(". \n×")
    sign_out(page)

    # 4. that technician sees the job, starts it and resolves it
    tech_email = {"Thabo Mokoena": "thabo.tech@resfix.local", "Pieter van Wyk": "pieter.tech@resfix.local"}[
        assignee.strip()]
    sign_in(page, base, tech_email)
    page.goto(detail_url)
    page.select_option("#status", "in_progress")
    page.fill("#note", "On my way")
    page.click("form[action$='/status'] button[type=submit]")
    expect(page.locator(".alert-success")).to_contain_text("in progress")
    page.fill("#minutes", "40")
    page.fill("#parts_used", "Drain cleaner")
    page.click("button:has-text('Log work')")
    page.select_option("#status", "resolved")
    page.fill("#note", "Cleared the trap")
    page.click("form[action$='/status'] button[type=submit]")
    expect(page.locator(".alert-success")).to_contain_text("resolved")
    sign_out(page)

    # 5. the resident gets notified, confirms and rates
    sign_in(page, base, "amahle@example.com", "Strong1Pass")
    page.click("#notif-button")
    expect(page.locator("#notif-list .notif-item").first).to_be_visible()
    page.click("#notif-read-all")  # a fetch() POST protected by the X-CSRFToken header
    expect(page.locator("#notif-count")).to_be_hidden()
    page.goto(detail_url)
    page.click(".star-rating label[title='5 stars']")
    page.fill("#comment", "Fixed the same day!")
    page.click("button:has-text('Confirm fixed')")
    expect(page.locator(".alert-success")).to_contain_text("closed")
    expect(page.locator(".status-badge").first).to_have_text("Closed")

    # 6. dark mode toggles and sticks
    page.click("#theme-toggle")
    assert page.evaluate("document.documentElement.dataset.bsTheme") == "dark"
    page.reload()
    assert page.evaluate("document.documentElement.dataset.bsTheme") == "dark"

    assert errors == [], errors
