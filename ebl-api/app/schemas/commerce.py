from pydantic import BaseModel, Field


class BasketItemAdd(BaseModel):
    variation_id: int = Field(..., examples=[1001])
    qty: int = Field(default=1, ge=1, le=20)


class BasketItemUpdate(BaseModel):
    qty: int = Field(..., ge=0, le=20)


class BasketItemOut(BaseModel):
    variation_id: int
    style_code: str
    name: str
    size: str | None = None
    colour: str | None = None
    qty: int
    unit_price: float
    line_total: float
    image: str | None = None
    in_stock: bool = True


class BasketResponse(BaseModel):
    cart_id: str
    items: list[BasketItemOut]
    cart_count: int
    subtotal: float


class QuoteItemInput(BaseModel):
    variation_id: int
    qty: int = Field(default=1, ge=1, le=20)


class QuoteRequest(BaseModel):
    wa_id: str | None = None
    items: list[QuoteItemInput] | None = None
    city: str | None = None
    country: str | None = "AE"
    coupon_code: str | None = None


class RemovedQuoteItem(BaseModel):
    variation_id: int
    name: str | None = None
    reason: str


class QuoteResponse(BaseModel):
    items: list[BasketItemOut]
    subtotal: float
    discount: float
    delivery_fee: float
    vat_amount: float
    total: float
    currency: str = "AED"
    eta_min_days: int
    eta_max_days: int
    removed_items: list[RemovedQuoteItem] = Field(default_factory=list)


class CheckoutCustomerIn(BaseModel):
    name: str = Field(..., min_length=1, examples=["Aisha Al Maktoum"])
    phone: str = Field(..., min_length=7, examples=["+971501234567"])
    email: str | None = Field(default=None, examples=["aisha@example.ae"])
    address: str = Field(..., min_length=2, examples=["Villa 14, Jumeirah 1"])
    area: str | None = Field(default=None, examples=["Jumeirah"])
    city: str = Field(..., min_length=2, examples=["Dubai"])
    country: str = Field(default="AE", examples=["AE"])
    landmark: str | None = Field(default=None, examples=["Near Mercato Mall"])


class CheckoutSessionCreateRequest(BaseModel):
    wa_id: str = Field(..., examples=["971501234567"])
    customer: CheckoutCustomerIn
    coupon_code: str | None = None
    gift_message: str | None = None
    gift_wrap: bool = False
    utm_source: str = "whatsapp"
    ref: str | None = None


class CheckoutSummary(BaseModel):
    item_lines: int
    cart_count: int
    subtotal: float
    delivery_fee: float
    total: float
    currency: str = "AED"


class CheckoutSessionCreateResponse(BaseModel):
    checkout_url: str
    token: str
    expires_at: str
    summary: CheckoutSummary


class CheckoutSessionDetailResponse(BaseModel):
    token: str
    wa_id: str
    expires_at: str
    used_at: str | None = None
    items: list[BasketItemOut]
    customer: dict
    quote: QuoteResponse
