import os
import secrets
from math import isfinite
from urllib.parse import urlsplit

import click
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, url_for
from flask_wtf import CSRFProtect
from flask_login import current_user

from extensions import db, limiter, login_manager, migrate
from models import AuditLog, Issue, User, Vote


load_dotenv()


class BaseConfig:
    CITY_NAME = "Kota"
    JSON_SORT_KEYS = False
    SECRET_KEY = os.getenv("SECRET_KEY")
    ADMIN_SETUP_SECRET = os.getenv("ADMIN_SETUP_SECRET")
    MAP_TILE_URL = os.getenv(
        "MAP_TILE_URL",
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    )
    MAP_TILE_ATTRIBUTION = os.getenv(
        "MAP_TILE_ATTRIBUTION",
        '&copy; <a href="https://www.openstreetmap.org/copyright">'
        "OpenStreetMap</a> contributors",
    )
    MAP_DEFAULT_LATITUDE = float(os.getenv("MAP_DEFAULT_LATITUDE", "25.18"))
    MAP_DEFAULT_LONGITUDE = float(os.getenv("MAP_DEFAULT_LONGITUDE", "75.83"))
    MAP_DEFAULT_ZOOM = int(os.getenv("MAP_DEFAULT_ZOOM", "12"))
    MAX_IMAGE_UPLOAD_BYTES = 5 * 1024 * 1024
    MAX_CONTENT_LENGTH = MAX_IMAGE_UPLOAD_BYTES + 64 * 1024
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 3600
    SESSION_PROTECTION = "strong"
    RATELIMIT_ENABLED = True
    WTF_CSRF_SECRET_KEY = os.getenv("WTF_CSRF_SECRET_KEY") or os.getenv("SECRET_KEY")
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:5000")
    SMTP_HOST = os.getenv("MAILTRAP_SMTP_HOST") or os.getenv("SMTP_HOST")
    SMTP_PORT = int(
        os.getenv("MAILTRAP_SMTP_PORT")
        or os.getenv("SMTP_PORT")
        or "587"
    )
    SMTP_USERNAME = os.getenv("MAILTRAP_SMTP_USERNAME") or os.getenv("SMTP_USERNAME")
    SMTP_PASSWORD = os.getenv("MAILTRAP_SMTP_PASSWORD") or os.getenv("SMTP_PASSWORD")
    SMTP_FROM = os.getenv("MAILTRAP_SMTP_FROM") or os.getenv("SMTP_FROM")
    SMTP_USE_TLS = (
        os.getenv("MAILTRAP_SMTP_USE_TLS")
        or os.getenv("SMTP_USE_TLS")
        or "true"
    ).lower() in {"1", "true", "yes"}
    SMTP_USE_SSL = (
        os.getenv("MAILTRAP_SMTP_USE_SSL")
        or os.getenv("SMTP_USE_SSL")
        or "false"
    ).lower() in {"1", "true", "yes"}
    SMTP_TIMEOUT = 10


class DevelopmentConfig(BaseConfig):
    ENVIRONMENT = "development"
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "SQLITE_DATABASE_URL",
        "sqlite:///" + os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "instance",
            "civiclens.db",
        ).replace("\\", "/"),
    )


class TestingConfig(BaseConfig):
    ENVIRONMENT = "testing"
    TESTING = True
    SECRET_KEY = "test-only-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    RATELIMIT_ENABLED = False
    WTF_CSRF_ENABLED = True


class ProductionConfig(BaseConfig):
    ENVIRONMENT = "production"
    ENV = "production"
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 3600
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL") or (
        f"https://{os.getenv('VERCEL_URL')}" if os.getenv("VERCEL_URL") else None
    )


def create_app(test_config=None):
    app = Flask(
        __name__,
        static_folder="public",
        static_url_path="/public",
    )

    if test_config is not None:
        app.config.from_object(TestingConfig)
        app.config.update(test_config)
    else:
        environment = os.getenv("FLASK_ENV", "development").lower()
        is_production = environment == "production" or os.getenv("VERCEL") == "1"
        app.config.from_object(
            ProductionConfig if is_production else DevelopmentConfig
        )

        if is_production and not app.config["SECRET_KEY"]:
            raise RuntimeError("SECRET_KEY must be set in production.")

        if not is_production:
            app.config["SECRET_KEY"] = app.config["SECRET_KEY"] or secrets.token_hex(32)
        if is_production:
            public_base_url = app.config.get("PUBLIC_BASE_URL")
            if not public_base_url or not public_base_url.startswith("https://"):
                raise RuntimeError("PUBLIC_BASE_URL must be an HTTPS URL in production.")

    database_url = app.config.get("SQLALCHEMY_DATABASE_URI")
    if app.config.get("ENV") == "production" and database_url:
        if database_url.startswith("postgres://"):
            database_url = database_url.replace(
                "postgres://",
                "postgresql+psycopg://",
                1,
            )
        elif database_url.startswith("postgresql://"):
            database_url = database_url.replace(
                "postgresql://",
                "postgresql+psycopg://",
                1,
            )
        app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    elif app.config.get("ENV") == "production" and not database_url:
        raise RuntimeError("DATABASE_URL must be set in production.")

    tile_url = urlsplit(app.config["MAP_TILE_URL"])
    if (
        tile_url.scheme not in {"http", "https"}
        or not tile_url.netloc
        or tile_url.username
        or tile_url.password
    ):
        raise RuntimeError("MAP_TILE_URL must be an absolute HTTP(S) URL.")
    if app.config.get("ENV") == "production" and tile_url.scheme != "https":
        raise RuntimeError("MAP_TILE_URL must use HTTPS in production.")
    if not app.config["MAP_TILE_ATTRIBUTION"].strip():
        raise RuntimeError("MAP_TILE_ATTRIBUTION must be configured.")
    if (
        not isfinite(app.config["MAP_DEFAULT_LATITUDE"])
        or not -90 <= app.config["MAP_DEFAULT_LATITUDE"] <= 90
        or not isfinite(app.config["MAP_DEFAULT_LONGITUDE"])
        or not -180 <= app.config["MAP_DEFAULT_LONGITUDE"] <= 180
        or not 1 <= app.config["MAP_DEFAULT_ZOOM"] <= 19
    ):
        raise RuntimeError("Map default center or zoom is invalid.")
    app.config["MAP_TILE_ORIGIN"] = f"{tile_url.scheme}://{tile_url.netloc}"

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth.community_login"
    login_manager.login_message_category = "warning"
    limiter.init_app(app)
    CSRFProtect(app)

    @app.before_request
    def require_temporary_password_change():
        if (
            current_user.is_authenticated
            and current_user.must_change_password
            and request.endpoint not in {
                "auth.change_password",
                "auth.logout",
                "static",
            }
        ):
            return redirect(url_for("auth.change_password"))

    @login_manager.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user is not None and user.is_active else None

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def request_too_large(error):
        return render_template("errors/413.html"), 413

    @app.errorhandler(503)
    def service_unavailable(error):
        return render_template("errors/503.html"), 503

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.after_request
    def set_security_headers(response):
        script_policy = (
            "script-src 'self'; "
            if request.endpoint in {"auth.reset_password", "auth.officer_activate"}
            else "script-src 'self' https://cdn.jsdelivr.net; "
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"{script_policy}"
            "style-src 'self' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://cdn.jsdelivr.net "
            f"{app.config['MAP_TILE_ORIGIN']}; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'; "
            "object-src 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(self)"
        response.headers["Cache-Control"] = "no-store"
        if app.config.get("ENV") == "production":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response

    @app.get("/health")
    def health():
        return jsonify(status="ok", service="CivicLens AI"), 200

    from routes.auth import auth_blueprint
    from routes.admin import admin_blueprint
    from routes.community import community_blueprint
    from routes.frontend import frontend_blueprint
    from routes.issues import issues_blueprint
    from routes.officers import officers_blueprint

    app.register_blueprint(frontend_blueprint)
    app.register_blueprint(auth_blueprint)
    app.register_blueprint(issues_blueprint)
    app.register_blueprint(community_blueprint)
    app.register_blueprint(officers_blueprint)
    app.register_blueprint(admin_blueprint)

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt="Admin name")
    def create_admin(email, name):
        """Create the first administrator outside the public registration flow."""
        email = email.strip().lower()
        existing_admin = User.query.filter_by(role="administrator").first()
        if existing_admin:
            raise click.ClickException(
                "An administrator already exists; no additional admin was created."
            )
        if User.query.filter_by(email=email).first():
            raise click.ClickException("That email already belongs to an account.")

        name_parts = name.split()
        if (
            len(name_parts) < 2
            or len(name_parts[0]) < 2
            or len(name_parts[0]) > 80
            or len(" ".join(name_parts[1:])) < 2
            or len(" ".join(name_parts[1:])) > 80
        ):
            raise click.ClickException(
                "Enter an admin name with first and last names, each 2-80 characters."
            )
        password = click.prompt(
            "Admin password",
            hide_input=True,
            confirmation_prompt=True,
        )
        if (
            len(password) < 12
            or len(password) > 128
            or not any(char.islower() for char in password)
            or not any(char.isupper() for char in password)
            or not any(char.isdigit() for char in password)
            or not any(not char.isalnum() for char in password)
        ):
            raise click.ClickException(
                "Use 12-128 characters with upper/lowercase letters, a number, "
                "and a symbol."
            )

        user = User(
            email=email,
            first_name=name_parts[0],
            last_name=" ".join(name_parts[1:]),
            role="administrator",
            is_active=True,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo("Administrator account provisioned.")

    create_admin_command = app.cli.commands["create-admin"]
    app.cli.add_command(click.Command(
        "provision-admin",
        params=create_admin_command.params,
        callback=create_admin_command.callback,
        help="Create the first administrator (alias for create-admin).",
    ))

    @app.cli.command("create-test-officer")
    @click.option("--email", prompt=True)
    @click.option("--first-name", prompt=True)
    @click.option("--last-name", prompt=True)
    @click.option("--department-area", prompt=True)
    def create_test_officer(email, first_name, last_name, department_area):
        """Create a temporary-password officer account in local development only."""
        if (
            app.config.get("ENVIRONMENT") != "development"
            or app.config.get("TESTING")
        ):
            raise click.ClickException(
                "Test officers can only be created in local development."
            )

        password = click.prompt(
            "Temporary password",
            hide_input=True,
            confirmation_prompt=True,
        )
        email = email.strip().lower()
        if "@" not in email or len(email) > 255:
            raise click.ClickException("Enter a valid email address.")
        if User.query.filter_by(email=email).first():
            raise click.ClickException("That email already belongs to an account.")
        if (
            len(password) < 12
            or len(password) > 128
            or not any(char.islower() for char in password)
            or not any(char.isupper() for char in password)
            or not any(char.isdigit() for char in password)
            or not any(not char.isalnum() for char in password)
        ):
            raise click.ClickException(
                "Use 12-128 characters with upper/lowercase letters, a number, "
                "and a symbol."
            )
        if not department_area.strip():
            raise click.ClickException("Department / area is required.")

        officer = User(
            email=email,
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            department_area=department_area.strip(),
            role="officer",
            is_active=True,
            must_change_password=True,
        )
        officer.set_password(password)
        db.session.add(officer)
        db.session.commit()
        click.echo(
            "Development officer account created. The officer must change the "
            "temporary password after signing in."
        )

    return app


app = create_app()
