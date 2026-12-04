"""Add officer activation tokens and application reasons.

Revision ID: 9a67d2b4301f
Revises: 3c438f1e4525
"""
from alembic import op
import sqlalchemy as sa


revision = "9a67d2b4301f"
down_revision = "3c438f1e4525"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("activation_token_hash", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "activation_token_expires_at",
                sa.DateTime(timezone=True),
                nullable=True,
            )
        )
        batch_op.create_unique_constraint(
            "uq_users_activation_token_hash",
            ["activation_token_hash"],
        )

    with op.batch_alter_table("officer_registration_requests") as batch_op:
        batch_op.add_column(sa.Column("reason", sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table("officer_registration_requests") as batch_op:
        batch_op.drop_column("reason")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint(
            "uq_users_activation_token_hash",
            type_="unique",
        )
        batch_op.drop_column("activation_token_expires_at")
        batch_op.drop_column("activation_token_hash")
