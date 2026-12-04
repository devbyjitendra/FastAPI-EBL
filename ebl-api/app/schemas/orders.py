from typing import Any

from pydantic import BaseModel, Field


class OrderSummaryOut(BaseModel):
    order_id: str
    created_at: str
    status: str
    total_aed: float
    item_count: int


class OrdersListResponse(BaseModel):
    orders: list[OrderSummaryOut]


class OrderCancelRequest(BaseModel):
    verified_phone: str
    reason: str = Field(..., min_length=2)


class OrderChangeRequest(BaseModel):
    verified_phone: str
    change_type: str = Field(..., examples=["address"])
    new_details: dict[str, Any]


class OrderRequestResponse(BaseModel):
    request_id: str
    order_id: str
    request_type: str
    status: str


class ReturnCreateRequest(BaseModel):
    verified_phone: str
    order_id: str
    items: list[dict[str, Any]]
    reason: str
    photos: list[str] | None = None


class ReturnCreateResponse(BaseModel):
    return_id: str
    order_id: str
    status: str
