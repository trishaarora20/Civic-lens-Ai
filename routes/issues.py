from io import BytesIO
import logging

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    send_file,
    url_for,
)
from flask_login import current_user
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from extensions import db, limiter
from forms import (
    ISSUE_CATEGORIES,
    CommentDeleteForm,
    CommentForm,
    IssueDeleteForm,
    IssueForm,
)
from models import Comment, Issue, IssueUpdate
from routes.access import roles_required
from services.image_storage import (
    IMAGE_KEY_PATTERN,
    ImageStorageError,
    ImageStorageNotConfigured,
    get_image_storage,
    new_image_key,
)
from services.image_uploads import (
    ImageTooLargeError,
    InvalidImageError,
    normalize_image_upload,
)


issues_blueprint = Blueprint("issues", __name__)
logger = logging.getLogger(__name__)
community_member_required = roles_required("resident")
CATEGORY_LABELS = dict(ISSUE_CATEGORIES)
IMAGE_MIME_TYPES = {
    "jpg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def _find_issue(issue_id):
    issue = db.session.get(Issue, issue_id)
    if issue is None:
        abort(404)
    return issue


def _require_editable_owner(issue):
    if issue.user_id != current_user.id or issue.status != "pending":
        abort(403)


def _render_form(form, title, issue=None):
    return render_template(
        "issues/form.html",
        form=form,
        page_title=title,
        issue=issue,
        category_labels=CATEGORY_LABELS,
        map_tile_url=current_app.config["MAP_TILE_URL"],
        map_tile_attribution=current_app.config["MAP_TILE_ATTRIBUTION"],
        map_default_latitude=current_app.config["MAP_DEFAULT_LATITUDE"],
        map_default_longitude=current_app.config["MAP_DEFAULT_LONGITUDE"],
        map_default_zoom=current_app.config["MAP_DEFAULT_ZOOM"],
    )


def _report_rows(user_id=None):
    comment_count = (
        select(func.count(Comment.id))
        .where(Comment.issue_id == Issue.id)
        .correlate(Issue)
        .scalar_subquery()
    )
    statement = (
        select(Issue, comment_count.label("comment_count"))
        .options(joinedload(Issue.reporter))
        .order_by(Issue.created_at.desc(), Issue.id.desc())
    )
    if user_id is not None:
        statement = statement.where(Issue.user_id == user_id)
    return db.session.execute(statement).all()


def _render_report_detail(report, comment_form=None, status=200):
    comments = db.session.execute(
        select(Comment)
        .options(joinedload(Comment.author))
        .where(Comment.issue_id == report.id)
        .order_by(Comment.created_at.asc(), Comment.id.asc())
    ).scalars().all()
    updates = db.session.execute(
        select(IssueUpdate)
        .options(joinedload(IssueUpdate.author))
        .where(IssueUpdate.issue_id == report.id)
        .order_by(IssueUpdate.created_at.asc(), IssueUpdate.id.asc())
    ).scalars().all()
    can_manage = (
        current_user.is_authenticated
        and current_user.role == "resident"
        and report.user_id == current_user.id
        and report.status == "pending"
    )
    return render_template(
        "issues/detail.html",
        report=report,
        category_labels=CATEGORY_LABELS,
        can_manage=can_manage,
        delete_form=IssueDeleteForm(),
        comment_form=comment_form or CommentForm(),
        comment_delete_form=CommentDeleteForm(),
        comments=comments,
        updates=updates,
    ), status


def _get_uploaded_image(form):
    upload = form.image.data
    if upload is None or not upload.filename:
        return None, None

    content, extension = normalize_image_upload(
        upload.stream,
        current_app.config["MAX_IMAGE_UPLOAD_BYTES"],
    )
    storage = get_image_storage()
    image_key = new_image_key(extension)
    storage.save(image_key, content)
    return storage, image_key


def _discard_image(storage, image_key):
    if storage is None or image_key is None:
        return
    try:
        storage.delete(image_key)
    except ImageStorageError:
        logger.exception("Could not clean up an unused issue image.")


def _image_errors(form):
    try:
        return _get_uploaded_image(form)
    except (InvalidImageError, ImageTooLargeError) as error:
        form.image.errors.append(str(error))
    except ImageStorageNotConfigured:
        logger.error("Issue image storage is not configured.")
        abort(503)
    except ImageStorageError:
        logger.exception("Could not store an issue image.")
        form.image.errors.append("The photograph could not be stored. Please try again.")
    return None, None


@issues_blueprint.get("/reports")
def public_reports():
    reports = _report_rows()
    return render_template(
        "issues/index.html",
        reports=reports,
        category_labels=CATEGORY_LABELS,
    )


@issues_blueprint.get("/my-reports")
@community_member_required
def my_reports():
    reports = _report_rows(current_user.id)
    return render_template(
        "issues/my_reports.html",
        reports=reports,
        category_labels=CATEGORY_LABELS,
    )


@issues_blueprint.route("/reports/new", methods=["GET", "POST"])
@community_member_required
def create_report():
    form = IssueForm()
    if not form.city.data:
        form.city.data = current_app.config["CITY_NAME"]

    if form.validate_on_submit():
        storage, image_key = _image_errors(form)
        if form.image.errors:
            return _render_form(form, "Report an issue"), 400

        report = Issue(
            user_id=current_user.id,
            title=form.title.data,
            description=form.description.data,
            category=form.category.data,
            severity=form.severity.data,
            city=form.city.data,
            locality=form.locality.data,
            latitude=form.latitude.data,
            longitude=form.longitude.data,
            status="pending",
            image_key=image_key,
        )
        db.session.add(report)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            _discard_image(storage, image_key)
            raise

        flash("Your issue report has been submitted.", "success")
        return redirect(url_for("issues.report_detail", issue_id=report.id))

    return _render_form(form, "Report an issue")


@issues_blueprint.get("/reports/<int:issue_id>")
def report_detail(issue_id):
    report = _find_issue(issue_id)
    return _render_report_detail(report)


@issues_blueprint.post("/reports/<int:issue_id>/comments")
@limiter.limit("10 per hour")
@community_member_required
def add_comment(issue_id):
    report = _find_issue(issue_id)
    form = CommentForm()
    if not form.validate_on_submit():
        return _render_report_detail(report, form, status=400)

    comment = Comment(
        issue_id=report.id,
        user_id=current_user.id,
        content=form.content.data,
    )
    db.session.add(comment)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    flash("Your comment was added.", "success")
    return redirect(url_for("issues.report_detail", issue_id=report.id, _anchor="comments"))


@issues_blueprint.post(
    "/reports/<int:issue_id>/comments/<int:comment_id>/delete"
)
@limiter.limit("20 per hour")
@community_member_required
def delete_comment(issue_id, comment_id):
    report = _find_issue(issue_id)
    comment = db.session.get(Comment, comment_id)
    if comment is None or comment.issue_id != report.id:
        abort(404)
    if comment.user_id != current_user.id:
        abort(403)

    form = CommentDeleteForm()
    if not form.validate_on_submit():
        abort(400)

    db.session.delete(comment)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    flash("Your comment was deleted.", "success")
    return redirect(url_for("issues.report_detail", issue_id=report.id, _anchor="comments"))


@issues_blueprint.route("/reports/<int:issue_id>/edit", methods=["GET", "POST"])
@community_member_required
def edit_report(issue_id):
    report = _find_issue(issue_id)
    _require_editable_owner(report)
    form = IssueForm(obj=report)

    if form.validate_on_submit():
        storage, image_key = _image_errors(form)
        if form.image.errors:
            return _render_form(form, "Edit report", report), 400

        previous_image_key = report.image_key
        report.title = form.title.data
        report.description = form.description.data
        report.category = form.category.data
        report.severity = form.severity.data
        report.city = form.city.data
        report.locality = form.locality.data
        report.latitude = form.latitude.data
        report.longitude = form.longitude.data
        if image_key is not None:
            report.image_key = image_key
        elif form.remove_image.data:
            report.image_key = None

        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            _discard_image(storage, image_key)
            raise

        if previous_image_key != report.image_key:
            _discard_image(storage or _storage_for_existing_image(), previous_image_key)
        flash("Your issue report has been updated.", "success")
        return redirect(url_for("issues.report_detail", issue_id=report.id))

    return _render_form(form, "Edit report", report)


@issues_blueprint.post("/reports/<int:issue_id>/delete")
@community_member_required
def delete_report(issue_id):
    report = _find_issue(issue_id)
    _require_editable_owner(report)
    form = IssueDeleteForm()
    if not form.validate_on_submit():
        abort(400)

    image_key = report.image_key
    db.session.delete(report)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        raise

    if image_key:
        try:
            get_image_storage().delete(image_key)
        except ImageStorageNotConfigured:
            logger.error("Issue image storage is not configured for image cleanup.")
        except ImageStorageError:
            logger.exception("Could not clean up a deleted issue image.")
    flash("Your issue report has been deleted.", "success")
    return redirect(url_for("issues.public_reports"))


def _storage_for_existing_image():
    try:
        return get_image_storage()
    except ImageStorageNotConfigured:
        logger.error("Issue image storage is not configured for image cleanup.")
        return None


@issues_blueprint.get("/reports/<int:issue_id>/image")
def report_image(issue_id):
    report = _find_issue(issue_id)
    image_key = report.image_key
    if not image_key or not IMAGE_KEY_PATTERN.fullmatch(image_key):
        abort(404)

    try:
        content = get_image_storage().read(image_key)
    except FileNotFoundError:
        abort(404)
    except ImageStorageNotConfigured:
        logger.error("Issue image storage is not configured.")
        abort(503)
    except ImageStorageError:
        logger.exception("Could not read an issue image.")
        abort(503)

    extension = image_key.rsplit(".", 1)[1]
    return send_file(
        BytesIO(content),
        mimetype=IMAGE_MIME_TYPES[extension],
        download_name=f"issue-image.{extension}",
        as_attachment=False,
        max_age=0,
    )
