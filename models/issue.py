from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from extensions import db


class Issue(db.Model):
    __tablename__ = "issues"
    __table_args__ = (
        CheckConstraint(
            "category IN ('pothole', 'garbage', 'water_leakage', "
            "'broken_streetlight', 'drainage', 'damaged_infrastructure', 'other')",
            name="ck_issues_category",
        ),
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_issues_severity",
        ),
        CheckConstraint(
            "status IN ('pending', 'under_review', 'approved', 'in_progress', "
            "'resolved', 'rejected')",
            name="ck_issues_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    city: Mapped[str] = mapped_column(String(100), nullable=False, default="Kota")
    locality: Mapped[str | None] = mapped_column(String(120), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[float | None] = mapped_column(Numeric(9, 6), nullable=True)
    image_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    reporter: Mapped["User"] = relationship(back_populates="issues")
    votes: Mapped[list["Vote"]] = relationship(
        back_populates="issue",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="issue",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    comments: Mapped[list["Comment"]] = relationship(
        back_populates="issue",
        cascade="all, delete-orphan",
    )
    updates: Mapped[list["IssueUpdate"]] = relationship(
        back_populates="issue",
        cascade="all, delete-orphan",
        order_by="IssueUpdate.created_at, IssueUpdate.id",
    )


Index("ix_issues_status_category", Issue.status, Issue.category)
Index("ix_issues_created_at", Issue.created_at)
Index("ix_issues_location", Issue.latitude, Issue.longitude)
