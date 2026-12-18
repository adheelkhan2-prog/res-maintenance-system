"""Build the read-only online demo (GitHub Pages).

Seeds a throw-away database with the demo data, signs in as a student, a technician and an administrator, saves every
page each of them can reach as static HTML and rewrites the links so the pages work without a server. Forms are shown
but not sent: the demo explains that and points to the full app.

    python scripts/build_demo.py [output_dir]      # default: _site
"""
import html as htmllib
import json
import re
import shutil
import sys
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from resfix import create_app  # noqa: E402
from resfix.extensions import db  # noqa: E402
from resfix.models import Notification, User  # noqa: E402
from resfix.seed import DEMO_PASSWORD, seed  # noqa: E402

APP = None
ROLES = [
    ("student", "student@resfix.local", "Student", "Lindiwe, Ritson House"),
    ("technician", "sipho.tech@resfix.local", "Technician", "Sipho, doors, locks and windows"),
    ("admin", "admin@resfix.local", "Administrator", "Nadia, residence office"),
]
SKIP = re.compile(r"logout|export|\.csv|/print|/photos/|/open$|^/api/|[?&](page|sort)=|^/auth/")
MAX_PAGES = 150
ATTR = re.compile(r'((?:href|src|action|data-[a-z-]+)=")(/[^"]*)(")')
AUTH_LINKS = ("/auth/login", "/auth/register", "/auth/forgot")


def slug(url):
    parts = urlsplit(url)
    name = parts.path.strip("/").replace("/", "-") or "index"
    if parts.query:
        name += "--" + re.sub(r"[^A-Za-z0-9]+", "-", parts.query).strip("-")
    return name + ".html"


def links(html):
    return [htmllib.unescape(m.group(2)) for m in ATTR.finditer(html) if m.group(1) == 'href="']


def crawl(client, start, extra=()):
    """Breadth-first crawl of every GET page reachable from start. Returns {url: html} and redirect aliases."""
    pages, aliases, queue, seen = {}, {}, deque([start, *extra]), set()
    while queue and len(pages) < MAX_PAGES:
        url = queue.popleft().split("#")[0]
        if url in seen or SKIP.search(url) and url != start:
            continue
        seen.add(url)
        resp = client.get(url)
        hops = 0
        while resp.status_code in (301, 302, 303) and hops < 3:
            target = urlsplit(resp.headers["Location"])
            target_url = target.path + (f"?{target.query}" if target.query else "")
            aliases[url] = target_url
            url = target_url
            seen.add(url)
            resp = client.get(url)
            hops += 1
        if resp.status_code != 200 or "text/html" not in resp.content_type or url in pages:
            continue
        html = resp.get_data(as_text=True)
        pages[url] = html
        for link in links(html):
            if link.startswith("/") and not link.startswith("/static/") and link.split("#")[0] not in seen:
                queue.append(link)
    return pages, aliases


def rewrite(html, pages, aliases, prefix, role_label=None):
    def target(url):
        url = htmllib.unescape(url)
        path, _, fragment = url.partition("#")
        frag = f"#{fragment}" if fragment else ""
        if path.startswith("/static/"):
            return prefix + path[1:]
        if path == "/auth/logout":
            return prefix + "index.html"
        if path.startswith(AUTH_LINKS):
            return prefix + "index.html#demo-roles"
        if path.startswith("/api/v1/notifications/read"):
            return "#"
        if path.startswith("/api/v1/notifications"):
            return "notifications.json"
        note = re.fullmatch(r"/notifications/(\d+)/open", path)
        if note:
            with APP.app_context():
                link = db.session.get(Notification, int(note.group(1)))
                path = (link.link if link and link.link else "/notifications").split("#")[0]
        path = aliases.get(path, path)
        if path in pages:
            return slug(path) + frag
        if path == "" and frag:
            return frag
        return prefix + "unavailable.html"

    html = ATTR.sub(lambda m: m.group(1) + target(m.group(2)) + m.group(3), html)
    # sign-in messages ("Welcome back") belong to the moment of crawling, not to the page
    html = re.sub(r'\s*<div class="flash-stack">.*?</div>\s*</div>\n', "\n", html, count=1, flags=re.S)
    html = html.replace("</head>", f'  <link rel="stylesheet" href="{prefix}static/css/demo.css">\n</head>', 1)
    html = html.replace("</body>", f'<script src="{prefix}static/js/demo.js"></script>\n</body>', 1)
    banner = demo_banner(prefix, role_label)
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + banner, html, count=1)


def demo_banner(prefix, role_label):
    switch = " ".join(
        f'<a class="demo-chip" href="{prefix}{key}/index.html">{label}</a>' for key, _, label, _ in ROLES)
    if role_label:
        who = f"Online demo: you are viewing ResFix as <strong>{role_label}</strong>."
    else:
        who = "Online demo with example data. Pick a role to look around:"
    return (f'\n<div class="demo-banner" id="demo-roles"><div class="container-xl">'
            f'<span>{who}</span><span class="demo-switch">{switch}'
            f'<a class="demo-chip demo-chip-plain" href="{prefix}index.html">Home</a></span></div></div>\n')


def write_role_index(out, key, first_url, pages):
    """<role>/index.html forwards to the role's home page."""
    target = slug(first_url)
    (out / key / "index.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={target}">'
        f'<title>ResFix demo</title><a href="{target}">Open the demo</a>')


def unavailable_page(out):
    template = (out / "help.html").read_text()
    body = ('<div class="row justify-content-center"><div class="col-lg-7 text-center py-5">'
            '<div class="demo-unavailable-icon"><i class="bi bi-cloud-slash"></i></div>'
            '<h1 class="h3 mt-3">Not part of the online demo</h1>'
            '<p class="text-body-secondary">This page needs the live server, for example exports, printing, the API '
            'or saving changes. Run ResFix yourself to try it: the README explains how in a few commands.</p>'
            '<p><a class="btn btn-primary" href="index.html#demo-roles">Back to the demo</a></p>'
            '</div></div>')
    page = re.sub(r'(<main id="main"[^>]*>).*?(</main>)', lambda m: m.group(1) + body + m.group(2), template,
                  count=1, flags=re.S)
    page = re.sub(r"<title>.*?</title>", "<title>Not in the demo · ResFix</title>", page, count=1)
    (out / "unavailable.html").write_text(page)


def build(out):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(ROOT / "resfix" / "static", out / "static")
    (out / ".nojekyll").write_text("")

    global APP
    app = APP = create_app("testing", {"SQLALCHEMY_DATABASE_URI": "sqlite://", "SEED_DEMO_DATA": False})
    with app.app_context():
        db.create_all()
        seed()
        db.session.commit()

    # Each request gets its own app context: one long-lived context would keep the first signed-in user in `g`.
    anon = app.test_client()
    pages, aliases = crawl(anon, "/")
    for extra in ("/help", "/privacy"):
        more, more_aliases = crawl(anon, extra)
        pages.update(more)
        aliases.update(more_aliases)
    pages = {u: h for u, h in pages.items() if u in ("/", "/help", "/privacy")}
    for url, html in pages.items():
        (out / slug(url)).write_text(rewrite(html, pages, aliases, ""))
    total = len(pages)

    for key, email, label, who in ROLES:
        client = app.test_client()
        resp = client.post("/auth/login", data={"email": email, "password": DEMO_PASSWORD})
        assert resp.status_code == 302, f"demo login failed for {email}"
        home = urlsplit(resp.headers["Location"]).path or "/"
        with app.app_context():
            user_id = User.query.filter_by(email=email).one().id
            note_links = [n.link for n in Notification.query.filter_by(user_id=user_id) if n.link]
        role_pages, role_aliases = crawl(client, home, note_links)
        (out / key).mkdir()
        feed = client.get("/api/v1/notifications").get_json()
        for item in feed["items"]:
            item["url"] = rewrite(f'<a href="{item["url"]}">', role_pages, role_aliases, "../") \
                .split('href="')[1].split('"')[0]
        (out / key / "notifications.json").write_text(json.dumps(feed))
        for url, html in role_pages.items():
            (out / key / slug(url)).write_text(rewrite(html, role_pages, role_aliases, "../", f"{label} ({who})"))
        write_role_index(out, key, home if home in role_pages else role_aliases.get(home, home), role_pages)
        total += len(role_pages)
        print(f"{label}: {len(role_pages)} pages")

    unavailable_page(out)
    print(f"Demo written to {out} ({total} pages)")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
