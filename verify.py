"""Runs W01-W28 and the Part C checkpoints against a freshly loaded database.
Usage: python verify.py   (it reloads the database itself, so it destroys any changes)"""
import os

import load_seed

if os.path.exists("notifications.log"):
    os.remove("notifications.log")
load_seed.load()

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402

c = TestClient(app)
PW = "SeatDesk@2026"
failed = []

# Request log: every call after the setup logins prints method, path, who, status and a short body.
import re  # noqa: E402

WHO = {}
_quiet = [True]
_orig_request = c.request


def _logged(method, url, **kw):
    resp = _orig_request(method, url, **kw)
    if not _quiet[0]:
        auth = (kw.get("headers") or {}).get("Authorization")
        who = WHO.get(auth, "no token") if auth is None or auth in WHO else "tampered token"
        body = re.sub(r'"access_token":"[^"]+"', '"access_token":"<jwt>"', resp.text)
        print(f"    {method} {url} [{who}] -> {resp.status_code} {body[:170]}")
    return resp


c.request = _logged


def check(step, ok, detail=""):
    print(("PASS" if ok else "FAIL"), step, detail)
    if not ok:
        failed.append(step)


def hdr(email, password=PW):
    r = c.post("/auth/login", json={"email": email, "password": password})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    WHO[h["Authorization"]] = email
    return h


def ids(resp):
    return [i["id"] for i in resp.json()["items"]]


def summ(resp):
    j = resp.json()
    return (resp.status_code, j["revenue_inr"], j["bookings_by_status"], j["busiest_route"], j["busiest_route_seats"])


aarav, diya, dev = hdr("aarav@mail.test"), hdr("diya@mail.test"), hdr("dev@mail.test")
ishaan, rohan, kabir = hdr("ishaan@mail.test"), hdr("rohan@mail.test"), hdr("kabir@mail.test")
ops, cond = hdr("ops.manager@seatdesk.test"), hdr("conductor.one@seatdesk.test")

_quiet[0] = False
r = c.get("/health"); check("W01", r.status_code == 200 and r.json() == {"status": "ok"})
r = c.post("/auth/login", json={"email": "aarav@mail.test", "password": "wrong"}); check("W02", r.status_code == 401 and r.json()["detail"] == "Wrong email or password")
r = c.get("/auth/me", headers=aarav)
check("W03", r.status_code == 200 and r.json() == {"id": 5, "email": "aarav@mail.test", "full_name": "Aarav Rao", "role": "passenger"}, str(r.json()))
check("W04", c.get("/auth/me").status_code == 401)
r = c.post("/auth/register", json={"email": "new.user@mail.test", "password": "Passw0rd!", "full_name": "New User"})
check("W05", r.status_code == 201 and "access_token" in r.json() and "token_type" in r.json())
check("W06", c.post("/auth/register", json={"email": "new.user@mail.test", "password": "Passw0rd!", "full_name": "New User"}).status_code == 400)
check("W07", c.post("/auth/register", json={"email": "x@mail.test", "password": "short", "full_name": "X"}).status_code == 422)

r = c.get("/trips"); j = r.json()
first = {"id": 2, "origin": "Bengaluru", "destination": "Chennai", "operator": "Highway Kings", "departure_at": "2026-12-01 18:00:00", "bus_type": "AC Sleeper", "fare_inr": 920, "seats_left": 26}
check("W08", j["total"] == 40 and j["page"] == 1 and j["limit"] == 10 and ids(r) == [2, 3, 4, 5, 7, 8, 9, 10, 12, 13] and "x-process-time" in r.headers and j["items"][0] == first, str(j["items"][0]))
r = c.get("/trips?origin=Pune&destination=Goa"); check("W09", r.json()["total"] == 4 and ids(r) == [42, 43, 44, 45])
r = c.get("/trips?max_fare=600"); check("W10", r.json()["total"] == 12 and ids(r) == [5, 8, 9, 10, 22, 23, 24, 25, 27, 28])
r = c.get("/trips?origin=pune&destination=goa&max_fare=800"); check("W11", r.json()["total"] == 2 and ids(r) == [42, 43])
r = c.get("/trips?page=2&limit=15"); check("W12", r.json()["total"] == 40 and r.json()["page"] == 2 and r.json()["limit"] == 15 and ids(r) == [20, 22, 23, 24, 25, 27, 28, 29, 30, 32, 33, 34, 35, 37, 38])
check("W13", c.get("/trips?max_fare=0").status_code == 422 and c.get("/trips?limit=51").status_code == 422)
r = c.get("/trips/22"); j = r.json()
check("W14", r.status_code == 200 and (j["origin"], j["destination"], j["departure_at"], j["bus_type"], j["fare_inr"], j["seats_left"]) == ("Pune", "Mumbai", "2026-12-01 18:00:00", "AC Seater", 280, 35) and c.get("/trips/999").status_code == 404)
check("W15", c.get("/operator/summary", headers=aarav).status_code == 403)
check("W16", summ(c.get("/operator/summary", headers=ops)) == (200, 182705, {"confirmed": 62, "cancelled": 18, "held": 14, "completed": 16}, "Goa to Mumbai", 38))
r1 = c.post("/operator/release-stale-holds", headers=ops); r2 = c.post("/operator/release-stale-holds", headers=ops)
check("W17", r1.json() == {"released": 12, "booking_ids": [8, 11, 14, 25, 28, 58, 63, 78, 104, 105, 106, 107]} and r2.json()["released"] == 0)
check("W18", summ(c.get("/operator/summary", headers=ops)) == (200, 182705, {"confirmed": 62, "cancelled": 30, "held": 2, "completed": 16}, "Goa to Mumbai", 34))

r = c.post("/bookings", json={"trip_id": 22, "seats": 3}, headers=aarav)
log = open("notifications.log").read() if os.path.exists("notifications.log") else ""
check("W19", r.status_code == 201 and r.json() == {"id": 111, "trip_id": 22, "passenger_id": 5, "seats": 3, "amount_inr": 840, "status": "held", "created_at": "2026-12-01 09:00:00"} and log.startswith("booking 111:") and c.get("/trips/22").json()["seats_left"] == 32, str(r.json()))
codes = [c.post("/bookings", json={"trip_id": 22, "seats": 0}, headers=aarav).status_code,
         c.post("/bookings", json={"trip_id": 22, "seats": 7}, headers=aarav).status_code,
         c.post("/bookings", json={"trip_id": 999, "seats": 1}, headers=aarav).status_code,
         c.post("/bookings", json={"trip_id": 1, "seats": 1}, headers=aarav).status_code,
         c.post("/bookings", json={"trip_id": 22, "seats": 1}, headers=ops).status_code,
         c.post("/bookings", json={"trip_id": 22, "seats": 1}).status_code]
check("W20", codes == [422, 422, 404, 400, 403, 401], str(codes))
rs = [c.post("/bookings", json={"trip_id": 15, "seats": 6}, headers=aarav) for _ in range(4)]
left = c.get("/trips/15").json()["seats_left"]; last = c.post("/bookings", json={"trip_id": 15, "seats": 1}, headers=aarav)
check("W21", [x.status_code for x in rs] == [201] * 4 and [x.json()["id"] for x in rs] == [112, 113, 114, 115] and all(x.json()["amount_inr"] == 8940 for x in rs) and left == 0 and last.status_code == 400 and "0" in last.json()["detail"], last.json()["detail"])
a, b, b2 = c.post("/bookings/111/pay", headers=diya), c.post("/bookings/111/pay", headers=aarav), c.post("/bookings/111/pay", headers=aarav)
check("W22", (a.status_code, b.status_code, b.json()["status"], b2.status_code) == (403, 200, "confirmed", 400))
check("W23", summ(c.get("/operator/summary", headers=ops)) == (200, 183545, {"confirmed": 63, "cancelled": 30, "held": 6, "completed": 16}, "Bengaluru to Hyderabad", 47))
p = lambda i, body, h: c.patch(f"/bookings/{i}/status", json=body, headers=h)
x = [p(111, {"status": "boarded"}, aarav).status_code, p(111, {"status": "completed"}, cond).status_code, p(111, {"status": "held"}, cond).status_code,
     p(111, {"status": "boarded"}, cond).status_code, p(111, {"status": "boarded"}, cond).status_code, p(111, {"status": "completed"}, cond).status_code,
     c.post("/bookings/111/cancel", headers=aarav).status_code]
check("W24", x == [403, 400, 422, 200, 400, 200, 400], str(x))
y = [c.post("/bookings/3/cancel", headers=dev), c.post("/bookings/18/cancel", headers=ishaan), c.post("/bookings/1/cancel", headers=rohan),
     c.post("/bookings/1/cancel", headers=rohan), c.post("/bookings/6/cancel", headers=kabir), c.post("/bookings/2/cancel", headers=rohan)]
check("W25", [(z.status_code, z.json().get("refund_inr")) for z in y] == [(200, 740), (200, 2034), (200, 0), (400, None), (200, 0), (403, None)], str([(z.status_code, z.json().get("refund_inr")) for z in y]))
r = c.get("/bookings?status=held", headers=ops); check("W26", r.json()["total"] == 5 and ids(r) == [38, 112, 113, 114, 115], str(ids(r)))
r1, r2, r3 = c.get("/bookings", headers=aarav), c.get("/bookings", headers=cond), c.get("/bookings", headers=ops)
check("W27", r1.json()["total"] == 15 and ids(r1) == [22, 27, 28, 35, 41, 62, 72, 82, 91, 106] and r2.status_code == 403 and r3.json()["total"] == 115, str(ids(r1)))
check("W28", summ(c.get("/operator/summary", headers=ops)) == (200, 180771, {"confirmed": 59, "cancelled": 34, "completed": 17, "held": 5}, "Bengaluru to Hyderabad", 45), str(summ(c.get("/operator/summary", headers=ops))))

# extra evidence: tampered token, CORS
tok = aarav["Authorization"].split()[1]; bad = tok[:-3] + ("AAA" if not tok.endswith("AAA") else "BBB")
check("TAMPER", c.get("/auth/me", headers={"Authorization": "Bearer " + bad}).status_code == 401)
ok = c.options("/bookings", headers={"Origin": "http://localhost:5500", "Access-Control-Request-Method": "POST"})
evil = c.options("/bookings", headers={"Origin": "http://evil.test", "Access-Control-Request-Method": "POST"})
check("CORS", ok.headers.get("access-control-allow-origin") == "http://localhost:5500" and "access-control-allow-origin" not in evil.headers, f"good={ok.status_code} evil={evil.status_code}")
import sqlite3  # noqa: E402
con = sqlite3.connect("seatdesk.db")
check("LEDGER", con.execute("select count(*), sum(entry_type='refund') from ledger").fetchone() == (105, 14))

# ---- Part C (fresh database again) ----
load_seed.load()
r = c.get("/routes/1/timetable?operator_a=Coastline Express&operator_b=Highway Kings")
check("C2a", [t["trip_id"] for t in r.json()] == [2, 3, 4, 5] and [t["operator"] for t in r.json()] == ["Highway Kings", "Coastline Express", "Highway Kings", "Coastline Express"])
check("C2b", c.get("/routes/1/timetable?operator_a=Highway Kings&operator_b=Coastline Express").json() == r.json())
check("C2c", [t["trip_id"] for t in c.get("/routes/1/timetable?operator_a=Highway Kings&operator_b=Nobody").json()] == [2, 4])
check("C2d", c.get("/routes/999/timetable?operator_a=a&operator_b=b").status_code == 404 and c.get("/routes/1/timetable?operator_a=a").status_code == 422)
cases = [("Pune to Goa under 800", {"origin": "Pune", "destination": "Goa", "max_fare_inr": 800, "bus_type": None}, 2, [42, 43]),
         ("I need an AC sleeper from Mumbai to Goa below INR 1,200", {"origin": "Mumbai", "destination": "Goa", "max_fare_inr": 1200, "bus_type": "AC Sleeper"}, 0, []),
         ("non ac bus Hyderabad to Pune", {"origin": "Hyderabad", "destination": "Pune", "max_fare_inr": None, "bus_type": "Non-AC Seater"}, 2, [47, 48]),
         ("anything leaving Chennai", {"origin": "Chennai", "destination": None, "max_fare_inr": None, "bus_type": None}, 4, [7, 8, 9, 10]),
         ("cheap bus to Bengaluru within 600 rupees", {"origin": None, "destination": "Bengaluru", "max_fare_inr": 600, "bus_type": None}, 3, [8, 9, 10])]
for q, parsed, total, tids in cases:
    r = c.post("/ai/search", json={"query": q}); j = r.json()
    check("C3 " + q[:22], r.status_code == 200 and j["parsed"] == parsed and j["total"] == total and [t["id"] for t in j["trips"]] == tids, str(j["parsed"]) if r.status_code == 200 else str(r.json()))
check("C3 502", c.post("/ai/search", json={"query": "hello there"}).status_code == 502 and c.post("/ai/search", json={"query": "Delhi to Jaipur under 500"}).status_code == 502)
check("C3 422", c.post("/ai/search", json={}).status_code == 422)
exp = {"refund for cancelling a ticket": [(1, .4042), (3, .3397), (8, .2981)], "luggage kg allowance": [(2, .6236), (6, .2722), (3, .2265)],
       "pay seat hold within minutes": [(5, .6025), (7, .2683), (3, .2631)], "child ticket": [(7, .4243), (3, .2774), (8, .1826)]}
for q, want in exp.items():
    got = [(h["id"], h["score"]) for h in c.get("/advisories/search", params={"q": q, "top_k": 3}).json()]
    check("C4 " + q[:20], [g[0] for g in got] == [w[0] for w in want] and all(abs(g[1] - w[1]) <= 0.0005 for g, w in zip(got, want)), str(got))
check("C4 422", c.get("/advisories/search?q=ab").status_code == 422 and c.get("/advisories/search?q=abc&top_k=9").status_code == 422)
print("\nFAILED:" if failed else "\nALL CHECKS PASSED", failed or "")