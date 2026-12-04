from unittest.mock import Mock

from app import create_app
from services.email_service import send_password_reset_email


def test_reset_email_contains_link_but_not_password(monkeypatch):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "SMTP_HOST": "mailtrap.test",
        "SMTP_PORT": 2525,
        "SMTP_USERNAME": "test-user",
        "SMTP_PASSWORD": "test-smtp-password",
        "SMTP_FROM": "CivicLens <no-reply@example.test>",
        "SMTP_USE_TLS": True,
        "SMTP_USE_SSL": False,
    })
    smtp = Mock()
    smtp_context = Mock()
    smtp_context.__enter__ = Mock(return_value=smtp)
    smtp_context.__exit__ = Mock(return_value=False)
    smtp_factory = Mock(return_value=smtp_context)
    monkeypatch.setattr("services.email_service.smtplib.SMTP", smtp_factory)
    reset_link = "http://127.0.0.1:5000/reset-password#token=random-reset-token"

    with app.app_context():
        send_password_reset_email("resident@example.test", reset_link)

    message = smtp.send_message.call_args.args[0]
    assert message["To"] == "resident@example.test"
    assert reset_link in message.get_content()
    assert "ResidentAccountPassword123!" not in message.get_content()
    smtp.login.assert_called_once_with("test-user", "test-smtp-password")
