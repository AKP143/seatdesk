// Page logic. Uses the functions from api.js.
const TOKEN_KEY = "seatdesk_token";

const messageEl = document.getElementById("message");
const tripListEl = document.getElementById("trip-list");
const searchForm = document.getElementById("search-form");
const loginForm = document.getElementById("login-form");

function showMessage(text) {
  messageEl.textContent = text;
}

// Reads the three filter inputs. Returns { query, error }.
function readFilters() {
  const origin = document.getElementById("origin").value.trim();
  const destination = document.getElementById("destination").value.trim();
  const maxFare = document.getElementById("max-fare").value.trim();

  let error = null;
  if (maxFare !== "" && !/^[1-9][0-9]*$/.test(maxFare)) {
    error = "Max fare must be a positive whole number";
  }

  const parts = [];
  if (origin !== "") parts.push("origin=" + encodeURIComponent(origin));
  if (destination !== "") parts.push("destination=" + encodeURIComponent(destination));
  if (maxFare !== "" && error === null) parts.push("max_fare=" + encodeURIComponent(maxFare));
  return { query: parts.join("&"), error: error };
}

function buildCard(trip) {
  const card = document.createElement("article");
  card.className = "trip-card";

  const title = document.createElement("h3");
  title.textContent = trip.origin + " to " + trip.destination;
  card.appendChild(title);

  const lines = [
    trip.operator + " - " + trip.bus_type,
    trip.departure_at,
    "INR " + trip.fare_inr,
    trip.seats_left + " seats left",
  ];
  lines.forEach(function (text) {
    const p = document.createElement("p");
    p.textContent = text;
    card.appendChild(p);
  });

  const button = document.createElement("button");
  button.className = "book-btn";
  button.setAttribute("data-trip-id", String(trip.id));
  button.textContent = "Book 1 seat";
  card.appendChild(button);

  return card;
}

function renderTrips(items) {
  tripListEl.textContent = ""; // clears the old cards; all API data is set with textContent
  if (items.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "No trips found";
    tripListEl.appendChild(empty);
    return;
  }
  items.forEach(function (trip) {
    tripListEl.appendChild(buildCard(trip));
  });
}

// announce = true for searches the user started (page load, search submit).
// announce = false for the reload after a booking: it redraws cards but leaves #message alone.
function loadTrips(announce) {
  const filters = readFilters();
  if (announce && filters.error !== null) {
    showMessage(filters.error);
    return Promise.resolve(); // invalid input: send no request
  }
  return fetchTrips(filters.query)
    .then(function (data) {
      renderTrips(data.items);
      if (announce) {
        showMessage(data.total + " trips found");
      }
    })
    .catch(function () {
      showMessage("Could not reach SeatDesk");
    });
}

function detailText(body, fallback) {
  return body && typeof body.detail === "string" ? body.detail : fallback;
}

searchForm.addEventListener("submit", function (event) {
  event.preventDefault();
  loadTrips(true);
});

loginForm.addEventListener("submit", function (event) {
  event.preventDefault();
  const email = document.getElementById("email").value.trim();
  const password = document.getElementById("password").value;
  loginRequest(email, password)
    .then(function (result) {
      if (result.status === 200) {
        localStorage.setItem(TOKEN_KEY, result.body.access_token);
        showMessage("Logged in as " + email);
      } else {
        showMessage(detailText(result.body, "Login failed"));
      }
    })
    .catch(function () {
      showMessage("Could not reach SeatDesk");
    });
});

// ONE click listener for every book button (event delegation).
tripListEl.addEventListener("click", function (event) {
  const target = event.target;
  if (!target.classList.contains("book-btn")) {
    return;
  }
  const tripId = Number(target.getAttribute("data-trip-id"));
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) {
    showMessage("Please log in first");
    return;
  }
  createBookingRequest(tripId, token)
    .then(function (result) {
      if (result.status === 201) {
        const text = "Seat held: booking #" + result.body.id + ", INR " + result.body.amount_inr;
        // Reload first, THEN write the message, so the reload cannot overwrite it.
        return loadTrips(false).then(function () {
          showMessage(text);
        });
      }
      showMessage(detailText(result.body, "Could not create the booking"));
    })
    .catch(function () {
      showMessage("Could not reach SeatDesk");
    });
});

// Page load: first search.
loadTrips(true);