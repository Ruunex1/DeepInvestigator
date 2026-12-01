"""Pydantic response models exposed by the HTTP API."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Service liveness response."""

    status: Literal["ok"]
