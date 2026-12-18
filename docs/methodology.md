# Development methodology: Crystal Yellow

The project followed **Crystal Yellow**, the Crystal family member for teams of about 10-20 people
(our group has 10-13 members). Crystal puts people and communication ahead of heavy process: frequent working
releases, close collaboration, regular reflection and a few lightweight but mandatory work products.

## How we applied Crystal's properties

| Crystal property | In this project |
|---|---|
| **Frequent delivery** | Four one-week increments, each ending with a running version shown to the group (see below) |
| **Reflective improvement** | 30-minute reflection workshop at the end of each increment: *keep / try / stop*; actions recorded in the increment notes |
| **Osmotic communication** | One group chat and one shared board; pair/mob sessions for the hard parts (workflow rules, security) |
| **Personal safety** | Anyone can raise a problem or disagree in the reflection workshop without blame |
| **Focus** | Each member owns one area per increment and has two protected working sessions a week |
| **Easy access to expert users** | Residents (fellow students) tried each increment; a residence administrator reviewed the admin screens |
| **Technical environment** | Git + GitHub with pull requests, automated tests and lint on every push (GitHub Actions), one-click deploy to Render |

## Roles (Crystal Yellow)

| Role | Responsibility |
|---|---|
| Executive sponsor | Lecturer: approves the proposal and the final solution |
| Coordinator / group leader | Plans increments, runs reflection workshops, single point of contact |
| Business expert / ambassador user | Represents residents and the residence office; accepts features |
| Lead designer | Architecture, database design, code reviews |
| Designers-programmers | Build and test features in pairs |
| UI/UX designer | Wireframes, accessibility, responsive layout |
| Tester | Test plan, functional and browser tests, release checklist |
| Writer | User guide, documentation, presentation |

## Increments

| Increment | Delivered | Reflection outcome |
|---|---|---|
| 1. Foundation | Project structure (factory + blueprints), database schema, registration and sign-in with roles, seed data | Agree on one shared template set and macros before building more pages |
| 2. Core flow | Report a fault (photos, urgency, duplicate warning), resident tracking, technician queue and status updates, admin assignment | Status rules were being checked in several places → moved into one workflow service |
| 3. Oversight | Admin dashboard and charts, SLA deadlines and overdue alerts, reports, CSV export, audit log, announcements, notifications + email | Residents wanted to know who is coming and when → added availability, room access and technician name |
| 4. Hardening | REST API, POPIA features (export / delete), security headers and CSP, accessibility pass, unit/functional/browser tests, deployment, documentation | Keep the test suite green on every pull request; add PostgreSQL to CI |

## Lightweight work products kept

Release plan (this page), increment notes and reflection actions, the architecture and database designs
(`docs/architecture.md`, `docs/database.md`), the test plan (`docs/testing.md`), the user guide
(`docs/user-guide.md`) and the running, tested code in Git.
