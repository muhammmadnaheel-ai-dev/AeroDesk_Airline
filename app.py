import hmac
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import psycopg
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

from weather import city_from_question, get_forecast

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
app = Flask(__name__, static_folder=HERE / "public" / "static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 24 * 1024

TABLES = {
    "Airline": "AirlineID AirlineName Country",
    "Airport": "AirportID AirportName City Country",
    "Aircraft": "AircraftID AirlineID Model Capacity",
    "Flight": "FlightID AircraftID DepartureAirportID ArrivalAirportID DepartureTime ArrivalTime FlightStatus",
    "Passenger": "PassengerID FullName Email Phone PassportNo",
    "Employee": "EmployeeID FullName Email Phone AirlineID JobTitle Salary",
    "Booking": "BookingID PassengerID FlightID BookingDate BookingStatus",
    "Ticket": "TicketID BookingID SeatNumber IssueDate",
    "Payment": "PaymentID BookingID Amount PaymentMethod PaymentStatus",
}
TABLES = {table: columns.split() for table, columns in TABLES.items()}
SUBTYPES = {"Passenger", "Employee"}
PERSON = {"FullName", "Email", "Phone"}
QUICK_ANSWERS = {
    "where are flight statuses": (
        "Open Flights in the sidebar and look for the Flight Status column. "
        "You can search for a flight or check the overview's Flight schedule for recent and upcoming flights."
    ),
    "how do i add a booking": (
        "Open Bookings in the sidebar and select Add booking. Choose the passenger and flight, "
        "set the booking status, then select Save record. Add the passenger or flight first if it is missing."
    ),
}


def operator_signed_in():
    password = os.getenv("AIRLINE_ADMIN_PASSWORD")
    if not password and not os.getenv("VERCEL") and request.remote_addr in {"127.0.0.1", "::1"}:
        return True
    auth = request.authorization
    return bool(password and auth and auth.username == "operator" and hmac.compare_digest(
        (auth.password or "").encode(), password.encode()
    ))


def operator_required():
    return jsonify(error="Use Operator sign-in to manage records or ask OpenRouter questions."), 403


@app.after_request
def prevent_authenticated_caching(response):
    if request.path.startswith("/api/") or "operator" in request.args:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.errorhandler(psycopg.IntegrityError)
def invalid_record(error):
    return jsonify(error="Check required fields, duplicate values, and related records."), 409


@app.errorhandler(psycopg.DataError)
def invalid_value(error):
    return jsonify(error="One or more values have an invalid type or format."), 400


@app.errorhandler(psycopg.Error)
def database_error(error):
    app.logger.warning("Database request failed (%s)", type(error).__name__)
    return jsonify(error="The database is unavailable. Check its connection and schema."), 503


@app.errorhandler(413)
def payload_too_large(error):
    return jsonify(error="This request is too large."), 413


def connect():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise psycopg.OperationalError("DATABASE_URL is missing")
    return psycopg.connect(url, connect_timeout=8)


def insert(cur, table, data, key):
    if not data:
        return cur.execute(f"INSERT INTO {table} DEFAULT VALUES RETURNING {key}").fetchone()[0]
    columns = ", ".join(data)
    marks = ", ".join(["%s"] * len(data))
    cur.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks}) RETURNING {key}", list(data.values()))
    return cur.fetchone()[0]


def update(cur, table, data, key, rid):
    if data:
        sets = ", ".join(f"{column}=%s" for column in data)
        cur.execute(f"UPDATE {table} SET {sets} WHERE {key}=%s", [*data.values(), rid])


@app.get("/")
def home():
    if request.args.get("operator") == "1" and not operator_signed_in():
        return "Operator sign-in required", 401, {"WWW-Authenticate": 'Basic realm="AeroDesk"'}
    return send_from_directory(HERE, "index.html")


@app.get("/api/schema")
def schema():
    return jsonify(list(TABLES.items()))


@app.get("/api/overview")
def overview():
    with connect() as con, con.cursor() as cur:
        counts = cur.execute("""
            SELECT (SELECT count(*) FROM Flight), (SELECT count(*) FROM Booking
            WHERE BookingStatus <> 'Cancelled'), (SELECT count(*) FROM Airport),
            (SELECT count(*) FROM Airline)
        """).fetchone()
        flights = cur.execute("""
            SELECT f.FlightID, al.AirlineName, d.City, a.City, f.DepartureTime,
                   f.ArrivalTime, f.FlightStatus
            FROM Flight f JOIN Aircraft ac USING (AircraftID)
            JOIN Airline al USING (AirlineID)
            JOIN Airport d ON d.AirportID = f.DepartureAirportID
            JOIN Airport a ON a.AirportID = f.ArrivalAirportID
            ORDER BY (f.DepartureTime >= LOCALTIMESTAMP) DESC,
                CASE WHEN f.DepartureTime >= LOCALTIMESTAMP THEN f.DepartureTime END,
                f.DepartureTime DESC, f.FlightID
            LIMIT 6
        """).fetchall()
    return jsonify(counts=counts, flights=[[str(value) for value in row] for row in flights])


@app.route("/api/<table>", methods=["GET", "POST"])
@app.route("/api/<table>/<int:rid>", methods=["PUT", "DELETE"])
def crud(table, rid=None):
    if not operator_signed_in():
        return operator_required()
    if table not in TABLES:
        return jsonify(error="Unknown table."), 404
    cols = TABLES[table]
    key = cols[0]
    with connect() as con, con.cursor() as cur:
        if request.method == "GET":
            source = table + "View" if table in SUBTYPES else table
            cur.execute(f"SELECT {', '.join(cols)} FROM {source} ORDER BY {key}")
            return jsonify([[None if value is None else str(value) for value in row] for row in cur])

        if rid is not None and not cur.execute(
            f"SELECT {key} FROM {table} WHERE {key}=%s FOR UPDATE", (rid,)
        ).fetchone():
            return jsonify(error="This record no longer exists."), 404

        if request.method == "DELETE":
            cur.execute(f"DELETE FROM {table} WHERE {key}=%s", (rid,))
            if table in SUBTYPES:
                cur.execute("""DELETE FROM Person WHERE PersonID=%s
                    AND PersonID NOT IN (SELECT PassengerID FROM Passenger)
                    AND PersonID NOT IN (SELECT EmployeeID FROM Employee)""", (rid,))
            return jsonify(ok=True)

        body = request.get_json(silent=True)
        if not isinstance(body, dict) or any(
            not isinstance(value, (str, int, float)) or isinstance(value, bool)
            for value in body.values()
        ):
            return jsonify(error="Provide valid form values."), 400
        data = {
            column: value.strip() if isinstance(value, str) else value
            for column, value in body.items() if column in cols[1:]
        }
        data = {column: value for column, value in data.items() if value != ""}
        person = {column: data.pop(column) for column in PERSON & data.keys()} if table in SUBTYPES else {}
        if request.method == "POST":
            if table in SUBTYPES:
                data[key] = insert(cur, "Person", person, "PersonID")
            rid = insert(cur, table, data, key)
        else:
            if person:
                update(cur, "Person", person, "PersonID", rid)
            update(cur, table, data, key, rid)
        return jsonify(ok=True, id=rid)


def lookup_weather(city):
    if not 2 <= len(city) <= 80:
        return {"error": "Enter a city name, such as Peshawar, Pakistan."}, 400
    try:
        forecast = get_forecast(city)
    except (URLError, TimeoutError, ValueError, KeyError, TypeError):
        return {"error": "Weather data is temporarily unavailable. Try again shortly."}, 502
    if not forecast:
        return {"error": "City not found. Try the city and country, such as Peshawar, Pakistan."}, 404
    return {"weather": forecast}, 200


@app.get("/api/weather")
def weather():
    result, code = lookup_weather(request.args.get("city", "").strip())
    return jsonify(result), code


@app.post("/api/chat")
def chat():
    body = request.get_json(silent=True)
    messages = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(messages, list) or not 1 <= len(messages) <= 9 or len(messages) % 2 == 0:
        return jsonify(error="Send a message to start the conversation."), 400
    history = []
    for index, message in enumerate(messages):
        role = "assistant" if index % 2 else "user"
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not 1 <= len(content.strip()) <= (4000 if index % 2 else 1000):
            return jsonify(error="Keep your question under 1,000 characters."), 400
        history.append({"role": role, "content": content.strip()})

    question = " ".join(history[-1]["content"].casefold().split()).rstrip("?! .")
    if question in QUICK_ANSWERS:
        return jsonify(reply=QUICK_ANSWERS[question])

    city = city_from_question(history[-1]["content"])
    if city is None and len(history) >= 3 and city_from_question(history[-3]["content"]) == "":
        candidate = history[-1]["content"].rstrip(" .")
        if all(part.replace("-", "").replace("'", "").isalpha() for part in candidate.replace(",", " ").split()):
            city = candidate
    if city == "":
        return jsonify(reply="Which city? Ask me for weather in Peshawar, Pakistan, for example.")
    if city is not None:
        result, code = lookup_weather(city)
        if code != 200:
            return jsonify(reply=result["error"])
        result["reply"] = "Here is the latest weather and three-day forecast for " + result["weather"]["location"] + "."
        return jsonify(result)

    if not operator_signed_in():
        return operator_required()

    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return jsonify(error="Chat is unavailable until the OpenRouter API key is configured."), 503

    instructions = (
        "You help staff use AeroDesk, a demo airline operations dashboard. Explain the Overview, "
        "flight schedule, and record management for airlines, airports, aircraft, flights, passengers, "
        "employees, bookings, tickets and payments. Explain common airline terms. You have no database "
        "access and cannot make changes. Never invent live flight details or request personal data. "
        "For weather, suggest searching by city in the Weather panel. For live flight status, direct users to their airline or airport. Use concise plain text."
    )
    payload = {
        "model": os.getenv("OPENROUTER_MODEL") or "openrouter/free",
        "messages": [{"role": "system", "content": instructions}, *history],
        "max_tokens": 1200,
    }
    if payload["model"] == "openrouter/free":
        payload["reasoning"] = {"effort": "low"}
    upstream = Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(payload).encode(),
                       headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urlopen(upstream, timeout=20) as result:
            choice = json.load(result)["choices"][0]
            reply = choice["message"]["content"]
        if not reply and choice.get("finish_reason") == "length":
            return jsonify(error="The model ran out of room for a reply. Please try again."), 502
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("Empty reply")
    except (URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
        return jsonify(error="The assistant could not reply. Try again in a moment."), 502
    return jsonify(reply=reply.strip()[:4000])


if __name__ == "__main__":
    app.run(host="127.0.0.1")
