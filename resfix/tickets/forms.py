from flask_wtf import FlaskForm
from flask_wtf.file import FileField, MultipleFileField
from wtforms import (
    BooleanField,
    DecimalField,
    IntegerField,
    RadioField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange, Optional

from ..models import Priority, Status
from ..validators import clean_text


class RequestForm(FlaskForm):
    category_id = SelectField("What kind of fault?", coerce=int, validators=[DataRequired("Choose a category.")])
    title = StringField("Short title", validators=[DataRequired(), Length(min=5, max=120), clean_text],
                        description="For example: Shower drain blocked")
    description = TextAreaField("Describe the problem", validators=[DataRequired(), Length(min=15, max=2000),
                                                                    clean_text],
                                description="What is wrong, where exactly, and since when.")
    priority = RadioField("How urgent is it?", choices=[(p, Priority.LABELS[p]) for p in Priority.ALL],
                          default=Priority.MEDIUM, validators=[DataRequired()])
    location_type = RadioField("Where is it?", choices=[("room", "In my room"), ("common", "A shared area")],
                               default="room")
    location_detail = StringField("Which shared area?", validators=[Optional(), Length(max=160), clean_text],
                                  description="For example: Block B, 2nd floor kitchen")
    photos = MultipleFileField("Photos (optional, up to 3)")
    permission_to_enter = BooleanField("Maintenance staff may enter my room if I'm not there")
    availability = StringField("When are you usually in?", validators=[Optional(), Length(max=160), clean_text],
                               description="For example: weekdays after 2 pm")
    confirm_duplicate = BooleanField("This is a different problem: submit it anyway")
    submit = SubmitField("Submit request")


class CommentForm(FlaskForm):
    body = TextAreaField("Add a message", validators=[DataRequired(), Length(max=1000), clean_text])
    is_internal = BooleanField("Staff only (the resident won't see this)")
    submit = SubmitField("Send")


class PhotoForm(FlaskForm):
    photo = FileField("Add a photo", validators=[DataRequired()])
    submit = SubmitField("Upload")


class StatusForm(FlaskForm):
    status = SelectField("New status", choices=[(s, Status.LABELS[s]) for s in Status.ALL])
    note = TextAreaField("Note for the resident", validators=[Optional(), Length(max=500), clean_text])
    submit = SubmitField("Update status")


class AssignForm(FlaskForm):
    technician_id = SelectField("Technician", coerce=int, validators=[DataRequired("Choose a technician.")])
    note = StringField("Instructions", validators=[Optional(), Length(max=300), clean_text])
    submit = SubmitField("Assign")


class PriorityForm(FlaskForm):
    priority = SelectField("Priority", choices=[(p, Priority.LABELS[p]) for p in Priority.ALL])
    submit = SubmitField("Change")


class WorkLogForm(FlaskForm):
    minutes = IntegerField("Time spent (minutes)", validators=[InputRequired(), NumberRange(0, 24 * 60)])
    parts_used = StringField("Parts / materials used", validators=[Optional(), Length(max=255), clean_text])
    cost = DecimalField("Cost of parts (R)", places=2, default=0, validators=[Optional(), NumberRange(0, 1000000)])
    note = StringField("What was done", validators=[Optional(), Length(max=500), clean_text])
    submit = SubmitField("Log work")


class FeedbackForm(FlaskForm):
    rating = RadioField("How was the service?", coerce=int, choices=[(i, str(i)) for i in range(5, 0, -1)],
                        validators=[DataRequired("Choose a rating.")])
    comment = TextAreaField("Comments (optional)", validators=[Optional(), Length(max=500), clean_text])
    submit = SubmitField("Confirm fixed and close")


class ReopenForm(FlaskForm):
    reason = TextAreaField("What is still wrong?", validators=[DataRequired(), Length(max=500), clean_text])
    submit = SubmitField("Re-open request")


class CancelForm(FlaskForm):
    reason = StringField("Reason (optional)", validators=[Optional(), Length(max=200), clean_text])
    submit = SubmitField("Cancel request")
