// API layer: the base address and every function that calls fetch.
const API_BASE = "http://127.0.0.1:8000";

function fetchTrips(queryString) {
  const url = API_BASE + "/trips" + (queryString ? "?" + queryString : "");
  return fetch(url).then(function (res) {
    return res.json();
  });
}

// Resolves to { status, body } so callers can look at the status code AND the JSON.
function postJson(path, payload, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }
  return fetch(API_BASE + path, {
    method: "POST",
    headers: headers,
    body: JSON.stringify(payload),
  }).then(function (res) {
    return res.json().then(function (body) {
      return { status: res.status, body: body };
    });
  });
}

function loginRequest(email, password) {
  return postJson("/auth/login", { email: email, password: password });
}

function createBookingRequest(tripId, token) {
  return postJson("/bookings", { trip_id: tripId, seats: 1 }, token);
}