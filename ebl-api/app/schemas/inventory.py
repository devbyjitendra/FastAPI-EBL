from pydantic import BaseModel, Field


class InventoryStockResponse(BaseModel):
    variation_id: int
    qty_available: int
    stock_status: str
    by_store: dict[str, int] | None = None


class StoreInventoryItem(BaseModel):
    variation_id: int
    store_id: str
    qty_available: int
    stock_status: str
    updated_at: str = ""


class StoreInventoryResponse(BaseModel):
    items: list[StoreInventoryItem]


class RestockResponse(BaseModel):
    variation_id: int
    expected_restock_date: str | None = None
    confidence: str | None = None


class NotifyStockRequest(BaseModel):
    wa_id: str = Field(..., examples=["971501234567"])
    variation_id: int = Field(..., examples=[1001])
    consent: bool = Field(..., examples=[True])


class NotifyStockResponse(BaseModel):
    alert_id: str
    status: str
