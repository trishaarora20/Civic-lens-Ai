from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DecimalField,
    FileField,
    HiddenField,
    PasswordField,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.fields.choices import SelectChoice
from wtforms.validators import (
    AnyOf,
    DataRequired,
    Email,
    EqualTo,
    Length,
    Optional,
    Regexp,
    ValidationError,
)


NAME_PATTERN = r"^[^\d<>]+$"

ISSUE_CATEGORIES = (
    ("pothole", "Potholes / road damage"),
    ("garbage", "Garbage"),
    ("water_leakage", "Water leakage"),
    ("broken_streetlight", "Broken streetlights"),
    ("drainage", "Drainage"),
    ("damaged_infrastructure", "Damaged public infrastructure"),
    ("other", "Other"),
)

ISSUE_SEVERITIES = (
    ("low", "Low"),
    ("medium", "Medium"),
    ("high", "High"),
    ("critical", "Critical"),
)

OFFICER_REPORT_STATUSES = (
    ("under_review", "Under Review"),
    ("approved", "Approved"),
    ("in_progress", "In Progress"),
    ("resolved", "Resolved"),
    ("rejected", "Rejected"),
)


def strip_text(value):
    return value.strip() if value is not None else value


class CoordinateRange:
    def __init__(self, minimum, maximum):
        self.minimum = Decimal(str(minimum))
        self.maximum = Decimal(str(maximum))

    def __call__(self, form, field):
        value = field.data
        if value is None:
            return
        if not value.is_finite() or not self.minimum <= value <= self.maximum:
            raise ValidationError(
                f"{field.label.text} must be between "
                f"{self.minimum} and {self.maximum}."
            )
        decimal_places = max(0, -value.normalize().as_tuple().exponent)
        if decimal_places > 6:
            raise ValidationError("Coordinates can have at most 6 decimal places.")


class RegistrationForm(FlaskForm):
    first_name = StringField(
        "First name",
        validators=[
            DataRequired(),
            Length(min=2, max=80),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    last_name = StringField(
        "Last name",
        validators=[
            DataRequired(),
            Length(min=2, max=80),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    email = StringField(
        "Email address",
        validators=[
            DataRequired(),
            Length(max=255),
            Email(),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(min=8, max=128, message="Password must be between 8 and 128 characters."),
        ],
    )


class AdminSetupForm(FlaskForm):
    full_name = StringField(
        "Admin full name",
        filters=[strip_text],
        validators=[
            DataRequired(),
            Length(min=5, max=160),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    email = StringField(
        "Email address",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=255), Email()],
    )
    setup_secret = PasswordField(
        "Initial setup secret",
        validators=[DataRequired(), Length(max=512)],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(min=12, max=128, message="Use at least 12 characters."),
            Regexp(r".*[a-z].*", message="Include a lowercase letter."),
            Regexp(r".*[A-Z].*", message="Include an uppercase letter."),
            Regexp(r".*\d.*", message="Include a number."),
            Regexp(r".*[^A-Za-z0-9].*", message="Include a symbol."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match."),
        ],
    )

    def validate_full_name(self, field):
        parts = field.data.split()
        if (
            len(parts) < 2
            or len(parts[0]) < 2
            or len(" ".join(parts[1:])) < 2
            or len(parts[0]) > 80
            or len(" ".join(parts[1:])) > 80
        ):
            raise ValidationError(
                "Enter a first and last name, each no longer than 80 characters."
            )


class OfficerProvisionForm(FlaskForm):
    first_name = StringField(
        "First name",
        filters=[strip_text],
        validators=[
            DataRequired(),
            Length(min=2, max=80),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    last_name = StringField(
        "Last name",
        filters=[strip_text],
        validators=[
            DataRequired(),
            Length(min=2, max=80),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    email = StringField(
        "Email address",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=255), Email()],
    )
    department_area = StringField(
        "Assigned department / area",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=120)],
    )
    designation = StringField(
        "Designation",
        filters=[strip_text],
        validators=[Optional(), Length(max=120)],
    )
    status = SelectField(
        "Account status",
        choices=[
            SelectChoice("active", "Active"),
            SelectChoice("inactive", "Inactive"),
        ],
        validators=[DataRequired(), AnyOf(["active", "inactive"])],
    )
    password = PasswordField(
        "Temporary password",
        validators=[
            DataRequired(),
            Length(min=12, max=128, message="Use at least 12 characters."),
            Regexp(r".*[a-z].*", message="Include a lowercase letter."),
            Regexp(r".*[A-Z].*", message="Include an uppercase letter."),
            Regexp(r".*\d.*", message="Include a number."),
            Regexp(r".*[^A-Za-z0-9].*", message="Include a symbol."),
        ],
    )


class OfficerRegistrationForm(FlaskForm):
    full_name = StringField(
        "Full name",
        filters=[strip_text],
        validators=[
            DataRequired(),
            Length(min=5, max=160),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    email = StringField(
        "Official email address",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=255), Email()],
    )
    department = StringField(
        "Department",
        filters=[strip_text],
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    designation = StringField(
        "Designation",
        filters=[strip_text],
        validators=[DataRequired(), Length(min=2, max=120)],
    )
    reason = TextAreaField(
        "Reason for requesting access",
        filters=[strip_text],
        validators=[DataRequired(), Length(min=10, max=2000)],
    )

    def validate_full_name(self, field):
        parts = field.data.split()
        if (
            len(parts) < 2
            or len(parts[0]) < 2
            or len(" ".join(parts[1:])) < 2
            or len(parts[0]) > 80
            or len(" ".join(parts[1:])) > 80
        ):
            raise ValidationError(
                "Enter a first and last name, each no longer than 80 characters."
            )


class OfficerRequestApprovalForm(FlaskForm):
    pass


class OfficerRequestRejectionForm(FlaskForm):
    reason = TextAreaField(
        "Reason for rejection",
        filters=[strip_text],
        validators=[DataRequired(), Length(min=5, max=1000)],
    )


class OfficerAccessForm(FlaskForm):
    first_name = StringField(
        "First name",
        filters=[strip_text],
        validators=[
            DataRequired(),
            Length(min=2, max=80),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    last_name = StringField(
        "Last name",
        filters=[strip_text],
        validators=[
            DataRequired(),
            Length(min=2, max=80),
            Regexp(NAME_PATTERN, message="Use a valid name."),
        ],
    )
    email = StringField(
        "Official email address",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=255), Email()],
    )
    department_area = StringField(
        "Assigned department / area",
        filters=[strip_text],
        validators=[Optional(), Length(max=120)],
    )
    designation = StringField(
        "Designation",
        filters=[strip_text],
        validators=[Optional(), Length(max=120)],
    )
    role = SelectField(
        "Role",
        choices=[
            SelectChoice(value, label)
            for value, label in (
                ("resident", "Community Member"),
                ("officer", "Officer"),
            )
        ],
        validators=[DataRequired(), AnyOf(["resident", "officer"])],
    )
    is_active = BooleanField("Account active")


class LoginForm(FlaskForm):
    email = StringField(
        "Email address",
        validators=[
            DataRequired(),
            Length(max=255),
            Email(),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(max=128),
        ],
    )


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField(
        "Current password",
        validators=[DataRequired(), Length(max=128)],
    )
    new_password = PasswordField(
        "New password",
        validators=[
            DataRequired(),
            Length(min=12, max=128, message="Use at least 12 characters."),
            Regexp(r".*[a-z].*", message="Include a lowercase letter."),
            Regexp(r".*[A-Z].*", message="Include an uppercase letter."),
            Regexp(r".*\d.*", message="Include a number."),
            Regexp(r".*[^A-Za-z0-9].*", message="Include a symbol."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[DataRequired(), EqualTo("new_password")],
    )


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Email address",
        validators=[DataRequired(), Length(max=255), Email()],
    )


class ResetPasswordForm(FlaskForm):
    reset_token = HiddenField(validators=[DataRequired()])
    password = PasswordField(
        "New password",
        validators=[
            DataRequired(),
            Length(min=12, max=128, message="Use at least 12 characters."),
            Regexp(r".*[a-z].*", message="Include a lowercase letter."),
            Regexp(r".*[A-Z].*", message="Include an uppercase letter."),
            Regexp(r".*\d.*", message="Include a number."),
            Regexp(r".*[^A-Za-z0-9].*", message="Include a symbol."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match."),
        ],
    )


class OfficerActivationForm(FlaskForm):
    activation_token = HiddenField(validators=[DataRequired()])
    password = PasswordField(
        "New password",
        validators=[
            DataRequired(),
            Length(min=12, max=128, message="Use at least 12 characters."),
            Regexp(r".*[a-z].*", message="Include a lowercase letter."),
            Regexp(r".*[A-Z].*", message="Include an uppercase letter."),
            Regexp(r".*\d.*", message="Include a number."),
            Regexp(r".*[^A-Za-z0-9].*", message="Include a symbol."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match."),
        ],
    )


class IssueForm(FlaskForm):
    title = StringField(
        "Title",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=160)],
    )
    description = TextAreaField(
        "Description",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=5000)],
    )
    category = SelectField(
        "Category",
        choices=[SelectChoice(value, label) for value, label in ISSUE_CATEGORIES],
        validators=[
            DataRequired(),
            AnyOf([value for value, _label in ISSUE_CATEGORIES]),
        ],
    )
    severity = SelectField(
        "Severity",
        choices=[SelectChoice(value, label) for value, label in ISSUE_SEVERITIES],
        validators=[
            DataRequired(),
            AnyOf([value for value, _label in ISSUE_SEVERITIES]),
        ],
    )
    city = StringField(
        "City",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=100)],
    )
    locality = StringField(
        "Locality",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=120)],
    )
    latitude = DecimalField(
        "Latitude",
        places=6,
        validators=[Optional(), CoordinateRange(-90, 90)],
    )
    longitude = DecimalField(
        "Longitude",
        places=6,
        validators=[Optional(), CoordinateRange(-180, 180)],
    )
    image = FileField("Photograph (JPEG, PNG or WebP; maximum 5 MB)")
    remove_image = BooleanField("Remove current photograph")

    def validate(self, extra_validators=None):
        valid = super().validate(extra_validators=extra_validators)
        has_latitude = self.latitude.data is not None
        has_longitude = self.longitude.data is not None
        if (
            has_latitude != has_longitude
            and not self.latitude.errors
            and not self.longitude.errors
        ):
            message = "Enter both coordinates, or leave both empty."
            self.latitude.errors.append(message)
            self.longitude.errors.append(message)
            valid = False
        return valid


class IssueDeleteForm(FlaskForm):
    pass


class CommentForm(FlaskForm):
    content = TextAreaField(
        "Add a comment",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=2000)],
    )


class CommentDeleteForm(FlaskForm):
    pass


class OfficerReportUpdateForm(FlaskForm):
    status = SelectField(
        "Report status",
        choices=[
            SelectChoice(value, label)
            for value, label in OFFICER_REPORT_STATUSES
        ],
        validators=[
            DataRequired(),
            AnyOf([value for value, _label in OFFICER_REPORT_STATUSES]),
        ],
    )
    message = TextAreaField(
        "Official response or progress update",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=2000)],
    )
