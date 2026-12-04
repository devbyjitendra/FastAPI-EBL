from pydantic import BaseModel, Field


class OptionItem(BaseModel):
    id: str
    title: str
    count: int


class OptionsResponse(BaseModel):
    slot: str
    options: list[OptionItem]
    matching_products: int
    skip: bool


class ProductImagesOut(BaseModel):
    home: str | None = None
    side: str | None = None
    top: str | None = None
    closeup: str | None = None
    back: str | None = None


class ProductVariantOut(BaseModel):
    variation_id: int
    size: str | None = None
    colour: str | None = None
    price: float
    in_stock: bool
    qty_available: int
    image: str | None = None
    images: ProductImagesOut | None = None


class ProductSearchItem(BaseModel):
    style_code: str
    product_name: str
    collection: str | None = None
    category: str | None = None
    selling_points: str | None = None
    price: float
    image: str | None = None
    product_url: str | None = None
    colours: list[str]
    sizes_in_stock: list[str]
    default_variation_id: int | None = None
    match_score: float | None = None
    variants: list[ProductVariantOut] | None = None


class ProductSearchResponse(BaseModel):
    count: int
    products: list[ProductSearchItem]


class ProductPackageOut(BaseModel):
    l_cm: float | None = None
    w_cm: float | None = None
    h_cm: float | None = None
    weight_kg: float | None = None


class ProductPolicyOut(BaseModel):
    return_eligible: str | bool | None = None
    return_window_days: int | None = None
    exchange_eligible: str | bool | None = None
    gift_wrap: str | bool | None = None
    warranty: str | None = None


class ProductDetailResponse(BaseModel):
    style_code: str
    product_name: str
    category: str | None = None
    collection: str | None = None
    gender_age: str | None = None
    occasion_tags: str | None = None
    selling_points: str | None = None
    price_from_aed: float | None = None
    price_to_aed: float | None = None
    product_url: str | None = None
    variants: list[ProductVariantOut]
    images: ProductImagesOut
    package: ProductPackageOut
    policy: ProductPolicyOut


class ProductMediaResponse(BaseModel):
    images: list[str]
    alt_text: str | None = None


class SizeChartRow(BaseModel):
    eu: str
    uk: str
    us: str
    foot_length_cm: float


class SizeGuideResponse(BaseModel):
    size_chart: list[SizeChartRow]
    fit_note: str
    recommended_size: str | None = None


class VariantPriceResponse(BaseModel):
    variation_id: int
    regular_price: float
    sale_price: float | None = None
    price: float
    currency: str = "AED"
    vat_included: bool = True
    promo_id: str | None = None


class CategoryOut(BaseModel):
    category_id: str
    category: str | None = None
    collection: str | None = None
    gender_age: str | None = None
    display_order: int | None = None
    journey_node: str | None = None
    list_title: str | None = None
    list_description: str | None = None
    style_count: int | None = None
    bot_ready_styles: int | None = None
    price_from_aed: float | None = None
    price_to_aed: float | None = None
    product_group: str | None = None
    product_type: str | None = None


class CategoriesResponse(BaseModel):
    categories: list[CategoryOut]


class StoreOut(BaseModel):
    store_id: str
    store_name: str
    city: str | None = None
    location_notes: str | None = None
    hours: str | None = None
    phone: str | None = None
    email: str | None = None
    map_url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_seasonal: bool = False


class StoresResponse(BaseModel):
    stores: list[StoreOut]


class NearestStoreOut(BaseModel):
    store_id: str
    store_name: str
    distance_km: float | None = None
    map_url: str | None = None
    is_open_now: bool


class NearestStoresResponse(BaseModel):
    stores: list[NearestStoreOut]


class StoreHourOut(BaseModel):
    store_id: str
    date: str
    open_time: str
    close_time: str
    is_open: bool
    special_note: str | None = None


class StoreHoursResponse(BaseModel):
    store_id: str
    hours: list[StoreHourOut]


class AppointmentSlotOut(BaseModel):
    store_id: str
    date: str
    slot_start: str
    slot_end: str
    available: bool


class AppointmentSlotsResponse(BaseModel):
    store_id: str
    slots: list[AppointmentSlotOut]


class EventOut(BaseModel):
    event_id: str
    name: str | None = None
    city: str | None = None
    venue: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    daily_hours: str | None = None
    store_id: str | None = None
    stand_no: str | None = None
    sales_focus: str | None = None
    invite_template: str | None = None
    status: str | None = None
    notes: str | None = None


class EventsResponse(BaseModel):
    events: list[EventOut]


class CompareProductsResponse(BaseModel):
    products: list[ProductDetailResponse]


class ContactChannelsResponse(BaseModel):
    channels: dict[str, str] = Field(default_factory=dict)
