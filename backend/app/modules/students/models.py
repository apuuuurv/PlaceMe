"""Tenant-scoped student profile ORM model."""

import uuid

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.base_model import TenantOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class StudentProfile(UUIDPrimaryKeyMixin, TimestampMixin, TenantOwnedMixin, Base):
    """Tenant-specific student academic identity."""

    __tablename__ = "student_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_student_profiles_tenant_id_id"),
        UniqueConstraint("tenant_id", "user_id", name="uq_student_profiles_tenant_user"),
        UniqueConstraint("tenant_id", "roll_number", name="uq_student_profiles_tenant_roll"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    roll_number: Mapped[str] = mapped_column(String(64), nullable=False)
    department: Mapped[str] = mapped_column(String(100), nullable=False)
    graduation_year: Mapped[int] = mapped_column(Integer, nullable=False)
