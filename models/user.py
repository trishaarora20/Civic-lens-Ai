from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from extensions import db


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('resident', 'officer', 'administrator')",
            name="ck_users_role",
        ),
        UniqueConstraint(
            "password_reset_token_hash",
            name="uq_users_password_reset_token_hash",
        ),
        UniqueConstraint(
            "activation_token_hash",
            name="uq_users_activation_token_hash",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_reset_token_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    password_reset_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    activation_token_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    activation_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="resident")
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    department_area: Mapped[str | None] = mapped_column(String(120), nullable=True)
    designation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    must_change_password: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    issues: Mapped[list["Issue"]] = relationship(back_populates="reporter")
    votes: Mapped[list["Vote"]] = relationship(back_populates="user")
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="actor")
    comments: Mapped[list["Comment"]] = relationship(back_populates="author")
    issue_updates: Mapped[list["IssueUpdate"]] = relationship(back_populates="author")

    @property
    def display_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_authenticated(self):
        return True

    @property
    def is_anonymous(self):
        return False

    def get_id(self):
        return str(self.id)

    def set_password(self, password):
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        from werkzeug.security import check_password_hash

        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


Index("ix_users_role_is_active", User.role, User.is_active)
Index(
    "uq_users_single_administrator",
    User.role,
    unique=True,
    sqlite_where=text("role = 'administrator'"),
    postgresql_where=text("role = 'administrator'"),
)
