from io import BytesIO
import re

from PIL import Image
import pytest

from app import create_app
from extensions import db
from models import Comment, Issue, User
from services.image_storage import IMAGE_KEY_PATTERN, LocalImageStorage
from services.image_uploads import normalize_image_upload


class MemoryImageStorage:
    def __init__(self):
        self.files = {}

    def save(self, key, content):
        self.files[key] = content

    def read(self, key):
        return self.files[key]

    def delete(self, key):
        self.files.pop(key, None)


@pytest.fixture
def issue_app(tmp_path):
    storage = MemoryImageStorage()
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "issue-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "ISSUE_IMAGE_STORAGE": storage,
        "ISSUE_IMAGE_STORAGE_PATH": str(tmp_path / "private-images"),
    })
    app.extensions["test_image_storage"] = storage

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def csrf_token(client, path):
    response = client.get(path)
    match = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', response.data)
    assert match is not None
    return match.group(1).decode("utf-8")


def make_user(email):
    user = User(
        email=email,
        first_name="Private",
        last_name="Resident",
        role="resident",
        is_active=True,
    )
    user.set_password("ResidentPassword123")
    db.session.add(user)
    db.session.commit()
    return user


def log_in(client, email):
    token = csrf_token(client, "/login")
    return client.post("/login", data={
        "csrf_token": token,
        "email": email,
        "password": "ResidentPassword123",
    })


def valid_report_data(**overrides):
    data = {
        "title": "Road damage near school",
        "description": "A deep pothole is blocking part of the road.",
        "category": "pothole",
        "severity": "high",
        "city": "Kota",
        "locality": "Talwandi",
        "latitude": "25.143500",
        "longitude": "75.832700",
    }
    data.update(overrides)
    return data


def make_report(
    owner,
    title,
    created_at=None,
    status="pending",
    description=None,
    latitude=None,
    longitude=None,
):
    report = Issue(
        reporter=owner,
        title=title,
        description=description or f"Description for {title}.",
        category="garbage",
        severity="medium",
        status=status,
        city="Kota",
        locality="Dadabari",
        latitude=latitude,
        longitude=longitude,
    )
    if created_at is not None:
        report.created_at = created_at
    db.session.add(report)
    db.session.commit()
    return report


def image_bytes(image_format="PNG"):
    image = Image.new("RGB", (4, 4), color=(30, 120, 80))
    output = BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


def test_authenticated_resident_can_create_public_report_with_image(issue_app):
    with issue_app.app_context():
        resident = make_user("resident@example.com")
        other_resident = make_user("other@example.com")
        resident_id = resident.id
        other_resident_id = other_resident.id

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        token = csrf_token(client, "/reports/new")
        data = valid_report_data(
            csrf_token=token,
            user_id=str(other_resident_id),
            image=(BytesIO(image_bytes()), "misleading.txt"),
        )
        response = client.post(
            "/reports/new",
            data=data,
            content_type="multipart/form-data",
        )
        assert response.status_code == 302
        detail = client.get(response.headers["Location"])
        assert detail.status_code == 200
        assert b"resident@example.com" not in detail.data
        assert b"Private Resident" in detail.data
        public_list = client.get("/reports")
        assert b"Road damage near school" in public_list.data
        assert b"resident@example.com" not in public_list.data

        with issue_app.app_context():
            report = Issue.query.one()
            assert report.user_id == resident_id
            assert report.user_id != other_resident_id
            assert report.status == "pending"
            assert IMAGE_KEY_PATTERN.fullmatch(report.image_key)
            assert report.image_key.endswith(".png")
            assert report.created_at is not None
            assert float(report.latitude) == 25.1435
            assert float(report.longitude) == 75.8327
            assert report.image_key.encode() not in detail.data
            assert b"25.143500" not in detail.data

        image_response = client.get("/reports/1/image")
        assert image_response.status_code == 200
        assert report.image_key not in image_response.headers.get(
            "Content-Disposition", ""
        )
        with Image.open(BytesIO(image_response.data)) as uploaded:
            assert uploaded.format == "PNG"


def test_report_pages_are_public_but_submission_requires_login(issue_app):
    with issue_app.test_client() as client:
        public_feed = client.get("/reports")
        assert public_feed.status_code == 200
        assert b"No community reports yet" in public_feed.data
        assert client.get("/reports/new").status_code == 302
        assert client.get("/reports/999").status_code == 404


def test_public_feed_shows_all_users_newest_first_and_only_display_names(issue_app):
    with issue_app.app_context():
        first_user = make_user("first.private@example.com")
        first_user.first_name = "Asha"
        first_user.last_name = "Sharma"
        second_user = make_user("second.private@example.com")
        second_user.first_name = "Ravi"
        second_user.last_name = "Mehta"
        older = make_report(first_user, "Older public issue")
        newer = make_report(second_user, "Newer public issue")
        db.session.add(
            Comment(issue=newer, author=first_user, content="One public comment.")
        )
        db.session.commit()
        older_id = older.id
        newer_id = newer.id

    with issue_app.test_client() as client:
        response = client.get("/reports")

    assert response.status_code == 200
    assert response.data.index(b"Newer public issue") < response.data.index(
        b"Older public issue"
    )
    assert b"Asha Sharma" in response.data
    assert b"Ravi Mehta" in response.data
    assert b"first.private@example.com" not in response.data
    assert b"second.private@example.com" not in response.data
    assert b"1 comment" in response.data
    assert older_id != newer_id


def test_my_reports_is_scoped_to_the_authenticated_user(issue_app):
    with issue_app.app_context():
        owner = make_user("my-reports@example.com")
        other = make_user("other-reports@example.com")
        make_report(owner, "My pothole")
        make_report(owner, "My garbage issue", status="resolved")
        make_report(other, "Not my report")

    with issue_app.test_client() as client:
        assert client.get("/my-reports").status_code == 302
        assert log_in(client, "my-reports@example.com").status_code == 302
        response = client.get("/my-reports")

    assert response.status_code == 200
    assert b"My pothole" in response.data
    assert b"My garbage issue" in response.data
    assert b"Not my report" not in response.data
    assert b"View" in response.data
    assert b"Edit" in response.data
    assert b"Delete" in response.data


def test_report_detail_shows_reporter_and_full_description(issue_app):
    long_description = "A" * 550
    with issue_app.app_context():
        reporter = make_user("detail-private@example.com")
        reporter.first_name = "Mina"
        reporter.last_name = "Patel"
        report = make_report(reporter, "Full detail report", description=long_description)
        report_id = report.id

    with issue_app.test_client() as client:
        response = client.get(f"/reports/{report_id}")

    assert response.status_code == 200
    assert long_description.encode() in response.data
    assert b"Mina Patel" in response.data
    assert b"detail-private@example.com" not in response.data


def test_owner_can_edit_and_delete_pending_report(issue_app):
    with issue_app.app_context():
        owner = make_user("owner@example.com")
        report = Issue(
            reporter=owner,
            title="Old title",
            description="A report description.",
            category="garbage",
            severity="medium",
            status="pending",
            city="Kota",
            locality="Dadabari",
        )
        db.session.add(report)
        db.session.commit()
        report_id = report.id

    with issue_app.test_client() as client:
        assert log_in(client, "owner@example.com").status_code == 302
        token = csrf_token(client, f"/reports/{report_id}/edit")
        response = client.post(
            f"/reports/{report_id}/edit",
            data=valid_report_data(csrf_token=token, title="Updated title"),
        )
        assert response.status_code == 302
        with issue_app.app_context():
            assert db.session.get(Issue, report_id).title == "Updated title"

        token = csrf_token(client, f"/reports/{report_id}")
        response = client.post(
            f"/reports/{report_id}/delete",
            data={"csrf_token": token},
        )
        assert response.status_code == 302
        with issue_app.app_context():
            assert db.session.get(Issue, report_id) is None


def test_resident_cannot_edit_or_delete_another_residents_report(issue_app):
    with issue_app.app_context():
        owner = make_user("owner@example.com")
        make_user("stranger@example.com")
        report = Issue(
            reporter=owner,
            title="Owner report",
            description="A report description.",
            category="garbage",
            severity="medium",
            status="pending",
            city="Kota",
            locality="Dadabari",
        )
        db.session.add(report)
        db.session.commit()
        report_id = report.id

    with issue_app.test_client() as client:
        assert log_in(client, "stranger@example.com").status_code == 302
        assert client.get(f"/reports/{report_id}/edit").status_code == 403
        token = csrf_token(client, "/reports/new")
        response = client.post(
            f"/reports/{report_id}/delete",
            data={"csrf_token": token},
        )
        assert response.status_code == 403

    with issue_app.app_context():
        assert db.session.get(Issue, report_id) is not None


def test_only_pending_reports_can_be_edited_or_deleted(issue_app):
    with issue_app.app_context():
        owner = make_user("owner@example.com")
        report = Issue(
            reporter=owner,
            title="Reviewed report",
            description="A report description.",
            category="garbage",
            severity="medium",
            status="resolved",
            city="Kota",
            locality="Dadabari",
        )
        db.session.add(report)
        db.session.commit()
        report_id = report.id

    with issue_app.test_client() as client:
        assert log_in(client, "owner@example.com").status_code == 302
        assert client.get(f"/reports/{report_id}/edit").status_code == 403
        token = csrf_token(client, "/reports/new")
        assert client.post(
            f"/reports/{report_id}/delete",
            data={"csrf_token": token},
        ).status_code == 403


def test_report_location_is_optional(issue_app):
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        data = valid_report_data(latitude="", longitude="")
        data["csrf_token"] = csrf_token(client, "/reports/new")
        response = client.post("/reports/new", data=data)
        assert response.status_code == 302

    with issue_app.app_context():
        report = Issue.query.one()
        assert report.latitude is None
        assert report.longitude is None


def test_location_picker_uses_configured_tiles_and_never_requests_device_location():
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "map-test-secret",
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "MAP_TILE_URL": "https://tiles.example.test/{z}/{x}/{y}.png",
        "MAP_TILE_ATTRIBUTION": "Example tile provider",
        "MAP_DEFAULT_LATITUDE": 25.18,
        "MAP_DEFAULT_LONGITUDE": 75.83,
        "MAP_DEFAULT_ZOOM": 11,
        "ISSUE_IMAGE_STORAGE": MemoryImageStorage(),
    })

    with app.app_context():
        db.create_all()
        make_user("resident@example.com")

    with app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        response = client.get("/reports/new")
        picker_script = client.get("/public/js/location-picker.js")

    assert response.status_code == 200
    assert b'id="issue-location-map"' in response.data
    assert b"https://tiles.example.test/{z}/{x}/{y}.png" in response.data
    assert b"Example tile provider" in response.data
    assert "img-src 'self' data: https://cdn.jsdelivr.net https://tiles.example.test;" in (
        response.headers["Content-Security-Policy"]
    )
    assert response.headers["Permissions-Policy"].startswith("geolocation=()")
    assert b"navigator.geolocation" not in picker_script.data

    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.mark.parametrize(
    "overrides",
    [
        {"category": "not-a-category"},
        {"severity": "urgent"},
        {"locality": " "},
        {"latitude": "90.1"},
        {"latitude": "NaN"},
        {"longitude": "Infinity"},
        {"latitude": "90.0000001"},
        {"longitude": "-181"},
        {"longitude": ""},
        {"title": "x" * 161},
    ],
)
def test_invalid_report_fields_are_rejected(issue_app, overrides):
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        data = valid_report_data(**overrides)
        data["csrf_token"] = csrf_token(client, "/reports/new")
        response = client.post("/reports/new", data=data)
        assert response.status_code == 200

    with issue_app.app_context():
        assert Issue.query.count() == 0


def test_invalid_image_content_is_rejected(issue_app):
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        data = valid_report_data(
            csrf_token=csrf_token(client, "/reports/new"),
            image=(BytesIO(b"not an image"), "photo.jpg"),
        )
        response = client.post(
            "/reports/new",
            data=data,
            content_type="multipart/form-data",
        )
        assert response.status_code == 400
        assert b"not a valid JPEG, PNG or WebP" in response.data

    with issue_app.app_context():
        assert Issue.query.count() == 0


def test_supported_image_formats_are_decoded_and_reencoded():
    for image_format, extension, output_format in (
        ("JPEG", "jpg", "JPEG"),
        ("PNG", "png", "PNG"),
        ("WEBP", "webp", "WEBP"),
    ):
        cleaned, actual_extension = normalize_image_upload(
            BytesIO(image_bytes(image_format)),
            max_bytes=1024 * 1024,
        )
        assert actual_extension == extension
        with Image.open(BytesIO(cleaned)) as normalized:
            assert normalized.format == output_format


def test_valid_but_unsupported_image_format_is_rejected(issue_app):
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        data = valid_report_data(
            csrf_token=csrf_token(client, "/reports/new"),
            image=(BytesIO(image_bytes("GIF")), "photo.gif"),
        )
        response = client.post(
            "/reports/new",
            data=data,
            content_type="multipart/form-data",
        )
        assert response.status_code == 400
        assert b"Choose a JPEG, PNG or WebP" in response.data

    with issue_app.app_context():
        assert Issue.query.count() == 0


def test_oversized_image_is_rejected(issue_app):
    issue_app.config["MAX_IMAGE_UPLOAD_BYTES"] = 128
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        data = valid_report_data(
            csrf_token=csrf_token(client, "/reports/new"),
            image=(BytesIO(b"x" * 129), "photo.png"),
        )
        response = client.post(
            "/reports/new",
            data=data,
            content_type="multipart/form-data",
        )
        assert response.status_code == 400
        assert b"no larger than 5 MB" in response.data

    with issue_app.app_context():
        assert Issue.query.count() == 0


def test_upload_requires_csrf(issue_app):
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        response = client.post("/reports/new", data=valid_report_data())

    assert response.status_code == 400


def test_local_storage_rejects_path_traversal(tmp_path):
    storage = LocalImageStorage(tmp_path / "private")
    with pytest.raises(FileNotFoundError):
        storage.read("../secret.txt")


def test_production_upload_requires_configured_external_storage(issue_app, tmp_path):
    issue_app.config["ENV"] = "production"
    issue_app.config["ISSUE_IMAGE_STORAGE"] = None
    with issue_app.app_context():
        make_user("resident@example.com")

    with issue_app.test_client() as client:
        assert log_in(client, "resident@example.com").status_code == 302
        data = valid_report_data(
            csrf_token=csrf_token(client, "/reports/new"),
            image=(BytesIO(image_bytes()), "photo.png"),
        )
        response = client.post(
            "/reports/new",
            data=data,
            content_type="multipart/form-data",
        )

    assert response.status_code == 503
    assert not (tmp_path / "private-images").exists()
    with issue_app.app_context():
        assert Issue.query.count() == 0


def test_authenticated_user_can_add_and_view_public_comments(issue_app):
    with issue_app.app_context():
        reporter = make_user("reporter@example.com")
        commenter = make_user("commenter.private@example.com")
        commenter.first_name = "Nisha"
        commenter.last_name = "Rao"
        report = make_report(reporter, "Report with discussion")
        report_id = report.id

    with issue_app.test_client() as client:
        assert log_in(client, "commenter.private@example.com").status_code == 302
        token = csrf_token(client, f"/reports/{report_id}")
        response = client.post(
            f"/reports/{report_id}/comments",
            data={
                "csrf_token": token,
                "content": "<script>alert(1)</script> Helpful update.",
            },
        )
        assert response.status_code == 302

        detail = client.get(f"/reports/{report_id}")
        assert detail.status_code == 200
        assert b"Nisha Rao" in detail.data
        assert b"commenter.private@example.com" not in detail.data
        assert b"&lt;script&gt;alert(1)&lt;/script&gt;" in detail.data
        assert b"1 comment" in client.get("/reports").data

    with issue_app.app_context():
        comment = Comment.query.one()
        assert comment.content == "<script>alert(1)</script> Helpful update."
        assert comment.author.display_name == "Nisha Rao"


def test_comment_author_can_delete_comment_and_others_cannot(issue_app):
    with issue_app.app_context():
        reporter = make_user("reporter@example.com")
        author = make_user("author@example.com")
        make_user("comment-viewer@example.com")
        report = make_report(reporter, "Comment ownership report")
        comment = Comment(
            issue=report,
            author=author,
            content="A comment owned by another resident.",
        )
        db.session.add(comment)
        db.session.commit()
        report_id = report.id
        comment_id = comment.id

    with issue_app.test_client() as client:
        assert log_in(client, "comment-viewer@example.com").status_code == 302
        assert client.get(f"/reports/{report_id}").status_code == 200
        token = csrf_token(client, f"/reports/{report_id}")
        denied = client.post(
            f"/reports/{report_id}/comments/{comment_id}/delete",
            data={"csrf_token": token},
        )
        assert denied.status_code == 403
        token = csrf_token(client, f"/reports/{report_id}")
        assert client.post("/logout", data={"csrf_token": token}).status_code == 302
        assert log_in(client, "author@example.com").status_code == 302
        token = csrf_token(client, f"/reports/{report_id}")
        deleted = client.post(
            f"/reports/{report_id}/comments/{comment_id}/delete",
            data={"csrf_token": token},
        )
        assert deleted.status_code == 302

    with issue_app.app_context():
        assert db.session.get(Comment, comment_id) is None


def test_comments_reject_empty_and_excessively_long_content(issue_app):
    with issue_app.app_context():
        reporter = make_user("reporter@example.com")
        commenter = make_user("commenter@example.com")
        report = make_report(reporter, "Comment validation report")
        report_id = report.id

    with issue_app.test_client() as client:
        assert log_in(client, "commenter@example.com").status_code == 302
        invalid_contents = (
            ("", b"required"),
            (" \t\n ", b"required"),
            ("x" * 2001, b"2000"),
        )
        for content, expected_error in invalid_contents:
            token = csrf_token(client, f"/reports/{report_id}")
            response = client.post(
                f"/reports/{report_id}/comments",
                data={"csrf_token": token, "content": content},
            )
            assert response.status_code == 400
            assert expected_error in response.data

    with issue_app.app_context():
        assert Comment.query.count() == 0


def test_anonymous_visitor_cannot_submit_comment(issue_app):
    with issue_app.app_context():
        reporter = make_user("reporter@example.com")
        report = make_report(reporter, "Login required for comment")
        report_id = report.id

    with issue_app.test_client() as client:
        token = csrf_token(client, "/login")
        response = client.post(
            f"/reports/{report_id}/comments",
            data={"csrf_token": token, "content": "Anonymous comment"},
        )

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with issue_app.app_context():
        assert Comment.query.count() == 0


def test_comment_submission_and_deletion_require_csrf(issue_app):
    with issue_app.app_context():
        reporter = make_user("reporter@example.com")
        commenter = make_user("commenter@example.com")
        report = make_report(reporter, "CSRF comment report")
        comment = Comment(issue=report, author=commenter, content="Keep this comment.")
        db.session.add(comment)
        db.session.commit()
        report_id = report.id
        comment_id = comment.id

    with issue_app.test_client() as client:
        assert log_in(client, "commenter@example.com").status_code == 302
        no_token_comment = client.post(
            f"/reports/{report_id}/comments",
            data={"content": "Missing token"},
        )
        no_token_delete = client.post(
            f"/reports/{report_id}/comments/{comment_id}/delete",
            data={},
        )

    assert no_token_comment.status_code == 400
    assert no_token_delete.status_code == 400


def test_deleting_report_cascades_its_comments(issue_app):
    with issue_app.app_context():
        owner = make_user("report-owner@example.com")
        commenter = make_user("comment-author@example.com")
        report = make_report(owner, "Delete with comment")
        comment = Comment(issue=report, author=commenter, content="This is history.")
        db.session.add(comment)
        db.session.commit()
        report_id = report.id
        comment_id = comment.id

    with issue_app.test_client() as client:
        assert log_in(client, "report-owner@example.com").status_code == 302
        token = csrf_token(client, f"/reports/{report_id}")
        response = client.post(
            f"/reports/{report_id}/delete",
            data={"csrf_token": token},
        )
        assert response.status_code == 302

    with issue_app.app_context():
        assert db.session.get(Issue, report_id) is None
        assert db.session.get(Comment, comment_id) is None
