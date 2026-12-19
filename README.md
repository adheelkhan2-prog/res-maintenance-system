# ResFix: Res/Room Maintenance Request System

A web app for university residences: students report faults in their room or residence, the residence office
assigns them to technicians, and everyone can follow each repair from "submitted" to "closed". Every request
has a deadline set by its urgency, a full history and a record of who did what.

PBDV301 / PBDE401 Project 1 (Web-Based Application Project), Group 20 & 4.

**▶ [Try the live demo in your browser](https://adheelkhan2-prog.github.io/res-maintenance-system/)** (example data,
no sign-up: look around as a student, a technician or the residence office)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/adheelkhan2-prog/res-maintenance-system)

![Maintenance overview](docs/screenshots/admin-dashboard.png)

## The problem

Faults in residences are reported on paper, by word of mouth or in WhatsApp groups. Reports get lost, nobody
knows who is handling them, urgent faults wait as long as cosmetic ones, and the residence office has no
record of what was fixed or how long it took. ResFix replaces that with one place to report, track and manage
every repair.

## What it does

**Residents (students)**
- Report a fault in under a minute: pick a category, describe it, choose how urgent it is and add up to three photos.
- Room and residence are filled in from the profile; faults in shared areas (bathrooms, kitchens, laundry) are supported.
- Warned when the same fault is already open in their room, so duplicates are not logged.
- Follow progress on a timeline, message the technician, confirm the fix and rate it, or re-open it if it is not fixed.
- In-app and email notifications on every change.
- Made for South African residences: load-shedding and municipal water notices, SAPS / ambulance emergency numbers,
  SA phone numbers and student numbers, rand amounts and times in SAST.

**Technicians**
- A job queue sorted by deadline, with overdue jobs flagged.
- Set jobs to in progress, on hold (with a reason) or resolved; log time and parts used; print a job card.
- Internal notes that residents do not see.

**Administrators (residence office)**
- A dashboard of open, unassigned and overdue requests; assign technicians with a suggested best match
  (right skills, fewest open jobs) or in bulk.
- Emergencies (flooding, sparks, broken locks) are assigned automatically.
- Reports: requests by status, category and residence, a 30-day trend, technician performance and repeat-fault hotspots.
- CSV export, announcements (for example a planned water shutdown), users, residences, rooms and categories,
  an audit log and housekeeping (auto-close of resolved requests nobody confirmed within 7 days).
- Set a temporary password for a resident who is locked out; when a technician is deactivated their open jobs
  go back to the queue so nothing is forgotten.

**For everyone**
- Responsive (phone first), accessible, light and dark themes, printable pages.
- A REST API (`/api/v1`) with token authentication for integrations. See [docs/API.md](docs/API.md).

Deadlines by urgency: emergency 4 hours, high 24 hours, medium 3 days, low 7 days.

## Screenshots

| Resident home | Report a fault |
| --- | --- |
| ![Resident home](docs/screenshots/resident-home.png) | ![Report a fault](docs/screenshots/report-fault.png) |

| Request detail | Technician jobs |
| --- | --- |
| ![Request detail](docs/screenshots/request-detail.png) | ![Technician jobs](docs/screenshots/technician-jobs.png) |

| Reports | Dark mode |
| --- | --- |
| ![Reports](docs/screenshots/admin-reports.png) | ![Dark mode](docs/screenshots/dark-mode.png) |

## Tech stack

- **Front end:** HTML5, CSS3, JavaScript, Bootstrap 5, Bootstrap Icons, Chart.js and the Schibsted Grotesk font (all served
  locally, no CDN).
- **Back end:** Python 3.12, Flask (application factory and blueprints), Flask-SQLAlchemy, Flask-Login,
  Flask-WTF, Flask-Bcrypt.
- **Database:** PostgreSQL in production, SQLite for development and tests. Normalised schema with primary
  keys, foreign keys and check constraints. See [docs/database.md](docs/database.md).
- **Testing:** pytest, pytest-cov, Playwright (browser tests), ruff (lint). Run on every push by GitHub Actions.
- **Hosting:** Render (blueprint in `render.yaml`) or PythonAnywhere.

## Security and POPIA

- Passwords hashed with bcrypt, with strength rules; accounts lock for 15 minutes after 5 failed logins.
- Role-based access on every page and API endpoint; residents only see their own requests.
- CSRF tokens on every form, parameterised queries through SQLAlchemy (no SQL injection), auto-escaped
  templates and a strict Content Security Policy (no XSS).
- Secure session cookies, security headers, single-use password reset links.
- Uploads checked by file content, renamed and served only to people allowed to see the request.
- POPIA: consent recorded at registration, a privacy notice, download-my-data (JSON) and delete-my-account
  (personal details anonymised, repair history kept for the residence).

More in [docs/security-popia.md](docs/security-popia.md).

## Run it locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env             # Windows: copy .env.example .env
flask --app wsgi seed            # creates the database and loads demo data
flask --app wsgi run --debug
```

Open http://127.0.0.1:5000.

### Demo accounts

All demo accounts use the password `Password123`.

| Role | Email |
| --- | --- |
| Administrator | `admin@resfix.local` |
| Technician | `sipho.tech@resfix.local` |
| Student | `student@resfix.local` |

Other commands: `flask --app wsgi create-admin`, `flask --app wsgi seed --reset`, `flask --app wsgi housekeeping`.

## Tests

```bash
ruff check .
pytest -m "not e2e" --cov=resfix     # unit, functional and API tests
playwright install chromium
pytest -m e2e                        # full journey in a real browser
```

Set `TEST_DATABASE_URL` to run the suite against PostgreSQL. See [docs/testing.md](docs/testing.md).

## Deploy

**Render:** click the Deploy to Render button above (or New → Blueprint → this repository). It creates a free
PostgreSQL database and the web service, generates a secret key and loads the demo data.

**PythonAnywhere:** step-by-step in [docs/deployment.md](docs/deployment.md).

**Online demo:** the **Online demo** workflow builds a read-only copy of the app with the demo data
(`scripts/build_demo.py`: it signs in as each role and saves every page) and publishes it to GitHub Pages on every
push to `main` and every Monday. Forms are shown but nothing is saved. Turn it on once under Settings → Pages →
Source: GitHub Actions.

## Project structure

```
resfix/
  __init__.py        app factory, security headers, error handlers
  config.py          development, testing and production settings
  models.py          database models and the request state machine
  services/          workflow, notifications, email, uploads, reports, audit
  auth/ main/        login, registration, password reset, dashboard, profile
  tickets/ tech/     reporting and tracking requests, technician jobs
  admin/ api/        administration and the REST API
  templates/ static/
tests/               pytest suite (unit, functional, API, security, browser)
docs/                proposal, architecture, database, API, security, testing, deployment, user guide
```

## Documentation

- [Project proposal](docs/proposal.md) ([PDF](docs/Project-Proposal.pdf))
- [Architecture](docs/architecture.md) and [database design](docs/database.md)
- [REST API](docs/API.md)
- [Security and POPIA](docs/security-popia.md)
- [Testing](docs/testing.md) and [deployment](docs/deployment.md)
- [Methodology (Crystal Yellow)](docs/methodology.md)
- [User guide](docs/user-guide.md)

## Licence

MIT. See `LICENSE`. Bootstrap, Bootstrap Icons and Chart.js are MIT licensed, and the Schibsted Grotesk font is
under the SIL Open Font License; their licences are in `resfix/static/vendor`.
