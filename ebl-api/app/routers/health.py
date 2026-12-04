from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.db import Database, get_db
from app.schemas.health import HealthResponse
from app.services.store import StoreAdapter, get_store

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health_check(
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    db_ok = await db.ping()
    sheets_ok = await store.ping() if settings.STORE_MODE == "sheets" else False
    overall = "ok" if db_ok else "degraded"
    return HealthResponse(
        status=overall,
        db=db_ok,
        sheets=sheets_ok,
        store_mode=settings.STORE_MODE,
        payment_mode=settings.PAYMENT_MODE,
        version=settings.APP_VERSION,
    )
