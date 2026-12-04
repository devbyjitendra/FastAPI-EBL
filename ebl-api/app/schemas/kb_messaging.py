from typing import Any

from pydantic import BaseModel, Field


class KbMatchRequest(BaseModel):
    text: str = Field(..., min_length=1)


class KbMatchResponse(BaseModel):
    intent: str | None = None
    slots: dict[str, Any] = Field(default_factory=dict)


class MessagingRenderRequest(BaseModel):
    payload_id: str
    values: dict[str, Any] = Field(default_factory=dict)


class RouteResolveResponse(BaseModel):
    route_id: str
    payload_ids: list[str] = Field(default_factory=list)
    save_to_session: dict[str, Any] = Field(default_factory=dict)
    data_source: str | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
