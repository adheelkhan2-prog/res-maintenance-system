# System architecture

ResFix is a server-rendered Flask application with a small REST API. Pages are HTML (Jinja2 + Bootstrap 5);
JavaScript only adds conveniences (live notification bell, room picker, photo previews, charts, validation),
so every core task also works with JavaScript switched off.

```mermaid
flowchart LR
    subgraph Browser
        UI[HTML5 / CSS3 / Bootstrap 5<br/>app.js, Chart.js]
    end
    subgraph Flask["Flask application (resfix/)"]
        direction TB
        BP["Blueprints<br/>auth · main · tickets · tech · admin · api"]
        SV["Services<br/>workflow · notify · email · uploads · reports · audit"]
        MD["Models (SQLAlchemy ORM)"]
        BP --> SV --> MD
        BP --> MD
    end
    DB[(SQLite in development<br/>PostgreSQL in production)]
    FS[[Uploaded photos<br/>instance/uploads]]
    SMTP[[SMTP email service]]
    Client[Other apps / scripts]

    UI -- "HTTPS: pages + forms (CSRF token)" --> BP
    UI -- "fetch() JSON + X-CSRFToken" --> BP
    Client -- "REST /api/v1 + Bearer token" --> BP
    MD --> DB
    SV --> FS
    SV -- "status emails" --> SMTP
```

## Code layout (separation of concerns)

| Folder / file | Responsibility |
|---|---|
| `resfix/__init__.py` | Application factory: config, extensions, blueprints, security headers, error pages |
| `resfix/config.py` | Development / testing / production settings from environment variables |
| `resfix/models.py` | Database tables, relationships, constraints and derived values (overdue, SLA) |
| `resfix/services/` | Business rules: request life-cycle, notifications, email, uploads, reports, audit trail |
| `resfix/auth/` | Register, sign in/out, lockout, password reset |
| `resfix/main/` | Landing page, resident home, notifications, profile, POPIA data export / deletion |
| `resfix/tickets/` | Report, view, discuss, update, assign, rate maintenance requests |
| `resfix/tech/` | Technician job queue |
| `resfix/admin/` | Dashboard, all requests, people, residences/rooms, categories, announcements, reports, audit log |
| `resfix/api/` | REST API (JSON) |
| `resfix/templates/` | Jinja2 templates, one folder per blueprint, shared macros in `_macros.html` |
| `resfix/static/` | CSS, JavaScript and vendored Bootstrap, Bootstrap Icons and Chart.js (no CDN needed) |
| `tests/` | Unit, functional, API, security and browser end-to-end tests |

## Request life-cycle

```mermaid
stateDiagram-v2
    [*] --> Submitted: resident reports
    Submitted --> Assigned: admin assigns<br/>(emergencies: automatic)
    Submitted --> Cancelled: resident cancels
    Assigned --> InProgress: technician starts
    Assigned --> Cancelled: resident cancels
    Assigned --> Submitted: admin unassigns
    InProgress --> OnHold: waiting for parts (reason required)
    OnHold --> InProgress
    InProgress --> Resolved: technician fixes
    OnHold --> Resolved
    Resolved --> Closed: resident confirms + rates<br/>or 7 days pass
    Resolved --> Assigned: resident re-opens<br/>(new deadline)
    Closed --> [*]
    Cancelled --> [*]
```

Every arrow is checked by `Status.TRANSITIONS` in `models.py`; any other move is refused, whether it comes from a page
or from the API. Each change writes a row to `status_changes` (the timeline), notifies the people involved and is
recorded in the audit log.

## Deadlines (service level agreement)

| Priority | Examples | Must be resolved within |
|---|---|---|
| Emergency | flooding, sparks, a door that won't lock | 4 hours (assigned automatically) |
| High | no hot water, broken window latch | 24 hours |
| Medium | dripping tap, broken shelf | 3 days |
| Low | loose handle, scuffed wall | 7 days |

## User flows

```mermaid
flowchart TD
    A[Resident signs in] --> B{Fault already reported<br/>in this room?}
    B -- yes, shown on home page --> C[Follow existing request]
    B -- no --> D[Report a fault:<br/>category, details, urgency, photos]
    D --> E{Duplicate check}
    E -- similar open request --> F[Warning: submit anyway?]
    F --> G
    E -- none --> G[Request submitted<br/>reference + deadline]
    G --> H[Admin assigns<br/>suggested technician]
    H --> I[Technician: in progress,<br/>work log, on hold, resolved]
    I --> J[Resident notified in app + email]
    J --> K{Fixed?}
    K -- yes --> L[Confirm + rate 1-5 → Closed]
    K -- no --> M[Re-open with reason] --> I
```
