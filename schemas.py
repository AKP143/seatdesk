"""SeatDesk Pydantic schemas (v2): request bodies and response models for Parts B and C."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------- Auth ----------
class RegisterRequest(BaseModel):
    # Plain str on purpose: EmailStr rejects the reserved .test domain used by the seed users.
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=1, max_length=100)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value):
        # bcrypt only accepts up to 72 BYTES (not characters).
        if len(value.encode("utf-8")) > 72:
            raise ValueError("password must be at most 72 bytes")
        return value


class LoginRequest(BaseModel):
    # No length rules here: a bad or over-long password must give 401, never 422.
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    """Safe user view. It has no password_hash field, so the hash can never leave the server."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str


# ---------- Trips ----------
class TripOut(BaseModel):
    id: int
    origin: str
    destination: str
    operator: str
    departure_at: str
    bus_type: str
    fare_inr: int
    seats_left: int


class TripPage(BaseModel):
    items: list[TripOut]
    total: int
    page: int
    limit: int


# ---------- Bookings ----------
class BookingCreate(BaseModel):
    trip_id: int
    seats: int = Field(ge=1, le=6)


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    trip_id: int
    passenger_id: int
    seats: int
    amount_inr: int
    status: str
    created_at: str


class BookingPage(BaseModel):
    items: list[BookingOut]
    total: int
    page: int
    limit: int


class StatusUpdate(BaseModel):
    # Anything other than these two values is a 422.
    status: Literal["boarded", "completed"]


class CancelResponse(BaseModel):
    id: int
    status: str
    refund_inr: int


# ---------- Operator desk ----------
class OperatorSummary(BaseModel):
    revenue_inr: int
    bookings_by_status: dict[str, int]
    busiest_route: str | None = None
    busiest_route_seats: int = 0


class ReleaseResponse(BaseModel):
    released: int
    booking_ids: list[int]


# ---------- Part C ----------
class TimetableItem(BaseModel):
    trip_id: int
    operator: str
    departure_at: str


class TripQuery(BaseModel):
    # Explicit "| None": the mock writes JSON null for missing keys, and Pydantic v2
    # rejects null for a plain `str = None` field.
    origin: str | None = None
    destination: str | None = None
    max_fare_inr: int | None = None
    bus_type: str | None = None


class AISearchRequest(BaseModel):
    query: str = Field(min_length=1)


class AISearchResponse(BaseModel):
    parsed: TripQuery
    total: int
    trips: list[TripOut]


class AdvisoryHit(BaseModel):
    id: int
    title: str
    score: float


class HealthResponse(BaseModel):
    status: str