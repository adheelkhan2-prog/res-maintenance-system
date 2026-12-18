from flask_wtf import FlaskForm
from wtforms import BooleanField, EmailField, PasswordField, SelectField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional

from ..validators import PASSWORD_RULES, clean_text, sa_phone, strong_password, student_number


class LoginForm(FlaskForm):
    # No format check here: the address only has to match an account.
    email = EmailField("Email", validators=[DataRequired(), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=128)])
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Sign in")


class RegisterForm(FlaskForm):
    student_number = StringField("Student number", validators=[DataRequired(), student_number])
    first_name = StringField("First name", validators=[DataRequired(), Length(max=60), clean_text])
    last_name = StringField("Last name", validators=[DataRequired(), Length(max=60), clean_text])
    email = EmailField("Email", validators=[DataRequired(), Email(), Length(max=255)])
    phone = StringField("Cell number", validators=[Optional(), sa_phone])
    residence_id = SelectField("Residence", coerce=int, validators=[DataRequired()])
    room_id = SelectField("Room", coerce=int, validate_choice=False, validators=[DataRequired()])
    password = PasswordField("Password", description=PASSWORD_RULES,
                             validators=[DataRequired(), Length(max=128), strong_password])
    confirm = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password",
                                                                                    "Passwords don't match.")])
    consent = BooleanField("I agree that my details may be used to handle my maintenance requests, "
                           "as set out in the privacy notice.", validators=[DataRequired(
                               "You need to agree to the privacy notice to use the system.")])
    submit = SubmitField("Create account")


class ForgotForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Length(max=255)])
    submit = SubmitField("Send reset link")


class ResetForm(FlaskForm):
    password = PasswordField("New password", description=PASSWORD_RULES,
                             validators=[DataRequired(), Length(max=128), strong_password])
    confirm = PasswordField("Confirm password", validators=[DataRequired(), EqualTo("password",
                                                                                    "Passwords don't match.")])
    submit = SubmitField("Set new password")
