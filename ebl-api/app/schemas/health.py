from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    db: bool
    sheets: bool
    store_mode: str
    payment_mode: str
    version: str
