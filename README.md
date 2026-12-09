# SeatDesk

A secured seat-booking desk for intercity bus travel: a SQLAlchemy database (Part A), a FastAPI REST API with sign-in, booking, payment, boarding, refunds and an operator desk (Part B), an algorithms toolkit with a free-text trip search and policy search (Part C), and a plain HTML/CSS/JavaScript browser client (Part D). All data is synthetic. Every time rule uses the fixed desk clock `DESK_NOW = 2026-12-01 09:00:00` from `seed_data.py`; only the JWT expiry uses the real clock.

## Run

From a clean clone (Python 3.11 or newer):

```
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
python load_seed.py
uvicorn main:app --port 8000
```

`python load_seed.py` prints `loaded: users=20 routes=10 trips=50 bookings=110 ledger=102` and can be run again at any time to reset the database. In a second terminal, serve the browser client:

```
cd web
python -m http.server 5500
```

Open `http://localhost:5500` (not 127.0.0.1: the API's CORS rule allows exactly `http://localhost:5500`). The API runs at `http://127.0.0.1:8000`, and its interactive documentation is at `/docs`.

Optional: `python verify.py` reloads the database and runs every API checkpoint (W01-W28 and the Part C checkpoints) with FastAPI's TestClient. Reload the database (`python load_seed.py`) afterwards before trying the API or the browser client by hand.

Demo users (all use the password `SeatDesk@2026`): `aarav@mail.test` (passenger), `ops.manager@seatdesk.test` (operator), `conductor.one@seatdesk.test` (conductor).

## Configuration

Settings are read from `.env` (copy `.env.example`; `.env` is git-ignored):

| Key | Meaning |
|---|---|
| `DATABASE_URL` | Database address. Absent means the local SQLite file `sqlite:///./seatdesk.db`. |
| `JWT_SECRET` | HMAC signing secret for tokens (the example value is development-only, 32+ characters). |
| `JWT_EXPIRE_MINUTES` | Token lifetime in minutes (60 in the example). |
| `LLM_MODE` | `mock` (default) uses the offline `mock_llm.py`. `gemini` is an optional hosted mode. |
| `GEMINI_API_KEY` | Only for `LLM_MODE=gemini`. Leave blank otherwise. Never commit it. |

Hosted database (optional): set `DATABASE_URL` to a PostgreSQL address and install `psycopg[binary]`. Because the loader inserts explicit id values, PostgreSQL id sequences must be advanced after loading, for each of the five tables: `SELECT setval(pg_get_serial_sequence('users', 'id'), (SELECT MAX(id) FROM users));` (change the table name). Hosted model (optional): `pip install google-genai`, set `LLM_MODE=gemini` and `GEMINI_API_KEY`. Everything in this project works in the default SQLite + mock mode with no account, key or network.

## Endpoint table

| Method and path | Who may call it | Success | Failure cases |
|---|---|---|---|
| GET /health | anyone | 200 | none |
| POST /auth/register | anyone | 201 token | 400 email taken; 422 password under 8 chars or over 72 bytes, or missing field |
| POST /auth/login | anyone | 200 token | 401 "Wrong email or password" |
| GET /auth/me | signed-in user | 200 | 401 |
| GET /trips | anyone | 200 page | 422 bad query values |
| GET /trips/{trip_id} | anyone | 200 | 404 |
| POST /bookings | passenger | 201 | 401, 403, 422, 404, 400 (departed, not enough seats) |
| GET /bookings | passenger (own), operator (all) | 200 page | 401, 403 conductor |
| POST /bookings/{id}/pay | passenger who owns it | 200 | 403 not owner, 400 not held, 404 |
| PATCH /bookings/{id}/status | operator, conductor | 200 | 403, 400 invalid move, 422 status not boarded/completed, 404 |
| POST /bookings/{id}/cancel | passenger who owns it | 200 with refund_inr | 403 not owner, 400 not cancellable, 404 |
| GET /operator/summary | operator | 200 | 401, 403 |
| POST /operator/release-stale-holds | operator | 200 | 401, 403 |
| GET /routes/{route_id}/timetable | anyone | 200 merged list | 404 unknown route, 422 missing operator_a/operator_b |
| POST /ai/search | anyone | 200 {parsed, total, trips} | 422 invalid body, 502 empty or invalid model reply |
| GET /advisories/search | anyone | 200 ranked list | 422 q missing/under 3 chars or top_k outside 1-8 |

## Algorithms

| Function | Approach | Time |
|---|---|---|
| merge_sorted | two pointers, one pass, ties take from `a` first | O(n + m) |
| second_highest_fare | one pass keeping largest and second largest | O(n) |
| duplicate_bookings | one pass with a dictionary of counts | O(n) |
| pairs_for_budget_nested | two nested loops over all index pairs | O(n^2) |
| pairs_for_budget_hashed | one pass with a dictionary of earlier indices | O(n) |

Measured on the 50 seed fares: the nested version made 1225 comparisons (50 x 49 / 2) and the hashed version made 50 lookups, for both budgets (1000 gives 4 pairs, 1500 gives 11 pairs, identical in both versions). A dictionary lookup does not grow with the list's length because the key is turned into a position (a hash) that is jumped to directly, instead of being searched for item by item.

## Verification log

All output below was produced by running the code in this repository on a freshly loaded database.

### R1-R5 (SQL reports, `sql/reports.sql`)

```
R1 (10 rows)
origin     destination  bookings  seats  amount_inr
---------  -----------  --------  -----  ----------
Bengaluru  Chennai      6         24     16440     
Bengaluru  Hyderabad    11        27     33070     
Chennai    Bengaluru    9         21     12230     
Goa        Mumbai       16        38     37440     
Hyderabad  Bengaluru    7         21     27900     
Hyderabad  Pune         10        18     14220     
Mumbai     Goa          7         17     15450     
Mumbai     Pune         10        29     9730      
Pune       Goa          8         24     22100     
Pune       Mumbai       8         21     6620      

R2 (2 rows)
bus_type    amount_inr
----------  ----------
AC Seater   67750     
AC Sleeper  70000     

R3 (4 rows)
id  origin     destination  bookings
--  ---------  -----------  --------
13  Bengaluru  Hyderabad    0       
17  Hyderabad  Bengaluru    0       
20  Hyderabad  Bengaluru    0       
50  Hyderabad  Pune         0       

R4 (12 rows)
id   created_at         
---  -------------------
8    2026-12-01 08:40:00
11   2026-12-01 08:02:00
14   2026-12-01 08:34:00
25   2026-12-01 08:02:00
28   2026-12-01 08:07:00
58   2026-12-01 08:41:00
63   2026-12-01 08:44:00
78   2026-12-01 08:29:00
104  2026-12-01 08:36:00
105  2026-12-01 08:09:00
106  2026-12-01 08:20:00
107  2026-12-01 08:21:00

R5 (2 rows)
entry_type  entries  amount_inr
----------  -------  ----------
charge      90       195670    
refund      12       12965
```

R3 interpretation: an INNER JOIN between trips and bookings would return 46 of the 50 trips, the ones with at least one booking. COUNT(*) would report 1 for each of the four empty trips instead of 0, because the LEFT JOIN produces one row full of NULLs for a trip with no bookings and COUNT(*) counts that row, while COUNT(b.id) skips the NULL.

### Database load

```
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
```

### W01-W28, token tampering, CORS ledger count, and Part C checkpoints (`python verify.py`)

Each request line shows the method, path, who made the request, the status and the start of the response body. A line starting with PASS means the status and key values matched the expected result. Tokens differ on every run and are shown as `<jwt>`.

```
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
    GET /health [no token] -> 200 {"status":"ok"}
PASS W01 
    POST /auth/login [no token] -> 401 {"detail":"Wrong email or password"}
PASS W02 
    GET /auth/me [aarav@mail.test] -> 200 {"id":5,"email":"aarav@mail.test","full_name":"Aarav Rao","role":"passenger"}
PASS W03 {'id': 5, 'email': 'aarav@mail.test', 'full_name': 'Aarav Rao', 'role': 'passenger'}
    GET /auth/me [no token] -> 401 {"detail":"Invalid or missing token"}
PASS W04 
    POST /auth/register [no token] -> 201 {"access_token":"<jwt>","token_type":"bearer"}
PASS W05 
    POST /auth/register [no token] -> 400 {"detail":"Email already registered"}
PASS W06 
    POST /auth/register [no token] -> 422 {"detail":[{"type":"string_too_short","loc":["body","password"],"msg":"String should have at least 8 characters","input":"short","ctx":{"min_length":8}}]}
PASS W07 
    GET /trips [no token] -> 200 {"items":[{"id":2,"origin":"Bengaluru","destination":"Chennai","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"AC Sleeper","fare_inr":920,"sea
PASS W08 {'id': 2, 'origin': 'Bengaluru', 'destination': 'Chennai', 'operator': 'Highway Kings', 'departure_at': '2026-12-01 18:00:00', 'bus_type': 'AC Sleeper', 'fare_inr': 920, 'seats_left': 26}
    GET /trips?origin=Pune&destination=Goa [no token] -> 200 {"items":[{"id":42,"origin":"Pune","destination":"Goa","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"Non-AC Seater","fare_inr":620,"seats_le
PASS W09 
    GET /trips?max_fare=600 [no token] -> 200 {"items":[{"id":5,"origin":"Bengaluru","destination":"Chennai","operator":"Coastline Express","departure_at":"2026-12-03 10:00:00","bus_type":"Non-AC Seater","fare_inr":4
PASS W10 
    GET /trips?origin=pune&destination=goa&max_fare=800 [no token] -> 200 {"items":[{"id":42,"origin":"Pune","destination":"Goa","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"Non-AC Seater","fare_inr":620,"seats_le
PASS W11 
    GET /trips?page=2&limit=15 [no token] -> 200 {"items":[{"id":20,"origin":"Hyderabad","destination":"Bengaluru","operator":"Coastline Express","departure_at":"2026-12-03 10:00:00","bus_type":"AC Seater","fare_inr":11
PASS W12 
    GET /trips?max_fare=0 [no token] -> 422 {"detail":[{"type":"greater_than","loc":["query","max_fare"],"msg":"Input should be greater than 0","input":"0","ctx":{"gt":0}}]}
    GET /trips?limit=51 [no token] -> 422 {"detail":[{"type":"less_than_equal","loc":["query","limit"],"msg":"Input should be less than or equal to 50","input":"51","ctx":{"le":50}}]}
PASS W13 
    GET /trips/22 [no token] -> 200 {"id":22,"origin":"Pune","destination":"Mumbai","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"AC Seater","fare_inr":280,"seats_left":35}
    GET /trips/999 [no token] -> 404 {"detail":"Trip not found"}
PASS W14 
    GET /operator/summary [aarav@mail.test] -> 403 {"detail":"Not allowed for your role"}
PASS W15 
    GET /operator/summary [ops.manager@seatdesk.test] -> 200 {"revenue_inr":182705,"bookings_by_status":{"cancelled":18,"completed":16,"confirmed":62,"held":14},"busiest_route":"Goa to Mumbai","busiest_route_seats":38}
PASS W16 
    POST /operator/release-stale-holds [ops.manager@seatdesk.test] -> 200 {"released":12,"booking_ids":[8,11,14,25,28,58,63,78,104,105,106,107]}
    POST /operator/release-stale-holds [ops.manager@seatdesk.test] -> 200 {"released":0,"booking_ids":[]}
PASS W17 
    GET /operator/summary [ops.manager@seatdesk.test] -> 200 {"revenue_inr":182705,"bookings_by_status":{"cancelled":30,"completed":16,"confirmed":62,"held":2},"busiest_route":"Goa to Mumbai","busiest_route_seats":34}
PASS W18 
    POST /bookings [aarav@mail.test] -> 201 {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"held","created_at":"2026-12-01 09:00:00"}
    GET /trips/22 [no token] -> 200 {"id":22,"origin":"Pune","destination":"Mumbai","operator":"Highway Kings","departure_at":"2026-12-01 18:00:00","bus_type":"AC Seater","fare_inr":280,"seats_left":32}
PASS W19 {'id': 111, 'trip_id': 22, 'passenger_id': 5, 'seats': 3, 'amount_inr': 840, 'status': 'held', 'created_at': '2026-12-01 09:00:00'}
    POST /bookings [aarav@mail.test] -> 422 {"detail":[{"type":"greater_than_equal","loc":["body","seats"],"msg":"Input should be greater than or equal to 1","input":0,"ctx":{"ge":1}}]}
    POST /bookings [aarav@mail.test] -> 422 {"detail":[{"type":"less_than_equal","loc":["body","seats"],"msg":"Input should be less than or equal to 6","input":7,"ctx":{"le":6}}]}
    POST /bookings [aarav@mail.test] -> 404 {"detail":"Trip not found"}
    POST /bookings [aarav@mail.test] -> 400 {"detail":"Trip has already departed"}
    POST /bookings [ops.manager@seatdesk.test] -> 403 {"detail":"Not allowed for your role"}
    POST /bookings [no token] -> 401 {"detail":"Invalid or missing token"}
PASS W20 [422, 422, 404, 400, 403, 401]
    POST /bookings [aarav@mail.test] -> 201 {"id":112,"trip_id":15,"passenger_id":5,"seats":6,"amount_inr":8940,"status":"held","created_at":"2026-12-01 09:00:00"}
    POST /bookings [aarav@mail.test] -> 201 {"id":113,"trip_id":15,"passenger_id":5,"seats":6,"amount_inr":8940,"status":"held","created_at":"2026-12-01 09:00:00"}
    POST /bookings [aarav@mail.test] -> 201 {"id":114,"trip_id":15,"passenger_id":5,"seats":6,"amount_inr":8940,"status":"held","created_at":"2026-12-01 09:00:00"}
    POST /bookings [aarav@mail.test] -> 201 {"id":115,"trip_id":15,"passenger_id":5,"seats":6,"amount_inr":8940,"status":"held","created_at":"2026-12-01 09:00:00"}
    GET /trips/15 [no token] -> 200 {"id":15,"origin":"Bengaluru","destination":"Hyderabad","operator":"Coastline Express","departure_at":"2026-12-03 10:00:00","bus_type":"AC Sleeper","fare_inr":1490,"seats
    POST /bookings [aarav@mail.test] -> 400 {"detail":"Only 0 seats left on this trip"}
PASS W21 Only 0 seats left on this trip
    POST /bookings/111/pay [diya@mail.test] -> 403 {"detail":"Not your booking"}
    POST /bookings/111/pay [aarav@mail.test] -> 200 {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"confirmed","created_at":"2026-12-01 09:00:00"}
    POST /bookings/111/pay [aarav@mail.test] -> 400 {"detail":"Only a held booking can be paid"}
PASS W22 
    GET /operator/summary [ops.manager@seatdesk.test] -> 200 {"revenue_inr":183545,"bookings_by_status":{"cancelled":30,"completed":16,"confirmed":63,"held":6},"busiest_route":"Bengaluru to Hyderabad","busiest_route_seats":47}
PASS W23 
    PATCH /bookings/111/status [aarav@mail.test] -> 403 {"detail":"Not allowed for your role"}
    PATCH /bookings/111/status [conductor.one@seatdesk.test] -> 400 {"detail":"Cannot move a confirmed booking to completed"}
    PATCH /bookings/111/status [conductor.one@seatdesk.test] -> 422 {"detail":[{"type":"literal_error","loc":["body","status"],"msg":"Input should be 'boarded' or 'completed'","input":"held","ctx":{"expected":"'boarded' or 'completed'"}}]
    PATCH /bookings/111/status [conductor.one@seatdesk.test] -> 200 {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"boarded","created_at":"2026-12-01 09:00:00"}
    PATCH /bookings/111/status [conductor.one@seatdesk.test] -> 400 {"detail":"Cannot move a boarded booking to boarded"}
    PATCH /bookings/111/status [conductor.one@seatdesk.test] -> 200 {"id":111,"trip_id":22,"passenger_id":5,"seats":3,"amount_inr":840,"status":"completed","created_at":"2026-12-01 09:00:00"}
    POST /bookings/111/cancel [aarav@mail.test] -> 400 {"detail":"A completed booking cannot be cancelled"}
PASS W24 [403, 400, 422, 200, 400, 200, 400]
    POST /bookings/3/cancel [dev@mail.test] -> 200 {"id":3,"status":"cancelled","refund_inr":740}
    POST /bookings/18/cancel [ishaan@mail.test] -> 200 {"id":18,"status":"cancelled","refund_inr":2034}
    POST /bookings/1/cancel [rohan@mail.test] -> 200 {"id":1,"status":"cancelled","refund_inr":0}
    POST /bookings/1/cancel [rohan@mail.test] -> 400 {"detail":"A cancelled booking cannot be cancelled"}
    POST /bookings/6/cancel [kabir@mail.test] -> 200 {"id":6,"status":"cancelled","refund_inr":0}
    POST /bookings/2/cancel [rohan@mail.test] -> 403 {"detail":"Not your booking"}
PASS W25 [(200, 740), (200, 2034), (200, 0), (400, None), (200, 0), (403, None)]
    GET /bookings?status=held [ops.manager@seatdesk.test] -> 200 {"items":[{"id":38,"trip_id":47,"passenger_id":18,"seats":2,"amount_inr":1520,"status":"held","created_at":"2026-12-01 08:58:00"},{"id":112,"trip_id":15,"passenger_id":5,
PASS W26 [38, 112, 113, 114, 115]
    GET /bookings [aarav@mail.test] -> 200 {"items":[{"id":22,"trip_id":44,"passenger_id":5,"seats":3,"amount_inr":3510,"status":"confirmed","created_at":"2026-11-29 19:55:00"},{"id":27,"trip_id":8,"passenger_id":
    GET /bookings [conductor.one@seatdesk.test] -> 403 {"detail":"Not allowed for your role"}
    GET /bookings [ops.manager@seatdesk.test] -> 200 {"items":[{"id":1,"trip_id":47,"passenger_id":9,"seats":2,"amount_inr":1520,"status":"cancelled","created_at":"2026-11-30 20:29:00"},{"id":2,"trip_id":37,"passenger_id":1
PASS W27 [22, 27, 28, 35, 41, 62, 72, 82, 91, 106]
    GET /operator/summary [ops.manager@seatdesk.test] -> 200 {"revenue_inr":180771,"bookings_by_status":{"cancelled":34,"completed":17,"confirmed":59,"held":5},"busiest_route":"Bengaluru to Hyderabad","busiest_route_seats":45}
    GET /operator/summary [ops.manager@seatdesk.test] -> 200 {"revenue_inr":180771,"bookings_by_status":{"cancelled":34,"completed":17,"confirmed":59,"held":5},"busiest_route":"Bengaluru to Hyderabad","busiest_route_seats":45}
PASS W28 (200, 180771, {'cancelled': 34, 'completed': 17, 'confirmed': 59, 'held': 5}, 'Bengaluru to Hyderabad', 45)
    GET /auth/me [tampered token] -> 401 {"detail":"Invalid or missing token"}
PASS TAMPER 
    OPTIONS /bookings [no token] -> 200 OK
    OPTIONS /bookings [no token] -> 400 Disallowed CORS origin
PASS CORS good=200 evil=400
PASS LEDGER 
loaded: users=20 routes=10 trips=50 bookings=110 ledger=102
    GET /routes/1/timetable?operator_a=Coastline Express&operator_b=Highway Kings [no token] -> 200 [{"trip_id":2,"operator":"Highway Kings","departure_at":"2026-12-01 18:00:00"},{"trip_id":3,"operator":"Coastline Express","departure_at":"2026-12-02 06:15:00"},{"trip_id
PASS C2a 
    GET /routes/1/timetable?operator_a=Highway Kings&operator_b=Coastline Express [no token] -> 200 [{"trip_id":2,"operator":"Highway Kings","departure_at":"2026-12-01 18:00:00"},{"trip_id":3,"operator":"Coastline Express","departure_at":"2026-12-02 06:15:00"},{"trip_id
PASS C2b 
    GET /routes/1/timetable?operator_a=Highway Kings&operator_b=Nobody [no token] -> 200 [{"trip_id":2,"operator":"Highway Kings","departure_at":"2026-12-01 18:00:00"},{"trip_id":4,"operator":"Highway Kings","departure_at":"2026-12-02 21:45:00"}]
PASS C2c 
    GET /routes/999/timetable?operator_a=a&operator_b=b [no token] -> 404 {"detail":"Route not found"}
    GET /routes/1/timetable?operator_a=a [no token] -> 422 {"detail":[{"type":"missing","loc":["query","operator_b"],"msg":"Field required","input":null}]}
PASS C2d 
    POST /ai/search [no token] -> 200 {"parsed":{"origin":"Pune","destination":"Goa","max_fare_inr":800,"bus_type":null},"total":2,"trips":[{"id":42,"origin":"Pune","destination":"Goa","operator":"Highway Kin
PASS C3 Pune to Goa under 800 {'origin': 'Pune', 'destination': 'Goa', 'max_fare_inr': 800, 'bus_type': None}
    POST /ai/search [no token] -> 200 {"parsed":{"origin":"Mumbai","destination":"Goa","max_fare_inr":1200,"bus_type":"AC Sleeper"},"total":0,"trips":[]}
PASS C3 I need an AC sleeper f {'origin': 'Mumbai', 'destination': 'Goa', 'max_fare_inr': 1200, 'bus_type': 'AC Sleeper'}
    POST /ai/search [no token] -> 200 {"parsed":{"origin":"Hyderabad","destination":"Pune","max_fare_inr":null,"bus_type":"Non-AC Seater"},"total":2,"trips":[{"id":47,"origin":"Hyderabad","destination":"Pune"
PASS C3 non ac bus Hyderabad t {'origin': 'Hyderabad', 'destination': 'Pune', 'max_fare_inr': None, 'bus_type': 'Non-AC Seater'}
    POST /ai/search [no token] -> 200 {"parsed":{"origin":"Chennai","destination":null,"max_fare_inr":null,"bus_type":null},"total":4,"trips":[{"id":7,"origin":"Chennai","destination":"Bengaluru","operator":"
PASS C3 anything leaving Chenn {'origin': 'Chennai', 'destination': None, 'max_fare_inr': None, 'bus_type': None}
    POST /ai/search [no token] -> 200 {"parsed":{"origin":null,"destination":"Bengaluru","max_fare_inr":600,"bus_type":null},"total":3,"trips":[{"id":8,"origin":"Chennai","destination":"Bengaluru","operator":
PASS C3 cheap bus to Bengaluru {'origin': None, 'destination': 'Bengaluru', 'max_fare_inr': 600, 'bus_type': None}
    POST /ai/search [no token] -> 502 {"detail":"Could not understand the request: model returned an empty reply"}
    POST /ai/search [no token] -> 502 {"detail":"Could not understand the request: model returned an empty reply"}
PASS C3 502 
    POST /ai/search [no token] -> 422 {"detail":[{"type":"missing","loc":["body","query"],"msg":"Field required","input":{}}]}
PASS C3 422 
    GET /advisories/search [no token] -> 200 [{"id":1,"title":"Cancellation and refund policy","score":0.4042},{"id":3,"title":"Boarding time","score":0.3397},{"id":8,"title":"Delayed departure","score":0.2981}]
PASS C4 refund for cancellin [(1, 0.4042), (3, 0.3397), (8, 0.2981)]
    GET /advisories/search [no token] -> 200 [{"id":2,"title":"Luggage allowance","score":0.6236},{"id":6,"title":"Rest stops","score":0.2722},{"id":3,"title":"Boarding time","score":0.2265}]
PASS C4 luggage kg allowance [(2, 0.6236), (6, 0.2722), (3, 0.2265)]
    GET /advisories/search [no token] -> 200 [{"id":5,"title":"Seat hold timer","score":0.6025},{"id":7,"title":"Child fares","score":0.2683},{"id":3,"title":"Boarding time","score":0.2631}]
PASS C4 pay seat hold within [(5, 0.6025), (7, 0.2683), (3, 0.2631)]
    GET /advisories/search [no token] -> 200 [{"id":7,"title":"Child fares","score":0.4243},{"id":3,"title":"Boarding time","score":0.2774},{"id":8,"title":"Delayed departure","score":0.1826}]
PASS C4 child ticket [(7, 0.4243), (3, 0.2774), (8, 0.1826)]
    GET /advisories/search?q=ab [no token] -> 422 {"detail":[{"type":"string_too_short","loc":["query","q"],"msg":"String should have at least 3 characters","input":"ab","ctx":{"min_length":3}}]}
    GET /advisories/search?q=abc&top_k=9 [no token] -> 422 {"detail":[{"type":"less_than_equal","loc":["query","top_k"],"msg":"Input should be less than or equal to 8","input":"9","ctx":{"le":8}}]}
PASS C4 422 

ALL CHECKS PASSED
```

### CORS preflight (real server, `curl`)

```
$ curl -i -X OPTIONS http://127.0.0.1:8000/bookings -H "Origin: http://localhost:5500" -H "Access-Control-Request-Method: POST"
HTTP/1.1 200 OK
access-control-allow-methods: DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT, QUERY
access-control-allow-origin: http://localhost:5500

$ curl -i -X OPTIONS http://127.0.0.1:8000/bookings -H "Origin: http://evil.test" -H "Access-Control-Request-Method: POST"
HTTP/1.1 400 Bad Request
(no access-control-allow-origin header in this response)
```

### Frontend checkpoints F1-F10

Run in a web browser against a freshly loaded database, with the API on port 8000 and web/ served on port 5500 at localhost:5500. The observed results match the expected results for every step.
```
PASS F1 10 cards, "40 trips found"
PASS F2 4 cards, "4 trips found", GET http://127.0.0.1:8000/trips?origin=Pune&destination=Goa
PASS F3 requests sent: 0
PASS F4 "12 trips found", 10 cards
PASS F5 
PASS F6 
PASS F7 "Wrong email or password"
PASS F8 "Logged in as diya@mail.test"
PASS F9-pre Pune to GoaHighway Kings - Non-AC Seater2026-12-01 18:00:00INR 62041 seats leftBook 1 seat
PASS F9 "Seat held: booking #111, INR 620"
PASS F10 Pune to GoaHighway Kings - Non-AC Seater2026-12-01 18:00:00INR 62040 seats leftBook 1 seat

ALL FRONTEND CHECKS PASSED
```