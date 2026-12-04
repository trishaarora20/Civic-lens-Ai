from app import create_app
from extensions import db
from models import AuditLog, Issue, User, Vote
from sqlalchemy.exc import IntegrityError
from datetime import datetime, timedelta, timezone
import hashlib
import re
import pytest
from urllib.parse import parse_qs, urlparse


@pytest.fixture
def database_app():
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "PUBLIC_BASE_URL": "http://127.0.0.1:5000",
    })

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_landing_page():
    app = create_app({"TESTING": True, "SECRET_KEY": "test-secret"})

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    assert b"CivicLens AI" in response.data


def test_health_endpoint():
    app = create_app({"TESTING": True, "SECRET_KEY": "test-secret"})

    with app.test_client() as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_security_headers_are_present():
    app = create_app({"TESTING": True, "SECRET_KEY": "test-secret"})

    with app.test_client() as client:
        response = client.get("/health")

    assert "Content-Security-Policy" in response.headers
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_login_page_layout():
    app = create_app({"TESTING": True, "SECRET_KEY": "test-secret"})

    with app.test_client() as client:
        response = client.get("/login")

    assert response.status_code == 200
    assert b"Community login" in response.data
    assert b"Officer login" in response.data


def test_register_page_layout():
    app = create_app({"TESTING": True, "SECRET_KEY": "test-secret"})

    with app.test_client() as client:
        response = client.get("/register")

    assert response.status_code == 200
    assert b"Create your account" in response.data


def csrf_token(client, page):
    response = client.get(page)
    match = re.search(
        rb'name="csrf_token"[^>]*value="([^"]+)"',
        response.data,
    )
    assert match is not None
    return match.group(1).decode("utf-8")


def test_registration_hashes_password_and_logs_in(database_app):
    with database_app.test_client() as client:
        token = csrf_token(client, "/register")
        response = client.post("/register", data={
            "csrf_token": token,
            "first_name": "Asha",
            "last_name": "Sharma",
            "email": "Asha.Example@Email.com",
            "password": "StrongPassword123",
            "role": "administrator",
        })

    assert response.status_code == 302
    with database_app.app_context():
        user = User.query.filter_by(email="asha.example@email.com").first()
        assert user is not None
        assert user.role == "resident"
        assert user.password_hash != "StrongPassword123"
        assert user.check_password("StrongPassword123")


def test_registration_login_logout_login_survives_app_restart(tmp_path):
    database_path = tmp_path / "civiclens-auth-regression.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    config = {
        "TESTING": True,
        "SECRET_KEY": "stable-test-secret",
        "SQLALCHEMY_DATABASE_URI": database_url,
    }

    first_app = create_app(config)
    with first_app.app_context():
        db.create_all()

    with first_app.test_client() as client:
        token = csrf_token(client, "/register")
        registration = client.post("/register", data={
            "csrf_token": token,
            "first_name": "Persistent",
            "last_name": "Resident",
            "email": "persistent@example.com",
            "password": "PersistentPassword123!",
        })
        assert registration.status_code == 302
        assert client.get("/account").status_code == 200

        token = csrf_token(client, "/account")
        assert client.post("/logout", data={"csrf_token": token}).status_code == 302
        assert client.get("/account").status_code == 302

        token = csrf_token(client, "/login")
        login_again = client.post("/login", data={
            "csrf_token": token,
            "email": "persistent@example.com",
            "password": "PersistentPassword123!",
        })
        assert login_again.status_code == 302
        assert client.get("/account").status_code == 200

    with first_app.app_context():
        db.session.remove()
        db.engine.dispose()

    restarted_app = create_app(config)
    with restarted_app.app_context():
        user = User.query.filter_by(email="persistent@example.com").one()
        assert user.password_hash is not None
        assert user.check_password("PersistentPassword123!")

    with restarted_app.test_client() as client:
        token = csrf_token(client, "/login")
        login_after_restart = client.post("/login", data={
            "csrf_token": token,
            "email": "persistent@example.com",
            "password": "PersistentPassword123!",
        })
        assert login_after_restart.status_code == 302
        assert client.get("/account").status_code == 200


def test_duplicate_email_is_rejected(database_app):
    with database_app.app_context():
        user = User(
            email="duplicate@example.com",
            first_name="Existing",
            last_name="User",
            role="resident",
            is_active=True,
        )
        user.set_password("ExistingPassword123")
        db.session.add(user)
        db.session.commit()

    with database_app.test_client() as client:
        token = csrf_token(client, "/register")
        response = client.post("/register", data={
            "csrf_token": token,
            "first_name": "Other",
            "last_name": "User",
            "email": "duplicate@example.com",
            "password": "StrongPassword123",
        })

    assert b"An account already exists" in response.data


def test_login_logout_and_invalid_credentials(database_app):
    with database_app.app_context():
        user = User(
            email="login@example.com",
            first_name="Login",
            last_name="User",
            role="resident",
            is_active=True,
        )
        user.set_password("CorrectPassword123")
        db.session.add(user)
        db.session.commit()

    with database_app.test_client() as client:
        token = csrf_token(client, "/login")
        invalid = client.post("/login", data={
            "csrf_token": token,
            "email": "login@example.com",
            "password": "WrongPassword",
        })
        assert b"Invalid email or password" in invalid.data

        token = csrf_token(client, "/login")
        valid = client.post("/login", data={
            "csrf_token": token,
            "email": "login@example.com",
            "password": "CorrectPassword123",
        })
        assert valid.status_code == 302
        assert client.get("/account").status_code == 200

        logout_token = csrf_token(client, "/account")
        logout = client.post("/logout", data={"csrf_token": logout_token})
        assert logout.status_code == 302
        assert client.get("/account").status_code == 302


def test_resident_cannot_access_admin_route(database_app):
    with database_app.app_context():
        user = User(
            email="resident@example.com",
            first_name="Resident",
            last_name="User",
            role="resident",
            is_active=True,
        )
        user.set_password("ResidentPassword123")
        db.session.add(user)
        db.session.commit()

    with database_app.test_client() as client:
        token = csrf_token(client, "/community/login")
        client.post("/community/login", data={
            "csrf_token": token,
            "email": "resident@example.com",
            "password": "ResidentPassword123",
        })
        assert client.get("/admin/check").status_code == 403


def test_administrator_can_access_admin_route(database_app):
    with database_app.app_context():
        user = User(
            email="admin@example.com",
            first_name="Admin",
            last_name="User",
            role="administrator",
            is_active=True,
        )
        user.set_password("AdminPassword123")
        db.session.add(user)
        db.session.commit()

    with database_app.test_client() as client:
        token = csrf_token(client, "/admin/login")
        client.post("/admin/login", data={
            "csrf_token": token,
            "email": "admin@example.com",
            "password": "AdminPassword123",
        })
        response = client.get("/admin/check")

    assert response.status_code == 200
    assert response.get_json()["role"] == "administrator"


def test_csrf_rejects_state_changing_requests(database_app):
    with database_app.test_client() as client:
        response = client.post("/register", data={
            "first_name": "Asha",
            "last_name": "Sharma",
            "email": "asha@example.com",
            "password": "StrongPassword123",
        })

    assert response.status_code == 400


def test_cli_provisions_admin_outside_public_registration(database_app):
    runner = database_app.test_cli_runner()
    result = runner.invoke(args=[
        "provision-admin",
        "--email", "first-admin@example.com",
        "--name", "First Admin",
    ], input="FirstAdminPassword123!\nFirstAdminPassword123!\n")

    assert result.exit_code == 0, result.output
    assert "FirstAdminPassword123!" not in result.output
    with database_app.app_context():
        admin = User.query.filter_by(email="first-admin@example.com").first()
        assert admin is not None
        assert admin.role == "administrator"


def create_reset_user():
    user = User(
        email="reset@example.com",
        first_name="Reset",
        last_name="User",
        role="resident",
        is_active=True,
    )
    user.set_password("OldPassword123!")
    db.session.add(user)
    db.session.commit()
    return user


def test_forgot_password_is_generic_and_stores_only_token_hash(
    database_app, monkeypatch
):
    sent = {}

    def capture_email(recipient, reset_url):
        sent["recipient"] = recipient
        sent["url"] = reset_url

    monkeypatch.setattr("routes.auth.send_password_reset_email", capture_email)
    with database_app.app_context():
        create_reset_user()

    with database_app.test_client() as client:
        token = csrf_token(client, "/forgot-password")
        response = client.post(
            "/forgot-password",
            data={"csrf_token": token, "email": "reset@example.com"},
            follow_redirects=True,
        )

        assert b"If an account exists for that email" in response.data

        token = csrf_token(client, "/forgot-password")
        missing_user_response = client.post(
            "/forgot-password",
            data={"csrf_token": token, "email": "missing@example.com"},
            follow_redirects=True,
        )
        assert b"If an account exists for that email" in missing_user_response.data

    assert sent["recipient"] == "reset@example.com"
    raw_token = parse_qs(urlparse(sent["url"]).fragment)["token"][0]
    assert urlparse(sent["url"]).path.endswith("/reset-password")
    assert sent["url"].startswith("http://127.0.0.1:5000/reset-password#token=")
    assert not urlparse(sent["url"]).query
    with database_app.app_context():
        user = User.query.filter_by(email="reset@example.com").first()
        assert user.password_reset_token_hash == hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()
        assert raw_token not in user.password_reset_token_hash
        assert user.password_reset_expires_at is not None


def test_email_delivery_failure_keeps_response_generic_and_clears_token(
    database_app, monkeypatch, caplog
):
    def fail_email(recipient, reset_url):
        raise RuntimeError("private SMTP failure detail")

    monkeypatch.setattr("routes.auth.send_password_reset_email", fail_email)
    with database_app.app_context():
        create_reset_user()

    with database_app.test_client() as client:
        token = csrf_token(client, "/forgot-password")
        response = client.post(
            "/forgot-password",
            data={"csrf_token": token, "email": "reset@example.com"},
            follow_redirects=True,
        )

    assert response.status_code == 200
    assert b"If an account exists for that email" in response.data
    assert "private SMTP failure detail" not in caplog.text
    with database_app.app_context():
        user = User.query.filter_by(email="reset@example.com").first()
        assert user.password_reset_token_hash is None
        assert user.password_reset_expires_at is None


def test_password_reset_accepts_token_once_and_updates_password(database_app):
    raw_token = "one-time-reset-token"
    with database_app.app_context():
        user = create_reset_user()
        original_hash = user.password_hash
        user.password_reset_token_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()
        user.password_reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        db.session.commit()

    reset_path = "/reset-password"
    with database_app.test_client() as client:
        token = csrf_token(client, reset_path)
        response = client.post(reset_path, data={
            "csrf_token": token,
            "reset_token": raw_token,
            "password": "NewStrongPassword123!",
            "confirm_password": "NewStrongPassword123!",
        })
        assert response.status_code == 302
        token = csrf_token(client, reset_path)
        assert client.post(reset_path, data={
            "csrf_token": token,
            "reset_token": raw_token,
            "password": "NewStrongPassword123!",
            "confirm_password": "NewStrongPassword123!",
        }).status_code == 400

        token = csrf_token(client, "/login")
        old_password_login = client.post("/login", data={
            "csrf_token": token,
            "email": "reset@example.com",
            "password": "OldPassword123!",
        })
        assert b"Invalid email or password" in old_password_login.data

        token = csrf_token(client, "/login")
        new_password_login = client.post("/login", data={
            "csrf_token": token,
            "email": "reset@example.com",
            "password": "NewStrongPassword123!",
        })
        assert new_password_login.status_code == 302

    with database_app.app_context():
        user = User.query.filter_by(email="reset@example.com").first()
        assert user.password_hash != original_hash
        assert user.check_password("NewStrongPassword123!")
        assert user.password_reset_token_hash is None
        assert user.password_reset_expires_at is None


def test_password_reset_rejects_invalid_and_expired_tokens(database_app):
    with database_app.app_context():
        user = create_reset_user()
        user.password_reset_token_hash = hashlib.sha256(
            b"expired-reset-token"
        ).hexdigest()
        user.password_reset_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.session.commit()

    with database_app.test_client() as client:
        token = csrf_token(client, "/reset-password")
        assert client.post("/reset-password", data={
            "csrf_token": token,
            "reset_token": "not-a-token",
        }).status_code == 400
        token = csrf_token(client, "/reset-password")
        assert client.post("/reset-password", data={
            "csrf_token": token,
            "reset_token": "expired-reset-token",
        }).status_code == 400


def test_password_reset_validates_strength_and_confirmation(database_app):
    raw_token = "validation-reset-token"
    with database_app.app_context():
        user = create_reset_user()
        user.password_reset_token_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()
        user.password_reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        db.session.commit()

    reset_path = "/reset-password"
    with database_app.test_client() as client:
        token = csrf_token(client, reset_path)
        weak_password = client.post(reset_path, data={
            "csrf_token": token,
            "reset_token": raw_token,
            "password": "weak",
            "confirm_password": "weak",
        })
        assert weak_password.status_code == 200
        assert b"Use at least 12 characters" in weak_password.data

        token = csrf_token(client, reset_path)
        mismatched = client.post(reset_path, data={
            "csrf_token": token,
            "reset_token": raw_token,
            "password": "NewStrongPassword123!",
            "confirm_password": "DifferentPassword123!",
        })
        assert mismatched.status_code == 200
        assert b"Passwords must match" in mismatched.data


def test_password_toggle_controls_are_accessible(database_app):
    with database_app.test_client() as client:
        login_page = client.get("/login")
        register_page = client.get("/register")

    assert b'data-password-toggle' in login_page.data
    assert b'aria-label="Show password"' in login_page.data
    assert b'data-password-toggle' in register_page.data
    assert b'aria-controls="register-password"' in register_page.data


def test_reset_password_page_has_toggles_for_both_password_fields(database_app):
    raw_token = "reset-ui-token"
    with database_app.app_context():
        user = create_reset_user()
        user.password_reset_token_hash = hashlib.sha256(
            raw_token.encode("utf-8")
        ).hexdigest()
        user.password_reset_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        db.session.commit()

    with database_app.test_client() as client:
        response = client.get("/reset-password")

    assert response.status_code == 200
    assert response.data.count(b'data-password-toggle') == 2
    assert b'aria-controls="reset-password"' in response.data
    assert b'aria-controls="confirm-password"' in response.data


def test_user_issue_relationship(database_app):
    with database_app.app_context():
        user = User(
            email="resident@example.com",
            first_name="Asha",
            last_name="Sharma",
            role="resident",
        )
        issue = Issue(
            title="Pothole near school",
            description="Deep pothole obstructing the road.",
            category="pothole",
            severity="high",
            status="pending",
            city="Kota",
            locality="Talwandi",
            latitude=25.1435,
            longitude=75.8327,
            reporter=user,
        )
        db.session.add(issue)
        db.session.commit()

        stored_issue = db.session.get(Issue, issue.id)
        assert stored_issue.reporter.email == "resident@example.com"
        assert stored_issue in user.issues


def test_vote_unique_constraint(database_app):
    with database_app.app_context():
        user = User(
            email="voter@example.com",
            first_name="Rahul",
            last_name="Mehta",
            role="resident",
        )
        issue = Issue(
            title="Broken streetlight",
            description="Streetlight is not working.",
            category="broken_streetlight",
            severity="medium",
            status="pending",
            city="Kota",
            reporter=user,
        )
        db.session.add_all([
            Vote(user=user, issue=issue),
            Vote(user=user, issue=issue),
        ])

        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_audit_log_relationship(database_app):
    with database_app.app_context():
        user = User(
            email="admin@example.com",
            first_name="Admin",
            last_name="User",
            role="administrator",
        )
        issue = Issue(
            title="Drainage blockage",
            description="Water is accumulating near the drain.",
            category="drainage",
            severity="high",
            status="pending",
            city="Kota",
            reporter=user,
        )
        audit = AuditLog(
            actor=user,
            issue=issue,
            action="issue_reviewed",
            details="Administrative review record",
        )
        db.session.add(audit)
        db.session.commit()

        stored_audit = db.session.get(AuditLog, audit.id)
        assert stored_audit.actor.role == "administrator"
        assert stored_audit.issue.category == "drainage"
