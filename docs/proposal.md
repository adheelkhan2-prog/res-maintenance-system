# ResFix: Res/Room Maintenance Request System

**Project proposal: PBDV301 / PBDE401 Project 1, Web-Based Application Project**

| Group | Group name | Group leader |
|---|---|---|
| 20 & 4 | | |

---

## 1. Purpose

Maintenance problems in residences (a leaking geyser, a door that won't lock, no hot water, broken furniture) are
reported today on paper forms, by word of mouth to the house committee, or in WhatsApp groups. Reports get lost, nobody
knows who is handling them, urgent faults wait as long as cosmetic ones, and the residence office has no record of
what was fixed, how long it took or which rooms keep breaking.

The impact is real: students live with unsafe or unusable rooms for days, the same fault is reported many times,
technicians drive to rooms without knowing what part to bring, and management cannot plan budgets or hold anyone
accountable because there is no data. A single web system where every fault is logged once, tracked to the end and
kept on record solves all of these at once.

## 2. Solution overview

ResFix is a responsive web application (Python/Flask, HTML5/CSS3/JavaScript with Bootstrap, PostgreSQL) used by three
kinds of people:

- **Residents** report a fault in under a minute: pick the category, describe it, choose how urgent it is and add up
  to three photos. Their residence and room are filled in from their profile. They then follow the request on a live
  timeline, message the technician, and finally confirm the fix and rate the service, or re-open it if it isn't fixed.
- **Technicians** get a personal job queue sorted by deadline, update the status (in progress, on hold with a
  reason, resolved), log time and parts used, and print a job card.
- **Administrators** (residence office) see everything: a live dashboard with open, unassigned and overdue
  requests, assign the technician the system suggests (right skill, fewest open jobs), change priorities, publish
  announcements such as a planned water shutdown, manage residences, rooms, staff and categories, and export the
  full maintenance record.

Every request receives a reference number (e.g. MR-2026-00042) and a **deadline calculated from its urgency**
(emergency 4 h, high 24 h, medium 3 days, low 7 days). Emergencies are assigned to a technician automatically.
Every change is recorded in the request's timeline and the audit log, and the people involved are notified in the
app and by email.

## 3. Key benefits and functionality

| Benefit | How |
|---|---|
| Nothing gets lost | One place for every fault, with a reference number and a full timeline |
| Faster resolution | Deadlines per priority, overdue alerts, emergency auto-assignment, skill-based technician suggestions, bulk assignment |
| Transparency for residents | Live status, technician name, messages, in-app and email notifications |
| Less duplication | Warning when the same fault is already open in the room; open faults in your room shown on your home page |
| Better first-time fixes | Photos, exact location, room-access permission and availability before the technician arrives |
| Quality control | Residents confirm and rate every fix; re-opened jobs are tracked |
| Proper record-keeping | Work logs (time, parts, cost), status history, audit log, CSV export, printable job cards |
| Management insight | Dashboard and reports: trends, by category and residence, technician performance, repeat-fault rooms, % within deadline |
| Security and POPIA | Role-based access, bcrypt passwords, CSRF/XSS/SQL-injection protection, consent, data export and deletion |
| Works everywhere | Responsive (phone first), accessible, dark mode; REST API for future integrations |

## 4. Milestones (Crystal Yellow increments)

| # | Phase | Dates (2026) | Deliverables |
|---|---|---|---|
| 1 | Research and requirements analysis | 9 – 15 Feb | Interviews with residents and the residence office, problem statement, user roles, requirements list |
| 2 | Design | 16 – 22 Feb | Wireframes, system architecture, database schema (ERD), user flows |
| – | **Proposal submitted** | **2 Mar** | This document |
| 3 | Development, increment 1: foundation | 23 Feb – 1 Mar | App structure, database, registration and sign-in with roles |
| 4 | Development, increment 2: core flow | 2 – 8 Mar | Report a fault, tracking, technician queue, assignment, notifications |
| 5 | Development, increment 3: oversight | 9 – 15 Mar | Dashboard, deadlines, reports, CSV export, audit log, announcements, REST API |
| 6 | Testing and hardening | 12 – 18 Mar | Unit, functional, API and browser tests; security and POPIA review; accessibility pass |
| 7 | Deployment | 18 – 20 Mar | Live on Render (cloud) with PostgreSQL |
| 8 | Evaluation | 20 – 23 Mar | User feedback session, reflection workshop, final documentation and presentation |

Each increment ends with a working demo and a short reflection workshop (keep / try / stop), as Crystal Yellow
prescribes.

## 5. Diagrams and mock-ups

### System architecture

```mermaid
flowchart LR
    UI["Browser<br/>HTML5 · CSS3 · Bootstrap · JS"] -- "HTTPS forms + JSON" --> APP
    EXT["Other apps"] -- "REST API /api/v1" --> APP
    subgraph APP["Flask application"]
        R["Blueprints: auth · requests · technician · admin · api"] --> S["Services: workflow · notifications · uploads · reports · audit"] --> M["SQLAlchemy models"]
    end
    M --> DB[("PostgreSQL")]
    S --> MAIL[["Email (SMTP)"]]
    S --> FILES[["Photo storage"]]
```

### Database schema (main tables)

```mermaid
erDiagram
    RESIDENCES ||--o{ ROOMS : has
    ROOMS ||--o{ USERS : "home of"
    USERS }o--o{ CATEGORIES : "technician skills"
    USERS ||--o{ MAINTENANCE_REQUESTS : reports
    USERS ||--o{ MAINTENANCE_REQUESTS : "assigned to"
    CATEGORIES ||--o{ MAINTENANCE_REQUESTS : classifies
    ROOMS ||--o{ MAINTENANCE_REQUESTS : "located in"
    MAINTENANCE_REQUESTS ||--o{ STATUS_CHANGES : timeline
    MAINTENANCE_REQUESTS ||--o{ COMMENTS : messages
    MAINTENANCE_REQUESTS ||--o{ ATTACHMENTS : photos
    MAINTENANCE_REQUESTS ||--o{ WORK_LOGS : "work done"
    MAINTENANCE_REQUESTS ||--o| FEEDBACK : rating
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUDIT_LOGS : performs
```

### Request life-cycle

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Submitted
    Submitted --> Assigned: admin / automatic for emergencies
    Assigned --> InProgress: technician starts
    InProgress --> OnHold: waiting for parts
    OnHold --> InProgress
    InProgress --> Resolved
    Resolved --> Closed: resident confirms + rates
    Resolved --> Assigned: resident re-opens
    Submitted --> Cancelled
    Assigned --> Cancelled
```

### User flow: reporting a fault

```mermaid
flowchart LR
    A[Sign in] --> B[Report a fault] --> C{Same fault<br/>already open?}
    C -- yes --> D[Warned: follow existing]
    C -- no --> E[Submitted:<br/>reference + deadline] --> F[Technician assigned] --> G[Work + updates] --> H{Fixed?}
    H -- yes --> I[Confirm + rate]
    H -- no --> J[Re-open] --> G
```

### Mock-ups

![Resident home](screenshots/resident-home.png)

![Report a fault](screenshots/report-fault.png)

![Administrator dashboard](screenshots/admin-dashboard.png)

![Technician job queue](screenshots/technician-jobs.png)
