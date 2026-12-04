from pathlib import Path

from flask_migrate import upgrade
from sqlalchemy import inspect
from sqlalchemy import text

from app import create_app
from extensions import db
from models import (
    Comment,
    Issue,
    IssueUpdate,
    OfficerRegistrationRequest,
    User,
)


def test_migration_chain_creates_comments_and_persists_records(tmp_path):
    database_file = tmp_path / "civiclens-migrations.db"
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "migration-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_file.as_posix()}",
    })
    migrations_directory = Path(__file__).resolve().parents[1] / "migrations"

    try:
        with app.app_context():
            upgrade(directory=str(migrations_directory))
            inspector = inspect(db.engine)
            assert "comments" in inspector.get_table_names()
            assert "issue_updates" in inspector.get_table_names()
            assert "officer_registration_requests" in inspector.get_table_names()
            user_columns = {
                column["name"] for column in inspector.get_columns("users")
            }
            assert "department_area" in user_columns
            assert "designation" in user_columns
            assert "must_change_password" in user_columns
            assert "activation_token_hash" in user_columns
            assert "activation_token_expires_at" in user_columns
            user_indexes = {
                index["name"] for index in inspector.get_indexes("users")
            }
            assert "uq_users_single_administrator" in user_indexes
            request_columns = {
                column["name"]
                for column in inspector.get_columns("officer_registration_requests")
            }
            assert "reason" in request_columns
            issue_columns = {
                column["name"] for column in inspector.get_columns("issues")
            }
            assert "image_key" in issue_columns

            user = User(
                email="migration@example.com",
                first_name="Migration",
                last_name="Resident",
                role="resident",
            )
            user.set_password("MigrationPassword123")
            officer = User(
                email="migration-officer@example.com",
                first_name="Migration",
                last_name="Officer",
                role="officer",
            )
            officer.set_password("OfficerPassword123!")
            issue = Issue(
                reporter=user,
                title="Persisted report",
                description="Report content survives a session reload.",
                category="garbage",
                severity="medium",
                status="under_review",
                city="Kota",
                locality="Dadabari",
            )
            comment = Comment(
                issue=issue,
                author=user,
                content="Persisted comment.",
            )
            update = IssueUpdate(
                issue=issue,
                author=officer,
                status="under_review",
                message="The report is being reviewed.",
            )
            access_request = OfficerRegistrationRequest(
                full_name="Pending Applicant",
                email="pending@example.com",
                department="Public Works",
                designation="Field Officer",
                reason="Application reason survives migration.",
                password_hash="hashed-password-value",
                status="pending",
            )
            db.session.add_all([
                user,
                officer,
                issue,
                comment,
                update,
                access_request,
            ])
            db.session.commit()
            user_id, issue_id, comment_id, update_id = (
                user.id,
                issue.id,
                comment.id,
                update.id,
            )
            access_request_id = access_request.id

            db.session.remove()
            persisted_comment = db.session.get(Comment, comment_id)
            assert persisted_comment.content == "Persisted comment."
            assert persisted_comment.issue_id == issue_id
            assert persisted_comment.user_id == user_id
            persisted_update = db.session.get(IssueUpdate, update_id)
            assert persisted_update.message == "The report is being reviewed."
            assert persisted_update.author.role == "officer"
            assert db.session.get(Issue, issue_id).status == "under_review"
            persisted_request = db.session.get(
                OfficerRegistrationRequest,
                access_request_id,
            )
            assert persisted_request.status == "pending"
            assert persisted_request.email == "pending@example.com"
            assert persisted_request.reason == "Application reason survives migration."
            assert persisted_request.password_hash == "hashed-password-value"

            db.session.delete(db.session.get(Issue, issue_id))
            db.session.commit()
            assert db.session.get(Comment, comment_id) is None
            assert db.session.get(IssueUpdate, update_id) is None
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()


def test_existing_reports_without_coordinates_survive_migrations(tmp_path):
    database_file = tmp_path / "civiclens-existing-reports.db"
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "migration-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_file.as_posix()}",
    })
    migrations_directory = Path(__file__).resolve().parents[1] / "migrations"

    try:
        with app.app_context():
            upgrade(directory=str(migrations_directory), revision="f59245ef77a2")
            db.session.execute(text("""
                INSERT INTO users (
                    email, first_name, last_name, role, is_active, created_at,
                    password_hash, password_reset_token_hash,
                    password_reset_expires_at
                )
                VALUES (
                    'existing@example.com', 'Existing', 'Resident', 'resident',
                    1, CURRENT_TIMESTAMP, NULL, NULL, NULL
                )
            """))
            user_id = db.session.execute(text(
                "SELECT id FROM users WHERE email = 'existing@example.com'"
            )).scalar_one()
            db.session.execute(text("""
                INSERT INTO issues (
                    user_id, title, description, category, severity, status,
                    city, locality, latitude, longitude, created_at, updated_at
                )
                VALUES (
                    :user_id, 'Coordinate-free report', 'Existing report data',
                    'garbage', 'medium', 'pending', 'Kota', 'Dadabari',
                    NULL, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                )
            """), {"user_id": user_id})
            db.session.commit()
            issue_id = db.session.execute(text(
                "SELECT id FROM issues WHERE title = 'Coordinate-free report'"
            )).scalar_one()

            db.session.remove()
            upgrade(directory=str(migrations_directory), revision="head")

            preserved = db.session.get(Issue, issue_id)
            preserved_user = db.session.get(User, user_id)
            assert preserved.title == "Coordinate-free report"
            assert preserved.latitude is None
            assert preserved.longitude is None
            assert preserved.image_key is None
            assert preserved_user.department_area is None
            assert not preserved_user.must_change_password
            assert "officer_registration_requests" in inspect(db.engine).get_table_names()
            assert preserved_user.designation is None
    finally:
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
