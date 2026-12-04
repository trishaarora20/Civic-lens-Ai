from flask import Blueprint, current_app, render_template, url_for
from flask_login import current_user
from sqlalchemy import func, select

from extensions import db
from models import Issue
from routes.access import roles_required


community_blueprint = Blueprint("community", __name__)
community_member_required = roles_required("resident")


@community_blueprint.get("/community")
@community_member_required
def dashboard():
    report_count = db.session.scalar(
        select(func.count(Issue.id)).where(Issue.user_id == current_user.id)
    )
    status_counts = dict(db.session.execute(
        select(Issue.status, func.count(Issue.id))
        .where(Issue.user_id == current_user.id)
        .group_by(Issue.status)
    ).all())
    recent_reports = db.session.execute(
        select(Issue)
        .where(Issue.user_id == current_user.id)
        .order_by(Issue.created_at.desc(), Issue.id.desc())
        .limit(5)
    ).scalars().all()
    return render_template(
        "dashboards/community.html",
        report_count=report_count,
        status_counts=status_counts,
        recent_reports=recent_reports,
    )


@community_blueprint.get("/community/map")
@community_member_required
def issue_map():
    reports = db.session.execute(
        select(Issue)
        .where(Issue.latitude.is_not(None), Issue.longitude.is_not(None))
        .order_by(Issue.created_at.desc(), Issue.id.desc())
    ).scalars().all()
    map_reports = [
        {
            "latitude": round(float(report.latitude), 3),
            "longitude": round(float(report.longitude), 3),
            "title": report.title,
            "category": report.category.replace("_", " ").title(),
            "status": report.status.replace("_", " ").title(),
            "location": ", ".join(
                part for part in (report.locality, report.city) if part
            ),
            "url": url_for("issues.report_detail", issue_id=report.id),
        }
        for report in reports
    ]
    return render_template(
        "dashboards/community_map.html",
        map_reports=map_reports,
        map_tile_url=current_app.config["MAP_TILE_URL"],
        map_tile_attribution=current_app.config["MAP_TILE_ATTRIBUTION"],
        map_default_latitude=current_app.config["MAP_DEFAULT_LATITUDE"],
        map_default_longitude=current_app.config["MAP_DEFAULT_LONGITUDE"],
        map_default_zoom=current_app.config["MAP_DEFAULT_ZOOM"],
    )
