"""Add officer roles, report workflow states and official updates.

Revision ID: b5d9324e9a1f
Revises: d2f47c916b80
"""
from alembic import op
import sqlalchemy as sa


revision = "b5d9324e9a1f"
down_revision = "d2f47c916b80"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('resident', 'officer', 'administrator')",
        )

    with op.batch_alter_table("issues") as batch_op:
        batch_op.drop_constraint("ck_issues_status", type_="check")
        batch_op.create_check_constraint(
            "ck_issues_status",
            "status IN ('pending', 'under_review', 'approved', "
            "'in_progress', 'resolved', 'rejected')",
        )

    op.create_table(
        "issue_updates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('under_review', 'approved', 'in_progress', "
            "'resolved', 'rejected')",
            name="ck_issue_updates_status",
        ),
        sa.ForeignKeyConstraint(["issue_id"], ["issues.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_issue_updates_issue_created_at",
        "issue_updates",
        ["issue_id", "created_at"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_issue_updates_issue_created_at", table_name="issue_updates")
    op.drop_table("issue_updates")

    op.execute("UPDATE users SET role = 'resident' WHERE role = 'officer'")
    op.execute(
        "UPDATE issues SET status = 'pending' "
        "WHERE status IN ('under_review', 'approved')"
    )

    with op.batch_alter_table("issues") as batch_op:
        batch_op.drop_constraint("ck_issues_status", type_="check")
        batch_op.create_check_constraint(
            "ck_issues_status",
            "status IN ('pending', 'in_progress', 'resolved', 'rejected')",
        )

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("ck_users_role", type_="check")
        batch_op.create_check_constraint(
            "ck_users_role",
            "role IN ('resident', 'administrator')",
        )
