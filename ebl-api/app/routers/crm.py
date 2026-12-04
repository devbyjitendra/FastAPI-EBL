import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.db import Database, get_db
from app.errors import AppError, NotFoundError, ValidationAppError
from app.schemas.crm import (
    ConsentRequest,
    CrmEventRequest,
    CrmEventResponse,
    CustomerUpdateRequest,
    LeadCreateRequest,
    LeadUpdateRequest,
    OtpRequest,
    OtpResponse,
    SessionUpdateRequest,
)
from app.security import require_api_key
from app.services.notify import send_otp
from app.utils.phone import normalize_phone

router = APIRouter(
    prefix="/api/v1",
    tags=["CRM & Verification"],
    dependencies=[Depends(require_api_key)],
)

EVENT_POINTS: dict[str, int] = {
    "product_viewed": 1,
    "category_selected": 2,
    "size_selected": 2,
    "compared": 2,
    "link_clicked": 3,
    "notify_me": 4,
    "add_to_cart": 5,
    "purchase": 10,
}


def _hash_otp(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


async def _get_setting_int(db: Database, key: str, default: int) -> int:
    row = await db.fetch_one(
        "SELECT value FROM config.settings WHERE setting_key = $1",
        key,
    )
    if not row or row.get("value") is None:
        return default
    try:
        return int(float(str(row["value"]).strip()))
    except (ValueError, TypeError):
        return default


@router.get("/crm/customers/{wa_id}", summary="Get customer profile")
async def get_customer(
    wa_id: str,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(wa_id) or wa_id
    row = await db.fetch_one(
        "SELECT * FROM crm.customers WHERE wa_id = $1",
        norm_wa,
    )
    if not row:
        return {"wa_id": norm_wa, "is_new": True}
    return {**row, "is_new": False}


@router.put("/crm/customers/{wa_id}", summary="Partial upsert customer profile (never overwrite with null)")
async def update_customer(
    wa_id: str,
    body: CustomerUpdateRequest,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(wa_id) or wa_id
    now = datetime.now(timezone.utc)
    data = body.model_dump()
    await db.execute(
        """
        INSERT INTO crm.customers (
            wa_id, name, email, language, city, emirate, gender_segment,
            size_footwear, fav_colour, budget_band, preferred_store,
            address, area, country, device_os, source, notes,
            first_seen, last_seen
        )
        VALUES (
            $1, $2, $3, $4, $5, $6, $7,
            $8, $9, $10, $11,
            $12, $13, $14, $15, $16, $17,
            $18, $18
        )
        ON CONFLICT (wa_id) DO UPDATE SET
            name = COALESCE($2, crm.customers.name),
            email = COALESCE($3, crm.customers.email),
            language = COALESCE($4, crm.customers.language),
            city = COALESCE($5, crm.customers.city),
            emirate = COALESCE($6, crm.customers.emirate),
            gender_segment = COALESCE($7, crm.customers.gender_segment),
            size_footwear = COALESCE($8, crm.customers.size_footwear),
            fav_colour = COALESCE($9, crm.customers.fav_colour),
            budget_band = COALESCE($10, crm.customers.budget_band),
            preferred_store = COALESCE($11, crm.customers.preferred_store),
            address = COALESCE($12, crm.customers.address),
            area = COALESCE($13, crm.customers.area),
            country = COALESCE($14, crm.customers.country),
            device_os = COALESCE($15, crm.customers.device_os),
            source = COALESCE($16, crm.customers.source),
            notes = COALESCE($17, crm.customers.notes),
            last_seen = $18
        """,
        norm_wa,
        data.get("name"),
        data.get("email"),
        data.get("language"),
        data.get("city"),
        data.get("emirate"),
        data.get("gender_segment"),
        data.get("size_footwear"),
        data.get("fav_colour"),
        data.get("budget_band"),
        data.get("preferred_store"),
        data.get("address"),
        data.get("area"),
        data.get("country"),
        data.get("device_os"),
        data.get("source"),
        data.get("notes"),
        now,
    )
    row = await db.fetch_one("SELECT * FROM crm.customers WHERE wa_id = $1", norm_wa)
    return row or {"wa_id": norm_wa}


@router.get("/crm/sessions/{wa_id}", summary="Get conversation session state")
async def get_session(
    wa_id: str,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(wa_id) or wa_id
    row = await db.fetch_one("SELECT * FROM crm.sessions WHERE wa_id = $1", norm_wa)
    if not row:
        return {"wa_id": norm_wa, "slots_json": {}, "handoff_active": False}
    slots = row.get("slots_json") or {}
    if isinstance(slots, str):
        slots = json.loads(slots)
    row["slots_json"] = slots
    return row


@router.put("/crm/sessions/{wa_id}", summary="Upsert session and merge slots_json")
async def update_session(
    wa_id: str,
    body: SessionUpdateRequest,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(wa_id) or wa_id
    now = datetime.now(timezone.utc)
    existing = await db.fetch_one("SELECT slots_json FROM crm.sessions WHERE wa_id = $1", norm_wa)
    merged_slots: dict[str, Any] = {}
    if existing and existing.get("slots_json"):
        raw = existing["slots_json"]
        merged_slots = json.loads(raw) if isinstance(raw, str) else dict(raw)
    if body.slots:
        merged_slots.update(body.slots)

    await db.execute(
        """
        INSERT INTO crm.sessions (
            wa_id, language, journey, slots_json, next_slot, current_node,
            basket_json, last_shown_json, handoff_active, cw_conversation_id,
            last_message_id, last_inbound_at, updated_at
        )
        VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7::jsonb, $8::jsonb, COALESCE($9, FALSE), $10, $11, $12, $12)
        ON CONFLICT (wa_id) DO UPDATE SET
            language = COALESCE($2, crm.sessions.language),
            journey = COALESCE($3, crm.sessions.journey),
            slots_json = $4::jsonb,
            next_slot = COALESCE($5, crm.sessions.next_slot),
            current_node = COALESCE($6, crm.sessions.current_node),
            basket_json = COALESCE($7::jsonb, crm.sessions.basket_json),
            last_shown_json = COALESCE($8::jsonb, crm.sessions.last_shown_json),
            handoff_active = COALESCE($9, crm.sessions.handoff_active),
            cw_conversation_id = COALESCE($10, crm.sessions.cw_conversation_id),
            last_message_id = COALESCE($11, crm.sessions.last_message_id),
            last_inbound_at = $12,
            updated_at = $12
        """,
        norm_wa,
        body.language,
        body.journey,
        json.dumps(merged_slots),
        body.next_slot,
        body.current_node,
        json.dumps(body.basket_json) if body.basket_json is not None else None,
        json.dumps(body.last_shown_json) if body.last_shown_json is not None else None,
        body.handoff_active,
        body.cw_conversation_id,
        body.last_message_id,
        now,
    )
    return await get_session(norm_wa, db)


@router.delete("/crm/sessions/{wa_id}/slots", summary="Clear session slots_json")
async def clear_session_slots(
    wa_id: str,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(wa_id) or wa_id
    await db.execute(
        "UPDATE crm.sessions SET slots_json = '{}'::jsonb, next_slot = NULL, updated_at = $2 WHERE wa_id = $1",
        norm_wa,
        datetime.now(timezone.utc),
    )
    return {"wa_id": norm_wa, "slots_json": {}}


@router.post("/crm/events", response_model=CrmEventResponse, summary="Record CRM behavioural event")
async def record_crm_event(
    body: CrmEventRequest,
    db: Database = Depends(get_db),
) -> CrmEventResponse:
    norm_wa = normalize_phone(body.wa_id) or body.wa_id
    now = datetime.now(timezone.utc)
    points = EVENT_POINTS.get(body.event_type, 0)

    await db.execute(
        """
        INSERT INTO crm.customers (wa_id, first_seen, last_seen)
        VALUES ($1, $2, $2)
        ON CONFLICT (wa_id) DO UPDATE SET last_seen = $2
        """,
        norm_wa,
        now,
    )

    await db.execute(
        """
        INSERT INTO crm.events (
            wa_id, event_type, style_code, variation_id, category,
            colour, size, value_aed, detail, channel, created_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 'whatsapp', $10)
        """,
        norm_wa,
        body.event_type,
        body.style_code,
        body.variation_id,
        body.category,
        body.colour,
        body.size,
        body.value_aed,
        body.detail,
        now,
    )

    for dim, val in (
        ("product", body.style_code),
        ("category", body.category),
        ("colour", body.colour),
    ):
        if val:
            await db.execute(
                """
                INSERT INTO crm.interests (wa_id, dimension, value, score, updated_at)
                VALUES ($1, $2, $3, $4, $5)
                ON CONFLICT (wa_id, dimension, value) DO UPDATE SET
                    score = crm.interests.score + $4,
                    updated_at = $5
                """,
                norm_wa,
                dim,
                val,
                max(1, points),
                now,
            )

    warm_th = await _get_setting_int(db, "lead_score_warm", 30)
    hot_th = await _get_setting_int(db, "lead_score_hot", 60)
    cust = await db.fetch_one(
        "SELECT lead_score, stage FROM crm.customers WHERE wa_id = $1",
        norm_wa,
    )
    new_score = int((cust or {}).get("lead_score") or 0) + points
    cur_stage = (cust or {}).get("stage") or "visitor"
    if body.event_type == "purchase" or cur_stage == "won":
        new_stage = "won"
    elif new_score >= hot_th:
        new_stage = "hot"
    elif new_score >= warm_th:
        new_stage = "warm"
    else:
        new_stage = cur_stage

    await db.execute(
        "UPDATE crm.customers SET lead_score = $2, stage = $3, last_seen = $4 WHERE wa_id = $1",
        norm_wa,
        new_score,
        new_stage,
        now,
    )
    return CrmEventResponse(ok=True, points=points, lead_score=new_score, stage=new_stage)


@router.post("/crm/leads", summary="Create a CRM lead")
async def create_lead(
    body: LeadCreateRequest,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(body.wa_id) or body.wa_id
    lead_id = f"LEAD_{secrets.token_hex(6).upper()}"
    now = datetime.now(timezone.utc)
    cust = await db.fetch_one(
        "SELECT lead_score, stage FROM crm.customers WHERE wa_id = $1",
        norm_wa,
    )
    await db.execute(
        """
        INSERT INTO crm.leads (
            lead_id, wa_id, lead_type, style_code, variation_id, occasion,
            budget_band, preferred_store, lead_score, stage, assigned_queue,
            notes, created_at, updated_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $13)
        """,
        lead_id,
        norm_wa,
        body.lead_type,
        body.style_code,
        body.variation_id,
        body.occasion,
        body.budget_band,
        body.preferred_store,
        int((cust or {}).get("lead_score") or 0),
        (cust or {}).get("stage") or "visitor",
        body.assigned_queue,
        body.notes,
        now,
    )
    return {"lead_id": lead_id, "wa_id": norm_wa, "status": "created"}


@router.patch("/crm/leads/{lead_id}", summary="Update a CRM lead")
async def update_lead(
    lead_id: str,
    body: LeadUpdateRequest,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    existing = await db.fetch_one("SELECT lead_id FROM crm.leads WHERE lead_id = $1", lead_id)
    if not existing:
        raise NotFoundError(f"Lead '{lead_id}' not found.")
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        UPDATE crm.leads
        SET stage = COALESCE($2, stage),
            assigned_queue = COALESCE($3, assigned_queue),
            cw_conversation_id = COALESCE($4, cw_conversation_id),
            lost_reason = COALESCE($5, lost_reason),
            notes = COALESCE($6, notes),
            updated_at = $7
        WHERE lead_id = $1
        """,
        lead_id,
        body.stage,
        body.assigned_queue,
        body.cw_conversation_id,
        body.lost_reason,
        body.notes,
        now,
    )
    row = await db.fetch_one("SELECT * FROM crm.leads WHERE lead_id = $1", lead_id)
    return row or {"lead_id": lead_id}


@router.post("/crm/consent", summary="Record customer consent grant or revocation")
async def record_consent(
    body: ConsentRequest,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    norm_wa = normalize_phone(body.wa_id) or body.wa_id
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO crm.customers (wa_id, first_seen, last_seen)
        VALUES ($1, $2, $2)
        ON CONFLICT (wa_id) DO UPDATE SET last_seen = $2
        """,
        norm_wa,
        now,
    )
    revoked_at = now if body.status == "revoked" else None
    await db.execute(
        """
        INSERT INTO crm.consents (wa_id, purpose, status, wording_version, source, created_at, revoked_at)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        """,
        norm_wa,
        body.purpose,
        body.status,
        body.wording_version,
        body.source,
        now,
        revoked_at,
    )
    if body.purpose.lower() == "marketing":
        await db.execute(
            "UPDATE crm.customers SET marketing_opt_in = $2 WHERE wa_id = $1",
            norm_wa,
            body.status == "granted",
        )
    return {"ok": True, "wa_id": norm_wa, "purpose": body.purpose, "status": body.status}


@router.post("/verify/otp", response_model=OtpResponse, summary="Send or verify phone OTP")
async def verify_otp(
    body: OtpRequest,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OtpResponse:
    norm_wa = normalize_phone(body.wa_id) or body.wa_id
    now = datetime.now(timezone.utc)

    if body.action == "send":
        one_hour_ago = now - timedelta(hours=1)
        sends_last_hour = await db.fetch_val(
            """
            SELECT COUNT(*)
            FROM crm.otp_codes
            WHERE wa_id = $1 AND created_at >= $2
            """,
            norm_wa,
            one_hour_ago,
        )
        if int(sends_last_hour or 0) >= 3:
            raise AppError(
                code="OTP_RATE_LIMITED",
                message="Maximum 3 OTP requests per hour exceeded.",
                status_code=429,
            )

        expiry_mins = await _get_setting_int(db, "otp_expiry", 10)
        code = f"{secrets.randbelow(900000) + 100000}"
        code_hash = _hash_otp(code)
        expires_at = now + timedelta(minutes=expiry_mins)

        await db.execute(
            """
            INSERT INTO crm.otp_codes (wa_id, code_hash, expires_at, attempts, created_at)
            VALUES ($1, $2, $3, 0, $4)
            """,
            norm_wa,
            code_hash,
            expires_at,
            now,
        )
        await send_otp(norm_wa, code)
        return OtpResponse(
            ok=True,
            status="sent",
            code_for_testing=code if settings.APP_ENV == "dev" else None,
        )

    # action == "check"
    if not body.code:
        raise ValidationAppError("Provide 'code' when action='check'.")

    max_attempts = await _get_setting_int(db, "otp_max_attempts", 3)
    record = await db.fetch_one(
        """
        SELECT id, code_hash, expires_at, attempts
        FROM crm.otp_codes
        WHERE wa_id = $1
        ORDER BY created_at DESC
        LIMIT 1
        """,
        norm_wa,
    )
    if not record:
        raise NotFoundError("No OTP found for this number.")

    exp = record["expires_at"]
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now > exp:
        raise AppError(code="OTP_EXPIRED", message="OTP has expired.", status_code=400)

    attempts = int(record.get("attempts") or 0)
    if attempts >= max_attempts:
        raise AppError(
            code="OTP_MAX_ATTEMPTS",
            message="Maximum verification attempts exceeded.",
            status_code=429,
        )

    if not secrets.compare_digest(_hash_otp(body.code.strip()), record["code_hash"]):
        await db.execute(
            "UPDATE crm.otp_codes SET attempts = attempts + 1 WHERE id = $1",
            record["id"],
        )
        raise AppError(code="OTP_INVALID", message="Invalid OTP code.", status_code=400)

    return OtpResponse(ok=True, status="verified")
