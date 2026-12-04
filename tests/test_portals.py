import html
import json
import re

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app
from extensions import db
from models import (
    AuditLog,
    Issue,
    IssueUpdate,
    OfficerRegistrationRequest,
    User,
)


@pytest.fixture
def portal_app():
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "portal-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
    })
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def csrf_token(client, path):
    response = client.get(path)
    match = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', response.data)
    assert match is not None, (
        f"Expected a CSRF token at {path}, got {response.status_code}: "
        f"{response.data[:300]!r}"
    )
    return match.group(1).decode()


def make_user(
    email,
    role="resident",
    active=True,
    department_area=None,
    must_change_password=False,
):
    user = User(
        email=email,
        first_name=email.split("@", 1)[0].title(),
        last_name="Portal",
        role=role,
        is_active=active,
        department_area=department_area,
        must_change_password=must_change_password,
    )
    user.set_password("PortalTestPassword123!")
    db.session.add(user)
    db.session.commit()
    return user


def make_issue(owner, title="Portal report", **overrides):
    values = {
        "title": title,
        "description": "A civic issue that needs attention.",
        "category": "pothole",
        "severity": "high",
        "status": "pending",
        "city": "Kota",
        "locality": "Talwandi",
    }
    values.update(overrides)
    issue = Issue(reporter=owner, **values)
    db.session.add(issue)
    db.session.commit()
    return issue


def login(client, email, path="/login", password="PortalTestPassword123!"):
    return client.post(path, data={
        "csrf_token": csrf_token(client, path),
        "email": email,
        "password": password,
    })


def test_create_admin_cli_hashes_password_and_prevents_duplicates(portal_app):
    runner = portal_app.test_cli_runner()
    result = runner.invoke(
        args=[
            "create-admin",
            "--name",
            "Asha Sharma",
            "--email",
            "admin@example.com",
        ],
        input="StrongAdminPassword123!\nStrongAdminPassword123!\n",
    )
    assert result.exit_code == 0, result.output
    assert "StrongAdminPassword123!" not in result.output

    with portal_app.app_context():
        admin = User.query.filter_by(role="administrator").one()
        assert admin.display_name == "Asha Sharma"
        assert admin.email == "admin@example.com"
        assert admin.is_active
        assert admin.check_password("StrongAdminPassword123!")

    duplicate = runner.invoke(
        args=[
            "create-admin",
            "--name",
            "Another Admin",
            "--email",
            "another@example.com",
        ],
    )
    assert duplicate.exit_code != 0
    assert "administrator already exists" in duplicate.output.lower()
    with portal_app.app_context():
        assert User.query.filter_by(role="administrator").count() == 1


def test_initial_admin_setup_is_secret_gated_and_one_time(portal_app):
    portal_app.config["ADMIN_SETUP_SECRET"] = "LocalOnlySetupSecret123!"
    with portal_app.app_context():
        resident = make_user("setup-resident@example.com")
        resident_email = resident.email

    with portal_app.test_client() as resident_client:
        login(resident_client, resident_email)
        assert resident_client.get("/admin/setup").status_code == 403

    with portal_app.test_client() as client:
        landing = client.get("/")
        assert b'href="/admin/login"' in landing.data
        assert b'href="/officer/login"' in landing.data
        assert b'href="/officer/register"' in landing.data
        assert b'href="/community/login"' in landing.data
        assert b'href="/admin/setup"' in landing.data

        setup_page = client.get("/admin/setup")
        assert setup_page.status_code == 200
        assert b"Admin full name" in setup_page.data
        assert b"Initial setup secret" in setup_page.data
        assert setup_page.data.count(b'data-password-toggle') == 3

        form_data = {
            "full_name": "Asha Sharma",
            "email": "setup-admin@example.com",
            "setup_secret": "WrongSetupSecret123!",
            "password": "SecureAdminPassword123!",
            "confirm_password": "SecureAdminPassword123!",
        }
        response = client.post(
            "/admin/setup",
            data={"csrf_token": csrf_token(client, "/admin/setup"), **form_data},
        )
        assert response.status_code == 400
        assert b"setup secret is incorrect" in response.data

        form_data["setup_secret"] = "LocalOnlySetupSecret123!"
        created = client.post(
            "/admin/setup",
            data={"csrf_token": csrf_token(client, "/admin/setup"), **form_data},
        )
        assert created.status_code == 302
        assert created.headers["Location"].endswith("/admin/login")

        assert client.get("/admin/setup").status_code == 404
        assert b'href="/admin/setup"' not in client.get("/").data

        admin_login_token = csrf_token(client, "/admin/login")
        signed_in = client.post("/admin/login", data={
            "csrf_token": admin_login_token,
            "email": "setup-admin@example.com",
            "password": "SecureAdminPassword123!",
        })
        assert signed_in.status_code == 302
        assert signed_in.headers["Location"].endswith("/admin")
        assert client.get("/admin").status_code == 200

    with portal_app.app_context():
        admin = User.query.filter_by(role="administrator").one()
        assert admin.display_name == "Asha Sharma"
        assert admin.is_active
        assert admin.check_password("SecureAdminPassword123!")

        duplicate = User(
            email="second-admin@example.com",
            first_name="Second",
            last_name="Admin",
            role="administrator",
            is_active=True,
        )
        duplicate.set_password("SecureAdminPassword123!")
        db.session.add(duplicate)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()
        assert User.query.filter_by(role="administrator").count() == 1


@pytest.mark.parametrize("forged_role", ["officer", "administrator"])
def test_public_registration_creates_only_community_members(portal_app, forged_role):
    with portal_app.test_client() as client:
        token = csrf_token(client, "/register")
        response = client.post("/register", data={
            "csrf_token": token,
            "first_name": "Asha",
            "last_name": "Sharma",
            "email": f"asha-{forged_role}@example.com",
            "password": "CommunityPassword123!",
            "role": forged_role,
        })

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/community")
    with portal_app.app_context():
        user = User.query.filter_by(email=f"asha-{forged_role}@example.com").one()
        assert user.role == "resident"


@pytest.mark.parametrize(
    ("role", "login_path", "destination"),
    [
        ("resident", "/community/login", "/community"),
        ("officer", "/officer/login", "/officer/dashboard"),
        ("administrator", "/admin/login", "/admin"),
    ],
)
def test_shared_login_redirects_by_database_role(
    portal_app, role, login_path, destination
):
    with portal_app.app_context():
        make_user(f"{role}@example.com", role=role)

    with portal_app.test_client() as client:
        response = login(client, f"{role}@example.com", path=login_path)

    assert response.status_code == 302
    assert response.headers["Location"].endswith(destination)


def test_community_and_officer_login_pages_are_separate_and_role_restricted(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        officer = make_user("officer@example.com", role="officer")
        resident_email = resident.email
        officer_email = officer.email

    with portal_app.test_client() as client:
        community_page = client.get("/community/login")
        officer_page = client.get("/officer/login")
        landing_page = client.get("/")
        officer_registration_page = client.get("/officer/register")
        assert b"Community login" in community_page.data
        assert b"Officer Login" not in community_page.data
        assert b"Admin login" in community_page.data
        assert b'href="/admin/login"' in community_page.data
        assert b"Admin login" in landing_page.data
        assert b'href="/admin/login"' in landing_page.data
        assert b"Officer Login" in officer_page.data
        assert b"secure staff access" in officer_page.data
        assert b"Request Officer Access" in officer_registration_page.data

        rejected_community = login(
            client,
            resident_email,
            path="/officer/login",
        )
        assert rejected_community.status_code == 200
        assert (
            b"Sign-in failed. Check your credentials and confirm officer access "
            b"is approved and active."
        ) in rejected_community.data
        assert client.get("/officer").headers["Location"].endswith("/officer/login")

    with portal_app.test_client() as client:
        rejected_officer = login(
            client,
            officer_email,
            path="/community/login",
        )
        assert rejected_officer.status_code == 200
        assert b"Invalid email or password." in rejected_officer.data
        assert client.get("/community").headers["Location"].endswith("/community/login")


def test_every_rendered_password_input_has_an_accessible_visibility_toggle(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        admin = make_user("admin@example.com", role="administrator")
        resident_email = resident.email
        admin_email = admin.email

    def assert_password_toggles(response):
        assert response.status_code == 200
        inputs = re.findall(
            rb'<input\b(?=[^>]*\btype="password")[^>]*>',
            response.data,
        )
        buttons = re.findall(
            rb'<button\b(?=[^>]*data-password-toggle)[^>]*>',
            response.data,
        )
        assert len(inputs) == len(buttons)
        for field in inputs:
            field_id = re.search(rb'\bid="([^"]+)"', field)
            assert field_id is not None
            assert b'type="password"' in field
            assert b'aria-label="Show password"' in response.data
            assert b'aria-pressed="false"' in response.data
            assert b'aria-controls="' + field_id.group(1) + b'"' in response.data

    with portal_app.test_client() as client:
        for path in (
            "/community/login",
            "/community/register",
            "/officer/login",
            "/admin/login",
            "/officer/activate",
            "/reset-password",
        ):
            assert_password_toggles(client.get(path))

    with portal_app.test_client() as client:
        login(client, resident_email)
        assert_password_toggles(client.get("/account/change-password"))

    with portal_app.test_client() as client:
        login(client, admin_email, path="/admin/login")
        assert_password_toggles(client.get("/admin/officers"))


def test_community_registration_has_dedicated_path_and_ignores_forged_role(portal_app):
    with portal_app.test_client() as client:
        token = csrf_token(client, "/community/register")
        response = client.post("/community/register", data={
            "csrf_token": token,
            "first_name": "Asha",
            "last_name": "Sharma",
            "email": "community-new@example.com",
            "password": "CommunityPassword123!",
            "role": "officer",
        })

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/community")
    with portal_app.app_context():
        user = User.query.filter_by(email="community-new@example.com").one()
        assert user.role == "resident"


def test_dashboards_enforce_roles_and_public_feed_remains_available(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        officer = make_user("officer@example.com", role="officer")
        admin = make_user("admin@example.com", role="administrator")
        make_issue(resident)
        resident_email = resident.email
        officer_email = officer.email
        admin_email = admin.email

    with portal_app.test_client() as client:
        assert client.get("/community").status_code == 302
        assert client.get("/officer").status_code == 302
        assert client.get("/admin").status_code == 302
        assert client.get("/reports").status_code == 200

    with portal_app.test_client() as client:
        login(client, resident_email)
        assert client.get("/community").status_code == 200
        assert client.get("/community/map").status_code == 200
        assert client.get("/officer").status_code == 403
        assert client.get("/admin").status_code == 403
        assert client.get("/admin/officers").status_code == 403

    with portal_app.test_client() as client:
        login(client, officer_email, path="/officer/login")
        assert client.get("/officer").status_code == 200
        assert client.get("/admin").status_code == 403
        assert client.get("/admin/officers").status_code == 403
        assert client.get("/community").status_code == 403
        assert client.get("/community/map").status_code == 403
        assert client.get("/my-reports").status_code == 403

    with portal_app.test_client() as client:
        login(client, admin_email, path="/admin/login")
        assert client.get("/admin").status_code == 200
        assert client.get("/admin/officers").status_code == 200
        assert client.get("/admin/audit-logs").status_code == 200
        assert client.get("/officer").status_code == 403
        assert client.get("/community").status_code == 403


def test_admin_dashboard_uses_shared_community_reports_and_map(portal_app):
    with portal_app.app_context():
        resident = make_user("reporter@example.com")
        admin = make_user("admin@example.com", role="administrator")
        officer = make_user(
            "active-officer@example.com",
            role="officer",
            department_area="Roads",
        )
        make_issue(
            resident,
            "Mapped pothole report",
            description="A detailed report submitted from the Community Portal.",
            category="pothole",
            severity="high",
            latitude=25.181,
            longitude=75.831,
            image_key="a" * 32 + ".jpg",
        )
        make_issue(
            resident,
            "Report under review",
            status="under_review",
        )
        make_issue(
            resident,
            "Report in progress",
            status="in_progress",
        )
        make_issue(
            resident,
            "Resolved report",
            status="resolved",
        )
        access_request = OfficerRegistrationRequest(
            full_name="Pending Applicant",
            email="pending@example.com",
            department="Public Works",
            designation="Field Officer",
            reason="I need access to review public works reports.",
            status="pending",
        )
        db.session.add(access_request)
        db.session.commit()
        admin_email = admin.email
        officer_name = officer.display_name

    with portal_app.test_client() as client:
        login(client, admin_email, path="/admin/login")
        response = client.get("/admin")

    assert response.status_code == 200
    assert re.search(
        rb"<span>Total Community users</span>\s*<strong>1</strong>",
        response.data,
    )
    assert re.search(
        rb"<span>Total reports submitted</span>\s*<strong>4</strong>",
        response.data,
    )
    assert b"Pending reports" in response.data
    assert b"Reports under review" in response.data
    assert b"Reports in progress" in response.data
    assert b"Resolved reports" in response.data
    assert b"Pending Officer access requests" in response.data
    assert b"Mapped pothole report" in response.data
    assert b"A detailed report submitted from the Community Portal." in response.data
    assert b"pending@example.com" in response.data
    assert b"I need access to review public works reports." in response.data
    assert b"Approve" in response.data
    assert b"Reject request" in response.data
    assert b"Required reason" in response.data
    assert officer_name.encode() in response.data
    assert b"/reports/1/image" in response.data

    map_element = re.search(
        rb'<div id="officer-issue-map"[^>]*>',
        response.data,
    )
    assert map_element is not None
    map_payload = re.search(rb"data-reports='([^']*)'", map_element.group(0))
    assert map_payload is not None
    map_reports = json.loads(html.unescape(map_payload.group(1).decode()))
    assert len(map_reports) == 1
    assert map_reports[0]["title"] == "Mapped pothole report"
    assert map_reports[0]["latitude"] == 25.181
    assert map_reports[0]["longitude"] == 75.831


def test_officer_registration_creates_pending_request_not_user(portal_app):
    registration_data = {
        "full_name": "Asha Sharma",
        "email": "Asha.Request@example.com",
        "department": "Public Works",
        "designation": "Field Officer",
        "reason": "I need access to review public works reports.",
        "role": "administrator",
    }

    with portal_app.test_client() as client:
        token = csrf_token(client, "/officer/register")
        response = client.post(
            "/officer/register",
            data={"csrf_token": token, **registration_data},
        )
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/officer/login")

        rejected_pending_login = login(
            client,
            "asha.request@example.com",
            path="/officer/login",
            password="AnyPassword123!",
        )
        assert rejected_pending_login.status_code == 200
        assert (
            b"Sign-in failed. Check your credentials and confirm officer access "
            b"is approved and active."
        ) in rejected_pending_login.data
        assert client.get("/officer/dashboard").headers["Location"].endswith(
            "/officer/login"
        )

        token = csrf_token(client, "/officer/register")
        duplicate = client.post(
            "/officer/register",
            data={"csrf_token": token, **registration_data},
        )
        assert duplicate.status_code == 400
        assert b"already exists" in duplicate.data

    with portal_app.app_context():
        access_request = OfficerRegistrationRequest.query.one()
        assert access_request.full_name == "Asha Sharma"
        assert access_request.email == "asha.request@example.com"
        assert access_request.department == "Public Works"
        assert access_request.designation == "Field Officer"
        assert access_request.reason == "I need access to review public works reports."
        assert access_request.status == "pending"
        assert access_request.password_hash is None
        assert User.query.filter_by(email=access_request.email).first() is None


def test_admin_approves_officer_request_and_officer_updates_public_report(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        resident = make_user("resident@example.com")
        report = make_issue(resident, "Report for approved officer")
        admin_email = admin.email
        report_id = report.id

    with portal_app.test_client() as applicant:
        token = csrf_token(applicant, "/officer/register")
        submitted = applicant.post("/officer/register", data={
            "csrf_token": token,
            "full_name": "Ravi Kumar",
            "email": "ravi.officer@example.com",
            "department": "Roads",
            "designation": "Review Officer",
            "reason": "I will review road maintenance reports for my assigned area.",
        })
        assert submitted.status_code == 302

    with portal_app.app_context():
        access_request = OfficerRegistrationRequest.query.one()
        request_id = access_request.id

    with portal_app.test_client() as admin_client:
        login(admin_client, admin_email, path="/admin/login")
        dashboard = admin_client.get("/admin")
        assert b"Ravi Kumar" in dashboard.data
        assert b"1 pending" in dashboard.data
        assert b"I will review road maintenance reports for my assigned area." in dashboard.data
        token = csrf_token(admin_client, "/admin")
        approved = admin_client.post(
            f"/admin/officer-requests/{request_id}/approve",
            data={"csrf_token": token},
        )
        assert approved.status_code == 302
        dashboard = admin_client.get("/admin")
        activation_match = re.search(
            rb"/officer/activate#token=([^\"&]+)",
            dashboard.data,
        )
        assert activation_match is not None
        first_activation_token = activation_match.group(1).decode()
        assert b"1 approved" in dashboard.data
        assert b"Local development activation link" in dashboard.data
        assert b"Resend activation link" in dashboard.data
        token = csrf_token(admin_client, "/admin")
        resent = admin_client.post(
            f"/admin/officer-requests/{request_id}/activation",
            data={"csrf_token": token},
        )
        assert resent.status_code == 302
        dashboard = admin_client.get("/admin")
        activation_match = re.search(
            rb"/officer/activate#token=([^\"&]+)",
            dashboard.data,
        )
        assert activation_match is not None
        activation_token = activation_match.group(1).decode()
        assert activation_token != first_activation_token

    with portal_app.app_context():
        access_request = db.session.get(OfficerRegistrationRequest, request_id)
        officer = User.query.filter_by(email="ravi.officer@example.com").one()
        assert access_request.status == "approved"
        assert access_request.account_id == officer.id
        assert access_request.password_hash is None
        assert access_request.reviewer.role == "administrator"
        assert access_request.reviewed_by_id == access_request.reviewer.id
        assert access_request.reviewed_at is not None
        assert officer.role == "officer"
        assert not officer.is_active
        assert officer.password_hash is None
        assert officer.activation_token_hash is not None
        assert officer.activation_token_expires_at is not None
        assert officer.department_area == "Roads"
        assert officer.designation == "Review Officer"
        assert AuditLog.query.filter_by(
            action="officer.request_approved"
        ).count() == 1
        assert AuditLog.query.filter_by(
            action="officer.activation_resent"
        ).count() == 1

    with portal_app.test_client() as officer_client:
        rejected_before_activation = login(
            officer_client,
            "ravi.officer@example.com",
            path="/officer/login",
            password="ApprovedOfficerPassword123!",
        )
        assert rejected_before_activation.status_code == 200
        activation_page = officer_client.get(
            f"/officer/activate#token={activation_token}"
        )
        assert activation_page.status_code == 200
        activation_csrf = csrf_token(officer_client, "/officer/activate")
        stale_token = officer_client.post(
            "/officer/activate",
            data={
                "csrf_token": activation_csrf,
                "activation_token": first_activation_token,
                "password": "ApprovedOfficerPassword123!",
                "confirm_password": "ApprovedOfficerPassword123!",
            },
        )
        assert stale_token.status_code == 400
        activation_csrf = csrf_token(officer_client, "/officer/activate")
        activated = officer_client.post(
            "/officer/activate",
            data={
                "csrf_token": activation_csrf,
                "activation_token": activation_token,
                "password": "ApprovedOfficerPassword123!",
                "confirm_password": "ApprovedOfficerPassword123!",
            },
        )
        assert activated.status_code == 302
        assert activated.headers["Location"].endswith("/officer/login")

    with portal_app.app_context():
        officer = User.query.filter_by(email="ravi.officer@example.com").one()
        assert officer.is_active
        assert officer.activation_token_hash is None
        assert officer.check_password("ApprovedOfficerPassword123!")

    with portal_app.test_client() as officer_client:
        signed_in = login(
            officer_client,
            "ravi.officer@example.com",
            path="/officer/login",
            password="ApprovedOfficerPassword123!",
        )
        assert signed_in.status_code == 302
        assert signed_in.headers["Location"].endswith("/officer/dashboard")
        assert officer_client.get("/officer/dashboard").status_code == 200

        review_path = f"/officer/reports/{report_id}"
        token = csrf_token(officer_client, review_path)
        update = officer_client.post(review_path, data={
            "csrf_token": token,
            "status": "under_review",
            "message": "An officer has started reviewing this issue.",
        })
        assert update.status_code == 302
        public_detail = officer_client.get(f"/reports/{report_id}")
        assert b"Under Review" in public_detail.data
        assert b"An officer has started reviewing this issue." in public_detail.data

    with portal_app.app_context():
        assert db.session.get(Issue, report_id).status == "under_review"
        assert IssueUpdate.query.one().author.role == "officer"


def test_admin_rejection_requires_reason_and_pending_request_never_logs_in(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        resident = make_user("resident@example.com")
        admin_email = admin.email
        resident_email = resident.email

    with portal_app.test_client() as applicant:
        token = csrf_token(applicant, "/officer/register")
        applicant.post("/officer/register", data={
            "csrf_token": token,
            "full_name": "Mina Patel",
            "email": "mina.officer@example.com",
            "department": "Drainage",
            "designation": "Area Reviewer",
            "reason": "I am responsible for reviews of drainage requests.",
        })

    with portal_app.app_context():
        access_request = OfficerRegistrationRequest.query.one()
        request_id = access_request.id

    with portal_app.test_client() as admin_client:
        login(admin_client, resident_email, path="/community/login")
        token = csrf_token(admin_client, "/community")
        unauthorized = admin_client.post(
            f"/admin/officer-requests/{request_id}/approve",
            data={"csrf_token": token},
        )
        assert unauthorized.status_code == 403

    with portal_app.test_client() as admin_client:
        login(admin_client, admin_email, path="/admin/login")
        token = csrf_token(admin_client, "/admin")
        missing_reason = admin_client.post(
            f"/admin/officer-requests/{request_id}/reject",
            data={"csrf_token": token, "reason": "  "},
        )
        assert missing_reason.status_code == 400

        token = csrf_token(admin_client, "/admin")
        rejected = admin_client.post(
            f"/admin/officer-requests/{request_id}/reject",
            data={
                "csrf_token": token,
                "reason": "The submitted department details need correction.",
            },
        )
        assert rejected.status_code == 302

    with portal_app.app_context():
        access_request = db.session.get(OfficerRegistrationRequest, request_id)
        assert access_request.status == "rejected"
        assert access_request.password_hash is None
        assert access_request.rejection_reason.startswith("The submitted")
        assert User.query.filter_by(email="mina.officer@example.com").first() is None
        assert AuditLog.query.filter_by(
            action="officer.request_rejected"
        ).count() == 1

    with portal_app.test_client() as client:
        login_response = login(
            client,
            "mina.officer@example.com",
            path="/officer/login",
            password="RejectedOfficerPassword123!",
        )
        assert login_response.status_code == 200
        assert (
            b"Sign-in failed. Check your credentials and confirm officer access "
            b"is approved and active."
        ) in login_response.data


def test_exact_global_footer_is_present_on_major_portal_pages(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        officer = make_user("officer@example.com", role="officer")
        admin = make_user("admin@example.com", role="administrator")
        identities = (resident.email, officer.email, admin.email)

    def assert_footer(response):
        assert response.status_code == 200
        assert response.data.count(b"Made by Trisha Arora") == 1
        assert response.data.count(
            "© 2026 CivicLens AI. All rights reserved.".encode()
        ) == 1
        assert b"Made with love" not in response.data
        assert b"Made with " not in response.data

    with portal_app.test_client() as client:
        for path in (
            "/",
            "/community/login",
            "/community/register",
            "/officer/login",
            "/officer/register",
            "/admin/login",
            "/reports",
        ):
            assert_footer(client.get(path))

    with portal_app.test_client() as client:
        login(client, identities[0], path="/community/login")
        assert_footer(client.get("/community"))

    with portal_app.test_client() as client:
        login(client, identities[1], path="/officer/login")
        assert_footer(client.get("/officer/dashboard"))
        assert_footer(client.get("/officer/map"))

    with portal_app.test_client() as client:
        login(client, identities[2], path="/admin/login")
        assert_footer(client.get("/admin"))
        assert_footer(client.get("/admin/officers"))
        assert_footer(client.get("/admin/audit-logs"))


def test_officer_updates_reports_with_reason_and_audit_history(portal_app):
    with portal_app.app_context():
        reporter = make_user("reporter@example.com")
        officer = make_user("officer@example.com", role="officer")
        report = make_issue(reporter)
        report_id = report.id
        officer_email = officer.email

    with portal_app.test_client() as client:
        login(client, officer_email, path="/officer/login")
        page = client.get(f"/officer/reports/{report_id}")
        assert page.status_code == 200
        token = csrf_token(client, f"/officer/reports/{report_id}")
        missing_reason = client.post(
            f"/officer/reports/{report_id}",
            data={
                "csrf_token": token,
                "status": "rejected",
                "message": "   ",
            },
        )
        assert missing_reason.status_code == 400

        token = csrf_token(client, f"/officer/reports/{report_id}")
        response = client.post(
            f"/officer/reports/{report_id}",
            data={
                "csrf_token": token,
                "status": "rejected",
                "message": "The reported location is outside the service area.",
            },
        )
        assert response.status_code == 302
        public_detail = client.get(f"/reports/{report_id}")
        assert b"The reported location is outside the service area." in public_detail.data
        assert b"Officer@example.com" not in public_detail.data

    with portal_app.app_context():
        report = db.session.get(Issue, report_id)
        assert report.status == "rejected"
        update = IssueUpdate.query.one()
        assert update.status == "rejected"
        assert update.author.role == "officer"
        audit = AuditLog.query.filter_by(action="issue.status_changed").one()
        assert audit.issue_id == report_id
        assert "pending->rejected" in audit.details


def test_non_officers_cannot_submit_official_updates(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        report = make_issue(resident)
        report_id = report.id
        resident_email = resident.email

    with portal_app.test_client() as client:
        login(client, resident_email)
        token = csrf_token(client, "/community")
        response = client.post(
            f"/officer/reports/{report_id}",
            data={
                "csrf_token": token,
                "status": "approved",
                "message": "Approved.",
            },
        )

    assert response.status_code == 403
    with portal_app.app_context():
        assert db.session.get(Issue, report_id).status == "pending"
        assert IssueUpdate.query.count() == 0
        assert AuditLog.query.count() == 0


def test_officer_can_approve_report_and_record_progress(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        officer = make_user("officer@example.com", role="officer")
        report = make_issue(resident)
        report_id = report.id
        officer_email = officer.email

    with portal_app.test_client() as client:
        login(client, officer_email, path="/officer/login")
        token = csrf_token(client, f"/officer/reports/{report_id}")
        response = client.post(
            f"/officer/reports/{report_id}",
            data={
                "csrf_token": token,
                "status": "approved",
                "message": "The report has been reviewed and approved.",
            },
        )
        assert response.status_code == 302

    with portal_app.app_context():
        assert db.session.get(Issue, report_id).status == "approved"
        assert IssueUpdate.query.one().status == "approved"
        assert AuditLog.query.filter_by(action="issue.status_changed").count() == 1


def test_officers_cannot_use_community_report_mutations(portal_app):
    with portal_app.app_context():
        officer = make_user("officer@example.com", role="officer")
        report = make_issue(officer, "Officer-owned legacy report")
        report_id = report.id
        officer_email = officer.email

    with portal_app.test_client() as client:
        login(client, officer_email, path="/officer/login")
        token = csrf_token(client, "/officer")
        assert client.post(
            "/reports/new",
            data={"csrf_token": token},
        ).status_code == 403
        assert client.get(f"/reports/{report_id}/edit").status_code == 403
        assert client.post(
            f"/reports/{report_id}/delete",
            data={"csrf_token": token},
        ).status_code == 403
        assert client.post(
            f"/reports/{report_id}/comments",
            data={"csrf_token": token, "content": "Not a community comment."},
        ).status_code == 403
        assert client.post(
            f"/reports/{report_id}/comments/999/delete",
            data={"csrf_token": token},
        ).status_code == 403


def test_admin_can_create_promote_and_deactivate_officer_accounts(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        resident = make_user("community@example.com")
        admin_email = admin.email
        resident_id = resident.id

    with portal_app.test_client() as client:
        login(client, admin_email, path="/admin/login")
        token = csrf_token(client, "/admin/officers")
        missing_status = client.post("/admin/officers", data={
            "csrf_token": token,
            "first_name": "No",
            "last_name": "Status",
            "email": "no.status@example.com",
            "department_area": "Roads",
            "password": "SecureOfficerPassword123!",
        })
        assert missing_status.status_code == 400

        token = csrf_token(client, "/admin/officers")
        created = client.post("/admin/officers", data={
            "csrf_token": token,
            "first_name": "New",
            "last_name": "Officer",
            "email": "new.officer@example.com",
            "department_area": "Roads, Talwandi",
            "designation": "Road Inspector",
            "status": "active",
            "password": "SecureOfficerPassword123!",
        })
        assert created.status_code == 302

        with portal_app.app_context():
            created_officer = User.query.filter_by(email="new.officer@example.com").one()
            assert created_officer.role == "officer"
            assert created_officer.is_active
            assert created_officer.department_area == "Roads, Talwandi"
            assert created_officer.must_change_password
            assert created_officer.check_password("SecureOfficerPassword123!")
            officer_id = created_officer.id

        token = csrf_token(client, "/admin/officers")
        duplicate = client.post("/admin/officers", data={
            "csrf_token": token,
            "first_name": "Duplicate",
            "last_name": "Officer",
            "email": "COMMUNITY@example.com",
            "department_area": "Roads",
            "status": "active",
            "password": "SecureOfficerPassword123!",
        })
        assert duplicate.status_code == 400

        token = csrf_token(client, "/admin/officers")
        promoted = client.post(
            f"/admin/officers/{resident_id}/manage",
            data={
                "csrf_token": token,
                "first_name": "Community",
                "last_name": "Portal",
                "email": "community@example.com",
                "department_area": "Roads",
                "role": "officer",
                "is_active": "y",
            },
        )
        assert promoted.status_code == 302

        token = csrf_token(client, "/admin/officers")
        edited = client.post(
            f"/admin/officers/{officer_id}/manage",
            data={
                "csrf_token": token,
                "first_name": "Updated",
                "last_name": "Officer",
                "email": "new.officer@example.com",
                "department_area": "Infrastructure, Kota",
                "designation": "Area Reviewer",
                "role": "officer",
                "is_active": "y",
            },
        )
        assert edited.status_code == 302

        token = csrf_token(client, "/admin/officers")
        deactivated = client.post(
            f"/admin/officers/{officer_id}/manage",
            data={
                "csrf_token": token,
                "first_name": "Updated",
                "last_name": "Officer",
                "email": "new.officer@example.com",
                "department_area": "Infrastructure, Kota",
                "designation": "Area Reviewer",
                "role": "officer",
            },
        )
        assert deactivated.status_code == 302

    with portal_app.app_context():
        promoted = db.session.get(User, resident_id)
        created_officer = db.session.get(User, officer_id)
        assert promoted.role == "officer"
        assert promoted.is_active
        assert created_officer.first_name == "Updated"
        assert created_officer.department_area == "Infrastructure, Kota"
        assert created_officer.designation == "Area Reviewer"
        assert not created_officer.is_active
        assert AuditLog.query.filter_by(action="officer.account_created").count() == 1
        assert AuditLog.query.filter_by(action="officer.account_updated").count() == 3


def test_admin_cannot_assign_admin_role_or_manage_an_admin_as_officer(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        resident = make_user("community@example.com")
        admin_id = admin.id
        resident_id = resident.id
        admin_email = admin.email

    with portal_app.test_client() as client:
        login(client, admin_email, path="/admin/login")
        token = csrf_token(client, "/admin/officers")
        denied_role = client.post(
            f"/admin/officers/{resident_id}/manage",
            data={
                "csrf_token": token,
                "first_name": "Community",
                "last_name": "Portal",
                "email": "community@example.com",
                "department_area": "Roads",
                "role": "administrator",
                "is_active": "y",
            },
        )
        assert denied_role.status_code == 400

        token = csrf_token(client, "/admin/officers")
        denied_admin = client.post(
            f"/admin/officers/{admin_id}/manage",
            data={
                "csrf_token": token,
                "first_name": "Admin",
                "last_name": "Portal",
                "email": "admin@example.com",
                "department_area": "",
                "role": "resident",
                "is_active": "y",
            },
        )
        assert denied_admin.status_code == 403

    with portal_app.app_context():
        assert db.session.get(User, admin_id).role == "administrator"
        assert db.session.get(User, resident_id).role == "resident"


def test_admin_created_officer_must_change_password_before_dashboard(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        admin_email = admin.email

    with portal_app.test_client() as admin_client:
        login(admin_client, admin_email, path="/admin/login")
        token = csrf_token(admin_client, "/admin/officers")
        created = admin_client.post("/admin/officers", data={
            "csrf_token": token,
            "first_name": "Asha",
            "last_name": "Officer",
            "email": "asha.officer@example.com",
            "department_area": "Road Maintenance",
            "status": "active",
            "password": "TemporaryOfficer123!",
        })
        assert created.status_code == 302

    with portal_app.app_context():
        created_officer = User.query.filter_by(
            email="asha.officer@example.com"
        ).one()
        assert created_officer.role == "officer"
        assert created_officer.is_active
        assert created_officer.check_password("TemporaryOfficer123!")
        assert created_officer.must_change_password

    with portal_app.test_client() as officer_client:
        login_response = login(
            officer_client,
            "asha.officer@example.com",
            path="/officer/login",
            password="TemporaryOfficer123!",
        )
        assert login_response.status_code == 302
        assert login_response.headers["Location"].endswith(
            "/account/change-password"
        )
        assert officer_client.get("/officer").headers["Location"].endswith(
            "/account/change-password"
        )

        token = csrf_token(officer_client, "/account/change-password")
        changed = officer_client.post(
            "/account/change-password",
            data={
                "csrf_token": token,
                "current_password": "TemporaryOfficer123!",
                "new_password": "ChangedOfficerPassword123!",
                "confirm_password": "ChangedOfficerPassword123!",
            },
        )
        assert changed.status_code == 302
        assert changed.headers["Location"].endswith("/officer/dashboard")
        assert officer_client.get("/officer").status_code == 200

    with portal_app.app_context():
        officer = User.query.filter_by(email="asha.officer@example.com").one()
        assert not officer.must_change_password
        assert officer.check_password("ChangedOfficerPassword123!")
        assert officer.role == "officer"


def test_admin_can_create_inactive_officer_who_cannot_sign_in(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        admin_email = admin.email

    with portal_app.test_client() as admin_client:
        login(admin_client, admin_email, path="/admin/login")
        token = csrf_token(admin_client, "/admin/officers")
        response = admin_client.post("/admin/officers", data={
            "csrf_token": token,
            "first_name": "Inactive",
            "last_name": "Officer",
            "email": "inactive.officer@example.com",
            "department_area": "Drainage",
            "status": "inactive",
            "password": "TemporaryOfficer123!",
        })
        assert response.status_code == 302

    with portal_app.app_context():
        officer = User.query.filter_by(email="inactive.officer@example.com").one()
        assert officer.role == "officer"
        assert not officer.is_active
        assert officer.must_change_password

    with portal_app.test_client() as client:
        rejected = login(
            client,
            "inactive.officer@example.com",
            path="/officer/login",
            password="TemporaryOfficer123!",
        )
        assert rejected.status_code == 200
        assert (
            b"Sign-in failed. Check your credentials and confirm officer access "
            b"is approved and active."
        ) in rejected.data


def test_resident_cannot_provision_officer_and_wrong_login_does_not_authenticate(
    portal_app,
):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        resident_email = resident.email

    with portal_app.test_client() as client:
        login(client, resident_email, path="/community/login")
        token = csrf_token(client, "/community")
        denied = client.post(
            "/admin/officers",
            data={
                "csrf_token": token,
                "first_name": "Unauthorised",
                "last_name": "Officer",
                "email": "forged.officer@example.com",
                "department_area": "Roads",
                "status": "active",
                "password": "ForgedOfficerPassword123!",
            },
        )
        assert denied.status_code == 403

    with portal_app.app_context():
        assert User.query.filter_by(email="forged.officer@example.com").count() == 0


def test_development_officer_command_is_not_available_in_testing(portal_app):
    result = portal_app.test_cli_runner().invoke(
        args=[
            "create-test-officer",
            "--email",
            "cli.officer@example.com",
            "--first-name",
            "CLI",
            "--last-name",
            "Officer",
            "--department-area",
            "Testing",
        ],
    )
    assert result.exit_code != 0
    assert "only be created in local development" in result.output
    with portal_app.app_context():
        assert User.query.filter_by(email="cli.officer@example.com").count() == 0


def test_development_officer_command_is_not_available_in_production():
    app = create_app({
        "TESTING": False,
        "ENVIRONMENT": "production",
        "DEBUG": False,
        "SECRET_KEY": "production-cli-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
    })
    result = app.test_cli_runner().invoke(
        args=[
            "create-test-officer",
            "--email",
            "cli.officer@example.com",
            "--first-name",
            "CLI",
            "--last-name",
            "Officer",
            "--department-area",
            "Testing",
        ],
    )
    assert result.exit_code != 0
    assert "only be created in local development" in result.output


def test_development_officer_command_prompts_and_forces_password_rotation():
    app = create_app({
        "TESTING": False,
        "ENVIRONMENT": "development",
        "DEBUG": True,
        "SECRET_KEY": "development-cli-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "RATELIMIT_ENABLED": False,
    })
    with app.app_context():
        db.create_all()

    try:
        result = app.test_cli_runner().invoke(
            args=[
                "create-test-officer",
                "--email",
                "cli.officer@example.com",
                "--first-name",
                "CLI",
                "--last-name",
                "Officer",
                "--department-area",
                "Testing",
            ],
            input="TemporaryOfficer123!\nTemporaryOfficer123!\n",
        )
        assert result.exit_code == 0, result.output
        assert "must change the temporary password" in result.output
        assert "TemporaryOfficer123!" not in result.output
        with app.app_context():
            officer = User.query.filter_by(email="cli.officer@example.com").one()
            assert officer.role == "officer"
            assert officer.must_change_password
            assert officer.department_area == "Testing"
            assert officer.check_password("TemporaryOfficer123!")
    finally:
        with app.app_context():
            db.session.remove()
            db.drop_all()


def test_deactivated_officer_session_loses_access_on_next_request(portal_app):
    with portal_app.app_context():
        admin = make_user("admin@example.com", role="administrator")
        officer = make_user("officer@example.com", role="officer")
        officer_id = officer.id
        officer_email = officer.email
        admin_email = admin.email

    officer_client = portal_app.test_client()
    admin_client = portal_app.test_client()
    with officer_client:
        assert login(officer_client, officer_email, path="/officer/login").status_code == 302
        assert officer_client.get("/officer").status_code == 200

    with admin_client:
        login(admin_client, admin_email, path="/admin/login")
        token = csrf_token(admin_client, "/admin/officers")
        response = admin_client.post(
            f"/admin/officers/{officer_id}/manage",
            data={
                "csrf_token": token,
                "first_name": "Officer",
                "last_name": "Portal",
                "email": officer_email,
                "department_area": "",
                "role": "officer",
            },
        )
        assert response.status_code == 302

    with officer_client:
        response = officer_client.get("/officer")
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/officer/login")


def test_officer_map_filters_reports_and_requires_officer_role(portal_app):
    with portal_app.app_context():
        resident = make_user("resident@example.com")
        officer = make_user("officer@example.com", role="officer")
        matching = make_issue(
            resident,
            "Matching mapped report",
            latitude=25.123456,
            longitude=75.654321,
            category="pothole",
            severity="high",
            locality="Talwandi",
        )
        make_issue(
            resident,
            "Different mapped report",
            latitude=25.123456,
            longitude=75.654321,
            category="garbage",
            severity="low",
            locality="Dadabari",
        )
        report_id = matching.id
        officer_email = officer.email
        resident_email = resident.email

    with portal_app.test_client() as client:
        login(client, resident_email, path="/community/login")
        assert client.get("/officer/map").status_code == 403

    with portal_app.test_client() as client:
        login(client, officer_email, path="/officer/login")
        response = client.get(
            "/officer/map?category=pothole&severity=high&status=pending"
            "&locality=Talwandi"
        )
        assert response.status_code == 200
        assert f"#{report_id}".encode() in response.data
        assert b"Matching mapped report" in response.data
        assert b"Different mapped report" not in response.data


def test_community_map_rounds_coordinates_and_omits_account_information(portal_app):
    with portal_app.app_context():
        resident = make_user("private.resident@example.com")
        make_issue(
            resident,
            "Mapped report",
            latitude=25.123456,
            longitude=75.654321,
        )
        make_issue(resident, "Unmapped report")

    with portal_app.test_client() as client:
        login(client, "private.resident@example.com")
        response = client.get("/community/map")

    assert response.status_code == 200
    assert b"25.123" in response.data
    assert b"75.654" in response.data
    assert b"25.123456" not in response.data
    assert b"75.654321" not in response.data
    assert b"private.resident@example.com" not in response.data
    assert b"Mapped report" in response.data
