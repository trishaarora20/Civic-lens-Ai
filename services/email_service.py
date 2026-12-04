import smtplib
import ssl
from email.message import EmailMessage

from flask import current_app


def send_password_reset_email(recipient, reset_url):
    _send_email(
        recipient,
        "Reset your CivicLens AI password",
        "A password reset was requested for your CivicLens AI account.\n\n"
        f"Use this link within 30 minutes:\n{reset_url}\n\n"
        "If you did not request this change, you can ignore this email.",
    )


def send_officer_activation_email(recipient, activation_url):
    _send_email(
        recipient,
        "Activate your CivicLens AI officer account",
        "Your CivicLens AI officer access request was approved.\n\n"
        f"Set your password and activate your account within 24 hours:\n"
        f"{activation_url}\n\n"
        "If you did not request officer access, you can ignore this email.",
    )


def _send_email(recipient, subject, body):
    settings = current_app.config
    host = settings.get("SMTP_HOST")
    sender = settings.get("SMTP_FROM")
    if not host or not sender:
        raise RuntimeError("SMTP_HOST and SMTP_FROM must be configured.")

    use_tls = settings["SMTP_USE_TLS"]
    use_ssl = settings["SMTP_USE_SSL"]
    if use_tls and use_ssl:
        raise RuntimeError("Configure SMTP_USE_TLS or SMTP_USE_SSL, not both.")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = recipient
    message.set_content(body)

    context = ssl.create_default_context()
    port = settings["SMTP_PORT"]
    timeout = settings["SMTP_TIMEOUT"]
    if use_ssl:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=timeout) as smtp:
            _authenticate(smtp, settings)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as smtp:
            if use_tls:
                smtp.starttls(context=context)
                smtp.ehlo()
            _authenticate(smtp, settings)
            smtp.send_message(message)


def _authenticate(smtp, settings):
    username = settings.get("SMTP_USERNAME")
    password = settings.get("SMTP_PASSWORD")
    if bool(username) != bool(password):
        raise RuntimeError("Configure both SMTP_USERNAME and SMTP_PASSWORD.")
    if username:
        smtp.login(username, password)
