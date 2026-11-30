from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from db.database import Base


class PasswordResetAudit(Base):
    __tablename__ = "password_reset_audits"

    id = Column(Integer, primary_key=True, index=True)
    target_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    admin_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    mode = Column(String(32), nullable=False)
    must_change_password = Column(Boolean, nullable=False)
    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    target_user = relationship("User", foreign_keys=[target_user_id])
    admin_user = relationship("User", foreign_keys=[admin_user_id])
