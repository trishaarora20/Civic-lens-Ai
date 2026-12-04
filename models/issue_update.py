from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from extensions import db


class IssueUpdate(db.Model):
    __tablename__ = "issue_updates"
    __table_args__ = (
        CheckConstraint(
            "status IN ('under_review', 'approved', 'in_progress', 'resolved', 'rejected')",
            name="ck_issue_updates_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    issue_id: Mapped[int] = mapped_column(
        ForeignKey("issues.id", ondelete="CASCADE"),
        nullable=False,
    )
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    issue: Mapped["Issue"] = relationship(back_populates="updates")
    author: Mapped["User"] = relationship(back_populates="issue_updates")


Index("ix_issue_updates_issue_created_at", IssueUpdate.issue_id, IssueUpdate.created_at)
