from pydantic import BaseModel, Field


class TicketCreateRequest(BaseModel):
    wa_id: str
    order_id: str | None = None
    issue_type: str
    complaint_type_id: str | None = None
    description: str | None = None
    photos: list[str] | None = None
    preferred_resolution: str | None = None


class TicketCreateResponse(BaseModel):
    ticket_id: str
    priority: str
    department: str
    sla: str | None = None


class ShortLinkCreateRequest(BaseModel):
    long_url: str
    ref: str | None = None
    campaign: str | None = None
    wa_id: str | None = None


class ShortLinkCreateResponse(BaseModel):
    short_url: str
    code: str
