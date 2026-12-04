from flask import Blueprint, current_app, render_template
from flask_login import current_user
from sqlalchemy import select

from extensions import db
from models import User


frontend_blueprint = Blueprint("frontend", __name__)


@frontend_blueprint.get("/")
def landing():
    admin_setup_available = False
    if current_app.config.get("ADMIN_SETUP_SECRET") and not current_user.is_authenticated:
        has_administrator = db.session.scalar(
            select(User.id)
            .where(User.role == "administrator")
            .limit(1)
        ) is not None
        admin_setup_available = not has_administrator
    return render_template(
        "index.html",
        admin_setup_available=admin_setup_available,
    )


