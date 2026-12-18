"""Demo data: residences, rooms, categories, staff, residents and ~3 months of request history,
so every screen and chart has something to show. Run with `flask --app wsgi seed`.

Demo accounts (all passwords: Password123):
  admin@resfix.local            administrator
  thabo.tech@resfix.local       technician (plumbing, carpentry)
  student@resfix.local          resident
"""
import random
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy import update as sa_update

from .extensions import db
from .models import (
    Announcement,
    Category,
    Comment,
    Feedback,
    MaintenanceRequest,
    Notification,
    Priority,
    Residence,
    Role,
    Room,
    Status,
    StatusChange,
    User,
    WorkLog,
    utcnow,
)

DEMO_PASSWORD = "Password123"

CATEGORIES = [
    ("Plumbing", "droplet", "Leaks, blocked drains, toilets, taps, showers"),
    ("Electrical", "lightning-charge", "Lights, plugs, switches, power tripping or not back after load-shedding"),
    ("Hot water / geyser", "thermometer-high", "No hot water, geyser leaks"),
    ("Doors, locks & keys", "key", "Doors that won't lock, broken handles, lost keys"),
    ("Windows & glass", "window", "Broken panes, latches, burglar bars"),
    ("Furniture", "lamp", "Beds, desks, chairs, cupboards"),
    ("Appliances", "plug", "Stoves, fridges, microwaves, kettles in shared kitchens"),
    ("Wi-Fi & network", "wifi", "No connection, slow network, broken access points"),
    ("Pest control", "bug", "Cockroaches, rats, bed bugs"),
    ("Cleaning & hygiene", "stars", "Spills, mould, refuse not collected"),
    ("Painting & walls", "brush", "Damp, cracks, peeling paint"),
    ("Safety & security", "shield-exclamation", "Fire equipment, broken security gates, lighting outside"),
]

RESIDENCES = [
    ("Ritson House", "RIT", "Ritson Campus", "Ritson Road, Durban", ["A", "B"], range(1, 4)),
    ("Berea Heights", "BER", "Steve Biko Campus", "Steve Biko Road, Durban", ["A", "B", "C"], range(1, 4)),
    ("Musgrave Court", "MUS", "ML Sultan Campus", "Berea Road, Durban", ["Main"], range(5)),
    ("Riverside Lodge", "RIV", "City Campus", "Anton Lembede Street, Durban", ["North", "South"], range(1, 3)),
]

TECHNICIANS = [
    ("Thabo", "Mokoena", "thabo.tech@resfix.local", ["Plumbing", "Hot water / geyser", "Furniture"]),
    ("Ayesha", "Naidoo", "ayesha.tech@resfix.local", ["Electrical", "Appliances", "Safety & security"]),
    ("Sipho", "Dlamini", "sipho.tech@resfix.local", ["Doors, locks & keys", "Windows & glass", "Painting & walls",
                                                     "Furniture"]),
    ("Lerato", "Khumalo", "lerato.tech@resfix.local", ["Wi-Fi & network", "Electrical"]),
    ("Pieter", "van Wyk", "pieter.tech@resfix.local", ["Pest control", "Cleaning & hygiene", "Plumbing"]),
]

FIRST = ["Zanele", "Kagiso", "Nomvula", "Ethan", "Priya", "Lwazi", "Ntombi", "Yusuf", "Amahle", "Bongani", "Chloe",
         "Siyabonga", "Fatima", "Mpho", "Kyle", "Thandeka", "Rivaan", "Sibusiso", "Naledi", "Junaid", "Asanda",
         "Liam", "Nokuthula", "Tshepo", "Kayla", "Andile", "Shreya", "Mandla"]
LAST = ["Zulu", "Ndlovu", "Pillay", "Govender", "Mthembu", "Smith", "Nkosi", "Moodley", "Cele", "Botha", "Shezi",
        "Maharaj", "Mahlangu", "Ngcobo", "Petersen", "Khan", "Mkhize", "Reddy", "Sithole", "Buthelezi"]

FAULTS = {
    "Plumbing": [("Shower drain blocked", "Water doesn't drain from the shower and floods the bathroom floor."),
                 ("Toilet keeps running", "The cistern never stops filling, you can hear water running all night."),
                 ("Leaking tap in basin", "The cold tap drips constantly even when closed tightly.")],
    "Electrical": [("Ceiling light not working", "The main light stopped working; new bulb didn't help."),
                   ("Plug point sparks", "The plug next to the desk sparks when a charger is plugged in."),
                   ("Power trips at night", "The room's power trips every evening when the heater is on."),
                   ("Power not back after load-shedding",
                    "Load-shedding ended at 20:30 but our floor still has no power; the rest of the block is fine.")],
    "Hot water / geyser": [("No hot water", "There has been no hot water in the showers on our floor since Monday."),
                           ("Geyser leaking", "Water is dripping from the ceiling below the geyser cupboard.")],
    "Doors, locks & keys": [("Door won't lock", "The room door lock is jammed and the door can't be locked."),
                            ("Broken door handle", "The inside handle came off; door only opens from outside.")],
    "Windows & glass": [("Cracked window pane", "The bottom window pane is cracked across the middle."),
                        ("Window latch broken", "The window won't close properly because the latch is broken.")],
    "Furniture": [("Broken bed slats", "Two bed slats are broken and the mattress sinks in."),
                  ("Desk drawer off its runner", "The desk drawer came off its runner and won't close."),
                  ("Wardrobe door hanging", "The wardrobe door hinge is loose and the door hangs open.")],
    "Appliances": [("Stove plate not heating", "The front left plate on the kitchen stove doesn't heat up."),
                   ("Fridge not cold", "The shared kitchen fridge is warm inside; food is spoiling.")],
    "Wi-Fi & network": [("No Wi-Fi in room", "My laptop can't find the residence Wi-Fi network in my room."),
                        ("Very slow internet", "Internet is extremely slow every evening, can't stream lectures.")],
    "Pest control": [("Cockroaches in kitchen", "There are many cockroaches in the kitchen cupboards at night."),
                     ("Bed bugs", "I am getting bitten at night and found small bugs in the mattress seams.")],
    "Cleaning & hygiene": [("Mould on bathroom ceiling", "Black mould is spreading on the bathroom ceiling."),
                           ("Refuse not collected", "The bins outside the block haven't been emptied in a week.")],
    "Painting & walls": [("Damp patch on wall", "A damp patch is growing on the wall next to the window."),
                         ("Peeling paint", "Paint is peeling off the wall above the bed.")],
    "Safety & security": [("Fire extinguisher missing", "The fire extinguisher on our floor has been removed."),
                          ("Security light out", "The outside light at the block entrance is not working.")],
}

COMMON_AREAS = ["Ground floor kitchen", "1st floor bathroom", "Study room", "Laundry room", "Block entrance",
                "2nd floor kitchen"]


def seed_if_empty():
    if User.query.first() is None:
        seed()


def seed(rng=None):
    rng = rng or random.Random(2026)
    now = utcnow()

    categories = {}
    for name, icon, description in CATEGORIES:
        categories[name] = Category(name=name, icon=icon, description=description)
        db.session.add(categories[name])

    rooms = []
    for name, code, campus, address, blocks, floors in RESIDENCES:
        res = Residence(name=name, code=code, campus=campus, address=address)
        db.session.add(res)
        for block in blocks:
            for floor in floors:
                for n in range(1, 7):
                    number = f"{block[0]}{floor}{n:02d}" if block != "Main" else f"{floor}{n:02d}"
                    room = Room(residence=res, number=number, block=None if block == "Main" else block, floor=floor,
                                capacity=2 if n % 3 == 0 else 1)
                    db.session.add(room)
                    rooms.append(room)

    admin = User(first_name="Nadia", last_name="Pillay", email="admin@resfix.local", phone="0712000001",
                 role=Role.ADMIN, consent_at=now)
    admin2 = User(first_name="Musa", last_name="Zungu", email="manager@resfix.local", role=Role.ADMIN, consent_at=now)
    for a in (admin, admin2):
        a.set_password(DEMO_PASSWORD)
        db.session.add(a)

    techs = []
    for first, last, email, skills in TECHNICIANS:
        t = User(first_name=first, last_name=last, email=email, role=Role.TECHNICIAN, consent_at=now,
                 skills=[categories[s] for s in skills])
        t.set_password(DEMO_PASSWORD)
        db.session.add(t)
        techs.append(t)

    students = []
    demo = User(student_number="22012345", first_name="Lindiwe", last_name="Mthembu", email="student@resfix.local",
                phone="0712345678", role=Role.STUDENT, room=rooms[7], consent_at=now)
    demo.set_password(DEMO_PASSWORD)
    db.session.add(demo)
    students.append(demo)
    used = set()
    for i in range(34):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        while (first, last) in used:
            first, last = rng.choice(FIRST), rng.choice(LAST)
        used.add((first, last))
        s = User(student_number=f"2{rng.randint(1, 5)}{rng.randint(100000, 999999)}", first_name=first, last_name=last,
                 email=f"{first.lower()}.{last.lower().replace(' ', '')}{i}@example.com",
                 role=Role.STUDENT, room=rng.choice(rooms), consent_at=now - timedelta(days=rng.randint(30, 200)))
        s.set_password(DEMO_PASSWORD)
        db.session.add(s)
        students.append(s)
    db.session.flush()

    # --- requests over the last 90 days -------------------------------------
    priorities = [Priority.LOW] * 3 + [Priority.MEDIUM] * 5 + [Priority.HIGH] * 3 + [Priority.EMERGENCY]
    n_requests = 140
    for i in range(n_requests):
        student = demo if i % 12 == 0 else rng.choice(students)
        cat_name = rng.choice(list(FAULTS))
        title, description = rng.choice(FAULTS[cat_name])
        age_days = (90 * (n_requests - i) / n_requests) + rng.random()
        created = now - timedelta(days=age_days, hours=rng.randint(0, 10))
        priority = rng.choice(priorities)
        common = rng.random() < 0.2
        req = MaintenanceRequest(
            title=title, description=description, category=categories[cat_name], priority=priority,
            residence_id=student.room.residence_id, room=None if common else student.room,
            location_detail=rng.choice(COMMON_AREAS) if common else None, requester=student,
            permission_to_enter=rng.random() < 0.6, availability=rng.choice(
                [None, "Weekdays after 14:00", "Mornings before 08:00", "Any time on weekends"]),
            status=Status.SUBMITTED, created_at=created, updated_at=created)
        req.set_due_date(created)
        db.session.add(req)
        db.session.flush()
        req.reference = f"MR-{created.year}-{req.id:05d}"
        db.session.add(StatusChange(request=req, user_id=student.id, to_status=Status.SUBMITTED,
                                    note="Request submitted", created_at=created))

        # how far along is it? older requests are mostly finished
        sla = timedelta(hours=Priority.SLA_HOURS[priority])
        if age_days < 1.5:
            stage = rng.choice(["submitted", "submitted", "assigned", "in_progress"])
        elif age_days < 7:
            stage = rng.choice(["assigned", "in_progress", "on_hold", "resolved", "resolved", "closed", "closed"])
        elif age_days < 21:
            stage = rng.choice(["closed"] * 8 + ["on_hold", "cancelled"])
        else:
            stage = rng.choice(["closed"] * 12 + ["cancelled"])
        if priority == Priority.EMERGENCY and stage == "submitted":
            stage = "assigned"  # emergencies are assigned automatically
        if student is demo and i == n_requests - 12:
            stage = "resolved"  # so the demo resident has a fix to confirm
        if stage == "submitted":
            continue
        if stage == "cancelled":
            t = created + timedelta(hours=rng.randint(1, 20))
            req.status, req.closed_at = Status.CANCELLED, t
            db.session.add(StatusChange(request=req, user_id=student.id, from_status=Status.SUBMITTED,
                                        to_status=Status.CANCELLED, note="Fixed it myself", created_at=t))
            continue

        skilled = [t for t in techs if categories[cat_name] in t.skills] or techs
        tech = rng.choice(skilled)
        t_assign = created + min(sla * 0.15, timedelta(hours=rng.randint(1, 12)))
        req.assignee, req.assigned_at, req.status = tech, t_assign, Status.ASSIGNED
        db.session.add(StatusChange(request=req, user_id=admin.id, from_status=Status.SUBMITTED,
                                    to_status=Status.ASSIGNED, note=f"Assigned to {tech.full_name}",
                                    created_at=t_assign))
        if stage == "assigned":
            continue
        t_start = t_assign + timedelta(hours=rng.uniform(0.5, 10))
        req.status, req.started_at = Status.IN_PROGRESS, t_start
        db.session.add(StatusChange(request=req, user_id=tech.id, from_status=Status.ASSIGNED,
                                    to_status=Status.IN_PROGRESS, note="On my way", created_at=t_start))
        if stage == "on_hold":
            req.status = Status.ON_HOLD
            db.session.add(StatusChange(request=req, user_id=tech.id, from_status=Status.IN_PROGRESS,
                                        to_status=Status.ON_HOLD, note="Waiting for parts from the supplier",
                                        created_at=t_start + timedelta(hours=1)))
            db.session.add(Comment(request=req, author_id=tech.id, created_at=t_start + timedelta(hours=1),
                                   body="I've ordered the replacement part, it should arrive in 2-3 days."))
            continue
        if stage == "in_progress":
            continue
        # resolved: most within SLA, some late
        factor = rng.uniform(0.2, 0.9) if rng.random() < 0.8 else rng.uniform(1.1, 2.5)
        t_done = max(t_start + timedelta(minutes=45), created + sla * factor)
        if t_done > now:
            t_done = now - timedelta(minutes=rng.randint(10, 120))
        req.status, req.resolved_at = Status.RESOLVED, t_done
        minutes = rng.choice([20, 30, 45, 60, 90, 120])
        part = rng.choice([None, ("Washer set", 35), ("Light fitting", 180), ("Door lock cylinder", 420),
                           ("Hinges x2", 60), ("Silicone sealant", 85), ("Plug socket", 95)])
        db.session.add(WorkLog(request=req, technician_id=tech.id, minutes=minutes,
                               parts_used=part[0] if part else None, cost=part[1] if part else 0,
                               note="Repaired and tested", created_at=t_done))
        db.session.add(StatusChange(request=req, user_id=tech.id, from_status=Status.IN_PROGRESS,
                                    to_status=Status.RESOLVED, note="Fixed and tested", created_at=t_done))
        if stage == "closed":
            t_close = t_done + timedelta(hours=rng.randint(2, 48))
            t_close = min(t_close, now)
            req.status, req.closed_at = Status.CLOSED, t_close
            rating = rng.choice([5, 5, 5, 4, 4, 4, 3, 2])
            comments = {5: [None, "Quick and friendly, thank you!", "Great job."],
                        4: [None, "Fixed well, took a day longer than expected."],
                        3: ["Took a while but it's fixed.", None],
                        2: ["Technician left a mess but the fault is fixed."]}
            db.session.add(Feedback(request=req, rating=rating, created_at=t_close,
                                    comment=rng.choice(comments[rating])))
            db.session.add(StatusChange(request=req, user_id=student.id, from_status=Status.RESOLVED,
                                        to_status=Status.CLOSED, note=f"Confirmed fixed by resident ({rating}/5)",
                                        created_at=t_close))

    db.session.add(Announcement(
        title="Planned water shutdown, Berea Heights Block B",
        body="eThekwini Water will switch off the supply on Saturday from 08:00 to 12:00 while the main valve is "
             "replaced. Please fill bottles the night before.",
        level="warning", residence=Residence.query.filter_by(code="BER").first(), author=admin,
        starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=6)))
    db.session.add(Announcement(
        title="Report faults here, not on WhatsApp",
        body="All maintenance faults must be logged on ResFix so they can be tracked. Emergencies (flooding, "
             "sparks, broken locks) are sent to a technician immediately.",
        level="info", author=admin, starts_at=now - timedelta(days=3), ends_at=now + timedelta(days=30)))
    db.session.add(Announcement(
        title="Load-shedding: switch off heaters and kettles",
        body="When Eskom load-shedding ends, switch on one appliance at a time so the block's breakers don't trip. "
             "If your room still has no power 30 minutes after power returns, report it under Electrical.",
        level="info", author=admin, starts_at=now - timedelta(days=2), ends_at=now + timedelta(days=14)))
    db.session.flush()
    _seed_notifications(now)
    # set "last updated" from the history (onupdate would otherwise stamp every row with now)
    db.session.execute(sa_update(MaintenanceRequest).values(updated_at=func.coalesce(
        MaintenanceRequest.closed_at, MaintenanceRequest.resolved_at, MaintenanceRequest.started_at,
        MaintenanceRequest.assigned_at, MaintenanceRequest.created_at)))
    db.session.commit()
    return {"users": User.query.count(), "requests": MaintenanceRequest.query.count()}


def _seed_notifications(now):
    """The bell messages people would have received over the last ten days (older ones already read)."""
    since = now - timedelta(days=10)
    admins = User.query.filter_by(role=Role.ADMIN).all()
    changes = (StatusChange.query.filter(StatusChange.created_at >= since)
               .order_by(StatusChange.created_at).all())
    for change in changes:
        req = change.request
        link = f"/requests/{req.id}"
        read = change.created_at < now - timedelta(days=2)
        label = Status.LABELS[change.to_status].lower()
        notes = []
        if change.to_status == Status.SUBMITTED:
            notes += [(a, f"New request {req.reference}: {req.title}") for a in admins]
        elif change.user_id != req.requester_id:
            notes.append((req.requester, f"{req.reference} {req.title} is now {label}."))
        if change.to_status == Status.ASSIGNED and req.assignee:
            notes.append((req.assignee, f"New job {req.reference}: {req.title}"))
        if change.to_status == Status.CLOSED and req.assignee:
            notes.append((req.assignee, f"{req.reference} was confirmed fixed by the resident."))
        for user, message in notes:
            if user is not None:
                db.session.add(Notification(user_id=user.id, request_id=req.id, message=message[:255], link=link,
                                            is_read=read, created_at=change.created_at))
