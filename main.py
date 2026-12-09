"""SeatDesk REST API (Parts B and C). Start with: uvicorn main:app --port 8000"""
import logging
import time
from datetime import datetime, timedelta

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from advisories import ADVISORIES
from algo import cosine_similarity, merge_sorted
from db import get_db
from llm_client import LLMError, extract_trip_query
from mock_llm import mock_embed
from models import Booking, Ledger, Route, Trip, User
from schemas import (
    AdvisoryHit, AISearchRequest, AISearchResponse, BookingCreate, BookingOut, BookingPage,
    CancelResponse, HealthResponse, LoginRequest, OperatorSummary, RegisterRequest,
    ReleaseResponse, StatusUpdate, TimetableItem, TokenResponse, TripOut, TripPage, UserOut,
)
from security import (
    create_access_token, get_current_user, hash_password, require_roles, verify_password,
)
from seed_data import DESK_NOW, FMT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("seatdesk")

app = FastAPI(title="SeatDesk")

# ---------- Cross-cutting: timing middleware and CORS ----------
@app.middleware("http")
async def timing_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Time"] = f"{elapsed_ms:.2f}ms"
    logger.info("%s %s -> %s in %.2fms", request.method, request.url.path, response.status_code, elapsed_ms)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5500"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- Helpers ----------
COUNTED_STATUSES = ("held", "confirmed", "boarded", "completed")  # these hold seats
PAYMENT_MOVES = {"confirmed": "boarded", "boarded": "completed"}  # the only PATCH moves
PASSWORD_OK_MSG = "Wrong email or password"


def hours_until(departure_at, now):
    return (datetime.strptime(departure_at, FMT) - datetime.strptime(now, FMT)).total_seconds() / 3600


def seats_left(db: Session, trip: Trip) -> int:
    booked = db.scalar(
        select(func.coalesce(func.sum(Booking.seats), 0)).where(
            Booking.trip_id == trip.id, Booking.status.in_(COUNTED_STATUSES)
        )
    )
    return trip.total_seats - booked


def trip_out(db: Session, trip: Trip) -> TripOut:
    return TripOut(
        id=trip.id, origin=trip.route.origin, destination=trip.route.destination,
        operator=trip.operator, departure_at=trip.departure_at, bus_type=trip.bus_type,
        fare_inr=trip.fare_inr, seats_left=seats_left(db, trip),
    )


def search_trips(db: Session, origin=None, destination=None, bus_type=None, max_fare=None,
                 offset=0, limit=None):
    """Future trips (departure_at >= DESK_NOW) matching the filters, by id. Returns (total, trips)."""
    stmt = select(Trip).join(Route, Route.id == Trip.route_id).where(Trip.departure_at >= DESK_NOW)
    if origin:
        stmt = stmt.where(func.lower(Route.origin) == origin.lower())
    if destination:
        stmt = stmt.where(func.lower(Route.destination) == destination.lower())
    if bus_type:
        stmt = stmt.where(func.lower(Trip.bus_type) == bus_type.lower())
    if max_fare is not None:
        stmt = stmt.where(Trip.fare_inr <= max_fare)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stmt = stmt.order_by(Trip.id).offset(offset)
    if limit is not None:
        stmt = stmt.limit(limit)
    return total, list(db.scalars(stmt))


def write_notification(booking_id: int, trip_id: int, seats: int, amount: int):
    """Runs AFTER the response is sent (FastAPI BackgroundTasks)."""
    with open("notifications.log", "a", encoding="utf-8") as f:
        f.write(f"booking {booking_id}: {seats} seat(s) on trip {trip_id}, INR {amount}\n")


def get_booking_or_404(db: Session, booking_id: int) -> Booking:
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


# ---------- Health and auth ----------
@app.get("/health", response_model=HealthResponse)
def health():
    return {"status": "ok"}


@app.post("/auth/register", response_model=TokenResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=email, password_hash=hash_password(body.password),
                full_name=body.full_name, role="passenger")  # role is never taken from the client
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenResponse(access_token=create_access_token(user))


@app.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    # Same message for unknown email and wrong password.
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail=PASSWORD_OK_MSG)
    return TokenResponse(access_token=create_access_token(user))


@app.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


# ---------- Trips ----------
@app.get("/trips", response_model=TripPage)
def list_trips(
    origin: str | None = None,
    destination: str | None = None,
    bus_type: str | None = None,
    max_fare: int | None = Query(None, gt=0),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    total, trips = search_trips(db, origin, destination, bus_type, max_fare,
                                offset=(page - 1) * limit, limit=limit)
    return TripPage(items=[trip_out(db, t) for t in trips], total=total, page=page, limit=limit)


@app.get("/trips/{trip_id}", response_model=TripOut)
def get_trip(trip_id: int, db: Session = Depends(get_db)):
    trip = db.get(Trip, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip_out(db, trip)


# ---------- Bookings ----------
@app.post("/bookings", response_model=BookingOut, status_code=201)
def create_booking(
    body: BookingCreate,
    background_tasks: BackgroundTasks,
    user: User = Depends(require_roles("passenger")),
    db: Session = Depends(get_db),
):
    trip = db.get(Trip, body.trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found")
    if trip.departure_at < DESK_NOW:
        raise HTTPException(status_code=400, detail="Trip has already departed")
    left = seats_left(db, trip)
    if body.seats > left:
        raise HTTPException(status_code=400, detail=f"Only {left} seats left on this trip")
    booking = Booking(trip_id=trip.id, passenger_id=user.id, seats=body.seats,
                      amount_inr=body.seats * trip.fare_inr,  # the server decides the price
                      status="held", created_at=DESK_NOW)
    db.add(booking)
    db.commit()
    db.refresh(booking)
    background_tasks.add_task(write_notification, booking.id, trip.id, booking.seats, booking.amount_inr)
    return booking


@app.get("/bookings", response_model=BookingPage)
def list_bookings(
    status: str | None = None,
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(require_roles("passenger", "operator")),
    db: Session = Depends(get_db),
):
    stmt = select(Booking)
    if user.role == "passenger":  # passengers only ever see their own
        stmt = stmt.where(Booking.passenger_id == user.id)
    if status:
        stmt = stmt.where(Booking.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Booking.id).offset((page - 1) * limit).limit(limit))
    return BookingPage(items=list(rows), total=total, page=page, limit=limit)


@app.post("/bookings/{booking_id}/pay", response_model=BookingOut)
def pay_booking(booking_id: int, user: User = Depends(require_roles("passenger")),
                db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id)
    if booking.passenger_id != user.id:
        raise HTTPException(status_code=403, detail="Not your booking")
    if booking.status != "held":
        raise HTTPException(status_code=400, detail="Only a held booking can be paid")
    booking.status = "confirmed"
    db.add(Ledger(booking_id=booking.id, entry_type="charge", amount_inr=booking.amount_inr))
    db.commit()
    db.refresh(booking)
    return booking


@app.patch("/bookings/{booking_id}/status", response_model=BookingOut)
def update_status(booking_id: int, body: StatusUpdate,
                  user: User = Depends(require_roles("operator", "conductor")),
                  db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id)
    if PAYMENT_MOVES.get(booking.status) != body.status:
        raise HTTPException(status_code=400,
                            detail=f"Cannot move a {booking.status} booking to {body.status}")
    booking.status = body.status
    db.commit()
    db.refresh(booking)
    return booking


@app.post("/bookings/{booking_id}/cancel", response_model=CancelResponse)
def cancel_booking(booking_id: int, user: User = Depends(require_roles("passenger")),
                   db: Session = Depends(get_db)):
    booking = get_booking_or_404(db, booking_id)
    if booking.passenger_id != user.id:
        raise HTTPException(status_code=403, detail="Not your booking")
    if booking.status not in ("held", "confirmed"):
        raise HTTPException(status_code=400, detail=f"A {booking.status} booking cannot be cancelled")
    refund = 0
    if booking.status == "confirmed":
        h = hours_until(booking.trip.departure_at, DESK_NOW)
        pct = 90 if h >= 24 else (50 if h >= 12 else 0)
        refund = booking.amount_inr * pct // 100
        if refund > 0:
            db.add(Ledger(booking_id=booking.id, entry_type="refund", amount_inr=refund))
    booking.status = "cancelled"
    db.commit()
    return CancelResponse(id=booking.id, status="cancelled", refund_inr=refund)


# ---------- Operator desk ----------
@app.get("/operator/summary", response_model=OperatorSummary)
def operator_summary(user: User = Depends(require_roles("operator")), db: Session = Depends(get_db)):
    charges = db.scalar(select(func.coalesce(func.sum(Ledger.amount_inr), 0))
                        .where(Ledger.entry_type == "charge"))
    refunds = db.scalar(select(func.coalesce(func.sum(Ledger.amount_inr), 0))
                        .where(Ledger.entry_type == "refund"))
    by_status = dict(db.execute(select(Booking.status, func.count()).group_by(Booking.status)).all())
    top = db.execute(
        select(Trip.route_id, func.sum(Booking.seats).label("seats"))
        .join(Trip, Trip.id == Booking.trip_id)
        .where(Booking.status != "cancelled")
        .group_by(Trip.route_id)
        .order_by(func.sum(Booking.seats).desc(), Trip.route_id.asc())  # ties: lower route id
        .limit(1)
    ).first()
    busiest, busiest_seats = None, 0
    if top:
        route = db.get(Route, top.route_id)
        busiest, busiest_seats = f"{route.origin} to {route.destination}", int(top.seats)
    return OperatorSummary(revenue_inr=charges - refunds, bookings_by_status=by_status,
                           busiest_route=busiest, busiest_route_seats=busiest_seats)


@app.post("/operator/release-stale-holds", response_model=ReleaseResponse)
def release_stale_holds(user: User = Depends(require_roles("operator")), db: Session = Depends(get_db)):
    cutoff = (datetime.strptime(DESK_NOW, FMT) - timedelta(minutes=15)).strftime(FMT)
    stale = list(db.scalars(
        select(Booking).where(Booking.status == "held", Booking.created_at < cutoff).order_by(Booking.id)
    ))
    for booking in stale:
        booking.status = "cancelled"  # never charged, so no ledger row
    db.commit()
    return ReleaseResponse(released=len(stale), booking_ids=[b.id for b in stale])


# ---------- Part C ----------
@app.get("/routes/{route_id}/timetable", response_model=list[TimetableItem])
def route_timetable(route_id: int, operator_a: str = Query(...), operator_b: str = Query(...),
                    db: Session = Depends(get_db)):
    if db.get(Route, route_id) is None:
        raise HTTPException(status_code=404, detail="Route not found")

    def operator_trips(name):
        rows = db.scalars(
            select(Trip).where(Trip.route_id == route_id, Trip.operator == name,
                               Trip.departure_at >= DESK_NOW).order_by(Trip.departure_at, Trip.id)
        )
        return list(rows)

    merged = merge_sorted(operator_trips(operator_a), operator_trips(operator_b),
                          key=lambda t: t.departure_at)
    return [TimetableItem(trip_id=t.id, operator=t.operator, departure_at=t.departure_at) for t in merged]


@app.post("/ai/search", response_model=AISearchResponse)
def ai_search(body: AISearchRequest, db: Session = Depends(get_db)):
    try:
        parsed = extract_trip_query(body.query)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=f"Could not understand the request: {exc}")
    total, trips = search_trips(db, parsed.origin, parsed.destination, parsed.bus_type,
                                parsed.max_fare_inr, limit=5)
    # total must count ALL matches, not just the 5 returned
    return AISearchResponse(parsed=parsed, total=total, trips=[trip_out(db, t) for t in trips])


_ADVISORY_VECTORS = [(a, mock_embed(a["title"] + " " + a["text"])) for a in ADVISORIES]


@app.get("/advisories/search", response_model=list[AdvisoryHit])
def advisory_search(q: str = Query(..., min_length=3), top_k: int = Query(3, ge=1, le=8)):
    query_vec = mock_embed(q)
    hits = [AdvisoryHit(id=a["id"], title=a["title"], score=round(cosine_similarity(query_vec, vec), 4))
            for a, vec in _ADVISORY_VECTORS]
    hits.sort(key=lambda h: (-h.score, h.id))
    return hits[:top_k]