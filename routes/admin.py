from datetime import datetime, timedelta, timezone
import hashlib
import logging
import smtplib
import secrets

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    session,
    url_for,
)
from flask_login import current_user
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload

from extensions import db, limiter
from forms import (
    ISSUE_CATEGORIES,
    OfficerAccessForm,
    OfficerProvisionForm,
    OfficerRequestApprovalForm,
    OfficerRequestRejectionForm,
)
from models import AuditLog, Issue, OfficerRegistrationRequest, User
from routes.access import roles_required
from services.email_service import send_officer_activation_email


admin_blueprint = Blueprint("admin", __name__)
administrator_required = roles_required("administrator")
logger = logging.getLogger(__name__)


def _officer_accounts():
    return db.session.execute(
        select(User)
        .where(User.role.in_(("resident", "officer")))
        .order_by(User.role, User.last_name, User.first_name, User.id)
    ).scalars().all()


def _render_officers(
    create_form=None,
    target_form=None,
    target_id=None,
    status=200,
):
    accounts = _officer_accounts()
    account_forms = []
    for account in accounts:
        form = (
            target_form
            if account.id == target_id and target_form is not None
            else OfficerAccessForm()
        )
        if form is not target_form:
            form.first_name.data = account.first_name
            form.last_name.data = account.last_name
            form.email.data = account.email
            form.department_area.data = account.department_area or ""
            form.designation.data = account.designation or ""
            form.role.data = account.role
            form.is_active.data = account.is_active
        account_forms.append((account, form))
    return render_template(
        "dashboards/admin_officers.html",
        create_form=create_form or OfficerProvisionForm(),
        account_forms=account_forms,
    ), status


@admin_blueprint.get("/admin")
@administrator_required
def dashboard():
    community_user_count = db.session.scalar(
        select(func.count(User.id)).where(User.role == "resident")
    )
    officer_count = db.session.scalar(
        select(func.count(User.id)).where(User.role == "officer")
    )
    active_officer_count = db.session.scalar(
        select(func.count(User.id)).where(
            User.role == "officer",
            User.is_active.is_(True),
        )
    )
    report_status_counts = dict(db.session.execute(
        select(Issue.status, func.count(Issue.id)).group_by(Issue.status)
    ).all())
    report_count = sum(report_status_counts.values())
    reports = db.session.execute(
        select(Issue)
        .options(joinedload(Issue.reporter))
        .order_by(Issue.created_at.desc(), Issue.id.desc())
    ).scalars().all()
    category_labels = dict(ISSUE_CATEGORIES)
    map_reports = [
        {
            "id": report.id,
            "latitude": float(report.latitude),
            "longitude": float(report.longitude),
            "title": report.title,
            "category": category_labels[report.category],
            "severity": report.severity.title(),
            "status": report.status.replace("_", " ").title(),
            "location": ", ".join(
                part for part in (report.locality, report.city) if part
            ),
            "submitted": report.created_at.strftime("%Y-%m-%d %H:%M UTC"),
            "url": url_for("issues.report_detail", issue_id=report.id),
        }
        for report in reports
        if report.latitude is not None and report.longitude is not None
    ]
    active_officers = db.session.execute(
        select(User)
        .where(
            User.role == "officer",
            User.is_active.is_(True),
        )
        .order_by(User.last_name, User.first_name, User.id)
    ).scalars().all()
    access_requests = db.session.execute(
        select(OfficerRegistrationRequest)
        .order_by(
            OfficerRegistrationRequest.created_at.desc(),
            OfficerRegistrationRequest.id.desc(),
        )
    ).scalars().all()
    request_counts = {
        status: db.session.scalar(
            select(func.count(OfficerRegistrationRequest.id)).where(
                OfficerRegistrationRequest.status == status
            )
        )
        for status in ("pending", "approved", "rejected")
    }
    pending_requests = [
        access_request
        for access_request in access_requests
        if access_request.status == "pending"
    ]
    recent_logs = db.session.execute(
        select(AuditLog)
        .options(joinedload(AuditLog.actor), joinedload(AuditLog.issue))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(10)
    ).scalars().all()
    return render_template(
        "dashboards/admin.html",
        officer_count=officer_count,
        active_officer_count=active_officer_count,
        community_user_count=community_user_count,
        report_count=report_count,
        report_status_counts=report_status_counts,
        reports=reports,
        map_reports=map_reports,
        active_officers=active_officers,
        category_labels=category_labels,
        access_requests=access_requests,
        request_counts=request_counts,
        local_activation_url=session.pop("local_officer_activation_url", None),
        map_tile_url=current_app.config["MAP_TILE_URL"],
        map_tile_attribution=current_app.config["MAP_TILE_ATTRIBUTION"],
        map_default_latitude=current_app.config["MAP_DEFAULT_LATITUDE"],
        map_default_longitude=current_app.config["MAP_DEFAULT_LONGITUDE"],
        map_default_zoom=current_app.config["MAP_DEFAULT_ZOOM"],
        approval_form=OfficerRequestApprovalForm(),
        rejection_forms={
            access_request.id: OfficerRequestRejectionForm()
            for access_request in pending_requests
        },
        recent_logs=recent_logs,
    )


@admin_blueprint.route("/admin/officers", methods=["GET", "POST"])
@administrator_required
@limiter.limit("10 per hour")
def officers():
    form = OfficerProvisionForm()
    if form.validate_on_submit():
        email = form.email.data.lower()
        if db.session.scalar(
            select(User.id).where(func.lower(User.email) == email)
        ):
            form.email.errors.append("An account already exists with this email.")
            return _render_officers(create_form=form, status=400)

        officer = User(
            first_name=form.first_name.data.strip(),
            last_name=form.last_name.data.strip(),
            email=email,
            department_area=form.department_area.data.strip(),
            designation=(form.designation.data or "").strip() or None,
            role="officer",
            is_active=form.status.data == "active",
            must_change_password=True,
        )
        officer.set_password(form.password.data)
        db.session.add(officer)
        try:
            db.session.flush()
            db.session.add(AuditLog(
                actor=current_user,
                action="officer.account_created",
                details=(
                    f"user_id={officer.id}; role=officer; "
                    f"active={str(officer.is_active).lower()}"
                ),
            ))
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.email.errors.append("An account already exists with this email.")
            return _render_officers(create_form=form, status=400)
        except SQLAlchemyError:
            db.session.rollback()
            raise

        flash(
            "Officer account created. Share the temporary password securely; "
            "it must be changed at first sign-in.",
            "success",
        )
        return redirect(url_for("admin.officers"))

    if form.is_submitted():
        return _render_officers(create_form=form, status=400)
    return _render_officers()


@admin_blueprint.post("/admin/officers/<int:user_id>/manage")
@administrator_required
@limiter.limit("30 per hour")
def manage_officer(user_id):
    account = db.session.get(User, user_id)
    if account is None:
        abort(404)
    if account.id == current_user.id or account.role == "administrator":
        abort(403)

    form = OfficerAccessForm()
    if not form.validate_on_submit():
        return _render_officers(
            target_form=form,
            target_id=account.id,
            status=400,
        )
    if (
        account.role != "officer"
        and form.role.data == "officer"
        and not form.department_area.data
    ):
        form.department_area.errors.append(
            "Enter the officer's assigned department or area."
        )
        return _render_officers(
            target_form=form,
            target_id=account.id,
            status=400,
        )

    old_role = account.role
    old_active = account.is_active
    old_email = account.email
    old_name = (account.first_name, account.last_name)
    old_department = account.department_area
    old_designation = account.designation
    new_email = form.email.data.strip().lower()
    duplicate = db.session.execute(
        select(User.id).where(
            func.lower(User.email) == new_email,
            User.id != account.id,
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        form.email.errors.append("An account already exists with this email.")
        return _render_officers(
            target_form=form,
            target_id=account.id,
            status=400,
        )

    account.first_name = form.first_name.data.strip()
    account.last_name = form.last_name.data.strip()
    account.email = new_email
    account.role = form.role.data
    account.is_active = form.is_active.data
    account.department_area = (
        form.department_area.data.strip()
        if account.role == "officer"
        else None
    )
    account.designation = (
        (form.designation.data or "").strip() or None
        if account.role == "officer"
        else None
    )
    if old_role != account.role and account.role == "officer":
        account.must_change_password = True

    changed = []
    if old_role != account.role:
        changed.append("role")
    if old_active != account.is_active:
        changed.append("active")
    if old_email != account.email:
        changed.append("email")
    if old_name != (account.first_name, account.last_name):
        changed.append("name")
    if old_department != account.department_area:
        changed.append("department_area")
    if old_designation != account.designation:
        changed.append("designation")
    if changed:
        db.session.add(AuditLog(
            actor=current_user,
            action="officer.account_updated",
            details=(
                f"user_id={account.id}; changed_fields={','.join(changed)}"
            ),
        ))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.email.errors.append("An account already exists with this email.")
            return _render_officers(
                target_form=form,
                target_id=account.id,
                status=400,
            )
        except SQLAlchemyError:
            db.session.rollback()
            raise
        flash("Account details and access were updated.", "success")
    else:
        flash("No account changes were made.", "info")
    return redirect(url_for("admin.officers"))


@admin_blueprint.post(
    "/admin/officer-requests/<int:request_id>/approve"
)
@administrator_required
@limiter.limit("30 per hour")
def approve_officer_request(request_id):
    form = OfficerRequestApprovalForm()
    if not form.validate_on_submit():
        abort(400)

    access_request = db.session.get(OfficerRegistrationRequest, request_id)
    if access_request is None:
        abort(404)
    if access_request.status != "pending":
        abort(409)
    if access_request.email.casefold() == current_user.email.casefold():
        abort(403)

    is_local = (
        current_app.config.get("ENVIRONMENT") == "development"
        or current_app.config.get("TESTING")
    )
    email_configured = bool(
        current_app.config.get("SMTP_HOST")
        and current_app.config.get("SMTP_FROM")
    )
    if not email_configured and not is_local:
        flash(
            "Configure SMTP delivery before approving requests in this environment.",
            "error",
        )
        return redirect(url_for("admin.dashboard"))
    if db.session.scalar(
        select(User.id).where(func.lower(User.email) == access_request.email)
    ):
        flash(
            "An account already uses this email. The request cannot be approved.",
            "error",
        )
        return redirect(url_for("admin.dashboard"))

    name_parts = access_request.full_name.split()
    first_name, last_name = name_parts[0], " ".join(name_parts[1:])
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    officer = User(
        first_name=first_name,
        last_name=last_name,
        email=access_request.email,
        role="officer",
        is_active=False,
        department_area=access_request.department,
        designation=access_request.designation,
        activation_token_hash=token_hash,
        activation_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    access_request.status = "approved"
    access_request.reviewed_at = datetime.now(timezone.utc)
    access_request.reviewer = current_user
    access_request.account = officer
    access_request.password_hash = None
    db.session.add_all([
        officer,
        AuditLog(
            actor=current_user,
            action="officer.request_approved",
            details=f"request_id={access_request.id}",
        ),
    ])
    email_failed = False
    try:
        db.session.flush()
        activation_url = (
            f"{current_app.config['PUBLIC_BASE_URL'].rstrip('/')}"
            f"{url_for('auth.officer_activate')}#token={token}"
        )
        if email_configured:
            try:
                send_officer_activation_email(access_request.email, activation_url)
            except (OSError, RuntimeError, smtplib.SMTPException):
                logger.warning("Officer activation email delivery failed.")
                if not is_local:
                    db.session.rollback()
                    flash(
                        "Approval was not saved because activation email delivery failed.",
                        "error",
                    )
                    return redirect(url_for("admin.dashboard"))
                email_failed = True
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(
            "The request could not be approved because an account with that "
            "email already exists.",
            "error",
        )
        return redirect(url_for("admin.dashboard"))
    except SQLAlchemyError:
        db.session.rollback()
        raise

    if not email_configured or email_failed:
        session["local_officer_activation_url"] = activation_url
    if email_failed:
        flash(
            "Email delivery failed. Use the local-development activation link "
            "below to share with the applicant.",
            "warning",
        )
    else:
        flash("Officer access request approved.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_blueprint.post(
    "/admin/officer-requests/<int:request_id>/activation"
)
@administrator_required
@limiter.limit("10 per hour")
def resend_officer_activation(request_id):
    form = OfficerRequestApprovalForm()
    if not form.validate_on_submit():
        abort(400)

    access_request = db.session.get(OfficerRegistrationRequest, request_id)
    if access_request is None:
        abort(404)
    officer = access_request.account
    if (
        access_request.status != "approved"
        or officer is None
        or officer.role != "officer"
        or officer.is_active
    ):
        abort(409)

    is_local = (
        current_app.config.get("ENVIRONMENT") == "development"
        or current_app.config.get("TESTING")
    )
    email_configured = bool(
        current_app.config.get("SMTP_HOST")
        and current_app.config.get("SMTP_FROM")
    )
    if not email_configured and not is_local:
        flash(
            "Configure SMTP delivery before issuing activation links in this environment.",
            "error",
        )
        return redirect(url_for("admin.dashboard"))

    token = secrets.token_urlsafe(32)
    officer.activation_token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()
    officer.activation_token_expires_at = datetime.now(timezone.utc) + timedelta(
        hours=24
    )
    activation_url = (
        f"{current_app.config['PUBLIC_BASE_URL'].rstrip('/')}"
        f"{url_for('auth.officer_activate')}#token={token}"
    )
    email_failed = False
    try:
        if email_configured:
            send_officer_activation_email(access_request.email, activation_url)
    except (OSError, RuntimeError, smtplib.SMTPException):
        logger.warning("Officer activation email delivery failed.")
        if not is_local:
            db.session.rollback()
            flash("Activation link was not issued because email delivery failed.", "error")
            return redirect(url_for("admin.dashboard"))
        email_failed = True

    db.session.add(AuditLog(
        actor=current_user,
        action="officer.activation_resent",
        details=f"request_id={access_request.id}",
    ))
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    if not email_configured or email_failed:
        session["local_officer_activation_url"] = activation_url
    if email_failed:
        flash(
            "Email delivery failed. Use the local-development activation link "
            "below to share with the applicant.",
            "warning",
        )
    else:
        flash("A new officer activation link was issued.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_blueprint.post(
    "/admin/officer-requests/<int:request_id>/reject"
)
@administrator_required
@limiter.limit("30 per hour")
def reject_officer_request(request_id):
    form = OfficerRequestRejectionForm()
    if not form.validate_on_submit():
        abort(400)

    access_request = db.session.get(OfficerRegistrationRequest, request_id)
    if access_request is None:
        abort(404)
    if access_request.status != "pending":
        abort(409)

    access_request.status = "rejected"
    access_request.rejection_reason = form.reason.data
    access_request.reviewed_at = datetime.now(timezone.utc)
    access_request.reviewer = current_user
    access_request.password_hash = None
    db.session.add(AuditLog(
        actor=current_user,
        action="officer.request_rejected",
        details=f"request_id={access_request.id}",
    ))
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    flash("Officer access request rejected.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_blueprint.get("/admin/audit-logs")
@administrator_required
def audit_logs():
    logs = db.session.execute(
        select(AuditLog)
        .options(joinedload(AuditLog.actor), joinedload(AuditLog.issue))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(100)
    ).scalars().all()
    return render_template("dashboards/admin_audit_logs.html", logs=logs)
