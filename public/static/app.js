"use strict";
const $ = id => document.getElementById(id);
const groups = [
  ["Workspace", [["overview", "Overview", "◈"]]],
  ["Flight operations", [["Flight", "Flights", "✈"], ["Booking", "Bookings", "▤"],
    ["Ticket", "Tickets", "▱"], ["Payment", "Payments", "◉"]]],
  ["Network", [["Airline", "Airlines", "◇"], ["Airport", "Airports", "⌖"], ["Aircraft", "Aircraft", "↗"]]],
  ["People", [["Passenger", "Passengers", "◎"], ["Employee", "Employees", "◌"]]]
];
const names = Object.fromEntries(groups.flatMap(([, items]) => items.map(([key, label]) => [key, label])));
const references = {
  AirlineID: "Airline", AircraftID: "Aircraft", DepartureAirportID: "Airport",
  ArrivalAirportID: "Airport", PassengerID: "Passenger", FlightID: "Flight", BookingID: "Booking"
};
const choices = {
  CabinClass: ["Economy", "Business"],
  FlightStatus: ["Scheduled", "Delayed", "Departed", "Arrived", "Cancelled"],
  BookingStatus: ["Pending", "Confirmed", "Cancelled"],
  PaymentStatus: ["Pending", "Paid", "Refunded"],
  PaymentMethod: ["Cash", "Card", "Bank Transfer"]
};
const labels = {
  FlightID: "Flight ID", AirlineID: "Airline ID", AirportID: "Airport ID", AircraftID: "Aircraft ID",
  DepartureAirportID: "Departure airport", ArrivalAirportID: "Arrival airport", PassengerID: "Passenger ID",
  EmployeeID: "Employee ID", BookingID: "Booking ID", PaymentID: "Payment ID", TicketID: "Ticket ID",
  PassportNo: "Passport number"
};
const label = field => labels[field] ?? field.replace(/([a-z])([A-Z])/g, "$1 $2");
const pageSize = 10;
const dateFormat = new Intl.DateTimeFormat("en", { day: "numeric", month: "short", year: "numeric" });
const timeFormat = new Intl.DateTimeFormat("en", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
let schema, viewVersion = 0, page = 0, visibleRows = [];
let activeEdit, activeDelete, noticeTimer, isOperator = false, currentAccount = null;
const publicTables = new Set(["Airline", "Airport", "Aircraft", "Flight"]);
const history = [];
const weekday = new Intl.DateTimeFormat("en", { weekday: "short", day: "numeric" });

function weatherCard(weather, parent) {
  const card = node("section", null, parent, "weather-card");
  node("h3", weather.location, card, "weather-place");
  node("p", weather.local_time.replace("T", " ") + " · " + weather.timezone, card, "weather-time");
  const current = node("p", null, card, "weather-now");
  node("strong", weatherValue(weather.temperature, "°C"), current);
  node("span", weather.condition, current);
  const metrics = node("div", null, card, "weather-metrics");
  for (const [label, value, unit] of [
    ["Feels like", weather.feels_like, "°C"], ["Humidity", weather.humidity, "%"], ["Wind", weather.wind, " km/h"]
  ]) {
    const metric = node("p", label, metrics, "weather-metric");
    node("strong", weatherValue(value, unit), metric);
  }
  const forecast = node("div", null, card, "weather-days");
  for (const day of weather.days) {
    const item = node("div", null, forecast, "weather-day");
    node("strong", weekday.format(new Date(day.date + "T00:00:00")), item);
    node("p", day.condition, item);
    node("p", weatherValue(day.low, "°") + " / " + weatherValue(day.high, "°"), item);
    node("p", "Precip. " + weatherValue(day.precipitation, "%"), item);
  }
  const source = node("p", "Forecast data by ", card, "weather-source");
  node("a", "Open-Meteo", source).href = "https://open-meteo.com/";
}

function weatherValue(value, unit) {
  return Number.isFinite(value) ? Math.round(value) + unit : "—";
}

$("weather-form").onsubmit = async event => {
  event.preventDefault();
  const city = $("weather-city").value.trim();
  if (!city || $("weather-submit").disabled) return;
  $("weather-submit").disabled = true;
  statusMessage($("weather-results"), "Loading forecast…");
  try {
    const { weather } = await api("/api/weather?city=" + encodeURIComponent(city));
    $("weather-results").replaceChildren();
    weatherCard(weather, $("weather-results"));
  } catch (error) {
    statusMessage($("weather-results"), error.message);
  } finally {
    $("weather-submit").disabled = false;
  }
};

function node(tag, text, parent, className) {
  const item = document.createElement(tag);
  if (text != null) item.textContent = text;
  if (className) item.className = className;
  parent?.append(item);
  return item;
}

async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(path, { method, headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error("Connection interrupted. Please try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
  return data;
}

function statusMessage(container, message, retry) {
  container.replaceChildren();
  const info = node("div", message, container, "empty");
  if (retry) node("button", "Try again", info, "quiet").onclick = retry;
}

function errorMessage(id, message = "") {
  $(id).textContent = message;
  $(id).hidden = !message;
}

function table(container, headings) {
  container.replaceChildren();
  const grid = node("table", null, container);
  const head = node("tr", null, node("thead", null, grid));
  headings.forEach(heading => { node("th", heading, head).scope = "col"; });
  return node("tbody", null, grid);
}

function dateText(value, withTime = true) {
  const date = new Date(value.replace(" ", "T") + (value.length === 10 ? "T00:00:00" : ""));
  if (Number.isNaN(date.getTime())) return value;
  return withTime ? dateFormat.format(date) + " · " + timeFormat.format(date) : dateFormat.format(date);
}

function statusCell(cell, value) {
  const badge = node("span", value, cell, "status");
  badge.dataset.value = value.toLowerCase();
}

function showStats(counts = []) {
  $("stats").replaceChildren();
  [["Flights", "✈"], ["Active bookings", "▤"], ["Airports", "⌖"], ["Airlines", "◇"]]
    .forEach(([title, icon], index) => {
      const card = node("article", null, $("stats"), "stat");
      node("span", icon, card, "stat-icon").setAttribute("aria-hidden", "true");
      const content = node("div", null, card);
      node("strong", counts[index] == null ? "—" : Number(counts[index]).toLocaleString(), content);
      node("span", title, content);
    });
}

async function loadOverview(version) {
  showStats();
  statusMessage($("schedule"), "Loading flight schedule…");
  try {
    const { counts, flights } = await api("/api/overview");
    if (version !== viewVersion) return;
    showStats(counts);
    if (!flights.length) return statusMessage($("schedule"), "No flights have been added yet.");
    const body = table($("schedule"), ["Flight", "Airline", "Route", "Departure", "Arrival", "Status", "Notice"]);
    for (const [id, airline, from, to, departure, arrival, status, note] of flights) {
      const row = node("tr", null, body);
      node("td", "#" + id, row, "id");
      node("td", airline, row);
      node("td", from + " → " + to, row);
      node("td", dateText(departure), row);
      node("td", dateText(arrival), row);
      statusCell(node("td", null, row), status);
      node("td", note || "—", row);
    }
  } catch (error) {
    if (version === viewVersion) statusMessage($("schedule"), error.message, render);
  }
}

function describeReference(type, row, network, flightRows) {
  const airline = network.airlines.find(a => String(a.id) === row[1]);
  if (type === "Aircraft") return (airline ? airline.name + " · " : "") + row[2] + " · #" + row[0];
  if (type === "Flight" || type === "Booking") {
    const id = type === "Flight" ? row[0] : row[2];
    const f = flightRows.find(f => String(f.id) === id);
    const info = f ? f.airline + " · " + f.origin + " → " + f.destination + " · " + dateText(f.departure) : "Flight #" + id;
    return type === "Flight" ? "#" + id + " · " + info : "Booking #" + row[0] + " · " + info + " · " + row[4];
  }
  return row[1] + " · #" + row[0];
}

function cellText(field, value, links) {
  if (value == null) return "—";
  if (field.endsWith("Time")) return dateText(value);
  if (field.endsWith("Date")) return dateText(value, false);
  return links[field]?.get(value) || value;
}

function renderRows(context) {
  const { type, columns, rows, links, editable } = context;
  const query = $("search").value.trim().toLowerCase();
  visibleRows = rows.filter(row => row.some((value, index) =>
    cellText(columns[index], value, links).toLowerCase().includes(query)));
  $("record-count").textContent = visibleRows.length + (visibleRows.length === 1 ? " record" : " records");
  const pages = Math.ceil(visibleRows.length / pageSize);
  page = Math.max(0, Math.min(page, pages - 1));
  $("pagination").hidden = pages <= 1;
  $("page").textContent = (page + 1) + " / " + pages;
  $("previous").disabled = page === 0;
  $("next").disabled = page + 1 >= pages;
  if (!visibleRows.length) return statusMessage($("grid"), query ? "No records match your search." : "No records yet.");
  const body = table($("grid"), [...columns.map(label), ...(editable ? ["Actions"] : [])]);
  for (const row of visibleRows.slice(page * pageSize, (page + 1) * pageSize)) {
    const line = node("tr", null, body);
    row.forEach((value, index) => {
      const field = columns[index];
      const td = node("td", null, line, index === 0 ? "id" : "");
      if (field.endsWith("Status") && value) statusCell(td, value);
      else td.textContent = cellText(field, value, links);
    });
    if (!editable) continue;
    const actions = node("div", null, node("td", null, line), "row-actions");
    const edit = node("button", "Edit", actions, "quiet");
    edit.setAttribute("aria-label", "Edit " + type + " " + row[0]);
    edit.onclick = () => openEditor(context, row);
    const remove = node("button", "Delete", actions, "quiet");
    remove.setAttribute("aria-label", "Delete " + type + " " + row[0]);
    remove.onclick = () => openDelete(type, row[0]);
    if (type === "Airline") {
      const schedule = node("a", "Schedule flight", actions, "quiet");
      schedule.href = "/admin?airline=" + encodeURIComponent(row[0]) + "#publish";
    }
  }
}

async function loadRecords(type, version) {
  let columns = schema[type];
  $("add").disabled = true;
  $("search").disabled = true;
  $("record-count").textContent = "";
  $("pagination").hidden = true;
  statusMessage($("grid"), "Loading records…");
  try {
    const summary = !isOperator && !publicTables.has(type);
    let rows;
    if (summary) {
      const result = await api("/api/summary/" + type);
      columns = result.columns;
      rows = result.rows;
    } else {
      rows = await api("/api/" + type);
    }
    const fields = (summary ? columns : columns.slice(1)).filter(field => references[field]);
    const related = [...new Set(fields.map(field => references[field]))];
    const [lists, network, flightRows] = await Promise.all([
      Promise.all(related.map(key => api("/api/" + key))),
      related.includes("Aircraft") ? api("/api/portal/network") : Promise.resolve({airlines: []}),
      related.some(key => key === "Flight" || key === "Booking") ? api("/api/portal/flights") : Promise.resolve([])
    ]);
    if (version !== viewVersion) return;
    const links = Object.fromEntries(fields.map(field => {
      const target = references[field];
      const options = lists[related.indexOf(target)].map(row => [row[0], describeReference(target, row, network, flightRows)]);
      return [field, new Map(options)];
    }));
    const airportRows = lists[related.indexOf("Airport")] || [];
    const airportCities = new Map(airportRows.map(row => [row[0], row[2] + ", " + row[3]]));
    const context = { type, columns, rows, links, editable: isOperator, airportCities, flightRows, relatedRows: Object.fromEntries(related.map((name, i) => [name, lists[i]])) };
    $("add").onclick = () => openEditor(context);
    $("add").disabled = !isOperator;
    $("search").disabled = false;
    $("search").oninput = () => { page = 0; renderRows(context); };
    $("previous").onclick = () => { page--; renderRows(context); };
    $("next").onclick = () => { page++; renderRows(context); };
    renderRows(context);
  } catch (error) {
    if (version === viewVersion) statusMessage($("grid"), error.message, render);
  }
}

async function render(reset = false) {
  const version = ++viewVersion;
  const type = location.hash.slice(1);

  const showRecords = type !== "overview" && Object.hasOwn(names, type);
  const section = showRecords ? type : "overview";
  for (const link of $("nav").querySelectorAll("a")) {
    if (link.hash === "#" + section) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  $("breadcrumb").textContent = names[section];
  $("title").textContent = showRecords ? names[type] : "Operations overview";
  $("description").textContent = showRecords ? "Search and manage " + names[type].toLowerCase() + " in your network." :
    "Monitor your network and manage daily airline operations.";
  $("overview").hidden = showRecords;
  $("records").hidden = !showRecords;
  $("add").hidden = true;
  $("record-access").hidden = true;
  if (reset) { $("search").value = ""; page = 0; }
  if (!showRecords) {
    api("/api/access").then(access => {
      if (version === viewVersion) updateOperatorLabel(access);
    }).catch(() => {});
    return loadOverview(version);
  }
  $("search").disabled = true;
  $("record-count").textContent = "";
  $("pagination").hidden = true;
  statusMessage($("grid"), "Loading records…");
  try {
    const access = await api("/api/access");
    if (version !== viewVersion) return;
    updateOperatorLabel(access);
  } catch (error) {
    if (version === viewVersion) statusMessage($("grid"), error.message, render);
    return;
  }
  $("add").hidden = !isOperator;
  $("record-access").hidden = isOperator;
  $("record-access").textContent = publicTables.has(type) ?
    "Live network records. Admin sign-in enables editing." :
    "Live summary from Neon. Admin sign-in enables individual records and editing.";
  $("description").textContent = isOperator ? "Search and manage " + names[type].toLowerCase() + " in your network." :
    "Browse " + names[type].toLowerCase() + " in your network.";
  $("add").textContent = "+ Add " + type.toLowerCase();
  if (!schema) {
    $("add").disabled = $("search").disabled = true;
    statusMessage($("grid"), "Loading record fields…");
    try {
      schema = Object.fromEntries(await api("/api/schema"));
    } catch (error) {
      if (version === viewVersion) statusMessage($("grid"), error.message, render);
      return;
    }
  }
  if (version === viewVersion) return loadRecords(type, version);
}

function updateOperatorLabel(access) {
  isOperator = access.operator;
  currentAccount = access.account;
  $("operator-link").hidden = Boolean(currentAccount);
  $("logout").hidden = !currentAccount;
  $("admin-link").hidden = !isOperator;
  $("account-name").hidden = !currentAccount;
  $("account-name").textContent = currentAccount?.name || currentAccount?.email || "";
  if (isOperator && new URLSearchParams(location.search).get("admin") === "1") {
    window.history.replaceState({}, "", "/dashboard" + location.hash);
    openAdminPanel();
  }
}

function openEditor({type, columns, links, airportCities, flightRows, relatedRows, rows}, row) {
  activeEdit = { type, id: row?.[0] };
  $("editor-title").textContent = (row ? "Edit " : "Add ") + type.toLowerCase();
  $("fields").replaceChildren();
  errorMessage("form-error");
  $("save").disabled = false;
  for (const [index, field] of columns.slice(1).entries()) {
    const current = row?.[index + 1] ?? "";
    const caption = node("label", references[field] && !field.includes("Airport") ? references[field] : label(field), $("fields"));
    const isSeat = type === "Ticket" && field === "SeatNumber";
    let options = isSeat ? [] : links[field] ?? choices[field]?.map(value => [value, value]);
    if (!row && field === "BookingID" && (type === "Ticket" || type === "Payment")) {
      const alreadyLinked = new Set(rows.map(record => record[1]));
      const eligible = new Set(relatedRows.Booking.filter(b =>
        !alreadyLinked.has(b[0]) && (type === "Ticket" ? b[4] === "Confirmed" : b[4] !== "Cancelled")
      ).map(b => b[0]));
      options = [...options].filter(([id]) => eligible.has(id));
    }
    if (!row && type === "Booking" && field === "FlightID") {
      const available = new Set(flightRows.filter(f => f.bookable &&
        (f.economyCapacity>f.economyReserved || f.businessCapacity>f.businessReserved)
      ).map(f => String(f.id)));
      options = [...options].filter(([id]) => available.has(id));
    }
    const input = node(options ? "select" : "input", null, caption);
    input.name = field;
    input.required = !["BookingDate", "IssueDate", "StatusNote", "RequestedSeat", "FareAmount"].includes(field);
    if (options) {
      node("option", "Select " + caption.firstChild.textContent.toLowerCase(), input).value = "";
      for (const [value, label] of options) node("option", label, input).value = value;
      if (choices[field] && (field.endsWith("Status") || field === "CabinClass") && !row) input.value = choices[field][0];
      else input.value = current;
      if (links[field]?.size === 0) {
        const help = node("small", "Add a " + references[field].toLowerCase() + " record first. ", caption);
        node("a", "Open " + references[field], help).href = "/dashboard#" + references[field];
      }
      continue;
    }
    input.type = field.endsWith("Time") ? "datetime-local" : field.endsWith("Date") ? "date" :
      field === "Email" ? "email" : field === "Phone" ? "tel" :
      ["Capacity", "BusinessCapacity", "EconomyFare", "BusinessFare", "FareAmount", "Amount", "Salary"].includes(field) ? "number" : "text";
    if (input.type === "number") {
      input.step = ["Capacity", "BusinessCapacity"].includes(field) ? "1" : "0.01";
      input.min = field === "BusinessCapacity" ? "0" : input.step;
    }
    if (input.type === "datetime-local") input.step = "1";
    if (field === "StatusNote") { input.maxLength = 180; input.placeholder = "E.g. delayed due to heavy rain"; }
    input.value = input.type === "datetime-local" ? current.replace(" ", "T") : current;
    if (!row && field === "BusinessCapacity") input.value = "0";
    if (!row && field === "EconomyFare") input.value = "18000";
    if (!row && field === "BusinessFare") input.value = "32000";
  }
  if (type === "Booking" && !row) {
    const form = $("record-form");
    const setFare = () => {
      const flight = flightRows.find(f => String(f.id) === form.elements.FlightID.value);
      if (flight) form.elements.FareAmount.value = form.elements.CabinClass.value === "Business" ? flight.businessFare : flight.economyFare;
    };
    form.elements.FlightID.onchange = setFare;
    form.elements.CabinClass.onchange = setFare;
  }
  if (type === "Payment" && !row) {
    const form = $("record-form");
    form.elements.BookingID.onchange = () => {
      const reservation = relatedRows.Booking.find(b => b[0] === form.elements.BookingID.value);
      if (reservation?.[7]) form.elements.Amount.value = reservation[7];
      else if (reservation) {
        const flight = flightRows.find(f => String(f.id) === reservation[2]);
        if (flight) form.elements.Amount.value = reservation[5] === "Business" ? flight.businessFare : flight.economyFare;
      }
    };
  }
  if (type === "Flight") {
    const weatherPanel = node("div", null, $("fields"), "guest-wide");
    const weatherButton = node("button", "Check route weather", weatherPanel, "quiet");
    weatherButton.type = "button";
    node("p", "Current modeled city weather. Use the flight status and note to record an operational decision.", weatherPanel, "flight-meta");
    const routeWeather = node("div", null, weatherPanel, "route-weather");
    weatherButton.onclick = async () => {
      const form = $("record-form");
      const destinations = [form.elements.DepartureAirportID.value, form.elements.ArrivalAirportID.value]
        .map(id => airportCities.get(id)).filter(Boolean);
      if (!destinations.length) return statusMessage(routeWeather, "Choose the route airports first.");
      weatherButton.disabled = true;
      statusMessage(routeWeather, "Checking weather…");
      const forecasts = await Promise.allSettled(destinations.map(city => api("/api/weather?city=" + encodeURIComponent(city))));
      routeWeather.replaceChildren();
      forecasts.forEach((forecast, index) => {
        if (forecast.status === "fulfilled") weatherCard(forecast.value.weather, routeWeather);
        else node("p", destinations[index] + ": " + forecast.reason.message, routeWeather, "flight-meta");
      });
      weatherButton.disabled = false;
    };
  }
  $("editor").showModal();
  if (type === "Ticket") {
    const booking = $("record-form").elements.BookingID;
    const seat = $("record-form").elements.SeatNumber;
    const initialSeat = row?.[columns.indexOf("SeatNumber")] ?? "";
    let seatRequest = 0;
    const loadSeats = async selected => {
      const version = ++seatRequest;
      seat.replaceChildren();
      node("option", "Choose a confirmed booking first", seat).value = "";
      seat.disabled = true;
      $("save").disabled = true;
      errorMessage("form-error");
      if (!booking.value) return;
      try {
        const result = await api("/api/seat-map/" + booking.value);
        if (version !== seatRequest) return;
        seat.replaceChildren();
        node("option", "Choose an available seat", seat).value = "";
        for (const option of result.seats) {
          const entry = node("option", option.seat + (option.available ? "" : " · Unavailable"), seat);
          entry.value = option.seat;
          entry.disabled = !option.available;
        }
        seat.value = selected;
        seat.disabled = false;
        $("save").disabled = false;
      } catch (error) {
        if (version === seatRequest) errorMessage("form-error", error.message);
      }
    };
    booking.onchange = () => loadSeats("");
    loadSeats(initialSeat);
  }
}

function openDelete(type, id) {
  activeDelete = { type, id };
  $("delete-description").textContent = "Delete " + type.toLowerCase() + " #" + id + "?";
  errorMessage("delete-error");
  $("delete-dialog").showModal();
}

async function changeRecord(dialog, button, errorId, action, message) {
  button.disabled = true;
  errorMessage(errorId);
  try {
    await action();
    dialog.close();
    clearTimeout(noticeTimer);
    $("notice").textContent = message;
    noticeTimer = setTimeout(() => { $("notice").textContent = ""; }, 3500);
    await render();
  } catch (error) {
    errorMessage(errorId, error.message);
  } finally {
    button.disabled = false;
  }
}

$("record-form").onsubmit = event => {
  event.preventDefault();
  const { type, id } = activeEdit;
  const body = Object.fromEntries(new FormData(event.currentTarget));
  changeRecord($("editor"), $("save"), "form-error", () =>
    api("/api/" + type + (id ? "/" + id : ""), id ? "PUT" : "POST", body), id ? "Record updated." : "Record added.");
};
$("delete-confirm").onclick = () => {
  const {type, id} = activeDelete;
  changeRecord($("delete-dialog"), $("delete-confirm"), "delete-error", () =>
    api("/api/" + type + "/" + id, "DELETE"), "Record deleted.");
};

function setMenu(open) {
  $("sidebar").classList.toggle("open", open);
  $("menu").setAttribute("aria-expanded", String(open));
}
$("menu").onclick = () => setMenu(!$("sidebar").classList.contains("open"));
window.addEventListener("hashchange", () => { setMenu(false); render(true); $("title").focus(); });
for (const [group, items] of groups) {
  node("div", group, $("nav"), "nav-label");
  for (const [type, title, icon] of items) {
    const link = node("a", null, $("nav"), "nav-link");
    link.href = "#" + type;
    link.addEventListener("click", () => setMenu(false));
    node("span", icon, link, "nav-icon").setAttribute("aria-hidden", "true");
    node("span", title, link);
  }
}
for (const button of document.querySelectorAll("[data-close]")) {
  button.onclick = () => $(button.dataset.close).close();
}
async function openGuestBooking(selectedFlight = "") {
  $("guest-form").reset();
  const passenger = currentAccount?.role === "passenger";
  for (const field of document.querySelectorAll("[data-guest-detail]")) {
    field.hidden = passenger;
    for (const input of field.querySelectorAll("input")) input.disabled = passenger;
  }
  $("signed-booking").hidden = !passenger;
  $("signed-booking").textContent = passenger ? "Booking for " + currentAccount.name + "." : "";
  $("guest-fields").hidden = false;
  $("guest-result").hidden = true;
  $("guest-result").replaceChildren();
  errorMessage("guest-error");
  $("guest-submit").hidden = false;
  $("guest-submit").disabled = true;
  const flight = $("guest-flight");
  flight.replaceChildren();
  node("option", "Loading available flights…", flight).value = "";
  $("guest-booking").showModal();
  try {
    const flights = await api("/api/bookable-flights");
    flight.replaceChildren();
    node("option", flights.length ? "Choose a flight" : "No upcoming flights available", flight).value = "";
    for (const [id, from, to, departure, airline, arrival, status, seats] of flights) {
      node("option", from + " → " + to + " · " + dateText(departure) + " · " + airline + " · " + seats + " seats", flight).value = id;
    }
    if (typeof selectedFlight === "string") flight.value = selectedFlight;
    $("guest-submit").disabled = !flights.length;
  } catch (error) {
    errorMessage("guest-error", error.message);
  }
}

for (const button of document.querySelectorAll("[data-book]")) button.onclick = () => openGuestBooking();

async function searchFlights(event) {
  event.preventDefault();
  const results = $("flight-results");
  const submit = $("flight-search").querySelector("button");
  submit.disabled = true;
  statusMessage(results, "Searching available flights…");
  try {
    const flights = await api("/api/flight-search");
    const from = $("flight-from").value.trim().toLowerCase();
    const to = $("flight-to").value.trim().toLowerCase();
    const date = $("flight-date").value;
    const matches = flights.filter(row => row[1].toLowerCase().includes(from) &&
      row[2].toLowerCase().includes(to) && (!date || row[3].startsWith(date)));
    results.replaceChildren();
    for (const [id, origin, destination, departure, airline, arrival, status, seats, note] of matches) {
      const card = node("article", null, results, "flight-option");
      const info = node("div", null, card);
      node("h3", origin + " → " + destination, info);
      node("p", airline + " · Flight #" + id, info, "flight-meta");
      node("p", dateText(departure) + " → " + dateText(arrival), info, "flight-meta");
      statusCell(info, status);
      node("span", " · " + seats + " seats available", info, "flight-meta");
      if (note) node("p", note, info, "flight-meta");
      const open = ["Scheduled", "Delayed"].includes(status) && Number(seats) > 0;
      const button = node("button", open ? "Book flight" : Number(seats) === 0 ? "Full" : "Unavailable", card, "primary");
      button.disabled = !open;
      button.onclick = () => openGuestBooking(id);
    }
    if (!matches.length) statusMessage(results, "No flights match your search.");
  } catch (error) {
    statusMessage(results, error.message);
  } finally {
    submit.disabled = false;
  }
}
$("flight-search").onsubmit = searchFlights;

let bookingView = 0;
function clearMyBookings() {
  bookingView++;
  $("my-bookings-form").reset();
  $("my-bookings-results").replaceChildren();
  $("find-bookings").disabled = false;
  errorMessage("my-bookings-error");
}
for (const button of document.querySelectorAll("[data-trips]")) {
  button.onclick = () => {
    clearMyBookings();
    $("my-bookings").showModal();
    const signedPassenger = currentAccount?.role === "passenger";
    $("my-bookings-form").hidden = signedPassenger;
    if (signedPassenger) {
      const version = ++bookingView;
      statusMessage($("my-bookings-results"), "Loading your reservations…");
      showMyBookings({}, version).catch(error => {
        if (version === bookingView) statusMessage($("my-bookings-results"), error.message);
      });
    }
  };
}
$("my-bookings").addEventListener("close", clearMyBookings);
async function showMyBookings(credentials, version) {
  const { bookings } = await api("/api/my-bookings", "POST", credentials);
  if (version !== bookingView) return;
  const results = $("my-bookings-results");
  results.replaceChildren();
  if (!bookings.length) return statusMessage(results, "You have no reservations yet.");
  for (const item of bookings) {
    const card = node("article", null, results, "trip-card");
    const heading = node("div", null, card, "trip-card-head");
    node("h3", item.from + " → " + item.to, heading);
    statusCell(heading, item.status);
    node("p", "Booking #" + item.id + " · " + item.airline + " · Flight #" + item.flight, card, "flight-meta");
    const detail = node("div", null, card, "trip-details");
    for (const [name, value] of [
      ["Departure", dateText(item.departure)], ["Arrival", dateText(item.arrival)],
      ["Flight status", item.flightStatus], ["Seat", item.seat ?? "Awaiting ticket"],
      ["Ticket number", item.ticketId ?? "Awaiting issue"], ["Payment amount", item.amount ?? "—"],
      ["Payment status", item.paymentStatus ?? "No payment recorded"], ["Payment method", item.paymentMethod ?? "—"], ["Booked on", dateText(item.date, false)]
    ]) {
      const field = node("div", name, detail);
      node("strong", value, field);
    }
    if (item.statusNote) node("p", item.statusNote, card, "flight-meta");
    if (item.canCancel) {
      const cancel = node("button", "Cancel pending booking", card, "quiet");
      cancel.onclick = async () => {
        if (!confirm("Cancel booking #" + item.id + "?")) return;
        cancel.disabled = true;
        errorMessage("my-bookings-error");
        try {
          await api("/api/my-bookings/" + item.id + "/cancel", "POST", credentials);
          await showMyBookings(credentials, version);
          render();
        } catch (error) {
          if (version === bookingView) errorMessage("my-bookings-error", error.message);
        } finally {
          cancel.disabled = false;
        }
      };
    } else if (item.status !== "Cancelled") {
      node("p", "Contact an operator for changes to this reservation.", card, "flight-meta");
    }
  }
}
$("my-bookings-form").onsubmit = async event => {
  event.preventDefault();
  const version = ++bookingView;
  const credentials = Object.fromEntries(new FormData(event.currentTarget));
  const button = $("find-bookings");
  button.disabled = true;
  errorMessage("my-bookings-error");
  statusMessage($("my-bookings-results"), "Loading your reservations…");
  try {
    await showMyBookings(credentials, version);
  } catch (error) {
    if (version === bookingView) {
      $("my-bookings-results").replaceChildren();
      errorMessage("my-bookings-error", error.message);
    }
  } finally {
    if (version === bookingView) button.disabled = false;
  }
};
$("guest-form").onsubmit = async event => {
  event.preventDefault();
  if ($("guest-submit").disabled) return;
  $("guest-submit").disabled = true;
  const closeButtons = $("guest-booking").querySelectorAll("[data-close]");
  closeButtons.forEach(button => { button.disabled = true; });
  $("guest-booking").oncancel = event => event.preventDefault();
  errorMessage("guest-error");
  try {
    const result = await api("/api/guest-booking", "POST", Object.fromEntries(new FormData(event.currentTarget)));
    $("guest-fields").hidden = $("guest-submit").hidden = true;
    const receipt = $("guest-result");
    receipt.hidden = false;
    node("h3", "Booking #" + result.id + " · " + result.status, receipt);
    node("p", "Your reservation is saved. An operator can confirm it. Use My bookings to track your flight, ticket and payment status.", receipt);
    if (result.accessCode) {
      node("p", "Save this private access code for future bookings. It is displayed once.", receipt);
      node("code", result.accessCode, receipt);
    }
    $("guest-form").reset();
    render();
  } catch (error) {
    errorMessage("guest-error", error.message);
  } finally {
    $("guest-submit").disabled = false;
    closeButtons.forEach(button => { button.disabled = false; });
    $("guest-booking").oncancel = null;
  }
};

$("operator-link").onclick = () => { location.href = "/login" + location.hash; };
$("logout").onclick = async () => {
  try {
    await api("/api/auth/logout", "POST", {});
    location.assign("/login");
  } catch (error) {
    $("notice").textContent = error.message;
  }
};

function adminDate(value) {
  return value ? new Date(value).toISOString().replace("T", " ").slice(0, 16) + " UTC" : "—";
}
async function loadAdminPanel() {
  statusMessage($("admin-accounts"), "Loading accounts…");
  $("admin-events").replaceChildren();
  $("admin-stats").replaceChildren();
  $("admin-financial").replaceChildren();
  try {
    const {counts, accounts, events, financial} = await api("/api/admin");
    for (const [title, value] of [["Passenger accounts", counts[0]], ["Successful sign-ins", counts[1]],
      ["Pending bookings",counts[2]], ["Total accounts", counts[3]]]) {
      const card = node("article", null, $("admin-stats"), "stat");
      const content = node("div", null, card);
      node("strong", value, content);
      node("span", title, content);
    }
    for (const [title,value] of [["Paid revenue",financial[0]], ["Pending payments",financial[1]],
      ["Refunded",financial[2]], ["Tickets issued",financial[3]], ["Delayed flights",financial[4]],
      ["Cancelled flights",financial[5]]]) {
      const card = node("article", null, $("admin-financial"), "stat");
      const content = node("div", null, card);
      node("strong", Number(value).toLocaleString("en", {maximumFractionDigits: 2}), content);
      node("span", title, content);
    }
    const users = table($("admin-accounts"), ["Email", "Name", "Role", "Registered", "Last sign-in"]);
    for (const [email, name, role, created, last] of accounts) {
      const row = node("tr", null, users);
      for (const field of [email, name, role, adminDate(created), adminDate(last)]) node("td", field, row);
    }
    const audit = table($("admin-events"), ["Email", "Result", "Time"]);
    for (const [email, success, date] of events) {
      const row = node("tr", null, audit);
      node("td", email, row);
      statusCell(node("td", null, row), success ? "Successful" : "Failed");
      node("td", adminDate(date), row);
    }
  } catch (error) {
    statusMessage($("admin-accounts"), error.message, loadAdminPanel);
  }
}
function openAdminPanel() {
  $("admin-panel").showModal();
  loadAdminPanel();
}
$("admin-link").onclick = openAdminPanel;
$("admin-refresh").onclick = loadAdminPanel;
for (const link of document.querySelectorAll(".admin-links a")) link.onclick = () => $("admin-panel").close();

for (const button of document.querySelectorAll("[data-chat]")) {
  button.onclick = () => { $("chat").showModal(); $("question").focus(); };
}
for (const button of document.querySelectorAll(".prompts button")) {
  button.onclick = () => { $("question").value = button.textContent; $("question").focus(); };
}
$("chat-form").onsubmit = async event => {
  event.preventDefault();
  const content = $("question").value.trim();
  if (!content || $("send").disabled) return;
  errorMessage("chat-error");
  $("send").disabled = true;
  $("question").readOnly = true;
  for (const button of document.querySelectorAll(".prompts button")) button.disabled = true;
  const user = { role: "user", content };
  const message = node("p", content, $("messages"), "bubble user");
  const loading = node("p", "Assistant is thinking…", $("messages"), "bubble assistant");
  loading.scrollIntoView({ block: "nearest" });
  try {
    const { reply, weather } = await api("/api/chat", "POST", { messages: [...history.slice(-8), user] });
    history.push(user, { role: "assistant", content: reply });
    loading.textContent = reply;
    if (weather) weatherCard(weather, $("messages"));
    $("question").value = "";
    $("messages").scrollTop = $("messages").scrollHeight;
  } catch (error) {
    message.remove();
    loading.remove();
    errorMessage("chat-error", error.message);
  } finally {
    $("send").disabled = false;
    $("question").readOnly = false;
    for (const button of document.querySelectorAll(".prompts button")) button.disabled = false;
    if ($("chat").open) $("question").focus();
  }
};
render(true);
