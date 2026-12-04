import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from app.db import Database, get_db
from app.errors import ValidationAppError
from app.schemas.inventory import (
    InventoryStockResponse,
    NotifyStockRequest,
    NotifyStockResponse,
    RestockResponse,
    StoreInventoryItem,
    StoreInventoryResponse,
)
from app.security import require_api_key
from app.services.store import StoreAdapter, get_store
from app.utils.phone import normalize_phone

router = APIRouter(
    prefix="/api/v1/inventory",
    tags=["Inventory"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/stock", response_model=InventoryStockResponse, summary="Get variant stock")
async def get_stock(
    variation_id: int = Query(..., description="Variant ID"),
    channel: str = Query(default="online", pattern="^(online|all)$"),
    store: StoreAdapter = Depends(get_store),
) -> InventoryStockResponse:
    data = await store.get_stock(variation_id=variation_id, channel=channel)
    return InventoryStockResponse(**data)


@router.get(
    "/stores",
    response_model=StoreInventoryResponse,
    summary="Get store-level inventory",
)
async def get_store_inventory(
    variation_id: int | None = Query(default=None),
    store_id: str | None = Query(default=None),
    store: StoreAdapter = Depends(get_store),
) -> StoreInventoryResponse:
    rows = await store.get_store_inventory(variation_id=variation_id, store_id=store_id)
    return StoreInventoryResponse(items=[StoreInventoryItem(**r) for r in rows])


@router.get("/restock", response_model=RestockResponse, summary="Get restock ETA")
async def get_restock(
    variation_id: int = Query(..., description="Variant ID"),
    store: StoreAdapter = Depends(get_store),
) -> RestockResponse:
    row = await store.get_restock(variation_id=variation_id)
    if not row:
        return RestockResponse(
            variation_id=variation_id,
            expected_restock_date=None,
            confidence=None,
        )
    return RestockResponse(**row)


@router.post(
    "/notify",
    response_model=NotifyStockResponse,
    summary="Subscribe to back-in-stock alert",
)
async def notify_back_in_stock(
    body: NotifyStockRequest,
    db: Database = Depends(get_db),
) -> NotifyStockResponse:
    if not body.consent:
        raise ValidationAppError("Customer consent is required for stock alerts.")
    wa_id = normalize_phone(body.wa_id)
    if not wa_id:
        raise ValidationAppError("Valid wa_id is required.")
    alert_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO crm.stock_alerts (alert_id, wa_id, variation_id, created_at)
        VALUES ($1, $2, $3, $4)
        """,
        alert_id,
        wa_id,
        body.variation_id,
        now,
    )
    return NotifyStockResponse(alert_id=str(alert_id), status="subscribed")
