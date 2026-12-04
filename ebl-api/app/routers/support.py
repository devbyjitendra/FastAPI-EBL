import json
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database, get_db
from app.errors import NotFoundError
from app.schemas.support_links import TicketCreateRequest, TicketCreateResponse
from app.security import require_api_key
from app.utils.phone import normalize_phone

router = APIRouter(
    prefix="/api/v1/support",
    tags=["Support"],
    dependencies=[Depends(require_api_key)],
)


@router.post("/tickets", response_model=TicketCreateResponse, summary="Create a support ticket")
async def create_ticket(
    body: TicketCreateRequest,
    db: Database = Depends(get_db),
) -> TicketCreateResponse:
    norm_wa = normalize_phone(body.wa_id) or body.wa_id
    cat: dict[str, Any] | None = None
    if body.complaint_type_id:
        cat = await db.fetch_one(
            """
            SELECT complaint_type_id, priority_rule, assigned_department, resolution_sla
            FROM kb.complaint_categories
            WHERE complaint_type_id = $1
            """,
            body.complaint_type_id,
        )
    if cat is None:
        cat = await db.fetch_one(
            """
            SELECT complaint_type_id, priority_rule, assigned_department, resolution_sla
            FROM kb.complaint_categories
            WHERE LOWER(issue_type) = LOWER($1)
            LIMIT 1
            """,
            body.issue_type,
        )

    priority = (cat or {}).get("priority_rule") or "normal"
    department = (cat or {}).get("assigned_department") or "customer_care"
    sla = (cat or {}).get("resolution_sla")
    ticket_id = f"TKT-{secrets.token_hex(4).upper()}"
    now = datetime.now(timezone.utc)

    await db.execute(
        """
        INSERT INTO commerce.tickets (
            ticket_id, wa_id, order_id, issue_type, complaint_type_id,
            priority, department, description, photos_json,
            preferred_resolution, status, created_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb, $10, 'open', $11)
        """,
        ticket_id,
        norm_wa,
        body.order_id,
        body.issue_type,
        (cat or {}).get("complaint_type_id") or body.complaint_type_id,
        priority,
        department,
        body.description,
        json.dumps(body.photos or []),
        body.preferred_resolution,
        now,
    )

    return TicketCreateResponse(
        ticket_id=ticket_id,
        priority=priority,
        department=department,
        sla=sla,
    )


@router.get("/tickets/{ticket_id}", summary="Get support ticket details")
async def get_ticket(
    ticket_id: str,
    verified_phone: str = Query(...),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    row = await db.fetch_one(
        "SELECT * FROM commerce.tickets WHERE ticket_id = $1",
        ticket_id,
    )
    if not row or normalize_phone(row.get("wa_id")) != normalize_phone(verified_phone):
        raise NotFoundError("Ticket not found.")
    return row
