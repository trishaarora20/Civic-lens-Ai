"""Add private image storage key to issues.

Revision ID: c47a2bd816f0
Revises: f59245ef77a2
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "c47a2bd816f0"
down_revision = "f59245ef77a2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "issues",
        sa.Column("image_key", sa.String(length=40), nullable=True),
    )


def downgrade():
    op.drop_column("issues", "image_key")
