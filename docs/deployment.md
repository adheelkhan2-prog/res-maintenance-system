# Deployment

ResFix runs on any host that runs Python 3.10+ (WSGI entry point `wsgi:app`).

## Render (recommended, free tier)

1. Push this repository to GitHub.
2. On [render.com](https://render.com): **New → Blueprint**, pick the repository. `render.yaml` creates a free
   PostgreSQL database and the web service, generates `SECRET_KEY`, and seeds the demo data on first start.
3. Open the URL Render gives you and sign in with a demo account (see the README).
4. Optional, for email notifications: add `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD` and `MAIL_DEFAULT_SENDER`
   in the service's *Environment* tab (for Gmail use an app password).
5. For a real deployment set `SEED_DEMO_DATA` to `false`, then create the first administrator in the Render shell:
   `flask --app wsgi create-admin`.

Notes:
- Photos are stored in the database, so they survive restarts even though Render's free web service has no disk.
- Render's free web service sleeps after 15 minutes without visitors (the first page then takes about a minute),
  and the free PostgreSQL database expires after 30 days. The GitHub Pages demo is the always-on link.
- Resolved requests the resident never confirms are closed automatically (checked at most once an hour while the
  site is in use), so no cron job is needed on Render.
- Without email settings, residents still get in-app notifications, and "Forgot password" tells them to ask the
  residence office: an administrator can set a temporary password from the user's page.

## PythonAnywhere

```bash
git clone https://github.com/<you>/<repo>.git
cd <repo>
python3.10 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # set SECRET_KEY, SESSION_COOKIE_SECURE=true
flask --app wsgi seed   # demo data, or: flask --app wsgi create-admin
```

In the **Web** tab: create a manual-configuration app, set the virtualenv to `~/<repo>/venv`, and in the WSGI file:

```python
import sys
sys.path.insert(0, "/home/<you>/<repo>")
from wsgi import app as application
```

Map `/static/` to `/home/<you>/<repo>/resfix/static`. Add a daily scheduled task
`cd ~/<repo> && venv/bin/flask --app wsgi housekeeping` to auto-close confirmed-stale requests.

## Environment variables

| Name | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | signs sessions and tokens (**required in production**) | dev value |
| `DATABASE_URL` | PostgreSQL / MySQL URL | SQLite file in `instance/` |
| `FLASK_ENV_NAME` | `development`, `production` | development (production on Render/PythonAnywhere) |
| `SESSION_COOKIE_SECURE` | send cookies over HTTPS only | true in production |
| `SEED_DEMO_DATA` | load demo data on first start | false |
| `UPLOAD_FOLDER` | older photos saved as files (new photos are kept in the database) | `instance/uploads` |
| `APP_BASE_URL` | public site address, for links in emails sent by `flask housekeeping` | empty |
| `MAIL_*` | SMTP settings for email notifications | emails go to the log |

## Scheduled job

`flask --app wsgi housekeeping` closes resolved requests the resident did not confirm within 7 days. Run it daily
(cron, a Render cron job or a PythonAnywhere scheduled task). Admins can also run it from the dashboard.
