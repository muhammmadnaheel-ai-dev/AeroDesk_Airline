import hmac
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import psycopg
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
app = Flask(__name__)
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


@app.before_request
def require_operator():
    password = os.getenv("AIRLINE_ADMIN_PASSWORD")
    if not password and request.remote_addr in {"127.0.0.1", "::1"}:
        return
    auth = request.authorization
    if password and auth and auth.username == "operator" and hmac.compare_digest(
        (auth.password or "").encode(), password.encode()
    ):
        return
    return "Operator sign-in required", 401, {"WWW-Authenticate": 'Basic realm="AeroDesk"'}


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

    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return jsonify(error="Chat is unavailable until the OpenRouter API key is configured."), 503

    instructions = (
        "You help staff use AeroDesk, a demo airline operations dashboard. Explain the Overview, "
        "flight schedule, and record management for airlines, airports, aircraft, flights, passengers, "
        "employees, bookings, tickets and payments. Explain common airline terms. You have no database "
        "access and cannot make changes. Never invent live flight details or request personal data. "
        "Use concise plain text and direct users to the relevant screen."
    )
    payload = {
        "model": os.getenv("OPENROUTER_MODEL") or "openrouter/free",
        "messages": [{"role": "system", "content": instructions}, *history],
        "max_tokens": 350,
    }
    upstream = Request("https://openrouter.ai/api/v1/chat/completions", json.dumps(payload).encode(),
                       headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urlopen(upstream, timeout=20) as result:
            reply = json.load(result)["choices"][0]["message"]["content"]
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("Empty reply")
    except (URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
        return jsonify(error="The assistant could not reply. Try again in a moment."), 502
    return jsonify(reply=reply.strip()[:4000])


if __name__ == "__main__":
    app.run(host="127.0.0.1")
