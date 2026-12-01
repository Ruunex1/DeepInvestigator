"""Pydantic response models exposed by the HTTP API."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Service liveness response."""

    status: Literal["ok"]


class CreateMissionRequest(BaseModel):
    """Public mission-submission request for the M1 baseline."""

    objective: str = Field(min_length=1, max_length=4_000)


class MissionAcceptedResponse(BaseModel):
    """Asynchronous-style acknowledgement returned on mission submission."""

    mission_id: UUID
