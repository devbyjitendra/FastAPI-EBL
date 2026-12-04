import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.db import Database
from app.errors import register_exception_handlers
from app.routers import (
    basket,
    catalog,
    checkout_api,
    checkout_pages,
    config,
    crm,
    health,
    inventory,
    kb,
    links,
    messaging,
    orders,
    pricing,
    shipping,
    support,
    webhooks,
)
from app.services.sheets_store import SheetsClient, SheetsStore
from app.services.woo_store import WooStore
from app.utils.phone import mask_phone

_PHONE_LOG_RE = re.compile(r"(\+?971\d{7,9}|00971\d{7,9}|05\d{8})")


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter that masks phone numbers."""

    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        msg = _PHONE_LOG_RE.sub(lambda m: mask_phone(m.group(0)), msg)
        payload = {
            "ts": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": msg,
        }
        for key in ("request_id", "method", "path", "status_code", "duration_ms", "order_id", "wa_id_masked", "tab"):
            val = getattr(record, key, None)
            if val is not None:
                payload[key] = val
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = get_settings()
    configure_logging(settings.LOG_LEVEL)
    logger = logging.getLogger("ebl.app")

    db = Database(settings.DATABASE_URL)
    try:
        await db.connect()
        logger.info("Database pool connected")
    except Exception as exc:
        logger.warning("Database pool connection deferred/failed on startup: %s", exc)

    app.state.db = db
    if settings.STORE_MODE == "woocommerce":
        app.state.store = WooStore()
    else:
        sheets = SheetsClient(
            spreadsheet_id=settings.GSHEET_ID,
            service_account_json=settings.GOOGLE_SERVICE_ACCOUNT_JSON,
            cache_ttl=settings.SHEETS_CACHE_TTL,
        )
        app.state.sheets = sheets
        app.state.store = SheetsStore(db=db, sheets=sheets, settings=settings)

    yield

    await db.close()
    logger.info("Database pool closed")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="EBL WhatsApp Sales Chatbot API",
        version=settings.APP_VERSION,
        description="REST API powering EBL (UAE camel-leather retail brand) WhatsApp sales chatbot.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    logger = logging.getLogger("ebl.http")

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "HTTP request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(catalog.router)
    app.include_router(catalog.feed_router)
    app.include_router(inventory.router)
    app.include_router(basket.router)
    app.include_router(checkout_api.router)
    app.include_router(checkout_pages.router)
    app.include_router(pricing.router)
    app.include_router(shipping.router)
    app.include_router(orders.router)
    app.include_router(crm.router)
    app.include_router(kb.router)
    app.include_router(messaging.router)
    app.include_router(config.router)
    app.include_router(support.router)
    app.include_router(links.api_router)
    app.include_router(links.public_router)
    app.include_router(webhooks.router)

    return app


app = create_app()
