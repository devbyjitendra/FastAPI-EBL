from fastapi import APIRouter, Depends

from app.db import Database, get_db
from app.security import require_api_key

router = APIRouter(
    prefix="/api/v1/config",
    tags=["Config"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/settings", summary="Get active config.settings key-value map")
async def get_config_settings(db: Database = Depends(get_db)) -> dict[str, str]:
    rows = await db.fetch_all(
        "SELECT setting_key, value FROM config.settings ORDER BY setting_key"
    )
    return {r["setting_key"]: str(r.get("value") or "") for r in rows}
