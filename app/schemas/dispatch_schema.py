from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.services.processing_service import ProcessingService


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class SubmissionInput(StrictInput):
    idempotency_key: str = Field(min_length=8, max_length=64)
    content: str = Field(min_length=3, max_length=20000)
    subject: str = Field(min_length=2, max_length=150)
    contact: str = Field(default="", max_length=100)
    location: str = Field(default="", max_length=2000)
    coordinate: dict | None = None
    affected_people: int | None = Field(default=None, ge=1, le=100000)
    episode: Literal["check", "repost", "new"] = "check"
    note: str = Field(default="", max_length=2000)

    @field_validator("coordinate")
    @classmethod
    def valid_point(cls, value):
        return ProcessingService.valid_coordinate(value) if value is not None else None


class TrackingInput(StrictInput):
    replace: bool = False


class SearchScopeInput(StrictInput):
    region_id: int = Field(gt=0)


class DetectScopeInput(StrictInput):
    refresh: bool = False


class TrackingTokenInput(StrictInput):
    tracking_token: str = Field(min_length=20, max_length=100)


class PositionInput(StrictInput):
    tracking_token: str = Field(min_length=20, max_length=100)
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)
    accuracy_m: float = Field(gt=0, le=100000)
    measured_at: datetime


class NoteInput(StrictInput):
    note: str = Field(min_length=3, max_length=2000)


class AssignmentInput(NoteInput):
    status: Literal["en_route", "on_site", "completed", "partial", "cancelled"]
    assisted_people: int = Field(default=0, ge=0, le=100000)


class MergeInput(NoteInput):
    target_id: int = Field(gt=0)


class VerifyInput(NoteInput):
    distinct: bool = False
    location: str | None = Field(default=None, min_length=3, max_length=2000)
    contact: str | None = Field(default=None, max_length=100)
    coordinate: dict | None = None

    @field_validator("coordinate")
    @classmethod
    def valid_point(cls, value):
        return ProcessingService.valid_coordinate(value) if value is not None else None


class TeamMembershipInput(StrictInput):
    user_id: int = Field(gt=0)
    team_id: int = Field(gt=0)
