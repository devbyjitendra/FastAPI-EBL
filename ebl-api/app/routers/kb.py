import re
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database, get_db
from app.errors import NotFoundError
from app.schemas.kb_messaging import KbMatchRequest, KbMatchResponse
from app.security import require_api_key

router = APIRouter(
    prefix="/api/v1/kb",
    tags=["Knowledge Base"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/faqs/{faq_id}", summary="Get FAQ by ID")
async def get_faq(faq_id: str, db: Database = Depends(get_db)) -> dict[str, Any]:
    row = await db.fetch_one("SELECT * FROM kb.faqs WHERE faq_id = $1", faq_id)
    if not row:
        raise NotFoundError(f"FAQ '{faq_id}' not found.")
    return row


@router.get("/faqs", summary="List FAQs by intent")
async def list_faqs(
    intent: str | None = None,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    if intent:
        rows = await db.fetch_all(
            "SELECT * FROM kb.faqs WHERE intent = $1 ORDER BY faq_id",
            intent,
        )
    else:
        rows = await db.fetch_all("SELECT * FROM kb.faqs ORDER BY faq_id")
    return {"faqs": rows}


@router.get("/policies/{policy_id}", summary="Get policy by ID")
async def get_policy(policy_id: str, db: Database = Depends(get_db)) -> dict[str, Any]:
    row = await db.fetch_one("SELECT * FROM kb.policies WHERE policy_id = $1", policy_id)
    if not row:
        raise NotFoundError(f"Policy '{policy_id}' not found.")
    return row


@router.get("/journey/{journey}", summary="Get ordered journey slots where status='Ready'")
async def get_journey_slots(journey: str, db: Database = Depends(get_db)) -> dict[str, Any]:
    rows = await db.fetch_all(
        """
        SELECT * FROM kb.journey_slots
        WHERE journey = $1 AND LOWER(COALESCE(status, '')) = 'ready'
        ORDER BY step_order NULLS LAST, slot_id
        """,
        journey,
    )
    return {"journey": journey, "slots": rows}


@router.get("/synonyms", summary="List slot synonyms")
async def list_synonyms(
    slot: str | None = None,
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    if slot:
        rows = await db.fetch_all(
            "SELECT * FROM kb.slot_synonyms WHERE slot = $1 ORDER BY synonym_id",
            slot,
        )
    else:
        rows = await db.fetch_all("SELECT * FROM kb.slot_synonyms ORDER BY slot, synonym_id")
    return {"synonyms": rows}


@router.get("/replies/{reply_id}", summary="Get journey reply variants")
async def get_reply_variants(reply_id: str, db: Database = Depends(get_db)) -> dict[str, Any]:
    row = await db.fetch_one("SELECT * FROM kb.journey_replies WHERE reply_id = $1", reply_id)
    if not row:
        raise NotFoundError(f"Reply '{reply_id}' not found.")
    variants = [v.strip() for v in str(row.get("text_en") or "").split("||") if v.strip()]
    return {"reply_id": reply_id, "variants": variants, "text_ar": row.get("text_ar")}


@router.post("/match", response_model=KbMatchResponse, summary="Deterministic NLU slot & intent match")
async def match_text(
    body: KbMatchRequest,
    db: Database = Depends(get_db),
) -> KbMatchResponse:
    text = body.text.strip()
    slots: dict[str, Any] = {}

    syn_rows = await db.fetch_all(
        "SELECT slot, value, synonyms_en, synonyms_ar, synonyms_arabizi FROM kb.slot_synonyms"
    )
    for row in syn_rows:
        slot_name = str(row.get("slot") or "").strip()
        if not slot_name or slot_name in slots:
            continue
        candidates: list[str] = [str(row.get("value") or "").strip()]
        for col in ("synonyms_en", "synonyms_ar", "synonyms_arabizi"):
            raw = str(row.get(col) or "")
            candidates.extend(p.strip() for p in re.split(r"[;,|]", raw) if p.strip())
        for kw in candidates:
            if not kw:
                continue
            pattern = r"(?<!\w)" + re.escape(kw) + r"(?!\w)"
            if re.search(pattern, text, flags=re.IGNORECASE):
                slots[slot_name] = row.get("value")
                break

    # Size detection (e.g. "size 42", "eu 41", standalone 35-48)
    if "size" not in slots:
        m_size = re.search(r"\b(?:size|eu)?\s*(3[5-9]|4[0-8])\b", text, flags=re.IGNORECASE)
        if m_size:
            slots["size"] = m_size.group(1)

    # Budget detection
    m_between = re.search(
        r"\b(?:between|from)\s+(\d{2,5})\s+(?:and|to|-)\s+(\d{2,5})\b",
        text,
        flags=re.IGNORECASE,
    )
    m_under = re.search(
        r"\b(?:under|below|max|less than|up to)\s+(\d{2,5})\b",
        text,
        flags=re.IGNORECASE,
    )
    m_over = re.search(
        r"\b(?:over|above|min|more than|at least)\s+(\d{2,5})\b",
        text,
        flags=re.IGNORECASE,
    )
    if m_between:
        slots["budget_min"] = int(m_between.group(1))
        slots["budget_max"] = int(m_between.group(2))
    elif m_under:
        slots["budget_max"] = int(m_under.group(1))
    elif m_over:
        slots["budget_min"] = int(m_over.group(1))

    # Gift detection
    if re.search(r"\b(gift|present|gifting|birthday|anniversary)\b", text, flags=re.IGNORECASE):
        slots["is_gift"] = True

    # Intent matching from kb.faqs keywords
    matched_intent: str | None = None
    faq_rows = await db.fetch_all(
        "SELECT intent, keywords FROM kb.faqs WHERE intent IS NOT NULL"
    )
    for f in faq_rows:
        kws = [k.strip() for k in re.split(r"[;,]", str(f.get("keywords") or "")) if k.strip()]
        for kw in kws:
            if re.search(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", text, flags=re.IGNORECASE):
                matched_intent = f["intent"]
                break
        if matched_intent:
            break

    return KbMatchResponse(intent=matched_intent, slots=slots)
