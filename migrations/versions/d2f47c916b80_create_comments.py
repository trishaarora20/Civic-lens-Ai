"""Create comments for public issue reports.

Revision ID: d2f47c916b80
Revises: c47a2bd816f0
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "d2f47c916b80"
down_revision = "c47a2bd816f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "comments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "length(trim(content)) BETWEEN 1 AND 2000",
            name="ck_comments_content_length",
        ),
        sa.ForeignKeyConstraint(["issue_id"], ["issues.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_comments_issue_created_at",
        "comments",
        ["issue_id", "created_at"],
        unique=False,
    )


def downgrade():
    op.drop_index("ix_comments_issue_created_at", table_name="comments")
    op.drop_table("comments")
