from pydantic import BaseModel


class PromotionOut(BaseModel):
    promo_id: str
    title: str
    description: str
    discount_type: str
    discount_value: float
    start_date: str
    end_date: str
    eligible_style_codes: list[str]
    url: str
    status: str


class PromotionsResponse(BaseModel):
    promotions: list[PromotionOut]


class CouponOut(BaseModel):
    coupon_code: str
    description: str
    discount_type: str
    discount_value: float
    min_spend_aed: float
    expiry_date: str
    eligible_style_codes: list[str]
    is_public: bool
    eligible: bool | None = None
    discount_preview_aed: float | None = None


class CouponsResponse(BaseModel):
    coupons: list[CouponOut]


class PaymentMethodOut(BaseModel):
    channel: str
    method: str
    active: bool


class PaymentMethodsResponse(BaseModel):
    methods: list[PaymentMethodOut]


class ShippingEstimateResponse(BaseModel):
    destination: str
    delivery_fee: float
    currency: str = "AED"
    eta_min_days: int
    eta_max_days: int
    estimated_delivery_date: str
    courier: str


class ShippingCountryOut(BaseModel):
    destination_type: str
    city_or_country: str
    delivery_fee_aed: float
    eta_min_days: int
    eta_max_days: int
    courier: str


class ShippingCountriesResponse(BaseModel):
    destinations: list[ShippingCountryOut]
