# REST API

Base URL: `/api/v1`. All responses are JSON. Errors look like `{"error": "...", "details": {...}}`.

## Authentication

- **Personal API token** (for scripts and other apps): create one on the *Profile* page and send
  `Authorization: Bearer <token>`. Only a SHA-256 hash of the token is stored.
- **Browser session**: pages call the API with the session cookie; `POST`/`PUT`/`DELETE` must then carry the
  `X-CSRFToken` header (taken from the `csrf-token` meta tag), which `static/js/app.js` does.

Permissions follow the user's role: residents see their own requests, technicians the jobs assigned to them,
administrators everything.

## Endpoints

| Method | Path | Who | Result |
|---|---|---|---|
| GET | `/` | anyone | list of endpoints |
| GET | `/me` | signed in | your account |
| GET | `/requests?status=&priority=&category=&residence=&q=&sort=&page=&per_page=` | signed in | requests you may see (paginated) |
| POST | `/requests` | resident | **201** + `Location` header |
| GET | `/requests/<id>` | owner, assignee, admin | request with history, comments, photos |
| PUT/PATCH | `/requests/<id>` | resident: `title`, `description` (before assignment) · technician: `status`, `note` · admin: also `priority`, `assigned_to_id` | updated request |
| DELETE | `/requests/<id>` | resident: cancels (**200**) · admin: deletes a cancelled request (**204**) | |
| GET | `/requests/<id>/comments` | owner, assignee, admin | messages (staff-only notes hidden from residents) |
| POST | `/requests/<id>/comments` | owner, assignee, admin | **201** |
| GET | `/categories` | signed in | active fault categories |
| GET | `/residences` | signed in | residences |
| GET | `/residences/<id>/rooms` | signed in | rooms |
| GET | `/notifications` | signed in | unread count + latest 10 |
| POST | `/notifications/read` | signed in | marks all read |
| GET | `/stats` | admin | dashboard numbers and chart data |

## Status codes

`200` OK · `201` created · `204` deleted · `400` bad JSON or missing CSRF header · `401` not signed in / bad token ·
`403` your role can't do that · `404` not found (also for requests you may not see, so their existence isn't
revealed) · `409` not allowed in the current status (e.g. resolving a request nobody is assigned to) ·
`422` validation failed (`details` names each field).

## Examples

```bash
TOKEN=...   # from your profile page
curl -H "Authorization: Bearer $TOKEN" https://your-app.onrender.com/api/v1/categories

curl -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"title": "Tap leaking", "description": "The basin tap drips constantly.", "category_id": 1, "priority": "medium"}' \
  https://your-app.onrender.com/api/v1/requests

# technician
curl -X PUT -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"status": "resolved", "note": "Replaced the washer"}' \
  https://your-app.onrender.com/api/v1/requests/42
```
