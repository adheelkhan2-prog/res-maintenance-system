"""Shared server-side validation (the browser checks the same rules first, see static/js/app.js)."""
import re

from wtforms.validators import ValidationError

PASSWORD_RULES = "At least 8 characters with an uppercase letter, a lowercase letter and a number."
PHONE_RE = re.compile(r"^(\+27|0)[6-8][0-9]{8}$")
STUDENT_NO_RE = re.compile(r"^[0-9]{8}$")


def password_problem(password):
    if len(password or "") < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Z]", password) or not re.search(r"[a-z]", password) or not re.search(r"[0-9]", password):
        return "Password needs an uppercase letter, a lowercase letter and a number."
    return None


def strong_password(form, field):
    problem = password_problem(field.data)
    if problem:
        raise ValidationError(problem)


def sa_phone(form, field):
    if field.data:
        cleaned = re.sub(r"[\s-]", "", field.data)
        if not PHONE_RE.match(cleaned):
            raise ValidationError("Enter a South African cell number, e.g. 071 234 5678.")
        field.data = cleaned


def student_number(form, field):
    if not STUDENT_NO_RE.match(field.data or ""):
        raise ValidationError("Student numbers are 8 digits.")


def clean_text(form, field):
    """Strip control characters and surrounding whitespace. HTML is escaped on output by Jinja."""
    if field.data:
        field.data = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", field.data).strip()
