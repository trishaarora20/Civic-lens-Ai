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
from flask_login import current_user
from sqlalchemy import func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from extensions import db, limiter
from forms import (
    ISSUE_CATEGORIES,
    ISSUE_SEVERITIES,
    OFFICER_REPORT_STATUSES,
    OfficerReportUpdateForm,
)
from models import AuditLog, Issue, IssueUpdate
from routes.access import roles_required


officers_blueprint = Blueprint("officers", __name__)
officer_required = roles_required("officer")
_status_labels = dict(OFFICER_REPORT_STATUSES)


def _find_issue(issue_id):
    issue = db.session.get(Issue, issue_id)
    if issue is None:
        abort(404)
    return issue


@officers_blueprint.get("/officer")
@officers_blueprint.get("/officer/dashboard")
@officer_required
def dashboard():
    total_reports = db.session.scalar(select(func.count(Issue.id)))
    status_counts = dict(db.session.execute(
        select(Issue.status, func.count(Issue.id)).group_by(Issue.status)
    ).all())
    reports = db.session.execute(
        select(Issue)
        .options(joinedload(Issue.reporter))
        .order_by(Issue.created_at.desc(), Issue.id.desc())
    ).scalars().all()
    return render_template(
        "dashboards/officer.html",
        reports=reports,
        total_reports=total_reports,
        status_counts=status_counts,
    )


@officers_blueprint.get("/officer/map")
@officer_required
def issue_map():
    categories = dict(ISSUE_CATEGORIES)
    severities = dict(ISSUE_SEVERITIES)
    statuses = {
        "pending": "Pending",
        **dict(OFFICER_REPORT_STATUSES),
    }
    category = request.args.get("category", "").strip()
    severity = request.args.get("severity", "").strip()
    status = request.args.get("status", "").strip()
    locality = request.args.get("locality", "").strip()

    if category and category not in categories:
        abort(400)
    if severity and severity not in severities:
        abort(400)
    if status and status not in statuses:
        abort(400)
    if len(locality) > 120:
        abort(400)

    statement = select(Issue).where(
        Issue.latitude.is_not(None),
        Issue.longitude.is_not(None),
    )
    if category:
        statement = statement.where(Issue.category == category)
    if severity:
        statement = statement.where(Issue.severity == severity)
    if status:
        statement = statement.where(Issue.status == status)
    if locality:
        statement = statement.where(
            or_(
                Issue.locality.contains(locality, autoescape=True),
                Issue.city.contains(locality, autoescape=True),
            )
        )

    reports = db.session.execute(
        statement.order_by(Issue.created_at.desc(), Issue.id.desc())
    ).scalars().all()
    map_reports = [
        {
            "id": report.id,
            "latitude": float(report.latitude),
            "longitude": float(report.longitude),
            "title": report.title,
            "category": categories[report.category],
            "severity": severities[report.severity],
            "status": statuses[report.status],
            "location": ", ".join(
                part for part in (report.locality, report.city) if part
            ),
            "submitted": report.created_at.strftime("%Y-%m-%d %H:%M UTC"),
            "url": url_for("officers.review_report", issue_id=report.id),
        }
        for report in reports
    ]
    return render_template(
        "dashboards/officer_map.html",
        map_reports=map_reports,
        categories=ISSUE_CATEGORIES,
        severities=ISSUE_SEVERITIES,
        statuses=tuple(statuses.items()),
        selected_category=category,
        selected_severity=severity,
        selected_status=status,
        locality=locality,
        map_tile_url=current_app.config["MAP_TILE_URL"],
        map_tile_attribution=current_app.config["MAP_TILE_ATTRIBUTION"],
        map_default_latitude=current_app.config["MAP_DEFAULT_LATITUDE"],
        map_default_longitude=current_app.config["MAP_DEFAULT_LONGITUDE"],
        map_default_zoom=current_app.config["MAP_DEFAULT_ZOOM"],
    )


@officers_blueprint.route(
    "/officer/reports/<int:issue_id>",
    methods=["GET", "POST"],
)
@officer_required
@limiter.limit("30 per hour")
def review_report(issue_id):
    report = _find_issue(issue_id)
    form = OfficerReportUpdateForm()
    if form.validate_on_submit():
        old_status = report.status
        new_status = form.status.data
        update = IssueUpdate(
            issue=report,
            author=current_user,
            status=new_status,
            message=form.message.data,
        )
        report.status = new_status
        db.session.add(update)
        try:
            db.session.flush()
            db.session.add(AuditLog(
                actor=current_user,
                issue=report,
                action=(
                    "issue.status_changed"
                    if old_status != new_status
                    else "issue.progress_update"
                ),
                details=(
                    f"status={old_status}->{new_status}; "
                    f"issue_update_id={update.id}"
                ),
            ))
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise

        flash("The report progress update was recorded.", "success")
        return redirect(url_for("officers.review_report", issue_id=report.id))

    if not form.is_submitted():
        form.status.data = (
            report.status
            if report.status in _status_labels
            else "under_review"
        )
    updates = db.session.execute(
        select(IssueUpdate)
        .options(joinedload(IssueUpdate.author))
        .where(IssueUpdate.issue_id == report.id)
        .order_by(IssueUpdate.created_at.desc(), IssueUpdate.id.desc())
    ).scalars().all()
    return render_template(
        "dashboards/officer_review.html",
        report=report,
        form=form,
        updates=updates,
        status_labels=_status_labels,
    ), 400 if form.is_submitted() else 200
