"""Drop and recreate all tables, then load the deterministic SeatDesk seed data.

Usage: python load_seed.py
Prints: loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
"""
import bcrypt

import seed_data
from db import Base, SessionLocal, engine
from models import Booking, Ledger, Route, Trip, User


def hash_password(plain):
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def load():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    data = seed_data.build()

    # One hash is enough: every seeded user shares DEMO_PASSWORD, and bcrypt is slow on purpose.
    demo_hash = hash_password(data["demo_password"])

    with SessionLocal() as db:
        # Parents before children: users, routes, trips, bookings, ledger.
        db.add_all([User(**u, password_hash=demo_hash) for u in data["users"]])
        db.flush()
        db.add_all([Route(**r) for r in data["routes"]])
        db.flush()
        db.add_all([Trip(**t) for t in data["trips"]])
        db.flush()
        db.add_all([Booking(**b) for b in data["bookings"]])
        db.flush()
        # Ledger rows have no id in the seed data, so the database assigns 1..102 in order.
        db.add_all([Ledger(**row) for row in data["ledger"]])
        db.commit()

    print(
        "loaded: "
        f"users={len(data['users'])} routes={len(data['routes'])} "
        f"trips={len(data['trips'])} bookings={len(data['bookings'])} "
        f"ledger={len(data['ledger'])}"
    )


if __name__ == "__main__":
    load()
