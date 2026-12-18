from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, Optional

from ..validators import PASSWORD_RULES, clean_text, sa_phone, strong_password


class ProfileForm(FlaskForm):
    first_name = StringField("First name", validators=[DataRequired(), Length(max=60), clean_text])
    last_name = StringField("Last name", validators=[DataRequired(), Length(max=60), clean_text])
    phone = StringField("Cell number", validators=[Optional(), sa_phone])
    residence_id = SelectField("Residence", coerce=int, validators=[Optional()])
    room_id = SelectField("Room", coerce=int, validate_choice=False, validators=[Optional()])
    notify_email = BooleanField("Email me when my requests change")
    submit = SubmitField("Save changes")


class PasswordForm(FlaskForm):
    current = PasswordField("Current password", validators=[DataRequired()])
    password = PasswordField("New password", description=PASSWORD_RULES,
                             validators=[DataRequired(), Length(max=128), strong_password])
    confirm = PasswordField("Confirm new password",
                            validators=[DataRequired(), EqualTo("password", "Passwords don't match.")])
    submit = SubmitField("Change password")


class DeleteAccountForm(FlaskForm):
    password = PasswordField("Your password", validators=[DataRequired()])
    submit = SubmitField("Delete my account")
