"""Enforce a single administrator account.

Revision ID: 2c47e1a9c380
Revises: 9a67d2b4301f
"""
from alembic import op
import sqlalchemy as sa


revision = "2c47e1a9c380"
down_revision = "9a67d2b4301f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_users_single_administrator",
        "users",
        ["role"],
        unique=True,
        sqlite_where=sa.text("role = 'administrator'"),
        postgresql_where=sa.text("role = 'administrator'"),
    )


def downgrade():
    op.drop_index("uq_users_single_administrator", table_name="users")
