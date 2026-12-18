# Testing

```bash
pip install -r requirements-dev.txt
ruff check .                    # lint
pytest -m "not e2e" --cov       # unit + functional tests with coverage
playwright install chromium     # once
pytest -m e2e                   # browser end-to-end test
```

| File | Kind | What it covers |
|---|---|---|
| `tests/test_models.py` | unit | bcrypt hashing, password rules, SLA due dates, overdue logic, allowed status changes, database constraints |
| `tests/test_workflow.py` | unit | full life-cycle, invalid moves, re-opening, technician suggestion, duplicate detection, auto-close |
| `tests/test_auth.py` | functional | registration validation, sign-in/out, lockout, deactivated accounts, open-redirect protection, password reset, role-based access |
| `tests/test_requests.py` | functional | reporting with photos, fake-image rejection, duplicates, shared areas, emergency auto-assignment, privacy between residents, the whole journey across three roles, re-open/cancel, priority changes, search/filters, CSV export (formula injection), bulk assignment, XSS escaping |
| `tests/test_admin.py` | functional | staff accounts, last-admin protection, residences and room ranges, categories, announcements, audit log, reports, seed data |
| `tests/test_api.py` | API | auth (token and session + CSRF), every method and status code, validation errors, permissions per role |
| `tests/test_security_privacy.py` | security / POPIA | security headers, CSRF, cookie flags, data export, account deletion, profile and password changes, API tokens |
| `tests/e2e/test_browser.py` | end-to-end | real Chromium: register (client-side validation, dynamic room list) → report with photo → admin assigns → technician works and resolves → resident reads notifications and rates; dark mode; fails on any JavaScript/CSP console error |

The suite runs on SQLite and, in CI, on PostgreSQL 16 as well (`.github/workflows/postgres.yml`).
Line coverage is about 88 %.

## Manual test checklist (before a release)

- [ ] Register on a phone; the room list fills in after choosing a residence
- [ ] Report a fault with two photos; the reference number and deadline appear
- [ ] Emergency request goes straight to a technician
- [ ] Admin dashboard numbers match the filtered request list
- [ ] Technician puts a job on hold (reason required) and resolves it
- [ ] Resident gets the email (with SMTP configured) and the bell count updates
- [ ] Confirm + rate closes the request; re-open sends it back with a new deadline
- [ ] CSV export opens in Excel
- [ ] Download my data / delete my account
- [ ] Dark mode, keyboard-only navigation (Tab, Enter, Space) and screen reader labels
