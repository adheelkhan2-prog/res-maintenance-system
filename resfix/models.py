"""Database models.

The schema is normalised to third normal form: residences own rooms, users live in a room,
requests point at a category, a residence and (optionally) a room, and everything that happens
to a request (status changes, comments, photos, work logs, feedback) lives in its own table with a
foreign key back to the request. See docs/database.md for the entity-relationship diagram.
"""
from datetime import UTC, datetime, timedelta

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, UniqueConstraint

from .extensions import bcrypt, db


def utcnow():
    # Stored as naive UTC so SQLite and PostgreSQL behave the same.
    return datetime.now(UTC).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

class Role:
    STUDENT = "student"
    TECHNICIAN = "technician"
    ADMIN = "admin"
    ALL = (STUDENT, TECHNICIAN, ADMIN)
    LABELS = {STUDENT: "Resident", TECHNICIAN: "Technician", ADMIN: "Administrator"}


class Status:
    SUBMITTED = "submitted"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    ON_HOLD = "on_hold"
    RESOLVED = "resolved"
    CLOSED = "closed"
    CANCELLED = "cancelled"

    ALL = (SUBMITTED, ASSIGNED, IN_PROGRESS, ON_HOLD, RESOLVED, CLOSED, CANCELLED)
    OPEN = (SUBMITTED, ASSIGNED, IN_PROGRESS, ON_HOLD)
    FINISHED = (RESOLVED, CLOSED, CANCELLED)
    LABELS = {
        SUBMITTED: "Submitted",
        ASSIGNED: "Assigned",
        IN_PROGRESS: "In progress",
        ON_HOLD: "On hold",
        RESOLVED: "Resolved",
        CLOSED: "Closed",
        CANCELLED: "Cancelled",
    }
    # Bootstrap colour per status
    COLOURS = {
        SUBMITTED: "secondary",
        ASSIGNED: "info",
        IN_PROGRESS: "primary",
        ON_HOLD: "warning",
        RESOLVED: "success",
        CLOSED: "dark",
        CANCELLED: "light",
    }
    # Which status may follow which. Anything not listed is refused.
    TRANSITIONS = {
        SUBMITTED: {ASSIGNED, CANCELLED},
        ASSIGNED: {IN_PROGRESS, ON_HOLD, RESOLVED, CANCELLED, SUBMITTED},
        IN_PROGRESS: {ON_HOLD, RESOLVED, ASSIGNED},
        ON_HOLD: {IN_PROGRESS, RESOLVED, ASSIGNED},
        RESOLVED: {CLOSED, ASSIGNED},  # ASSIGNED = re-opened by the resident
        CLOSED: set(),
        CANCELLED: set(),
    }


class Priority:
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    EMERGENCY = "emergency"
    ALL = (LOW, MEDIUM, HIGH, EMERGENCY)
    LABELS = {LOW: "Low", MEDIUM: "Medium", HIGH: "High", EMERGENCY: "Emergency"}
    COLOURS = {LOW: "secondary", MEDIUM: "info", HIGH: "warning", EMERGENCY: "danger"}
    # Service level agreement: hours allowed until the request must be resolved.
    SLA_HOURS = {LOW: 168, MEDIUM: 72, HIGH: 24, EMERGENCY: 4}
    HINTS = {
        LOW: "Cosmetic or minor: a loose handle, a scuffed wall (7 days)",
        MEDIUM: "Inconvenient but usable: a dripping tap, a broken shelf (3 days)",
        HIGH: "Affects daily living: no hot water, a broken window latch (24 hours)",
        EMERGENCY: "Danger or major damage: flooding, sparks, a door that won't lock (4 hours)",
    }


# ---------------------------------------------------------------------------
# Association table: which categories a technician is skilled in
# ---------------------------------------------------------------------------

technician_skills = db.Table(
    "technician_skills",
    db.Column("user_id", db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    db.Column("category_id", db.Integer, db.ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True),
)


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------

class Residence(db.Model):
    __tablename__ = "residences"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    code = db.Column(db.String(12), nullable=False, unique=True)
    campus = db.Column(db.String(80), nullable=False)
    address = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    rooms = db.relationship("Room", back_populates="residence", cascade="all, delete-orphan",
                            order_by="Room.number")

    def __repr__(self):
        return f"<Residence {self.code}>"


class Room(db.Model):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("residence_id", "number", name="uq_room_number"),)

    id = db.Column(db.Integer, primary_key=True)
    residence_id = db.Column(db.Integer, db.ForeignKey("residences.id", ondelete="CASCADE"), nullable=False,
                             index=True)
    number = db.Column(db.String(20), nullable=False)
    block = db.Column(db.String(20))
    floor = db.Column(db.Integer)
    capacity = db.Column(db.Integer, nullable=False, default=1)

    residence = db.relationship("Residence", back_populates="rooms")
    occupants = db.relationship("User", back_populates="room")

    @property
    def label(self):
        block = f"Block {self.block}, " if self.block else ""
        return f"{self.residence.name}: {block}Room {self.number}"

    def __repr__(self):
        return f"<Room {self.residence_id}/{self.number}>"


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), nullable=False, unique=True)
    icon = db.Column(db.String(40), nullable=False, default="tools")  # bootstrap-icons name
    description = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    technicians = db.relationship("User", secondary=technician_skills, back_populates="skills")

    def __repr__(self):
        return f"<Category {self.name}>"


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('student','technician','admin')", name="ck_user_role"),)

    id = db.Column(db.Integer, primary_key=True)
    student_number = db.Column(db.String(20), unique=True)
    first_name = db.Column(db.String(60), nullable=False)
    last_name = db.Column(db.String(60), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    phone = db.Column(db.String(20))
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=Role.STUDENT, index=True)
    room_id = db.Column(db.Integer, db.ForeignKey("rooms.id", ondelete="SET NULL"), index=True)

    is_active_account = db.Column(db.Boolean, nullable=False, default=True)
    notify_email = db.Column(db.Boolean, nullable=False, default=True)
    failed_logins = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    api_token_hash = db.Column(db.String(64), unique=True)

    consent_at = db.Column(db.DateTime)  # POPIA consent to process personal information
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login_at = db.Column(db.DateTime)

    room = db.relationship("Room", back_populates="occupants")
    skills = db.relationship("Category", secondary=technician_skills, back_populates="technicians")

    requests = db.relationship("MaintenanceRequest", back_populates="requester",
                               foreign_keys="MaintenanceRequest.requester_id")
    assigned_requests = db.relationship("MaintenanceRequest", back_populates="assignee",
                                        foreign_keys="MaintenanceRequest.assigned_to_id")
    notifications = db.relationship("Notification", back_populates="user", cascade="all, delete-orphan",
                                    order_by="Notification.created_at.desc()")

    # --- passwords -----------------------------------------------------------
    def set_password(self, password):
        self.password_hash = bcrypt.generate_password_hash(password).decode("utf-8")

    def check_password(self, password):
        return bcrypt.check_password_hash(self.password_hash, password)

    # --- flask-login ---------------------------------------------------------
    @property
    def is_active(self):
        return self.is_active_account

    # --- helpers -------------------------------------------------------------
    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @property
    def initials(self):
        return (self.first_name[:1] + self.last_name[:1]).upper()

    @property
    def role_label(self):
        return Role.LABELS.get(self.role, self.role)

    @property
    def is_admin(self):
        return self.role == Role.ADMIN

    @property
    def is_technician(self):
        return self.role == Role.TECHNICIAN

    @property
    def is_student(self):
        return self.role == Role.STUDENT

    @property
    def is_locked(self):
        return self.locked_until is not None and self.locked_until > utcnow()

    @property
    def unread_count(self):
        return Notification.query.filter_by(user_id=self.id, is_read=False).count()

    @property
    def open_job_count(self):
        return MaintenanceRequest.query.filter(
            MaintenanceRequest.assigned_to_id == self.id,
            MaintenanceRequest.status.in_(Status.OPEN),
        ).count()

    def __repr__(self):
        return f"<User {self.email} ({self.role})>"


# ---------------------------------------------------------------------------
# Maintenance requests
# ---------------------------------------------------------------------------

class MaintenanceRequest(db.Model):
    __tablename__ = "maintenance_requests"
    __table_args__ = (
        CheckConstraint("priority IN ('low','medium','high','emergency')", name="ck_request_priority"),
        CheckConstraint(
            "status IN ('submitted','assigned','in_progress','on_hold','resolved','closed','cancelled')",
            name="ck_request_status",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(20), unique=True, index=True)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False, index=True)
    priority = db.Column(db.String(12), nullable=False, default=Priority.MEDIUM, index=True)
    status = db.Column(db.String(20), nullable=False, default=Status.SUBMITTED, index=True)

    residence_id = db.Column(db.Integer, db.ForeignKey("residences.id"), nullable=False, index=True)
    room_id = db.Column(db.Integer, db.ForeignKey("rooms.id", ondelete="SET NULL"), index=True)
    location_detail = db.Column(db.String(160))  # e.g. "2nd floor kitchen" for common areas

    requester_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    assigned_to_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)

    permission_to_enter = db.Column(db.Boolean, nullable=False, default=False)
    availability = db.Column(db.String(160))

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    due_at = db.Column(db.DateTime, index=True)
    assigned_at = db.Column(db.DateTime)
    started_at = db.Column(db.DateTime)
    resolved_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime)
    reopen_count = db.Column(db.Integer, nullable=False, default=0)

    category = db.relationship("Category")
    residence = db.relationship("Residence")
    room = db.relationship("Room")
    requester = db.relationship("User", back_populates="requests", foreign_keys=[requester_id])
    assignee = db.relationship("User", back_populates="assigned_requests", foreign_keys=[assigned_to_id])

    history = db.relationship("StatusChange", back_populates="request", cascade="all, delete-orphan",
                              order_by="StatusChange.created_at")
    comments = db.relationship("Comment", back_populates="request", cascade="all, delete-orphan",
                               order_by="Comment.created_at")
    attachments = db.relationship("Attachment", back_populates="request", cascade="all, delete-orphan")
    work_logs = db.relationship("WorkLog", back_populates="request", cascade="all, delete-orphan",
                                order_by="WorkLog.created_at")
    feedback = db.relationship("Feedback", back_populates="request", uselist=False, cascade="all, delete-orphan")

    # --- derived values --------------------------------------------------------
    def set_due_date(self, start=None):
        start = start or self.created_at or utcnow()
        self.due_at = start + timedelta(hours=Priority.SLA_HOURS[self.priority])

    @property
    def is_open(self):
        return self.status in Status.OPEN

    @property
    def is_overdue(self):
        return self.is_open and self.due_at is not None and self.due_at < utcnow()

    @property
    def status_label(self):
        return Status.LABELS[self.status]

    @property
    def status_colour(self):
        return Status.COLOURS[self.status]

    @property
    def priority_label(self):
        return Priority.LABELS[self.priority]

    @property
    def priority_colour(self):
        return Priority.COLOURS[self.priority]

    @property
    def location_label(self):
        if self.room is not None:
            label = self.room.label
        else:
            label = self.residence.name
        if self.location_detail:
            label += f" ({self.location_detail})"
        return label

    @property
    def resolution_hours(self):
        if self.resolved_at is None:
            return None
        return round((self.resolved_at - self.created_at).total_seconds() / 3600, 1)

    @property
    def total_minutes(self):
        return sum(log.minutes or 0 for log in self.work_logs)

    @property
    def total_cost(self):
        return round(sum(float(log.cost or 0) for log in self.work_logs), 2)

    def can_move_to(self, new_status):
        return new_status in Status.TRANSITIONS.get(self.status, set())

    def __repr__(self):
        return f"<MaintenanceRequest {self.reference} {self.status}>"


class StatusChange(db.Model):
    """One row per status change: the request's timeline and the audit trail of who did what."""

    __tablename__ = "status_changes"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("maintenance_requests.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    from_status = db.Column(db.String(20))
    to_status = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    request = db.relationship("MaintenanceRequest", back_populates="history")
    user = db.relationship("User")

    @property
    def to_label(self):
        return Status.LABELS.get(self.to_status, self.to_status)


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("maintenance_requests.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    body = db.Column(db.Text, nullable=False)
    is_internal = db.Column(db.Boolean, nullable=False, default=False)  # staff-only note
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    request = db.relationship("MaintenanceRequest", back_populates="comments")
    author = db.relationship("User")


class Attachment(db.Model):
    __tablename__ = "attachments"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("maintenance_requests.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    stored_name = db.Column(db.String(80), nullable=False, unique=True)
    original_name = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(40), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    # The photo itself. Kept in the database so it survives restarts on hosts without a persistent disk
    # (Render's free plan). deferred: only loaded when the photo is actually served.
    data = db.deferred(db.Column(db.LargeBinary))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    request = db.relationship("MaintenanceRequest", back_populates="attachments")
    uploaded_by = db.relationship("User")


class WorkLog(db.Model):
    """Time and parts a technician spent on a job: the maintenance record."""

    __tablename__ = "work_logs"
    __table_args__ = (CheckConstraint("minutes >= 0", name="ck_worklog_minutes"),
                      CheckConstraint("cost >= 0", name="ck_worklog_cost"))

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("maintenance_requests.id", ondelete="CASCADE"),
                           nullable=False, index=True)
    technician_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    minutes = db.Column(db.Integer, nullable=False, default=0)
    parts_used = db.Column(db.String(255))
    cost = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    note = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    request = db.relationship("MaintenanceRequest", back_populates="work_logs")
    technician = db.relationship("User")


class Feedback(db.Model):
    __tablename__ = "feedback"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="ck_feedback_rating"),)

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("maintenance_requests.id", ondelete="CASCADE"),
                           nullable=False, unique=True)
    rating = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    request = db.relationship("MaintenanceRequest", back_populates="feedback")


# ---------------------------------------------------------------------------
# Communication and records
# ---------------------------------------------------------------------------

class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id = db.Column(db.Integer, db.ForeignKey("maintenance_requests.id", ondelete="CASCADE"))
    message = db.Column(db.String(255), nullable=False)
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="notifications")


class Announcement(db.Model):
    """Notices from res management, e.g. a planned water shutdown. No residence = everyone."""

    __tablename__ = "announcements"
    __table_args__ = (CheckConstraint("level IN ('info','warning','danger')", name="ck_announcement_level"),)

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    body = db.Column(db.Text, nullable=False)
    level = db.Column(db.String(10), nullable=False, default="info")
    residence_id = db.Column(db.Integer, db.ForeignKey("residences.id", ondelete="CASCADE"), index=True)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    starts_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    ends_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    residence = db.relationship("Residence")
    author = db.relationship("User")

    @property
    def is_current(self):
        now = utcnow()
        return self.starts_at <= now and (self.ends_at is None or self.ends_at >= now)


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = db.Column(db.String(60), nullable=False, index=True)
    entity_type = db.Column(db.String(40))
    entity_id = db.Column(db.Integer)
    details = db.Column(db.String(500))
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User")
