from typing import Any

from pydantic import BaseModel, Field


class CustomerUpdateRequest(BaseModel):
    name: str | None = None
    email: str | None = None
    language: str | None = None
    city: str | None = None
    emirate: str | None = None
    gender_segment: str | None = None
    size_footwear: str | None = None
    fav_colour: str | None = None
    budget_band: str | None = None
    preferred_store: str | None = None
    address: str | None = None
    area: str | None = None
    country: str | None = None
    device_os: str | None = None
    source: str | None = None
    notes: str | None = None


class SessionUpdateRequest(BaseModel):
    language: str | None = None
    journey: str | None = None
    slots: dict[str, Any] | None = None
    next_slot: str | None = None
    current_node: str | None = None
    basket_json: Any | None = None
    last_shown_json: Any | None = None
    handoff_active: bool | None = None
    cw_conversation_id: str | None = None
    last_message_id: str | None = None


class CrmEventRequest(BaseModel):
    wa_id: str
    event_type: str
    style_code: str | None = None
    variation_id: int | None = None
    category: str | None = None
    colour: str | None = None
    size: str | None = None
    value_aed: float | None = None
    detail: str | None = None


class CrmEventResponse(BaseModel):
    ok: bool
    points: int
    lead_score: int
    stage: str


class LeadCreateRequest(BaseModel):
    wa_id: str
    lead_type: str | None = None
    style_code: str | None = None
    variation_id: int | None = None
    occasion: str | None = None
    need_by_date: str | None = None
    budget_band: str | None = None
    preferred_store: str | None = None
    assigned_queue: str | None = None
    notes: str | None = None


class LeadUpdateRequest(BaseModel):
    stage: str | None = None
    assigned_queue: str | None = None
    cw_conversation_id: str | None = None
    lost_reason: str | None = None
    notes: str | None = None


class ConsentRequest(BaseModel):
    wa_id: str
    purpose: str
    status: str = Field(..., pattern="^(granted|revoked)$")
    wording_version: str = "v1"
    source: str = "whatsapp"


class OtpRequest(BaseModel):
    wa_id: str
    action: str = Field(..., pattern="^(send|check)$")
    code: str | None = None


class OtpResponse(BaseModel):
    ok: bool
    status: str
    code_for_testing: str | None = None
