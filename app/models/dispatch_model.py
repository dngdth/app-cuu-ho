"""Additive field-operation tables; RescueRequest remains the canonical case."""
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, text
from app.db.database import Base
from app.models.operations_model import utcnow


class RescueCase(Base):
    __tablename__ = "rescue_case"
    request_id = Column(Integer, ForeignKey("rescue_request.id"), primary_key=True)
    merged_into_id = Column(Integer, ForeignKey("rescue_case.request_id"), index=True)
    subject_key = Column(String(200), nullable=False, default="")
    phone_key = Column(String(32), nullable=False, default="", index=True)
    address_key = Column(Text, nullable=False, default="")
    review_required = Column(Boolean, nullable=False, default=False)
    possible_duplicates = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CaseSubmission(Base):
    __tablename__ = "case_submission"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("rescue_case.request_id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("app_user.id"), nullable=False, index=True)
    idempotency_key = Column(String(64), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key"),)


class RescueTeam(Base):
    __tablename__ = "rescue_team"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    tracker_hash = Column(String(64))
    tracking_user_id = Column(Integer, ForeignKey("app_user.id"))
    longitude = Column(Float)
    latitude = Column(Float)
    accuracy_m = Column(Float)
    measured_at = Column(DateTime(timezone=True))
    received_at = Column(DateTime(timezone=True))
    tracking_started_at = Column(DateTime(timezone=True))


class TeamMember(Base):
    __tablename__ = "rescue_team_member"
    user_id = Column(Integer, ForeignKey("app_user.id"), primary_key=True)
    team_id = Column(Integer, ForeignKey("rescue_team.id"), nullable=False, index=True)


class RescueAssignment(Base):
    __tablename__ = "rescue_assignment"
    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey("rescue_case.request_id"), nullable=False, index=True)
    team_id = Column(Integer, ForeignKey("rescue_team.id"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("app_user.id"), nullable=False)
    status = Column(String(20), nullable=False, default="accepted")
    assisted_people = Column(Integer, nullable=False, default=0)
    note = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    __table_args__ = (
        Index("uq_case_active_assignment", "case_id", unique=True,
              postgresql_where=text("status IN ('accepted', 'en_route', 'on_site')")),
        Index("uq_team_active_assignment", "team_id", unique=True,
              postgresql_where=text("status IN ('accepted', 'en_route', 'on_site')")),
    )
