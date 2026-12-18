# Database design

The schema is in third normal form: every fact is stored once, in the table it describes, and other tables point at
it with foreign keys. Places (residences → rooms), people (users, technician skills) and requests (with their history,
messages, photos, work logs and feedback) are separate entities. Integrity is enforced by the database itself:
primary keys, foreign keys with `ON DELETE` rules, `UNIQUE` constraints (e.g. one room number per residence, one
feedback per request) and `CHECK` constraints (valid roles, statuses, priorities, ratings 1-5, non-negative costs).

SQLite is used for development and tests; PostgreSQL in production (the same SQLAlchemy models run on both, and CI
runs the test suite on both).

```mermaid
erDiagram
    RESIDENCES ||--o{ ROOMS : has
    ROOMS ||--o{ USERS : "home of"
    USERS }o--o{ CATEGORIES : "technician_skills"
    USERS ||--o{ MAINTENANCE_REQUESTS : reports
    USERS ||--o{ MAINTENANCE_REQUESTS : "assigned to"
    CATEGORIES ||--o{ MAINTENANCE_REQUESTS : classifies
    RESIDENCES ||--o{ MAINTENANCE_REQUESTS : "located in"
    ROOMS ||--o{ MAINTENANCE_REQUESTS : "located in"
    MAINTENANCE_REQUESTS ||--o{ STATUS_CHANGES : timeline
    MAINTENANCE_REQUESTS ||--o{ COMMENTS : messages
    MAINTENANCE_REQUESTS ||--o{ ATTACHMENTS : photos
    MAINTENANCE_REQUESTS ||--o{ WORK_LOGS : "work done"
    MAINTENANCE_REQUESTS ||--o| FEEDBACK : rating
    USERS ||--o{ NOTIFICATIONS : receives
    RESIDENCES ||--o{ ANNOUNCEMENTS : "targeted at"
    USERS ||--o{ AUDIT_LOGS : performs

    RESIDENCES {
        int id PK
        string name UK
        string code UK
        string campus
        string address
        bool is_active
    }
    ROOMS {
        int id PK
        int residence_id FK
        string number "UK with residence_id"
        string block
        int floor
        int capacity
    }
    USERS {
        int id PK
        string student_number UK
        string first_name
        string last_name
        string email UK
        string phone
        string password_hash "bcrypt"
        string role "student | technician | admin"
        int room_id FK
        bool is_active_account
        int failed_logins
        datetime locked_until
        string api_token_hash UK "SHA-256"
        datetime consent_at "POPIA"
    }
    CATEGORIES {
        int id PK
        string name UK
        string icon
        bool is_active
    }
    MAINTENANCE_REQUESTS {
        int id PK
        string reference UK "MR-2026-00042"
        string title
        text description
        int category_id FK
        string priority
        string status
        int residence_id FK
        int room_id FK "null = shared area"
        string location_detail
        int requester_id FK
        int assigned_to_id FK
        bool permission_to_enter
        datetime created_at
        datetime due_at "from priority SLA"
        datetime resolved_at
        datetime closed_at
        int reopen_count
    }
    STATUS_CHANGES {
        int id PK
        int request_id FK
        int user_id FK
        string from_status
        string to_status
        string note
        datetime created_at
    }
    COMMENTS {
        int id PK
        int request_id FK
        int author_id FK
        text body
        bool is_internal "staff only"
    }
    ATTACHMENTS {
        int id PK
        int request_id FK
        int uploaded_by_id FK
        string stored_name UK "random"
        string original_name
        string mime_type
        int size_bytes
    }
    WORK_LOGS {
        int id PK
        int request_id FK
        int technician_id FK
        int minutes
        string parts_used
        decimal cost
    }
    FEEDBACK {
        int id PK
        int request_id FK,UK
        int rating "1-5"
        string comment
    }
    NOTIFICATIONS {
        int id PK
        int user_id FK
        int request_id FK
        string message
        bool is_read
    }
    ANNOUNCEMENTS {
        int id PK
        int residence_id FK "null = everyone"
        int author_id FK
        string title
        text body
        string level
        datetime starts_at
        datetime ends_at
    }
    AUDIT_LOGS {
        int id PK
        int user_id FK
        string action
        string entity_type
        int entity_id
        string details
        string ip_address
        datetime created_at
    }
```

## Design decisions

- **Residence is stored on the request** as well as the (optional) room, because a request can be for a shared area
  (kitchen, laundry) that is not a room. `room_id` is `NULL` for those and `location_detail` says where.
- **Users are never hard-deleted.** Deleting an account (POPIA) blanks the personal fields and deactivates the
  account, so the building's repair history and the statistics stay correct.
- **Status history is its own table** rather than columns on the request: it keeps every change (who, when, why), so
  a request can be re-opened any number of times without losing information.
- **Indexes** on the columns used for filtering and sorting: status, priority, due date, residence, category,
  requester, assignee, notification read flag, audit action and date.
