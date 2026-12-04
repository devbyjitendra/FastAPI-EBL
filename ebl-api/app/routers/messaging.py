import json
import re
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database, get_db
from app.errors import NotFoundError, ValidationAppError
from app.schemas.kb_messaging import MessagingRenderRequest, RouteResolveResponse
from app.security import require_api_key

router = APIRouter(
    prefix="/api/v1/messaging",
    tags=["Messaging"],
    dependencies=[Depends(require_api_key)],
)

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


@router.post("/render", summary="Render a WhatsApp payload template")
async def render_payload(
    body: MessagingRenderRequest,
    db: Database = Depends(get_db),
) -> Any:
    row = await db.fetch_one(
        """
        SELECT payload_id, json_template, status
        FROM messaging.payload_library
        WHERE payload_id = $1
        """,
        body.payload_id,
    )
    if not row:
        raise NotFoundError(f"Payload '{body.payload_id}' not found.")
    if str(row.get("status") or "").strip().lower() == "inactive":
        raise ValidationAppError(f"Payload '{body.payload_id}' is Inactive.")

    rendered = str(row.get("json_template") or "")
    for key, val in body.values.items():
        quoted_pat = re.compile(r'"\{\{\s*' + re.escape(key) + r'\s*\}\}"')
        bare_pat = re.compile(r'\{\{\s*' + re.escape(key) + r'\s*\}\}')
        if isinstance(val, (list, dict)):
            raw_json = json.dumps(val, ensure_ascii=False)
            rendered = quoted_pat.sub(lambda _m: raw_json, rendered)
            rendered = bare_pat.sub(lambda _m: raw_json, rendered)
        else:
            if val is None:
                escaped_inner = ""
                bare_json = "null"
            elif isinstance(val, bool):
                escaped_inner = "true" if val else "false"
                bare_json = escaped_inner
            elif isinstance(val, (int, float)):
                escaped_inner = str(val)
                bare_json = str(val)
            else:
                escaped_inner = json.dumps(str(val), ensure_ascii=False)[1:-1]
                bare_json = json.dumps(str(val), ensure_ascii=False)
            rendered = quoted_pat.sub(lambda _m: f'"{escaped_inner}"', rendered)
            rendered = bare_pat.sub(lambda _m: bare_json, rendered)

    remaining = _PLACEHOLDER_RE.findall(rendered)
    if remaining:
        raise ValidationAppError(
            f"Unfilled template placeholder(s): {', '.join(sorted(set(remaining)))}"
        )

    try:
        return json.loads(rendered)
    except json.JSONDecodeError as exc:
        raise ValidationAppError(f"Rendered template is not valid JSON: {exc}")


def _parse_kv_pairs(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    s = raw.strip()
    if s.startswith("{"):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    out: dict[str, Any] = {}
    for part in re.split(r"[|;&,]", s):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


@router.get(
    "/routes/resolve",
    response_model=RouteResolveResponse,
    summary="Resolve journey route ID and inline parameters",
)
async def resolve_route(
    id: str = Query(..., description="Route identifier, e.g. 'go:N_2|who_for=Men' or 'add_1001'"),
    db: Database = Depends(get_db),
) -> RouteResolveResponse:
    inline_params: dict[str, Any] = {}
    lookup_id = id.strip()
    if "|" in lookup_id:
        parts = lookup_id.split("|")
        lookup_id = parts[0].strip()
        for p in parts[1:]:
            if "=" in p:
                k, v = p.split("=", 1)
                inline_params[k.strip()] = v.strip()

    rows = await db.fetch_all("SELECT * FROM messaging.journey_routes")
    matched: dict[str, Any] | None = None

    # 1. Exact match
    for r in rows:
        if str(r.get("route_id") or "").strip() == lookup_id:
            matched = r
            break

    # 2. Prefix match (e.g. 'add_*')
    if matched is None:
        for r in rows:
            rid = str(r.get("route_id") or "").strip()
            if rid.endswith("*") and lookup_id.startswith(rid[:-1]):
                matched = r
                break

    if matched is None:
        raise NotFoundError(f"Route '{id}' not found.")

    payload_ids = [
        p.strip()
        for p in re.split(r"[;,]", str(matched.get("payload_ids") or ""))
        if p.strip()
    ]
    save_to_session = _parse_kv_pairs(matched.get("save_to_session"))
    save_to_session.update(inline_params)
    filters = _parse_kv_pairs(matched.get("filters"))
    filters.update(inline_params)

    return RouteResolveResponse(
        route_id=lookup_id,
        payload_ids=payload_ids,
        save_to_session=save_to_session,
        data_source=matched.get("data_source"),
        filters=filters,
    )
