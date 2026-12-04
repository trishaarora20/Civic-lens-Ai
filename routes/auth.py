from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import secrets
import smtplib

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from extensions import db, limiter
from forms import (
    AdminSetupForm,
    ChangePasswordForm,
    ForgotPasswordForm,
    LoginForm,
    OfficerActivationForm,
    OfficerRegistrationForm,
    RegistrationForm,
    ResetPasswordForm,
)
from models import OfficerRegistrationRequest, User
from routes.access import roles_required
from services.email_service import send_password_reset_email


auth_blueprint = Blueprint("auth", __name__)
logger = logging.getLogger(__name__)
administrator_required = roles_required("administrator")


def _dashboard_redirect(user):
    if user.must_change_password:
        return redirect(url_for("auth.change_password"))
    endpoint = {
        "resident": "community.dashboard",
        "officer": "officers.dashboard",
        "administrator": "admin.dashboard",
    }.get(user.role)
    if endpoint:
        return redirect(url_for(endpoint))
    return redirect(url_for("frontend.landing"))


def _login_endpoint(role):
    return {
        "resident": "auth.community_login",
        "officer": "auth.officer_login",
        "administrator": "auth.admin_login",
    }.get(role, "auth.community_login")


@auth_blueprint.route(
    "/register",
    methods=["GET", "POST"],
    endpoint="community_register",
)
@auth_blueprint.route(
    "/community/register",
    methods=["GET", "POST"],
    endpoint="community_register",
)
@limiter.limit("5 per hour")
def community_register():
    return _register()


def _register():
    if current_user.is_authenticated:
        return _dashboard_redirect(current_user)

    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if db.session.scalar(
            select(User.id).where(func.lower(User.email) == email)
        ):
            form.email.errors.append("An account already exists with this email.")
        else:
            user = User(
                first_name=form.first_name.data.strip(),
                last_name=form.last_name.data.strip(),
                email=email,
                role="resident",
                is_active=True,
            )
            user.set_password(form.password.data)
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.email.errors.append("An account already exists with this email.")
            else:
                login_user(user)
                db.session.commit()
                flash("Your resident account was created successfully.", "success")
                return _dashboard_redirect(user)

    return render_template("auth/register.html", form=form)


@auth_blueprint.route("/admin/setup", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def admin_setup():
    setup_secret = current_app.config.get("ADMIN_SETUP_SECRET")
    if not isinstance(setup_secret, str) or not setup_secret:
        abort(404)
    if db.session.scalar(
        select(User.id)
        .where(User.role == "administrator")
        .limit(1)
    ) is not None:
        abort(404)
    if current_user.is_authenticated:
        abort(403)

    form = AdminSetupForm()
    if form.validate_on_submit():
        submitted_secret = form.setup_secret.data.encode("utf-8")
        expected_secret = setup_secret.encode("utf-8")
        if not hmac.compare_digest(submitted_secret, expected_secret):
            form.setup_secret.errors.append("The initial setup secret is incorrect.")
        else:
            email = form.email.data.strip().lower()
            if db.session.scalar(
                select(User.id).where(func.lower(User.email) == email)
            ):
                form.email.errors.append("An account already uses this email.")
            else:
                name_parts = form.full_name.data.split()
                administrator = User(
                    first_name=name_parts[0],
                    last_name=" ".join(name_parts[1:]),
                    email=email,
                    role="administrator",
                    is_active=True,
                )
                administrator.set_password(form.password.data)
                db.session.add(administrator)
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    if db.session.scalar(
                        select(User.id)
                        .where(User.role == "administrator")
                        .limit(1)
                    ) is not None:
                        abort(404)
                    form.email.errors.append(
                        "An account already uses this email."
                    )
                else:
                    flash(
                        "Admin account created. Sign in to open the Admin Dashboard.",
                        "success",
                    )
                    return redirect(url_for("auth.admin_login"))

    return render_template(
        "auth/admin_setup.html",
        form=form,
    ), 400 if form.is_submitted() else 200


@auth_blueprint.route("/officer/register", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def officer_register():
    if current_user.is_authenticated:
        return _dashboard_redirect(current_user)

    form = OfficerRegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        existing_account = db.session.scalar(
            select(User.id).where(func.lower(User.email) == email)
        )
        existing_request = db.session.scalar(
            select(OfficerRegistrationRequest.id).where(
                OfficerRegistrationRequest.email == email
            )
        )
        if existing_account or existing_request:
            form.email.errors.append(
                "A request or account already exists for this email."
            )
        else:
            full_name = " ".join(form.full_name.data.split())
            access_request = OfficerRegistrationRequest(
                full_name=full_name,
                email=email,
                department=form.department.data,
                designation=form.designation.data,
                reason=form.reason.data,
            )
            db.session.add(access_request)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.email.errors.append(
                    "A request or account already exists for this email."
                )
            else:
                flash(
                    "Your officer access request was submitted. An administrator "
                    "must approve it before you can activate your account or sign in.",
                    "success",
                )
                return redirect(url_for("auth.officer_login"))

    return render_template(
        "auth/officer_register.html",
        form=form,
    ), 400 if form.is_submitted() else 200


@auth_blueprint.route("/officer/activate", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def officer_activate():
    form = OfficerActivationForm()
    token = form.activation_token.data or ""
    token_hash = _hash_reset_token(token) if token else ""
    now = datetime.now(timezone.utc)
    user = User.query.filter(
        User.role == "officer",
        User.is_active.is_(False),
        User.activation_token_hash == token_hash,
        User.activation_token_expires_at > now,
    ).first() if token else None

    if request.method == "POST" and not user:
        return render_template(
            "auth/officer_activate.html",
            form=form,
            invalid_token=True,
        ), 400

    if form.validate_on_submit():
        result = db.session.execute(
            update(User)
            .where(
                User.id == user.id,
                User.role == "officer",
                User.is_active.is_(False),
                User.activation_token_hash == token_hash,
                User.activation_token_expires_at > datetime.now(timezone.utc),
            )
            .values(
                password_hash=generate_password_hash(form.password.data),
                is_active=True,
                activation_token_hash=None,
                activation_token_expires_at=None,
                must_change_password=False,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            db.session.rollback()
            return render_template(
                "auth/officer_activate.html",
                form=form,
                invalid_token=True,
            ), 400
        db.session.commit()
        flash("Your officer account is active. You can now sign in.", "success")
        return redirect(url_for("auth.officer_login"))

    return render_template(
        "auth/officer_activate.html",
        form=form,
        invalid_token=False,
    ), 400 if form.is_submitted() else 200


@auth_blueprint.route(
    "/login",
    methods=["GET", "POST"],
    endpoint="community_login",
)
@auth_blueprint.route(
    "/community/login",
    methods=["GET", "POST"],
    endpoint="community_login",
)
@limiter.limit("10 per hour")
def community_login():
    return _login("resident")


@auth_blueprint.route("/officer/login", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def officer_login():
    return _login("officer")


@auth_blueprint.route("/admin/login", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def admin_login():
    return _login("administrator")


def _login(role):
    if current_user.is_authenticated:
        return _dashboard_redirect(current_user)

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if (
            not user
            or user.role != role
            or not user.check_password(form.password.data)
            or not user.is_active
        ):
            error_message = "Invalid email or password."
            if role == "officer":
                error_message = (
                    "Sign-in failed. Check your credentials and confirm officer "
                    "access is approved and active."
                )
            form.password.errors.append(error_message)
        else:
            login_user(user)
            flash("You are now logged in.", "success")
            return _dashboard_redirect(user)

    template = {
        "officer": "auth/officer_login.html",
        "administrator": "auth/admin_login.html",
    }.get(role, "auth/login.html")
    return render_template(
        template,
        form=form,
    )


@auth_blueprint.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per hour")
def forgot_password():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email, is_active=True).first()

        if user:
            token = secrets.token_urlsafe(32)
            user.password_reset_token_hash = _hash_reset_token(token)
            user.password_reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
            db.session.commit()

            relative_url = url_for("auth.reset_password")
            reset_url = (
                f"{current_app.config['PUBLIC_BASE_URL'].rstrip('/')}"
                f"{relative_url}#token={token}"
            )
            try:
                send_password_reset_email(user.email, reset_url)
            except (OSError, RuntimeError, smtplib.SMTPException):
                user.password_reset_token_hash = None
                user.password_reset_expires_at = None
                db.session.commit()
                logger.warning("Password reset email delivery failed.")

        flash(
            "If an account exists for that email, password reset instructions will be sent.",
            "info",
        )
        return redirect(url_for("auth.forgot_password"))

    return render_template("auth/forgot_password.html", form=form)


@auth_blueprint.route("/reset-password", methods=["GET", "POST"])
@limiter.limit("10 per hour")
def reset_password():
    form = ResetPasswordForm()
    now = datetime.now(timezone.utc)
    if request.method == "POST":
        token = form.reset_token.data or ""
        token_hash = _hash_reset_token(token)
        user = User.query.filter(
            User.password_reset_token_hash == token_hash,
            User.password_reset_expires_at > now,
            User.is_active.is_(True),
        ).first()
        if not user:
            return render_template("auth/reset_invalid.html"), 400

    if form.validate_on_submit():
        token_hash = _hash_reset_token(form.reset_token.data)
        reset_time = datetime.now(timezone.utc)
        result = db.session.execute(
            update(User)
            .where(
                User.id == user.id,
                User.password_reset_token_hash == token_hash,
                User.password_reset_expires_at > reset_time,
                User.is_active.is_(True),
            )
            .values(
                password_hash=generate_password_hash(form.password.data),
                password_reset_token_hash=None,
                password_reset_expires_at=None,
                must_change_password=False,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            db.session.rollback()
            return render_template("auth/reset_invalid.html"), 400
        db.session.commit()
        flash("Your password has been reset. You can now log in.", "success")
        return redirect(url_for(_login_endpoint(user.role)))

    return render_template("auth/reset_password.html", form=form)


def _hash_reset_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@auth_blueprint.route("/account/change-password", methods=["GET", "POST"])
@login_required
@limiter.limit("10 per hour")
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            form.current_password.errors.append("Current password is incorrect.")
            return render_template("auth/change_password.html", form=form), 400

        current_user.set_password(form.new_password.data)
        current_user.must_change_password = False
        current_user.password_reset_token_hash = None
        current_user.password_reset_expires_at = None
        db.session.commit()
        flash("Your password has been updated.", "success")
        return _dashboard_redirect(current_user)

    return render_template(
        "auth/change_password.html",
        form=form,
    ), 400 if form.is_submitted() else 200


@auth_blueprint.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("frontend.landing"))


@auth_blueprint.get("/account")
@login_required
def account():
    return render_template("auth/account.html")


@auth_blueprint.get("/admin/check")
@administrator_required
def admin_check():
    return {"status": "authorized", "role": "administrator"}
