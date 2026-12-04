import csv
import io
import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.db import Database, get_db
from app.errors import NotFoundError, ValidationAppError
from app.schemas.catalog import (
    AppointmentSlotOut,
    AppointmentSlotsResponse,
    CategoriesResponse,
    CategoryOut,
    CompareProductsResponse,
    ContactChannelsResponse,
    EventOut,
    EventsResponse,
    NearestStoreOut,
    NearestStoresResponse,
    OptionItem,
    OptionsResponse,
    ProductDetailResponse,
    ProductImagesOut,
    ProductMediaResponse,
    ProductPackageOut,
    ProductPolicyOut,
    ProductSearchItem,
    ProductSearchResponse,
    ProductVariantOut,
    SizeChartRow,
    SizeGuideResponse,
    StoreHourOut,
    StoreHoursResponse,
    StoreOut,
    StoresResponse,
    VariantPriceResponse,
)
from app.security import require_api_key, verify_feed_key
from app.services.store import StoreAdapter, get_store

router = APIRouter(
    prefix="/api/v1",
    tags=["Catalog"],
    dependencies=[Depends(require_api_key)],
)

_SIZE_CHART_PATH = Path(__file__).resolve().parent.parent / "data" / "size_chart.json"


def _load_size_chart() -> dict[str, Any]:
    with _SIZE_CHART_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _who_for_genders(who_for: str | None) -> set[str] | None:
    if not who_for:
        return None
    val = who_for.strip().lower()
    if val in {"men", "man", "male", "him"}:
        return {"men", "unisex"}
    if val in {"women", "woman", "female", "her"}:
        return {"women", "unisex"}
    if val in {"kids", "kid", "junior", "infant", "child", "children"}:
        return {"junior", "infant"}
    return {val}


def _split_semi(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.split(";") if part.strip()]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def _is_store_open_now(hours_str: str | None) -> bool:
    if not hours_str:
        return True
    # Best-effort parse for "10:00-22:00" or "10:00 - 22:00"
    import re

    m = re.search(r"(\d{1,2}:\d{2})\s*[-–]\s*(\d{1,2}:\d{2})", hours_str)
    if not m:
        return True
    try:
        now_t = datetime.now().time()
        start_t = datetime.strptime(m.group(1), "%H:%M").time()
        end_t = datetime.strptime(m.group(2), "%H:%M").time()
        if start_t <= end_t:
            return start_t <= now_t <= end_t
        return now_t >= start_t or now_t <= end_t
    except ValueError:
        return True


async def _get_colour_families(db: Database) -> dict[str, set[str]]:
    rows = await db.fetch_all(
        """
        SELECT value, maps_to_catalog
        FROM kb.slot_synonyms
        WHERE LOWER(slot) = 'colour'
        """
    )
    families: dict[str, set[str]] = {}
    for r in rows:
        fam = str(r.get("value") or "").strip()
        if not fam:
            continue
        members = {m.lower() for m in _split_semi(r.get("maps_to_catalog"))}
        if not members:
            members = {fam.lower()}
        families[fam] = members
    return families


async def _load_active_catalog(
    db: Database,
    store: StoreAdapter,
    *,
    include_out_of_stock: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]], dict[int, int]]:
    products = await db.fetch_all(
        """
        SELECT style_code, product_name, category, collection, gender_age,
               occasion_tags, selling_points, price_from_aed, price_to_aed,
               product_url, home_image, colours, sizes, gift_suitable,
               gift_wrap, return_eligible, return_window_days, exchange_eligible,
               warranty, alternative_products, matching_style, complete_the_look
        FROM catalog.products
        WHERE LOWER(COALESCE(bot_ready::text, '')) IN ('yes', 'true', 't', '1')
        """
    )
    variants = await db.fetch_all(
        """
        SELECT variation_id, style_code, variant_name, colour, size,
               selling_price_aed, home_image, side_image, top_image,
               closeup_image, back_image, image_alt, product_url
        FROM catalog.product_variants
        WHERE LOWER(COALESCE(sellable::text, '')) IN ('yes', 'true', 't', '1')
        """
    )
    stock_map = await store.get_stock_map("ONLINE")
    variants_by_style: dict[str, list[dict[str, Any]]] = {}
    for v in variants:
        vid = int(v["variation_id"])
        qty = stock_map.get(vid, 0)
        if not include_out_of_stock and qty <= 0:
            continue
        v["qty_available"] = qty
        variants_by_style.setdefault(v["style_code"], []).append(v)

    in_stock_products = [p for p in products if variants_by_style.get(p["style_code"])]
    return in_stock_products, variants_by_style, stock_map


async def _filter_products(
    db: Database,
    products: list[dict[str, Any]],
    variants_by_style: dict[str, list[dict[str, Any]]],
    *,
    who_for: str | None = None,
    product_group: str | None = None,
    product_type: str | None = None,
    category: str | None = None,
    collection: str | None = None,
    occasion: str | None = None,
    colour: str | None = None,
    size: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    is_gift: bool | None = None,
) -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    colour_families = await _get_colour_families(db)
    allowed_genders = _who_for_genders(who_for)

    group_categories: set[str] | None = None
    type_categories: set[str] | None = None
    if product_group or product_type:
        cat_rows = await db.fetch_all(
            "SELECT category, product_group, product_type FROM catalog.categories"
        )
        if product_group:
            group_categories = {
                str(r["category"]).lower()
                for r in cat_rows
                if str(r.get("product_group") or "").strip().lower()
                == product_group.strip().lower()
                and r.get("category")
            }
        if product_type:
            type_categories = {
                str(r["category"]).lower()
                for r in cat_rows
                if str(r.get("product_type") or "").strip().lower()
                == product_type.strip().lower()
                and r.get("category")
            }

    target_colours: set[str] | None = None
    if colour:
        c_low = colour.strip().lower()
        for fam_name, members in colour_families.items():
            if fam_name.lower() == c_low:
                target_colours = members
                break
        if target_colours is None:
            target_colours = {c_low}

    filtered: list[dict[str, Any]] = []
    for p in products:
        if allowed_genders is not None:
            ga = str(p.get("gender_age") or "").strip().lower()
            if ga not in allowed_genders:
                continue
        p_cat = str(p.get("category") or "").strip().lower()
        if group_categories is not None and p_cat not in group_categories:
            continue
        if type_categories is not None and p_cat not in type_categories:
            continue
        if category and p_cat != category.strip().lower():
            continue
        if collection and str(p.get("collection") or "").strip().lower() != collection.strip().lower():
            continue
        if occasion:
            occ_tags = {o.lower() for o in _split_semi(p.get("occasion_tags"))}
            if occasion.strip().lower() not in occ_tags:
                continue
        if is_gift is True and str(p.get("gift_suitable") or "").strip().lower() not in {"yes", "true", "t", "1"}:
            continue

        # Variant-level filters (colour, size, price)
        matching_vars = []
        for v in variants_by_style.get(p["style_code"], []):
            if target_colours is not None:
                v_col = str(v.get("colour") or "").strip().lower()
                if v_col not in target_colours:
                    continue
            if size and str(v.get("size") or "").strip().lower() != size.strip().lower():
                continue
            v_price = float(v.get("selling_price_aed") or 0.0)
            if min_price is not None and v_price < min_price:
                continue
            if max_price is not None and v_price > max_price:
                continue
            matching_vars.append(v)

        if not matching_vars:
            continue

        p_copy = dict(p)
        p_copy["_matching_variants"] = matching_vars
        filtered.append(p_copy)

    return filtered, colour_families


@router.get("/catalog/options", response_model=OptionsResponse, summary="Get journey slot options")
async def get_catalog_options(
    slot: str = Query(
        ...,
        pattern="^(who_for|product_group|occasion|product_type|collection|colour|size|budget|city)$",
    ),
    who_for: str | None = None,
    product_group: str | None = None,
    occasion: str | None = None,
    product_type: str | None = None,
    collection: str | None = None,
    colour: str | None = None,
    size: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    is_gift: bool | None = None,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> OptionsResponse:
    if slot == "city":
        stores_resp = await get_stores(city=None, open_now=False, db=db)
        city_counts: dict[str, int] = {}
        for s in stores_resp.stores:
            if s.city:
                city_counts[s.city] = city_counts.get(s.city, 0) + 1
        opts = [
            OptionItem(id=c, title=c, count=cnt)
            for c, cnt in sorted(city_counts.items())
        ][:10]
        return OptionsResponse(
            slot=slot,
            options=opts,
            matching_products=len(stores_resp.stores),
            skip=len(opts) <= 1,
        )

    products, variants_by_style, _ = await _load_active_catalog(
        db, store, include_out_of_stock=include_out_of_stock
    )
    filtered, colour_families = await _filter_products(
        db,
        products,
        variants_by_style,
        who_for=who_for,
        product_group=product_group,
        product_type=product_type,
        collection=collection,
        occasion=occasion,
        colour=colour,
        size=size,
        min_price=min_price,
        max_price=max_price,
        is_gift=is_gift,
    )

    counts: dict[str, int] = {}
    if slot == "who_for":
        for label, genders in [
            ("Men", {"men", "unisex"}),
            ("Women", {"women", "unisex"}),
            ("Kids", {"junior", "infant"}),
        ]:
            cnt = sum(
                1
                for p in filtered
                if str(p.get("gender_age") or "").strip().lower() in genders
            )
            if cnt > 0:
                counts[label] = cnt
    elif slot in {"product_group", "product_type"}:
        cat_rows = await db.fetch_all(
            "SELECT category, product_group, product_type FROM catalog.categories"
        )
        cat_lookup: dict[str, set[str]] = {}
        for r in cat_rows:
            val = str(r.get(slot) or "").strip()
            cat = str(r.get("category") or "").strip().lower()
            if val and cat:
                cat_lookup.setdefault(val, set()).add(cat)
        for val, cats in cat_lookup.items():
            cnt = sum(
                1
                for p in filtered
                if str(p.get("category") or "").strip().lower() in cats
            )
            if cnt > 0:
                counts[val] = cnt
    elif slot == "collection":
        for p in filtered:
            col = str(p.get("collection") or "").strip()
            if col:
                counts[col] = counts.get(col, 0) + 1
    elif slot == "occasion":
        for p in filtered:
            for occ in set(_split_semi(p.get("occasion_tags"))):
                counts[occ] = counts.get(occ, 0) + 1
    elif slot == "colour":
        for fam, members in colour_families.items():
            cnt = 0
            for p in filtered:
                var_cols = {
                    str(v.get("colour") or "").strip().lower()
                    for v in p["_matching_variants"]
                }
                if var_cols & members:
                    cnt += 1
            if cnt > 0:
                counts[fam] = cnt
        if not colour_families:
            for p in filtered:
                for col in {
                    str(v.get("colour") or "").strip()
                    for v in p["_matching_variants"]
                    if v.get("colour")
                }:
                    counts[col] = counts.get(col, 0) + 1
    elif slot == "size":
        for p in filtered:
            for sz in {
                str(v.get("size") or "").strip()
                for v in p["_matching_variants"]
                if v.get("size")
            }:
                counts[sz] = counts.get(sz, 0) + 1
    elif slot == "budget":
        row = await db.fetch_one(
            "SELECT value FROM config.settings WHERE setting_key = 'budget_bands'"
        )
        raw_bands = (
            str(row["value"])
            if row and row.get("value")
            else "0-250, 250-500, 500-1000, 1000-2000, 2000+"
        )
        for band in [b.strip() for b in raw_bands.split(",") if b.strip()]:
            if band.endswith("+"):
                low = float(band[:-1])
                high = float("inf")
            elif "-" in band:
                lo_s, hi_s = band.split("-", 1)
                low, high = float(lo_s), float(hi_s)
            else:
                continue
            cnt = 0
            for p in filtered:
                prices = [
                    float(v.get("selling_price_aed") or 0)
                    for v in p["_matching_variants"]
                ]
                if any(low <= pr <= high for pr in prices):
                    cnt += 1
            if cnt > 0:
                counts[band] = cnt

    opts = [
        OptionItem(id=k, title=k, count=v)
        for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    ][:10]

    return OptionsResponse(
        slot=slot,
        options=opts,
        matching_products=len(filtered),
        skip=len(opts) <= 1,
    )


@router.get(
    "/catalog/products/search",
    response_model=ProductSearchResponse,
    summary="Search in-stock bot-ready products",
)
async def search_products(
    q: str | None = None,
    who_for: str | None = None,
    product_group: str | None = None,
    product_type: str | None = None,
    category: str | None = None,
    collection: str | None = None,
    occasion: str | None = None,
    colour: str | None = None,
    size: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    is_gift: bool | None = None,
    include_out_of_stock: bool = Query(
        default=False,
        description="Include out-of-stock variants/products",
    ),
    include_variants: bool = Query(
        default=False,
        description="Include full variants list on each product",
    ),
    sort: str = Query(
        default="best_match",
        pattern="^(best_match|price_asc|price_desc|newest)$",
    ),
    limit: int = Query(default=5, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> ProductSearchResponse:
    products, variants_by_style, _ = await _load_active_catalog(
        db, store, include_out_of_stock=include_out_of_stock
    )
    filtered, _ = await _filter_products(
        db,
        products,
        variants_by_style,
        who_for=who_for,
        product_group=product_group,
        product_type=product_type,
        category=category,
        collection=collection,
        occasion=occasion,
        colour=colour,
        size=size,
        min_price=min_price,
        max_price=max_price,
        is_gift=is_gift,
    )

    q_terms = [t.lower() for t in (q or "").split() if t.strip()]
    scored: list[tuple[float, dict[str, Any]]] = []
    for p in filtered:
        score = 1.0
        if q_terms:
            haystack = " ".join(
                str(p.get(f) or "")
                for f in (
                    "product_name",
                    "category",
                    "collection",
                    "occasion_tags",
                    "selling_points",
                    "colours",
                )
            ).lower()
            hits = sum(1 for term in q_terms if term in haystack)
            if hits == 0:
                continue
            score = round(hits / len(q_terms), 2)
        p["_match_score"] = score
        scored.append((score, p))

    def _min_var_price(prod: dict[str, Any]) -> float:
        prices = [float(v.get("selling_price_aed") or 0.0) for v in prod["_matching_variants"]]
        return min(prices) if prices else 0.0

    if sort == "price_asc":
        scored.sort(key=lambda x: _min_var_price(x[1]))
    elif sort == "price_desc":
        scored.sort(key=lambda x: _min_var_price(x[1]), reverse=True)
    elif sort == "newest":
        scored.sort(key=lambda x: str(x[1].get("style_code") or ""), reverse=True)
    else:
        scored.sort(key=lambda x: (-x[0], str(x[1].get("product_name") or "")))

    total_count = len(scored)
    page = scored[offset : offset + limit]

    items: list[ProductSearchItem] = []
    for score, p in page:
        mvars = p["_matching_variants"]
        min_p = _min_var_price(p)
        colours_list = sorted(
            {str(v.get("colour") or "").strip() for v in mvars if v.get("colour")}
        )
        sizes_list = sorted(
            {str(v.get("size") or "").strip() for v in mvars if v.get("size")}
        )
        default_vid = int(mvars[0]["variation_id"]) if mvars else None
        variant_list = (
            [
                ProductVariantOut(
                    variation_id=int(v["variation_id"]),
                    size=v.get("size"),
                    colour=v.get("colour"),
                    price=round(float(v.get("selling_price_aed") or 0.0), 2),
                    in_stock=int(v.get("qty_available") or 0) > 0,
                    qty_available=int(v.get("qty_available") or 0),
                    image=v.get("home_image") or p.get("home_image"),
                    images=ProductImagesOut(
                        home=v.get("home_image") or p.get("home_image"),
                        side=v.get("side_image"),
                        top=v.get("top_image"),
                        closeup=v.get("closeup_image"),
                        back=v.get("back_image"),
                    ),
                )
                for v in mvars
            ]
            if include_variants
            else None
        )
        items.append(
            ProductSearchItem(
                style_code=p["style_code"],
                product_name=p.get("product_name") or "",
                collection=p.get("collection"),
                category=p.get("category"),
                selling_points=p.get("selling_points"),
                price=round(min_p, 2),
                image=p.get("home_image") or (mvars[0].get("home_image") if mvars else None),
                product_url=p.get("product_url"),
                colours=colours_list,
                sizes_in_stock=sizes_list,
                default_variation_id=default_vid,
                match_score=score if q_terms else None,
                variants=variant_list,
            )
        )

    return ProductSearchResponse(count=total_count, products=items)


async def _build_product_detail(
    db: Database,
    store: StoreAdapter,
    style_code: str,
) -> ProductDetailResponse:
    prod = await db.fetch_one(
        """
        SELECT style_code, product_name, category, collection, gender_age,
               occasion_tags, selling_points, price_from_aed, price_to_aed,
               product_url, home_image, gift_wrap, return_eligible,
               return_window_days, exchange_eligible, warranty
        FROM catalog.products
        WHERE style_code = $1
        """,
        style_code,
    )
    if not prod:
        raise NotFoundError(f"Product '{style_code}' not found.")

    variants = await db.fetch_all(
        """
        SELECT variation_id, size, colour, selling_price_aed,
               home_image, side_image, top_image, closeup_image, back_image,
               package_l_cm, package_w_cm, package_h_cm, shipping_weight_kg,
               sellable
        FROM catalog.product_variants
        WHERE style_code = $1 AND LOWER(COALESCE(sellable::text, '')) IN ('yes', 'true', 't', '1')
        ORDER BY variation_id
        """,
        style_code,
    )
    stock_map = await store.get_stock_map("ONLINE")
    promos = await store.get_promotions(style_code=style_code)

    variant_outs: list[ProductVariantOut] = []
    first_var = variants[0] if variants else {}
    for v in variants:
        vid = int(v["variation_id"])
        qty = stock_map.get(vid, 0)
        reg = float(v.get("selling_price_aed") or 0.0)
        best = reg
        for pr in promos:
            if pr["discount_type"] == "percent":
                best = min(best, round(reg * (1.0 - pr["discount_value"] / 100.0), 2))
            elif pr["discount_type"] == "amount":
                best = min(best, round(max(0.0, reg - pr["discount_value"]), 2))
        variant_outs.append(
            ProductVariantOut(
                variation_id=vid,
                size=v.get("size"),
                colour=v.get("colour"),
                price=round(best, 2),
                in_stock=qty > 0,
                qty_available=qty,
                image=v.get("home_image") or prod.get("home_image"),
                images=ProductImagesOut(
                    home=v.get("home_image") or prod.get("home_image"),
                    side=v.get("side_image"),
                    top=v.get("top_image"),
                    closeup=v.get("closeup_image"),
                    back=v.get("back_image"),
                ),
            )
        )

    return ProductDetailResponse(
        style_code=prod["style_code"],
        product_name=prod.get("product_name") or "",
        category=prod.get("category"),
        collection=prod.get("collection"),
        gender_age=prod.get("gender_age"),
        occasion_tags=prod.get("occasion_tags"),
        selling_points=prod.get("selling_points"),
        price_from_aed=float(prod["price_from_aed"]) if prod.get("price_from_aed") is not None else None,
        price_to_aed=float(prod["price_to_aed"]) if prod.get("price_to_aed") is not None else None,
        product_url=prod.get("product_url"),
        variants=variant_outs,
        images=ProductImagesOut(
            home=first_var.get("home_image") or prod.get("home_image"),
            side=first_var.get("side_image"),
            top=first_var.get("top_image"),
            closeup=first_var.get("closeup_image"),
            back=first_var.get("back_image"),
        ),
        package=ProductPackageOut(
            l_cm=float(first_var["package_l_cm"]) if first_var.get("package_l_cm") is not None else None,
            w_cm=float(first_var["package_w_cm"]) if first_var.get("package_w_cm") is not None else None,
            h_cm=float(first_var["package_h_cm"]) if first_var.get("package_h_cm") is not None else None,
            weight_kg=float(first_var["shipping_weight_kg"]) if first_var.get("shipping_weight_kg") is not None else None,
        ),
        policy=ProductPolicyOut(
            return_eligible=prod.get("return_eligible"),
            return_window_days=prod.get("return_window_days"),
            exchange_eligible=prod.get("exchange_eligible"),
            gift_wrap=prod.get("gift_wrap"),
            warranty=prod.get("warranty"),
        ),
    )


@router.get(
    "/catalog/products/compare",
    response_model=CompareProductsResponse,
    summary="Compare 2-3 products side by side",
)
async def compare_products(
    codes: str = Query(..., description="Comma-separated style_codes (2-3)"),
    size: str | None = Query(default=None, description="Filter variants by size"),
    colour: str | None = Query(default=None, description="Filter variants by colour"),
    in_stock_only: bool = Query(default=False, description="Only include in-stock variants"),
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> CompareProductsResponse:
    code_list = [c.strip() for c in codes.split(",") if c.strip()][:3]
    if len(code_list) < 2:
        raise ValidationAppError("Provide at least 2 style_codes in 'codes'.")
    details = [await _build_product_detail(db, store, code) for code in code_list]
    if size or colour or in_stock_only:
        for d in details:
            variants = d.variants
            if size:
                variants = [v for v in variants if (v.size or "").lower() == size.strip().lower()]
            if colour:
                variants = [v for v in variants if (v.colour or "").lower() == colour.strip().lower()]
            if in_stock_only:
                variants = [v for v in variants if v.in_stock]
            d.variants = variants
            if variants and variants[0].images is not None:
                d.images = variants[0].images
    return CompareProductsResponse(products=details)


@router.get(
    "/catalog/products/{style_code}",
    response_model=ProductDetailResponse,
    summary="Get full product details",
)
async def get_product_detail(
    style_code: str,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> ProductDetailResponse:
    return await _build_product_detail(db, store, style_code)


@router.get(
    "/catalog/products/{style_code}/variants",
    response_model=list[ProductVariantOut],
    summary="Filter product variants by size/colour",
)
async def get_product_variants(
    style_code: str,
    size: str | None = None,
    colour: str | None = None,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> list[ProductVariantOut]:
    detail = await _build_product_detail(db, store, style_code)
    results = detail.variants
    if size:
        results = [v for v in results if (v.size or "").lower() == size.strip().lower()]
    if colour:
        results = [v for v in results if (v.colour or "").lower() == colour.strip().lower()]
    return results


@router.get(
    "/catalog/products/{style_code}/media",
    response_model=ProductMediaResponse,
    summary="Get product media gallery",
)
async def get_product_media(
    style_code: str,
    db: Database = Depends(get_db),
) -> ProductMediaResponse:
    prod = await db.fetch_one(
        "SELECT home_image, product_name FROM catalog.products WHERE style_code = $1",
        style_code,
    )
    if not prod:
        raise NotFoundError(f"Product '{style_code}' not found.")
    var = await db.fetch_one(
        """
        SELECT home_image, side_image, top_image, closeup_image, back_image, image_alt
        FROM catalog.product_variants
        WHERE style_code = $1
        LIMIT 1
        """,
        style_code,
    )
    imgs: list[str] = []
    for candidate in (
        prod.get("home_image"),
        var.get("home_image") if var else None,
        var.get("side_image") if var else None,
        var.get("top_image") if var else None,
        var.get("closeup_image") if var else None,
        var.get("back_image") if var else None,
    ):
        if candidate and candidate not in imgs:
            imgs.append(candidate)
    return ProductMediaResponse(
        images=imgs,
        alt_text=(var.get("image_alt") if var else None) or prod.get("product_name"),
    )


@router.get(
    "/catalog/products/{style_code}/size-guide",
    response_model=SizeGuideResponse,
    summary="Get size guide and recommendation",
)
async def get_size_guide(
    style_code: str,
    usual_size: str | None = None,
    db: Database = Depends(get_db),
) -> SizeGuideResponse:
    prod = await db.fetch_one(
        "SELECT style_code FROM catalog.products WHERE style_code = $1",
        style_code,
    )
    if not prod:
        raise NotFoundError(f"Product '{style_code}' not found.")
    chart_data = _load_size_chart()
    rows = [SizeChartRow(**r) for r in chart_data["size_chart"]]
    recommended: str | None = None
    if usual_size:
        u = usual_size.strip().upper()
        for r in rows:
            if u in {r.eu.upper(), r.uk.upper(), r.us.upper()}:
                recommended = f"EU {r.eu}"
                break
        if recommended is None:
            recommended = f"EU {usual_size.strip()}"
    return SizeGuideResponse(
        size_chart=rows,
        fit_note=chart_data["fit_note"],
        recommended_size=recommended,
    )


@router.get(
    "/catalog/variants/{variation_id}/price",
    response_model=VariantPriceResponse,
    summary="Get live price with active promotions",
)
async def get_variant_price(
    variation_id: int,
    store: StoreAdapter = Depends(get_store),
) -> VariantPriceResponse:
    price_info = await store.get_price(variation_id)
    if not price_info:
        raise NotFoundError(f"Variant {variation_id} not found.")
    return VariantPriceResponse(**price_info)


@router.get(
    "/catalog/products/{style_code}/related",
    response_model=ProductSearchResponse,
    summary="Get complete-the-look related products in stock",
)
async def get_related_products(
    style_code: str,
    colour: str | None = None,
    limit: int = Query(default=5, ge=1, le=10),
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> ProductSearchResponse:
    prod = await db.fetch_one(
        "SELECT complete_the_look FROM catalog.products WHERE style_code = $1",
        style_code,
    )
    if not prod:
        raise NotFoundError(f"Product '{style_code}' not found.")
    related_codes = [
        c.strip()
        for c in str(prod.get("complete_the_look") or "").replace(";", ",").split(",")
        if c.strip()
    ]
    if not related_codes:
        return ProductSearchResponse(count=0, products=[])

    products, variants_by_style, _ = await _load_active_catalog(
        db, store, include_out_of_stock=include_out_of_stock
    )
    rel_prods = [p for p in products if p["style_code"] in related_codes]
    filtered, _ = await _filter_products(
        db, rel_prods, variants_by_style, colour=colour
    )
    out: list[ProductSearchItem] = []
    for p in filtered[:limit]:
        mvars = p["_matching_variants"]
        min_p = min(float(v.get("selling_price_aed") or 0.0) for v in mvars)
        out.append(
            ProductSearchItem(
                style_code=p["style_code"],
                product_name=p.get("product_name") or "",
                collection=p.get("collection"),
                category=p.get("category"),
                selling_points=p.get("selling_points"),
                price=round(min_p, 2),
                image=p.get("home_image"),
                product_url=p.get("product_url"),
                colours=sorted({str(v.get("colour") or "") for v in mvars if v.get("colour")}),
                sizes_in_stock=sorted({str(v.get("size") or "") for v in mvars if v.get("size")}),
                default_variation_id=int(mvars[0]["variation_id"]) if mvars else None,
            )
        )
    return ProductSearchResponse(count=len(out), products=out)


@router.get(
    "/catalog/products/{style_code}/alternatives",
    response_model=ProductSearchResponse,
    summary="Get alternative in-stock products",
)
async def get_alternative_products(
    style_code: str,
    size: str | None = None,
    colour: str | None = None,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> ProductSearchResponse:
    prod = await db.fetch_one(
        """
        SELECT style_code, alternative_products, collection, category
        FROM catalog.products
        WHERE style_code = $1
        """,
        style_code,
    )
    if not prod:
        raise NotFoundError(f"Product '{style_code}' not found.")

    products, variants_by_style, _ = await _load_active_catalog(
        db, store, include_out_of_stock=include_out_of_stock
    )
    alt_codes = [
        c.strip()
        for c in str(prod.get("alternative_products") or "").replace(";", ",").split(",")
        if c.strip()
    ]

    candidates = [p for p in products if p["style_code"] in alt_codes]
    filtered, _ = await _filter_products(
        db, candidates, variants_by_style, size=size, colour=colour
    )
    if not filtered and prod.get("collection"):
        same_col = [
            p
            for p in products
            if p["style_code"] != style_code
            and p.get("collection") == prod.get("collection")
        ]
        filtered, _ = await _filter_products(
            db, same_col, variants_by_style, size=size, colour=colour
        )
    if not filtered and prod.get("category"):
        same_cat = [
            p
            for p in products
            if p["style_code"] != style_code
            and p.get("category") == prod.get("category")
        ]
        filtered, _ = await _filter_products(
            db, same_cat, variants_by_style, size=size, colour=colour
        )

    out: list[ProductSearchItem] = []
    for p in filtered[:5]:
        mvars = p["_matching_variants"]
        min_p = min(float(v.get("selling_price_aed") or 0.0) for v in mvars)
        out.append(
            ProductSearchItem(
                style_code=p["style_code"],
                product_name=p.get("product_name") or "",
                collection=p.get("collection"),
                category=p.get("category"),
                selling_points=p.get("selling_points"),
                price=round(min_p, 2),
                image=p.get("home_image"),
                product_url=p.get("product_url"),
                colours=sorted({str(v.get("colour") or "") for v in mvars if v.get("colour")}),
                sizes_in_stock=sorted({str(v.get("size") or "") for v in mvars if v.get("size")}),
                default_variation_id=int(mvars[0]["variation_id"]) if mvars else None,
            )
        )
    return ProductSearchResponse(count=len(out), products=out)


@router.get(
    "/catalog/categories",
    response_model=CategoriesResponse,
    summary="List bot-ready categories",
)
async def list_categories(
    who_for: str | None = None,
    product_group: str | None = None,
    db: Database = Depends(get_db),
) -> CategoriesResponse:
    rows = await db.fetch_all(
        """
        SELECT category_id, category, collection, gender_age, display_order,
               journey_node, list_title, list_description, style_count,
               bot_ready_styles, price_from_aed, price_to_aed,
               product_group, product_type
        FROM catalog.categories
        WHERE COALESCE(bot_ready_styles, 0) > 0
        ORDER BY display_order NULLS LAST, category_id
        """
    )
    allowed_genders = _who_for_genders(who_for)
    cats: list[CategoryOut] = []
    for r in rows:
        if allowed_genders is not None:
            ga = str(r.get("gender_age") or "").strip().lower()
            if ga not in allowed_genders:
                continue
        if product_group and str(r.get("product_group") or "").strip().lower() != product_group.strip().lower():
            continue
        cats.append(
            CategoryOut(
                category_id=r["category_id"],
                category=r.get("category"),
                collection=r.get("collection"),
                gender_age=r.get("gender_age"),
                display_order=r.get("display_order"),
                journey_node=r.get("journey_node"),
                list_title=r.get("list_title"),
                list_description=r.get("list_description"),
                style_count=r.get("style_count"),
                bot_ready_styles=r.get("bot_ready_styles"),
                price_from_aed=float(r["price_from_aed"]) if r.get("price_from_aed") is not None else None,
                price_to_aed=float(r["price_to_aed"]) if r.get("price_to_aed") is not None else None,
                product_group=r.get("product_group"),
                product_type=r.get("product_type"),
            )
        )
    return CategoriesResponse(categories=cats)


@router.get(
    "/catalog/stores/nearest",
    response_model=NearestStoresResponse,
    summary="Find nearest stores by coordinates or city",
)
async def get_nearest_stores(
    lat: float | None = None,
    lng: float | None = None,
    city: str | None = None,
    limit: int = Query(default=3, ge=1, le=10),
    db: Database = Depends(get_db),
) -> NearestStoresResponse:
    stores_resp = await get_stores(city=city if (lat is None or lng is None) else None, open_now=False, db=db)
    results: list[NearestStoreOut] = []
    for s in stores_resp.stores:
        if lat is not None and lng is not None:
            if s.latitude is None or s.longitude is None:
                continue
            dist = _haversine_km(lat, lng, s.latitude, s.longitude)
        else:
            dist = None
        results.append(
            NearestStoreOut(
                store_id=s.store_id,
                store_name=s.store_name,
                distance_km=dist,
                map_url=s.map_url,
                is_open_now=_is_store_open_now(s.hours),
            )
        )
    if lat is not None and lng is not None:
        results.sort(key=lambda x: x.distance_km if x.distance_km is not None else 999999.0)
    return NearestStoresResponse(stores=results[:limit])


@router.get(
    "/catalog/stores",
    response_model=StoresResponse,
    summary="List active retail and seasonal stores",
)
async def get_stores(
    city: str | None = None,
    open_now: bool = False,
    db: Database = Depends(get_db),
) -> StoresResponse:
    rows = await db.fetch_all(
        """
        SELECT store_id, name, type, city, location_notes, hours,
               phone, email, map_url, latitude, longitude, is_seasonal
        FROM catalog.stores
        ORDER BY store_id
        """
    )
    events = await db.fetch_all(
        "SELECT store_id, start_date, end_date FROM catalog.events_calendar"
    )
    today = date.today()
    active_seasonal_ids: set[str] = set()
    for ev in events:
        sid = ev.get("store_id")
        sd, ed = ev.get("start_date"), ev.get("end_date")
        if sid and sd and ed and sd <= today <= ed:
            active_seasonal_ids.add(sid)

    out: list[StoreOut] = []
    for r in rows:
        is_seasonal = str(r.get("is_seasonal") or "").strip().lower() in {"yes", "true", "t", "1"}
        if is_seasonal and r["store_id"] not in active_seasonal_ids:
            continue
        if city and str(r.get("city") or "").strip().lower() != city.strip().lower():
            continue
        if open_now and not _is_store_open_now(r.get("hours")):
            continue
        out.append(
            StoreOut(
                store_id=r["store_id"],
                store_name=r.get("name") or "",
                city=r.get("city"),
                location_notes=r.get("location_notes"),
                hours=r.get("hours"),
                phone=r.get("phone"),
                email=r.get("email"),
                map_url=r.get("map_url"),
                latitude=float(r["latitude"]) if r.get("latitude") is not None else None,
                longitude=float(r["longitude"]) if r.get("longitude") is not None else None,
                is_seasonal=is_seasonal,
            )
        )
    return StoresResponse(stores=out)


@router.get(
    "/catalog/stores/{store_id}",
    response_model=StoreOut,
    summary="Get store details",
)
async def get_store_detail(
    store_id: str,
    db: Database = Depends(get_db),
) -> StoreOut:
    r = await db.fetch_one(
        """
        SELECT store_id, name, type, city, location_notes, hours,
               phone, email, map_url, latitude, longitude, is_seasonal
        FROM catalog.stores
        WHERE store_id = $1
        """,
        store_id,
    )
    if not r:
        raise NotFoundError(f"Store '{store_id}' not found.")
    return StoreOut(
        store_id=r["store_id"],
        store_name=r.get("name") or "",
        city=r.get("city"),
        location_notes=r.get("location_notes"),
        hours=r.get("hours"),
        phone=r.get("phone"),
        email=r.get("email"),
        map_url=r.get("map_url"),
        latitude=float(r["latitude"]) if r.get("latitude") is not None else None,
        longitude=float(r["longitude"]) if r.get("longitude") is not None else None,
        is_seasonal=str(r.get("is_seasonal") or "").strip().lower() in {"yes", "true", "t", "1"},
    )


@router.get(
    "/catalog/stores/{store_id}/hours",
    response_model=StoreHoursResponse,
    summary="Get store hours from schedule",
)
async def get_store_hours(
    store_id: str,
    date: str | None = Query(default=None, description="YYYY-MM-DD"),
    store: StoreAdapter = Depends(get_store),
) -> StoreHoursResponse:
    rows = await store.get_store_hours(store_id=store_id, target_date=date)
    return StoreHoursResponse(
        store_id=store_id,
        hours=[StoreHourOut(**r) for r in rows],
    )


@router.get(
    "/catalog/stores/{store_id}/slots",
    response_model=AppointmentSlotsResponse,
    summary="Get available store appointment slots",
)
async def get_store_slots(
    store_id: str,
    date: str | None = Query(default=None, description="YYYY-MM-DD"),
    store: StoreAdapter = Depends(get_store),
) -> AppointmentSlotsResponse:
    rows = await store.get_appointment_slots(store_id=store_id, target_date=date)
    return AppointmentSlotsResponse(
        store_id=store_id,
        slots=[AppointmentSlotOut(**r) for r in rows],
    )


@router.get(
    "/catalog/events",
    response_model=EventsResponse,
    summary="List pop-up & seasonal events",
)
async def list_events(
    status: str | None = None,
    city: str | None = None,
    db: Database = Depends(get_db),
) -> EventsResponse:
    rows = await db.fetch_all(
        """
        SELECT event_id, name, city, venue, start_date, end_date,
               daily_hours, store_id, stand_no, sales_focus,
               invite_template, status, notes
        FROM catalog.events_calendar
        ORDER BY start_date NULLS LAST, event_id
        """
    )
    out: list[EventOut] = []
    for r in rows:
        if status and str(r.get("status") or "").strip().lower() != status.strip().lower():
            continue
        if city and str(r.get("city") or "").strip().lower() != city.strip().lower():
            continue
        out.append(
            EventOut(
                event_id=r["event_id"],
                name=r.get("name"),
                city=r.get("city"),
                venue=r.get("venue"),
                start_date=r["start_date"].isoformat() if r.get("start_date") else None,
                end_date=r["end_date"].isoformat() if r.get("end_date") else None,
                daily_hours=r.get("daily_hours"),
                store_id=r.get("store_id"),
                stand_no=r.get("stand_no"),
                sales_focus=r.get("sales_focus"),
                invite_template=r.get("invite_template"),
                status=r.get("status"),
                notes=r.get("notes"),
            )
        )
    return EventsResponse(events=out)


@router.get(
    "/catalog/events/{event_id}",
    response_model=EventOut,
    summary="Get event details",
)
async def get_event_detail(
    event_id: str,
    db: Database = Depends(get_db),
) -> EventOut:
    r = await db.fetch_one(
        """
        SELECT event_id, name, city, venue, start_date, end_date,
               daily_hours, store_id, stand_no, sales_focus,
               invite_template, status, notes
        FROM catalog.events_calendar
        WHERE event_id = $1
        """,
        event_id,
    )
    if not r:
        raise NotFoundError(f"Event '{event_id}' not found.")
    return EventOut(
        event_id=r["event_id"],
        name=r.get("name"),
        city=r.get("city"),
        venue=r.get("venue"),
        start_date=r["start_date"].isoformat() if r.get("start_date") else None,
        end_date=r["end_date"].isoformat() if r.get("end_date") else None,
        daily_hours=r.get("daily_hours"),
        store_id=r.get("store_id"),
        stand_no=r.get("stand_no"),
        sales_focus=r.get("sales_focus"),
        invite_template=r.get("invite_template"),
        status=r.get("status"),
        notes=r.get("notes"),
    )


@router.get(
    "/contact-channels",
    response_model=ContactChannelsResponse,
    summary="Get official contact channels",
)
async def get_contact_channels(
    store: StoreAdapter = Depends(get_store),
) -> ContactChannelsResponse:
    channels = await store.get_contact_channels()
    return ContactChannelsResponse(channels=channels)


feed_router = APIRouter(
    prefix="/api/v1/catalog",
    tags=["Catalog"],
    dependencies=[Depends(verify_feed_key)],
)


@feed_router.get("/feed.csv", summary="Meta Commerce Catalogue CSV feed")
async def get_catalog_feed_csv(
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> Response:
    rows = await db.fetch_all(
        """
        SELECT pv.variation_id, pv.style_code, pv.colour, pv.size,
               pv.selling_price_aed, pv.home_image AS var_image,
               pv.product_url AS var_url,
               p.product_name, p.selling_points, p.home_image AS prod_image,
               p.product_url AS prod_url
        FROM catalog.product_variants pv
        JOIN catalog.products p ON p.style_code = pv.style_code
        WHERE LOWER(COALESCE(p.bot_ready::text, '')) IN ('yes', 'true', 't', '1')
          AND LOWER(COALESCE(pv.sellable::text, '')) IN ('yes', 'true', 't', '1')
        ORDER BY pv.variation_id
        """
    )
    stock_map = await store.get_stock_map("ONLINE")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "title",
            "description",
            "availability",
            "condition",
            "price",
            "link",
            "image_link",
            "brand",
            "item_group_id",
            "size",
            "color",
        ]
    )
    for r in rows:
        vid = int(r["variation_id"])
        qty = stock_map.get(vid, 0)
        availability = "in stock" if qty > 0 else "out of stock"
        price_val = int(round(float(r.get("selling_price_aed") or 0)))
        writer.writerow(
            [
                vid,
                r.get("product_name") or "",
                r.get("selling_points") or r.get("product_name") or "",
                availability,
                "new",
                f"{price_val} AED",
                r.get("var_url") or r.get("prod_url") or "",
                r.get("var_image") or r.get("prod_image") or "",
                "EBL",
                r.get("style_code") or "",
                r.get("size") or "",
                r.get("colour") or "",
            ]
        )
    return Response(content=buf.getvalue(), media_type="text/csv; charset=utf-8")
