import io
import os

import pytest

from resfix import create_app
from resfix.extensions import db
from resfix.models import Category, Residence, Role, Room, User, utcnow

PASSWORD = "Password123"

# Smallest valid PNG (1x1 pixel)
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def app(tmp_path):
    overrides = {"UPLOAD_FOLDER": str(tmp_path / "uploads")}
    if os.environ.get("TEST_DATABASE_URL"):  # e.g. PostgreSQL in CI
        overrides["SQLALCHEMY_DATABASE_URI"] = os.environ["TEST_DATABASE_URL"]
    app = create_app("testing", overrides)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def make_user(role=Role.STUDENT, email=None, room=None, skills=(), **kw):
    n = User.query.count() + 1
    user = User(first_name=kw.pop("first_name", f"User{n}"), last_name=kw.pop("last_name", "Test"),
                email=email or f"user{n}@example.com", role=role, room=room, consent_at=utcnow(),
                student_number=kw.pop("student_number", f"2200{n:04d}" if role == Role.STUDENT else None), **kw)
    user.set_password(PASSWORD)
    user.skills = list(skills)
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def world(app):
    """A residence with rooms, two categories, an admin, two technicians and two residents."""
    res = Residence(name="Ritson House", code="RIT", campus="Ritson Campus")
    rooms = [Room(residence=res, number=str(n), block="A", floor=1) for n in (101, 102, 103)]
    plumbing = Category(name="Plumbing", icon="droplet")
    electrical = Category(name="Electrical", icon="lightning-charge")
    db.session.add_all([res, *rooms, plumbing, electrical])
    db.session.commit()
    admin = make_user(Role.ADMIN, "admin@example.com", first_name="Ada")
    plumber = make_user(Role.TECHNICIAN, "plumber@example.com", skills=[plumbing], first_name="Thabo")
    sparky = make_user(Role.TECHNICIAN, "sparky@example.com", skills=[electrical], first_name="Ayesha")
    student = make_user(Role.STUDENT, "student@example.com", room=rooms[0], first_name="Lindiwe")
    other = make_user(Role.STUDENT, "other@example.com", room=rooms[1], first_name="Kagiso")
    return {"res": res, "rooms": rooms, "plumbing": plumbing, "electrical": electrical, "admin": admin,
            "plumber": plumber, "sparky": sparky, "student": student, "other": other}


def login(client, email, password=PASSWORD):
    return client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=False)


def photo_file(name="leak.png", data=PNG):
    return (io.BytesIO(data), name)


def submit_request(client, category, **overrides):
    data = {"category_id": category.id, "title": "Shower drain blocked",
            "description": "Water does not drain and floods the bathroom floor.", "priority": "medium",
            "location_type": "room", "availability": "After 14:00", "permission_to_enter": "y"}
    data.update(overrides)
    return client.post("/requests/new", data=data, content_type="multipart/form-data")
