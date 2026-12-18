# Security and POPIA compliance

## Security controls

| Threat | Control | Where |
|---|---|---|
| Stolen passwords | bcrypt hashes (salted, slow); strength rules checked in the browser and on the server | `models.User.set_password`, `validators.py` |
| Password guessing | account locked for 15 minutes after 5 wrong passwords; same message for unknown email and wrong password | `auth/routes.py` |
| Session hijacking / fixation | new session on sign-in, `HttpOnly` + `SameSite=Lax` cookies (`Secure` in production), Flask-Login "strong" protection, 8-hour lifetime | `config.py`, `auth/routes.py` |
| Cross-site request forgery | CSRF token on every form (Flask-WTF); API needs `X-CSRFToken` for session callers; sign-out is POST only | `extensions.py`, `api/routes.py` |
| SQL injection | SQLAlchemy ORM with bound parameters only; no SQL built from strings | everywhere |
| Cross-site scripting | Jinja2 auto-escaping; JavaScript writes text with `textContent`; strict Content-Security-Policy (`script-src 'self'`, no inline scripts or styles) | templates, `app.js`, `__init__.py` |
| Clickjacking | `X-Frame-Options: DENY`, `frame-ancestors 'none'` | `__init__.py` |
| Malicious uploads | extension allow-list **and** file signature check; random file names; 5 MB limit; stored outside `static/` and served only to people allowed to see the request | `services/uploads.py` |
| Spreadsheet formula injection | cells starting with `= + - @` are prefixed in CSV exports | `services/reports.py` |
| Open redirects | `?next=` only accepts local paths | `auth/routes.py` |
| Broken access control | role checks on every view (`roles_required`), per-request checks (`can_view_request`), API returns 404 for requests you may not see | `decorators.py` |
| Account enumeration | password-reset page answers the same whether or not the email exists | `auth/routes.py` |
| Reset link abuse | signed, 1-hour, single-use tokens (invalid once the password changes) | `auth/routes.py` |
| Accountability | audit log of sign-ins, changes and exports with user, time and IP | `services/audit.py` |
| Other headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, HSTS over HTTPS, `Cache-Control: no-store` on pages | `__init__.py` |

Secrets (secret key, database URL, SMTP password) come from environment variables and are never committed;
production refuses to start with the default secret key.

## POPIA (Protection of Personal Information Act 4 of 2013)

| POPIA condition | How ResFix meets it |
|---|---|
| Accountability | Audit log; named administrators; privacy notice |
| Processing limitation (consent, minimality) | Explicit consent checkbox at registration (date stored); only the details needed to fix faults are collected; phone number optional |
| Purpose specification | Privacy notice states the single purpose: handling maintenance requests |
| Further processing limitation | No marketing, no sharing outside residence management and maintenance staff |
| Information quality | Residents can correct their details and room at any time |
| Openness | Privacy notice linked from every page footer and the registration form |
| Security safeguards | See the table above |
| Data subject participation | *Download my data* (JSON export) and *Delete my account* on the profile page; admins can action removal requests |

Deleting an account removes the person's name, email, student number, phone and room and deactivates the account;
the anonymous maintenance records remain because the residence must keep a repair history for its buildings.
