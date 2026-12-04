-- EBL WhatsApp Sales Chatbot API - Supabase Postgres Schema
-- Run this script before importing CSVs (import order: parent -> child).

CREATE SCHEMA IF NOT EXISTS kb;
CREATE SCHEMA IF NOT EXISTS messaging;
CREATE SCHEMA IF NOT EXISTS catalog;
CREATE SCHEMA IF NOT EXISTS crm;
CREATE SCHEMA IF NOT EXISTS commerce;
CREATE SCHEMA IF NOT EXISTS config;

-- ============================================================================
-- KB SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS kb.intents (
    intent_id TEXT PRIMARY KEY,
    intent_name TEXT,
    description TEXT,
    example_en TEXT,
    default_action_type TEXT,
    requires_verification TEXT,
    primary_backend TEXT,
    escalation_department TEXT,
    priority TEXT,
    api_endpoint_ids TEXT
);

CREATE TABLE IF NOT EXISTS kb.faqs (
    faq_id TEXT PRIMARY KEY,
    category TEXT,
    subcategory TEXT,
    intent TEXT REFERENCES kb.intents(intent_id) ON DELETE SET NULL,
    question TEXT,
    alternative_questions TEXT,
    keywords TEXT,
    answer_en TEXT,
    required_entities TEXT,
    action_type TEXT,
    escalation_required TEXT,
    escalation_department TEXT,
    language TEXT,
    status TEXT,
    answer_type TEXT,
    n8n_route TEXT,
    api_endpoint_ids TEXT,
    wa_component TEXT,
    next_best_action TEXT,
    payload_id TEXT,
    last_updated DATE
);

CREATE TABLE IF NOT EXISTS kb.training_utterances (
    utterance_id TEXT PRIMARY KEY,
    utterance TEXT,
    language TEXT,
    intent TEXT,
    faq_id TEXT REFERENCES kb.faqs(faq_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS kb.policies (
    policy_id TEXT PRIMARY KEY,
    policy_category TEXT,
    policy_name TEXT,
    policy_text TEXT,
    eligibility_conditions TEXT,
    exceptions TEXT,
    effective_from DATE,
    effective_to DATE,
    source_url TEXT,
    approval_status TEXT,
    live_api_override TEXT,
    last_updated DATE
);

CREATE TABLE IF NOT EXISTS kb.escalation_rules (
    rule_id TEXT PRIMARY KEY,
    intent TEXT,
    trigger_condition TEXT,
    priority TEXT,
    department TEXT,
    required_information TEXT,
    agent_queue TEXT,
    customer_message TEXT,
    automation_action TEXT,
    active TEXT,
    api_endpoint_ids TEXT,
    chatwoot_team TEXT,
    chatwoot_label TEXT,
    chatwoot_priority TEXT
);

CREATE TABLE IF NOT EXISTS kb.complaint_categories (
    complaint_type_id TEXT PRIMARY KEY,
    complaint_category TEXT,
    issue_type TEXT,
    required_fields TEXT,
    priority_rule TEXT,
    assigned_department TEXT,
    resolution_sla TEXT,
    escalation_rule TEXT,
    acknowledgement_template TEXT,
    api_endpoint_ids TEXT
);

CREATE TABLE IF NOT EXISTS kb.guardrails (
    rule_id TEXT PRIMARY KEY,
    area TEXT,
    rule TEXT
);

CREATE TABLE IF NOT EXISTS kb.journey_slots (
    slot_id TEXT PRIMARY KEY,
    journey TEXT,
    step_order INT,
    slot TEXT,
    required TEXT,
    input_type TEXT,
    ask_text_en TEXT,
    ask_text_ar TEXT,
    options_source TEXT,
    filter_by TEXT,
    skip_if TEXT,
    ack_reply_id TEXT,
    saves_to TEXT,
    on_complete TEXT,
    notes TEXT,
    status TEXT
);

CREATE TABLE IF NOT EXISTS kb.slot_synonyms (
    synonym_id TEXT PRIMARY KEY,
    slot TEXT,
    value TEXT,
    maps_to_catalog TEXT,
    synonyms_en TEXT,
    synonyms_ar TEXT,
    synonyms_arabizi TEXT,
    match_type TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS kb.journey_replies (
    reply_id TEXT PRIMARY KEY,
    trigger TEXT,
    text_en TEXT,
    text_ar TEXT,
    notes TEXT
);

-- ============================================================================
-- MESSAGING SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS messaging.payload_library (
    payload_id TEXT PRIMARY KEY,
    funnel_stage TEXT,
    type TEXT,
    language TEXT,
    purpose TEXT,
    trigger TEXT,
    sales_goal TEXT,
    json_template TEXT,
    placeholders TEXT,
    needs_api TEXT,
    api_endpoint TEXT,
    next_step TEXT,
    send_window TEXT,
    fallback TEXT,
    status TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS messaging.wa_templates (
    template_key TEXT PRIMARY KEY,
    meta_template_name TEXT,
    category TEXT,
    funnel_stage TEXT,
    header TEXT,
    body TEXT,
    variables TEXT,
    footer TEXT,
    buttons TEXT,
    trigger_event TEXT,
    api_endpoint_ids TEXT,
    consent_needed TEXT,
    language TEXT,
    arabic_version TEXT,
    status TEXT
);

CREATE TABLE IF NOT EXISTS messaging.flows (
    flow_key TEXT PRIMARY KEY,
    meta_flow_id TEXT,
    waba TEXT,
    name TEXT,
    category TEXT,
    first_screen TEXT,
    with_endpoint TEXT,
    status TEXT,
    used_by_faqs TEXT,
    response_fields TEXT,
    sales_goal TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS messaging.journey_routes (
    route_id TEXT PRIMARY KEY,
    match_type TEXT,
    payload_ids TEXT,
    save_to_session TEXT,
    data_source TEXT,
    filters TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS messaging.campaign_sends (
    send_id BIGSERIAL PRIMARY KEY,
    wa_id TEXT,
    template_key TEXT,
    campaign TEXT,
    product_style TEXT,
    variation_id BIGINT,
    sent_at TIMESTAMPTZ,
    status TEXT,
    read_at TIMESTAMPTZ,
    clicked_at TIMESTAMPTZ,
    order_id TEXT,
    order_value NUMERIC,
    error_code TEXT
);

CREATE TABLE IF NOT EXISTS messaging.message_log (
    log_id BIGSERIAL PRIMARY KEY,
    wa_id TEXT,
    direction TEXT,
    wamid TEXT,
    msg_type TEXT,
    payload_id TEXT,
    template_key TEXT,
    faq_id TEXT,
    intent TEXT,
    journey_node TEXT,
    content_summary TEXT,
    status TEXT,
    error_code TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- CATALOG SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS catalog.products (
    style_code TEXT PRIMARY KEY,
    product_name TEXT,
    category TEXT,
    collection TEXT,
    gender_age TEXT,
    occasion_tags TEXT,
    selling_points TEXT,
    price_from_aed NUMERIC,
    price_to_aed NUMERIC,
    woo_product_id BIGINT,
    product_url TEXT,
    home_image TEXT,
    colours TEXT,
    sizes TEXT,
    variant_count INT,
    sellable_variants INT,
    customisable TEXT,
    gift_suitable TEXT,
    gift_wrap TEXT,
    return_eligible TEXT,
    return_window_days INT,
    exchange_eligible TEXT,
    warranty TEXT,
    alternative_products TEXT,
    matching_style TEXT,
    complete_the_look TEXT,
    bot_ready TEXT
);

CREATE TABLE IF NOT EXISTS catalog.product_variants (
    variation_id BIGINT PRIMARY KEY,
    product_id BIGINT,
    erp_code TEXT,
    style_code TEXT REFERENCES catalog.products(style_code) ON DELETE CASCADE,
    variant_name TEXT,
    colour TEXT,
    pantone TEXT,
    size TEXT,
    selling_price_aed NUMERIC,
    vat_rate NUMERIC,
    base_uom TEXT,
    image_alt TEXT,
    product_url TEXT,
    home_image TEXT,
    side_image TEXT,
    top_image TEXT,
    closeup_image TEXT,
    back_image TEXT,
    package_l_cm NUMERIC,
    package_w_cm NUMERIC,
    package_h_cm NUMERIC,
    shipping_weight_kg NUMERIC,
    approval_status TEXT,
    sellable TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS catalog.categories (
    category_id TEXT PRIMARY KEY,
    category TEXT,
    collection TEXT,
    gender_age TEXT,
    display_order INT,
    journey_node TEXT,
    list_title TEXT,
    list_description TEXT,
    style_count INT,
    bot_ready_styles INT,
    price_from_aed NUMERIC,
    price_to_aed NUMERIC,
    product_group TEXT,
    product_type TEXT
);

CREATE TABLE IF NOT EXISTS catalog.stores (
    store_id TEXT PRIMARY KEY,
    name TEXT,
    type TEXT,
    city TEXT,
    location_notes TEXT,
    hours TEXT,
    phone TEXT,
    email TEXT,
    map_url TEXT,
    latitude NUMERIC,
    longitude NUMERIC,
    is_seasonal TEXT,
    appointments TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS catalog.events_calendar (
    event_id TEXT PRIMARY KEY,
    name TEXT,
    city TEXT,
    venue TEXT,
    start_date DATE,
    end_date DATE,
    daily_hours TEXT,
    store_id TEXT,
    stand_no TEXT,
    sales_focus TEXT,
    invite_template TEXT,
    status TEXT,
    notes TEXT
);

-- ============================================================================
-- CRM SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS crm.customers (
    wa_id TEXT PRIMARY KEY,
    erp_customer_id TEXT,
    name TEXT,
    email TEXT,
    language TEXT,
    city TEXT,
    emirate TEXT,
    gender_segment TEXT,
    size_footwear TEXT,
    fav_colour TEXT,
    budget_band TEXT,
    preferred_store TEXT,
    address TEXT,
    area TEXT,
    country TEXT,
    device_os TEXT,
    source TEXT,
    source_ad_id TEXT,
    lead_score INT DEFAULT 0,
    stage TEXT DEFAULT 'visitor',
    vip_tier TEXT,
    lifetime_value_aed NUMERIC DEFAULT 0,
    orders_count INT DEFAULT 0,
    marketing_opt_in BOOLEAN DEFAULT FALSE,
    first_seen TIMESTAMPTZ DEFAULT NOW(),
    last_seen TIMESTAMPTZ,
    last_purchase_at TIMESTAMPTZ,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS crm.consents (
    consent_id BIGSERIAL PRIMARY KEY,
    wa_id TEXT REFERENCES crm.customers(wa_id) ON DELETE CASCADE,
    purpose TEXT,
    status TEXT,
    wording_version TEXT,
    source TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    revoked_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crm.events (
    event_id BIGSERIAL PRIMARY KEY,
    wa_id TEXT REFERENCES crm.customers(wa_id) ON DELETE CASCADE,
    event_type TEXT,
    style_code TEXT,
    variation_id BIGINT,
    category TEXT,
    collection TEXT,
    colour TEXT,
    size TEXT,
    value_aed NUMERIC,
    detail TEXT,
    channel TEXT,
    ref TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS crm.interests (
    wa_id TEXT NOT NULL,
    dimension TEXT NOT NULL,
    value TEXT NOT NULL,
    score NUMERIC DEFAULT 0,
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (wa_id, dimension, value)
);

CREATE TABLE IF NOT EXISTS crm.sessions (
    wa_id TEXT PRIMARY KEY,
    language TEXT,
    journey TEXT,
    slots_json JSONB DEFAULT '{}'::jsonb,
    next_slot TEXT,
    current_node TEXT,
    basket_json JSONB,
    last_shown_json JSONB,
    handoff_active BOOLEAN DEFAULT FALSE,
    cw_conversation_id TEXT,
    last_message_id TEXT,
    last_inbound_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS crm.leads (
    lead_id TEXT PRIMARY KEY,
    wa_id TEXT,
    lead_type TEXT,
    style_code TEXT,
    variation_id BIGINT,
    occasion TEXT,
    need_by_date DATE,
    budget_band TEXT,
    preferred_store TEXT,
    lead_score INT,
    stage TEXT,
    assigned_queue TEXT,
    cw_conversation_id TEXT,
    lost_reason TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crm.stock_alerts (
    alert_id UUID PRIMARY KEY,
    wa_id TEXT,
    variation_id BIGINT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    notified_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crm.otp_codes (
    id BIGSERIAL PRIMARY KEY,
    wa_id TEXT,
    code_hash TEXT,
    expires_at TIMESTAMPTZ,
    attempts INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- COMMERCE SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS commerce.carts (
    cart_id TEXT PRIMARY KEY,
    wa_id TEXT,
    items_json JSONB,
    subtotal_aed NUMERIC,
    shipping_aed NUMERIC,
    total_aed NUMERIC,
    status TEXT CHECK (status IN ('open', 'sent', 'converted', 'expired')),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    converted_order_id TEXT
);

CREATE TABLE IF NOT EXISTS commerce.cart_links (
    link_id TEXT PRIMARY KEY,
    cart_id TEXT REFERENCES commerce.carts(cart_id) ON DELETE CASCADE,
    wa_id TEXT,
    token TEXT UNIQUE,
    target_url TEXT,
    customer_json JSONB,
    quote_json JSONB,
    utm_source TEXT,
    ref TEXT,
    sent_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    clicked_at TIMESTAMPTZ,
    used_at TIMESTAMPTZ,
    device_os TEXT,
    order_id TEXT
);

CREATE TABLE IF NOT EXISTS commerce.orders (
    order_id TEXT PRIMARY KEY,
    woo_order_id TEXT,
    wa_id TEXT,
    phone TEXT,
    customer_name TEXT,
    email TEXT,
    customer_json JSONB,
    order_source TEXT CHECK (order_source IN ('demo_checkout', 'sheet_mock', 'woocommerce')),
    channel TEXT,
    status TEXT,
    payment_status TEXT,
    subtotal_aed NUMERIC,
    vat_aed NUMERIC,
    shipping_aed NUMERIC,
    total_aed NUMERIC,
    payment_method TEXT,
    cart_token TEXT,
    invoice_url TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    paid_at TIMESTAMPTZ,
    shipped_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS commerce.order_items (
    order_item_id BIGSERIAL PRIMARY KEY,
    order_id TEXT REFERENCES commerce.orders(order_id) ON DELETE CASCADE,
    variation_id BIGINT,
    erp_code TEXT,
    style_code TEXT,
    name TEXT,
    size TEXT,
    colour TEXT,
    qty INT,
    unit_price_aed NUMERIC,
    line_total_aed NUMERIC
);

CREATE TABLE IF NOT EXISTS commerce.order_requests (
    request_id UUID PRIMARY KEY,
    wa_id TEXT,
    order_id TEXT,
    request_type TEXT CHECK (request_type IN ('new', 'cancel', 'change')),
    payload_json JSONB,
    status TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS commerce.returns_requests (
    return_id UUID PRIMARY KEY,
    wa_id TEXT,
    order_id TEXT,
    items_json JSONB,
    reason TEXT,
    photos_json JSONB,
    status TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS commerce.tickets (
    ticket_id TEXT PRIMARY KEY,
    wa_id TEXT,
    order_id TEXT,
    flow_token TEXT,
    issue_type TEXT,
    complaint_type_id TEXT,
    priority TEXT,
    department TEXT,
    description TEXT,
    photos_json JSONB,
    preferred_resolution TEXT,
    status TEXT DEFAULT 'open',
    cw_conversation_id TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS commerce.short_links (
    code TEXT PRIMARY KEY,
    long_url TEXT,
    ref TEXT,
    campaign TEXT,
    wa_id TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS commerce.link_clicks (
    id BIGSERIAL PRIMARY KEY,
    code TEXT,
    clicked_at TIMESTAMPTZ DEFAULT NOW(),
    user_agent TEXT,
    device_os TEXT,
    device_type TEXT
);

-- ============================================================================
-- CONFIG SCHEMA
-- ============================================================================

CREATE TABLE IF NOT EXISTS config.settings (
    setting_key TEXT PRIMARY KEY,
    value TEXT,
    unit TEXT,
    used_for TEXT,
    sales_reason TEXT,
    status TEXT
);

CREATE TABLE IF NOT EXISTS config.lead_signals (
    signal_id TEXT PRIMARY KEY,
    signal TEXT,
    detected_by TEXT,
    points NUMERIC,
    type TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS config.chatwoot_queues (
    agent_queue TEXT PRIMARY KEY,
    department TEXT,
    chatwoot_team TEXT,
    team_id TEXT,
    chatwoot_label TEXT,
    default_priority TEXT,
    extra_labels TEXT,
    notes TEXT
);

-- Default settings seed (safe to re-run)
INSERT INTO config.settings (setting_key, value, unit, used_for, sales_reason, status)
VALUES
    ('low_stock_threshold', '2', 'units', 'inventory_status', 'Trigger low stock urgency', 'Active')
ON CONFLICT (setting_key) DO NOTHING;

-- ============================================================================
-- SAFE COLUMN MIGRATIONS (for pre-existing Supabase tables)
-- ============================================================================

ALTER TABLE commerce.cart_links
    ADD COLUMN IF NOT EXISTS cart_id TEXT,
    ADD COLUMN IF NOT EXISTS wa_id TEXT,
    ADD COLUMN IF NOT EXISTS token TEXT,
    ADD COLUMN IF NOT EXISTS target_url TEXT,
    ADD COLUMN IF NOT EXISTS customer_json JSONB,
    ADD COLUMN IF NOT EXISTS quote_json JSONB,
    ADD COLUMN IF NOT EXISTS utm_source TEXT,
    ADD COLUMN IF NOT EXISTS ref TEXT,
    ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS clicked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS used_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS device_os TEXT,
    ADD COLUMN IF NOT EXISTS order_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_cart_links_token ON commerce.cart_links(token);

ALTER TABLE commerce.orders
    ADD COLUMN IF NOT EXISTS woo_order_id TEXT,
    ADD COLUMN IF NOT EXISTS wa_id TEXT,
    ADD COLUMN IF NOT EXISTS phone TEXT,
    ADD COLUMN IF NOT EXISTS customer_name TEXT,
    ADD COLUMN IF NOT EXISTS email TEXT,
    ADD COLUMN IF NOT EXISTS customer_json JSONB,
    ADD COLUMN IF NOT EXISTS order_source TEXT,
    ADD COLUMN IF NOT EXISTS channel TEXT,
    ADD COLUMN IF NOT EXISTS status TEXT,
    ADD COLUMN IF NOT EXISTS payment_status TEXT,
    ADD COLUMN IF NOT EXISTS subtotal_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS vat_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS shipping_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS total_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS payment_method TEXT,
    ADD COLUMN IF NOT EXISTS cart_token TEXT,
    ADD COLUMN IF NOT EXISTS invoice_url TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS paid_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS shipped_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMPTZ;

ALTER TABLE commerce.carts
    ADD COLUMN IF NOT EXISTS wa_id TEXT,
    ADD COLUMN IF NOT EXISTS items_json JSONB,
    ADD COLUMN IF NOT EXISTS subtotal_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS shipping_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS total_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS status TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS converted_order_id TEXT;

ALTER TABLE commerce.order_items
    ADD COLUMN IF NOT EXISTS order_id TEXT,
    ADD COLUMN IF NOT EXISTS variation_id BIGINT,
    ADD COLUMN IF NOT EXISTS erp_code TEXT,
    ADD COLUMN IF NOT EXISTS style_code TEXT,
    ADD COLUMN IF NOT EXISTS name TEXT,
    ADD COLUMN IF NOT EXISTS size TEXT,
    ADD COLUMN IF NOT EXISTS colour TEXT,
    ADD COLUMN IF NOT EXISTS qty INT,
    ADD COLUMN IF NOT EXISTS unit_price_aed NUMERIC,
    ADD COLUMN IF NOT EXISTS line_total_aed NUMERIC;

ALTER TABLE commerce.tickets
    ADD COLUMN IF NOT EXISTS wa_id TEXT,
    ADD COLUMN IF NOT EXISTS order_id TEXT,
    ADD COLUMN IF NOT EXISTS flow_token TEXT,
    ADD COLUMN IF NOT EXISTS issue_type TEXT,
    ADD COLUMN IF NOT EXISTS complaint_type_id TEXT,
    ADD COLUMN IF NOT EXISTS priority TEXT,
    ADD COLUMN IF NOT EXISTS department TEXT,
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS photos_json JSONB,
    ADD COLUMN IF NOT EXISTS preferred_resolution TEXT,
    ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'open',
    ADD COLUMN IF NOT EXISTS cw_conversation_id TEXT,
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ;

ALTER TABLE commerce.link_clicks
    ADD COLUMN IF NOT EXISTS code TEXT,
    ADD COLUMN IF NOT EXISTS clicked_at TIMESTAMPTZ DEFAULT NOW(),
    ADD COLUMN IF NOT EXISTS user_agent TEXT,
    ADD COLUMN IF NOT EXISTS device_os TEXT,
    ADD COLUMN IF NOT EXISTS device_type TEXT;

ALTER TABLE crm.events
    ADD COLUMN IF NOT EXISTS wa_id TEXT;

ALTER TABLE crm.leads
    ADD COLUMN IF NOT EXISTS wa_id TEXT;

ALTER TABLE crm.otp_codes
    ADD COLUMN IF NOT EXISTS wa_id TEXT;

-- ============================================================================
-- INDEXES
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_products_category ON catalog.products(category);
CREATE INDEX IF NOT EXISTS idx_products_collection ON catalog.products(collection);
CREATE INDEX IF NOT EXISTS idx_products_gender_age ON catalog.products(gender_age);
CREATE INDEX IF NOT EXISTS idx_products_bot_ready ON catalog.products(bot_ready);

CREATE INDEX IF NOT EXISTS idx_variants_style_code ON catalog.product_variants(style_code);
CREATE INDEX IF NOT EXISTS idx_variants_variation_id ON catalog.product_variants(variation_id);
CREATE INDEX IF NOT EXISTS idx_variants_sellable ON catalog.product_variants(sellable);

CREATE INDEX IF NOT EXISTS idx_categories_gender_age ON catalog.categories(gender_age);

CREATE INDEX IF NOT EXISTS idx_crm_events_wa_id ON crm.events(wa_id);
CREATE INDEX IF NOT EXISTS idx_crm_leads_wa_id ON crm.leads(wa_id);
CREATE INDEX IF NOT EXISTS idx_crm_otp_wa_id ON crm.otp_codes(wa_id);

CREATE INDEX IF NOT EXISTS idx_carts_wa_id ON commerce.carts(wa_id);
CREATE INDEX IF NOT EXISTS idx_cart_links_wa_id ON commerce.cart_links(wa_id);
CREATE INDEX IF NOT EXISTS idx_cart_links_token ON commerce.cart_links(token);
CREATE INDEX IF NOT EXISTS idx_orders_wa_id ON commerce.orders(wa_id);
CREATE INDEX IF NOT EXISTS idx_orders_phone ON commerce.orders(phone);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON commerce.order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_tickets_wa_id ON commerce.tickets(wa_id);
CREATE INDEX IF NOT EXISTS idx_link_clicks_code ON commerce.link_clicks(code);
