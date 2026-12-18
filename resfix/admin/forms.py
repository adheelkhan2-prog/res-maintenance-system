from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateTimeLocalField,
    EmailField,
    IntegerField,
    PasswordField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, Length, NumberRange, Optional, Regexp

from ..models import Role
from ..validators import PASSWORD_RULES, clean_text, sa_phone, strong_password


class StaffForm(FlaskForm):
    first_name = StringField("First name", validators=[DataRequired(), Length(max=60), clean_text])
    last_name = StringField("Last name", validators=[DataRequired(), Length(max=60), clean_text])
    email = EmailField("Email", validators=[DataRequired(), Email(), Length(max=255)])
    phone = StringField("Cell number", validators=[Optional(), sa_phone])
    role = SelectField("Role", choices=[(Role.TECHNICIAN, "Technician"), (Role.ADMIN, "Administrator")])
    skills = SelectMultipleField("Skills (technicians)", coerce=int)
    password = PasswordField("Temporary password", description=PASSWORD_RULES,
                             validators=[DataRequired(), strong_password])
    submit = SubmitField("Create account")


class EditUserForm(FlaskForm):
    role = SelectField("Role", choices=[(r, Role.LABELS[r]) for r in Role.ALL])
    skills = SelectMultipleField("Skills", coerce=int)
    is_active_account = BooleanField("Account active")
    submit = SubmitField("Save")


class ResidenceForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(max=120), clean_text])
    code = StringField("Short code", validators=[DataRequired(), Length(max=12),
                                                 Regexp(r"^[A-Za-z0-9-]+$", message="Letters, numbers and -")])
    campus = StringField("Campus", validators=[DataRequired(), Length(max=80), clean_text])
    address = StringField("Address", validators=[Optional(), Length(max=255), clean_text])
    submit = SubmitField("Save residence")


class RoomsForm(FlaskForm):
    block = StringField("Block", validators=[Optional(), Length(max=20), clean_text])
    floor = IntegerField("Floor", validators=[Optional(), NumberRange(0, 50)])
    numbers = StringField("Room numbers", validators=[DataRequired(), Length(max=200)],
                          description="A list or ranges, e.g. 101-110, 115, A12")
    capacity = IntegerField("Beds per room", default=1, validators=[DataRequired(), NumberRange(1, 8)])
    submit = SubmitField("Add rooms")


class CategoryForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(max=60), clean_text])
    icon = StringField("Icon", default="tools", validators=[DataRequired(), Length(max=40),
                                                            Regexp(r"^[a-z0-9-]+$")],
                       description="A Bootstrap Icons name, e.g. droplet, lightning-charge, wifi")
    description = StringField("Description", validators=[Optional(), Length(max=255), clean_text])
    submit = SubmitField("Save category")


class AnnouncementForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired(), Length(max=120), clean_text])
    body = TextAreaField("Message", validators=[DataRequired(), Length(max=2000), clean_text])
    level = SelectField("Type", choices=[("info", "Information"), ("warning", "Planned work / warning"),
                                         ("danger", "Urgent")])
    residence_id = SelectField("Who sees it", coerce=int)
    starts_at = DateTimeLocalField("Show from", format="%Y-%m-%dT%H:%M", validators=[Optional()])
    ends_at = DateTimeLocalField("Show until", format="%Y-%m-%dT%H:%M", validators=[Optional()])
    notify_residents = BooleanField("Also send it to residents' notifications")
    submit = SubmitField("Publish")
