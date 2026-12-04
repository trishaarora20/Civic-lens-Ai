"""Add officer assignment and temporary-password rotation fields.

Revision ID: f7c913a02b8e
Revises: b5d9324e9a1f
"""
from alembic import op
import sqlalchemy as sa


revision = "f7c913a02b8e"
down_revision = "b5d9324e9a1f"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("department_area", sa.String(length=120), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "must_change_password",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("must_change_password")
        batch_op.drop_column("department_area")
