import hashlib
from datetime import datetime, timedelta
import re
import secrets
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import psycopg
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from weather import city_from_question, get_forecast

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
app = Flask(__name__, static_folder=HERE / "public" / "static", static_url_path="/static")
app.config.update(
    MAX_CONTENT_LENGTH=24 * 1024,
    SECRET_KEY=os.getenv("SESSION_SECRET") or (None if os.getenv("VERCEL") else secrets.token_hex(32)),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=bool(os.getenv("VERCEL")),
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
)

TABLES = {
    "Airline": "AirlineID AirlineName Country",
    "Airport": "AirportID AirportName City Country",
    "Aircraft": "AircraftID AirlineID Model Capacity BusinessCapacity",
    "Flight": "FlightID AircraftID DepartureAirportID ArrivalAirportID DepartureTime ArrivalTime FlightStatus StatusNote EconomyFare BusinessFare",
    "Passenger": "PassengerID FullName Email Phone PassportNo",
    "Employee": "EmployeeID FullName Email Phone AirlineID JobTitle Salary",
    "Booking": "BookingID PassengerID FlightID BookingDate BookingStatus CabinClass RequestedSeat FareAmount",
    "Ticket": "TicketID BookingID SeatNumber IssueDate",
    "Payment": "PaymentID BookingID Amount PaymentMethod PaymentStatus",
}
TABLES = {table: columns.split() for table, columns in TABLES.items()}
SUBTYPES = {"Passenger", "Employee"}
PUBLIC_TABLES = {"Airline", "Airport", "Aircraft", "Flight"}
PUBLIC_SUMMARIES = {
    "Booking": (["FlightID", "BookingStatus", "Count"],
                "SELECT FlightID, BookingStatus, count(*) FROM Booking GROUP BY FlightID, BookingStatus ORDER BY FlightID, BookingStatus"),
    "Ticket": (["FlightID", "Count"],
               "SELECT FlightID, count(*) FROM Ticket JOIN Booking USING (BookingID) GROUP BY FlightID ORDER BY FlightID"),
    "Payment": (["PaymentStatus", "Count"],
                "SELECT PaymentStatus, count(*) FROM Payment GROUP BY PaymentStatus ORDER BY PaymentStatus"),
    "Passenger": (["PassengerCount"],
                  "SELECT count(*) FROM Passenger"),
    "Employee": (["AirlineID", "JobTitle", "Count"],
                 "SELECT AirlineID, JobTitle, count(*) FROM Employee GROUP BY AirlineID, JobTitle ORDER BY AirlineID, JobTitle"),
}
PERSON = {"FullName", "Email", "Phone"}
QUICK_ANSWERS = {
    "where are flight statuses": (
        "Open Flights in the sidebar and look for the Flight Status column. "
        "You can search for a flight or check the overview's Flight schedule for recent and upcoming flights."
    ),
    "how do i add a booking": (
        "Select Book a flight, choose a flight and enter your passenger details. "
        "Submit the request and keep the access code if you receive one. Operators can manage all bookings from Bookings."
    ),
}


def signed_in_account():
    if not session.get("account"):
        return None
    with connect() as con, con.cursor() as cur:
        row = cur.execute("""
            SELECT a.AccountID, a.Email, a.Role, a.PassengerID, p.FullName, a.EmployeeID
            FROM Account a LEFT JOIN Person p ON p.PersonID=COALESCE(a.PassengerID,a.EmployeeID)
            WHERE a.AccountID=%s
        """, (session["account"],)).fetchone()
    if not row:
        session.clear()
        return None
    return dict(zip(("id", "email", "role", "passengerId", "name", "employeeId"), row))


def operator_signed_in():
    account = signed_in_account()
    return bool(account and account["role"] == "admin")


def operator_required():
    return jsonify(error="Admin sign-in is required to perform this action."), 403


def valid_email(email):
    return isinstance(email, str) and len(email) <= 100 and bool(
        re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
    )


def start_session(account_id):
    session.clear()
    session["account"] = account_id
    session.permanent = True


@app.before_request
def reject_cross_site_changes():
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("Sec-Fetch-Site") == "cross-site":
        return jsonify(error="Request origin is not allowed."), 403


@app.after_request
def prevent_authenticated_caching(response):
    if request.path.startswith("/api/") or request.path in {"/", "/dashboard", "/login", "/register", "/passenger", "/admin", "/employee", "/flights"}:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.errorhandler(psycopg.errors.RaiseException)
def operational_conflict(error):
    return jsonify(error=error.diag.message_primary or "Cannot complete this operation."), 409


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
    account = signed_in_account()
    return redirect("/" + account["role"] if account else "/login")


@app.get("/dashboard")
def dashboard():
    account = signed_in_account()
    if not account:
        return redirect("/flights")
    if account["role"] != "admin":
        return redirect("/" + account["role"])
    return send_from_directory(HERE, "index.html")


@app.get("/flights")
def public_flights():
    account = signed_in_account()
    if account:
        return redirect("/" + account["role"])
    return send_from_directory(HERE, "portal.html")


@app.get("/favicon.ico")
def favicon():
    return send_from_directory(HERE / "public", "favicon.ico", mimetype="image/x-icon")


@app.post("/api/auth/register")
def register():
    if not app.secret_key:
        return jsonify(error="Sign-in is temporarily unavailable."), 503
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Enter valid registration details."), 400
    values = {}
    for field, size in (("email", 100), ("name", 100), ("phone", 20), ("passport", 20), ("accessCode", 80)):
        value = body.get(field, "")
        if not isinstance(value, str) or len(value.strip()) > size:
            return jsonify(error="Check your registration details."), 400
        values[field] = value.strip()
    email = values["email"].lower()
    password = body.get("password")
    if not valid_email(email) or not isinstance(password, str) or not 8 <= len(password) <= 128:
        return jsonify(error="Enter a valid email and a password of 8 to 128 characters."), 400
    code = values["accessCode"]
    if not code and not all(values[field] for field in ("name", "phone", "passport")):
        return jsonify(error="Enter your name, phone, and demo passport number."), 400
    with connect() as con, con.cursor() as cur:
        if cur.execute("SELECT 1 FROM Account WHERE Email=%s", (email,)).fetchone():
            return jsonify(error="Registration could not be completed. Sign in if you already have an account."), 409
        if code:
            passenger_id = guest_passenger_id(cur, email, code)
            if not passenger_id:
                return jsonify(error="Could not verify your previous guest access code."), 403
        else:
            if cur.execute("SELECT 1 FROM Person WHERE lower(Email)=%s", (email,)).fetchone():
                return jsonify(error="An existing passenger needs their previous access code or admin assistance."), 409
            passenger_id = insert(cur, "Person", {"FullName": values["name"], "Email": email,
                                                   "Phone": values["phone"]}, "PersonID")
            insert(cur, "Passenger", {"PassengerID": passenger_id, "PassportNo": values["passport"]}, "PassengerID")
        account_id = insert(cur, "Account", {"Email": email, "PasswordHash": generate_password_hash(password),
                                               "Role": "passenger", "PassengerID": passenger_id}, "AccountID")
        if code:
            cur.execute("DELETE FROM PassengerAccess WHERE PassengerID=%s", (passenger_id,))
        cur.execute("INSERT INTO SignInEvent (AccountID, Email, Successful) VALUES (%s, %s, TRUE)",
                    (account_id, email))
    start_session(account_id)
    return jsonify(ok=True), 201


@app.post("/api/auth/login")
def login():
    if not app.secret_key:
        return jsonify(error="Sign-in is temporarily unavailable."), 503
    body = request.get_json(silent=True)
    email = body.get("email") if isinstance(body, dict) else None
    password = body.get("password") if isinstance(body, dict) else None
    if not isinstance(email, str) or not valid_email(email.strip()) or not isinstance(password, str) or not 1 <= len(password) <= 128:
        return jsonify(error="Enter a valid email and password."), 400
    email = email.strip().lower()
    with connect() as con, con.cursor() as cur:
        record = cur.execute("SELECT AccountID, PasswordHash FROM Account WHERE Email=%s FOR UPDATE", (email,)).fetchone()
        failures = cur.execute("""
            SELECT count(*) FROM SignInEvent WHERE Email=%s AND NOT Successful
              AND OccurredAt > CURRENT_TIMESTAMP - INTERVAL '15 minutes'
              AND OccurredAt > COALESCE((SELECT max(OccurredAt) FROM SignInEvent
                          WHERE Email=%s AND Successful), '-infinity'::timestamptz)
        """, (email, email)).fetchone()[0]
        if failures >= 8:
            return jsonify(error="Too many attempts. Try again in 15 minutes."), 429
        successful = bool(record and check_password_hash(record[1], password))
        cur.execute("INSERT INTO SignInEvent (AccountID, Email, Successful) VALUES (%s, %s, %s)",
                    (record[0] if record else None, email, successful))
        if not successful:
            return jsonify(error="Email or password is incorrect."), 401
    start_session(record[0])
    return jsonify(ok=True)


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@app.get("/api/admin")
def admin_panel():
    if not operator_signed_in():
        return operator_required()
    with connect() as con, con.cursor() as cur:
        counts = cur.execute("""
            SELECT (SELECT count(*) FROM Account WHERE Role='passenger'),
                   (SELECT count(*) FROM SignInEvent WHERE Successful),
                   (SELECT count(*) FROM Booking WHERE BookingStatus='Pending'),
                   (SELECT count(*) FROM Account)
        """).fetchone()
        accounts = cur.execute("""
            SELECT a.Email, COALESCE(p.FullName, 'Administrator'), a.Role, a.CreatedAt,
                   max(e.OccurredAt) FILTER (WHERE e.Successful)
            FROM Account a LEFT JOIN Person p ON p.PersonID=COALESCE(a.PassengerID,a.EmployeeID)
            LEFT JOIN SignInEvent e ON e.AccountID=a.AccountID
            GROUP BY a.AccountID,p.FullName ORDER BY a.AccountID DESC LIMIT 100
        """).fetchall()
        events = cur.execute("""
            SELECT Email, Successful, OccurredAt FROM SignInEvent ORDER BY EventID DESC LIMIT 100
        """).fetchall()
        financial = cur.execute("""
            SELECT COALESCE(sum(Amount) FILTER (WHERE PaymentStatus='Paid'),0),
                   COALESCE(sum(Amount) FILTER (WHERE PaymentStatus='Pending'),0),
                   COALESCE(sum(Amount) FILTER (WHERE PaymentStatus='Refunded'),0),
                   (SELECT count(*) FROM Ticket),
                   (SELECT count(*) FROM Flight WHERE FlightStatus='Delayed'),
                   (SELECT count(*) FROM Flight WHERE FlightStatus='Cancelled')
            FROM Payment
        """).fetchone()
    return jsonify(counts=counts, accounts=accounts, events=events, financial=financial)


@app.get("/passenger")
@app.get("/admin")
@app.get("/employee")
def role_portal():
    account = signed_in_account()
    if not account:
        return redirect("/login")
    if request.path != "/" + account["role"]:
        return redirect("/" + account["role"])
    return send_from_directory(HERE, "portal.html")


@app.get("/api/portal/flights")
def portal_flights():
    account = signed_in_account()
    role = account["role"] if account else "guest"
    employee_id = account["employeeId"] if account else None
    with connect() as con, con.cursor() as cur:
        cur.execute("""
            SELECT f.FlightID, al.AirlineName, d.City, a.City, f.DepartureTime, f.ArrivalTime,
                   f.FlightStatus, f.StatusNote, ac.Capacity-ac.BusinessCapacity, ac.BusinessCapacity,
                   f.EconomyFare, f.BusinessFare,
                   count(b.BookingID) FILTER (WHERE b.CabinClass='Economy'),
                   count(b.BookingID) FILTER (WHERE b.CabinClass='Business'),
                   f.DepartureTime>LOCALTIMESTAMP AND f.FlightStatus IN ('Scheduled','Delayed')
            FROM Flight f JOIN Aircraft ac USING(AircraftID) JOIN Airline al USING(AirlineID)
            JOIN Airport d ON d.AirportID=f.DepartureAirportID JOIN Airport a ON a.AirportID=f.ArrivalAirportID
            LEFT JOIN Booking b ON b.FlightID=f.FlightID AND b.BookingStatus<>'Cancelled'
            WHERE (%s <> 'employee' OR al.AirlineID=(SELECT AirlineID FROM Employee WHERE EmployeeID=%s))
            GROUP BY f.FlightID, al.AirlineName, d.City,a.City,ac.Capacity,ac.BusinessCapacity
            ORDER BY f.DepartureTime DESC
        """, (role,employee_id))
        fields = ("id","airline","origin","destination","departure","arrival","status","note","economyCapacity",
                  "businessCapacity","economyFare","businessFare","economyReserved","businessReserved","bookable")
        flights = []
        for row in cur.fetchall():
            flight = dict(zip(fields, row))
            for field in ("departure", "arrival"):
                flight[field] = flight[field].isoformat()
            flights.append(flight)
        return jsonify(flights)


@app.get("/api/portal/network")
def portal_network():
    """A live directory includes carriers and airports even before flights exist."""
    account = signed_in_account()
    employee_id = account["employeeId"] if account and account["role"] == "employee" else None
    with connect() as con, con.cursor() as cur:
        airlines = cur.execute("""
            SELECT al.AirlineID, al.AirlineName, al.Country,
                   count(DISTINCT ac.AircraftID), count(DISTINCT f.FlightID),
                   count(DISTINCT f.FlightID) FILTER (WHERE f.DepartureTime>LOCALTIMESTAMP
                     AND f.FlightStatus IN ('Scheduled','Delayed'))
            FROM Airline al LEFT JOIN Aircraft ac USING(AirlineID) LEFT JOIN Flight f USING(AircraftID)
            WHERE (%s::int IS NULL OR al.AirlineID=(SELECT AirlineID FROM Employee WHERE EmployeeID=%s))
            GROUP BY al.AirlineID ORDER BY al.AirlineName
        """, (employee_id, employee_id)).fetchall()
        airports = cur.execute("SELECT AirportID,AirportName,City,Country FROM Airport ORDER BY City,AirportName").fetchall()
        aircraft = cur.execute("""
            SELECT AircraftID,AirlineID,Model,Capacity,BusinessCapacity FROM Aircraft
            WHERE (%s::int IS NULL OR AirlineID=(SELECT AirlineID FROM Employee WHERE EmployeeID=%s))
            ORDER BY Model,AircraftID
        """, (employee_id, employee_id)).fetchall()
    return jsonify(
        airlines=[dict(zip(("id","name","country","aircraft","flights","upcoming"), a)) for a in airlines],
        airports=[dict(zip(("id","name","city","country"), a)) for a in airports],
        aircraft=[dict(zip(("id","airlineId","model","capacity","businessCapacity"), a)) for a in aircraft]
    )


@app.post("/api/portal/publish-flight")
def publish_flight():
    if not operator_signed_in():
        return operator_required()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Enter valid flight details."), 400
    required = ("airlineId","departureAirportId","arrivalAirportId","departure","arrival","economyFare","businessFare")
    if any(not isinstance(data.get(key), str) or not data[key].strip() for key in required):
        return jsonify(error="Complete all flight details."), 400
    try:
        departure = datetime.fromisoformat(data["departure"])
        arrival = datetime.fromisoformat(data["arrival"])
        if departure.tzinfo is not None or arrival.tzinfo is not None or arrival <= departure:
            return jsonify(error="Arrival must be after departure using local schedule times."), 400
    except ValueError:
        return jsonify(error="Enter valid departure and arrival times."), 400
    with connect() as con, con.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(621314)")
        if cur.execute("SELECT %s::timestamp <= LOCALTIMESTAMP", (departure,)).fetchone()[0]:
            return jsonify(error="Departure must be in the future."), 400
        if not cur.execute("SELECT 1 FROM Airline WHERE AirlineID=%s", (data["airlineId"],)).fetchone():
            return jsonify(error="Select an existing airline."), 404
        aircraft_id = data.get("aircraftId", "")
        if not isinstance(aircraft_id, str):
            return jsonify(error="Choose an existing aircraft or add a new one."), 400
        if aircraft_id:
            if not cur.execute("SELECT 1 FROM Aircraft WHERE AircraftID=%s AND AirlineID=%s",
                               (aircraft_id, data["airlineId"])).fetchone():
                return jsonify(error="Choose an aircraft from this airline."), 409
        else:
            model = data.get("model", "")
            if not isinstance(model, str) or not model.strip() or len(model)>60:
                return jsonify(error="Enter a valid aircraft model."), 400
            try:
                capacity = int(data.get("capacity", ""))
                business = int(data.get("businessCapacity", "0"))
            except (TypeError, ValueError):
                return jsonify(error="Enter whole-number cabin capacities."), 400
            if not 1 <= capacity <= 59994 or not 0 <= business <= capacity:
                return jsonify(error="Business capacity must be between zero and total capacity."), 400
            aircraft_id = insert(cur, "Aircraft", {"AirlineID":data["airlineId"], "Model":model.strip(),
                                                  "Capacity":capacity, "BusinessCapacity":business}, "AircraftID")
        flight_id = insert(cur, "Flight", {
            "AircraftID":aircraft_id, "DepartureAirportID":data["departureAirportId"],
            "ArrivalAirportID":data["arrivalAirportId"], "DepartureTime":data["departure"],
            "ArrivalTime":data["arrival"], "EconomyFare":data["economyFare"], "BusinessFare":data["businessFare"]
        }, "FlightID")
    return jsonify(ok=True, id=flight_id), 201


@app.get("/api/portal/seats/<int:flight>")
def portal_seats(flight):
    account = signed_in_account()
    if not account or account["role"] not in ("passenger","admin"):
        return jsonify(error="Passenger or admin sign-in required."),403
    with connect() as con, con.cursor() as cur:
        aircraft = cur.execute("SELECT Capacity,BusinessCapacity FROM Flight JOIN Aircraft USING(AircraftID) WHERE FlightID=%s",(flight,)).fetchone()
        if not aircraft:
            return jsonify(error="Flight not found."),404
        occupied = {seat for row in cur.execute("""
            SELECT b.RequestedSeat,t.SeatNumber FROM Booking b LEFT JOIN Ticket t USING(BookingID)
            WHERE b.FlightID=%s AND b.BookingStatus<>'Cancelled'
        """,(flight,)) for seat in row if seat}
    capacity,business = aircraft
    seats = []
    for i in range(min(capacity,59994)):
        seat = f"{i//6+1}{'ABCDEF'[i%6]}"
        seats.append(dict(seat=seat,cabin="Economy" if i<capacity-business else "Business",available=seat not in occupied))
    return jsonify(seats)


@app.post("/api/portal/payment/<int:booking>")
def submit_portal_payment(booking):
    account = signed_in_account()
    if not account or account["role"]!="passenger":
        return jsonify(error="Passenger sign-in required."),403
    body=request.get_json(silent=True) or {}
    method=body.get("method")
    if method not in ("Cash","Card","Bank Transfer"):
        return jsonify(error="Choose a payment method."),400
    with connect() as con, con.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(621314)")
        row=cur.execute("""
           SELECT COALESCE(b.FareAmount,CASE WHEN b.CabinClass='Business' THEN f.BusinessFare ELSE f.EconomyFare END)
           FROM Booking b JOIN Flight f USING(FlightID) WHERE b.BookingID=%s AND b.PassengerID=%s
           AND b.BookingStatus='Pending' AND f.FlightStatus IN ('Scheduled','Delayed') AND f.DepartureTime>LOCALTIMESTAMP
           FOR UPDATE OF b
        """,(booking,account["passengerId"])).fetchone()
        if not row:
            return jsonify(error="This booking cannot accept payment."),409
        cur.execute("UPDATE Booking SET FareAmount=COALESCE(FareAmount,%s) WHERE BookingID=%s",(row[0],booking))
        cur.execute("""INSERT INTO Payment(BookingID,Amount,PaymentMethod,PaymentStatus)
                       VALUES (%s,%s,%s,'Pending') ON CONFLICT (BookingID) DO NOTHING""",(booking,row[0],method))
    return jsonify(ok=True)


@app.get("/api/portal/admin")
def portal_admin_records():
    if not operator_signed_in():
        return operator_required()
    with connect() as con, con.cursor() as cur:
        rows=cur.execute("""
          SELECT b.BookingID,p.FullName,b.FlightID,b.CabinClass,b.RequestedSeat,b.BookingStatus,
                 pay.Amount,pay.PaymentStatus,t.SeatNumber,t.TicketID,al.AirlineName,d.City,a.City
          FROM Booking b JOIN Person p ON p.PersonID=b.PassengerID
          JOIN Flight f USING(FlightID) JOIN Aircraft ac USING(AircraftID) JOIN Airline al USING(AirlineID)
          JOIN Airport d ON d.AirportID=f.DepartureAirportID JOIN Airport a ON a.AirportID=f.ArrivalAirportID
          LEFT JOIN Payment pay USING(BookingID) LEFT JOIN Ticket t USING(BookingID)
          ORDER BY b.BookingID DESC
        """).fetchall()
        employees=cur.execute("""SELECT e.EmployeeID,p.FullName,p.Email,e.JobTitle,a.AccountID
          FROM Employee e JOIN Person p ON p.PersonID=e.EmployeeID LEFT JOIN Account a ON a.EmployeeID=e.EmployeeID
          ORDER BY p.FullName""").fetchall()
    keys=("id","name","flight","cabin","requestedSeat","status","amount","payment","seat","ticket","airline","origin","destination")
    return jsonify(bookings=[dict(zip(keys,r)) for r in rows], employees=employees)


@app.post("/api/portal/confirm/<int:booking>")
def confirm_portal_booking(booking):
    if not operator_signed_in():
        return operator_required()
    body=request.get_json(silent=True) or {}
    seat=body.get("seat","")
    if not isinstance(seat,str) or not re.fullmatch(r"[1-9][0-9]{0,3}[A-F]",seat):
        return jsonify(error="Enter an available seat number."),400
    with connect() as con, con.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(621314)")
        row=cur.execute("""SELECT b.BookingStatus,p.PaymentStatus,t.TicketID
         FROM Booking b JOIN Flight f USING(FlightID) LEFT JOIN Payment p USING(BookingID)
         LEFT JOIN Ticket t USING(BookingID) WHERE b.BookingID=%s AND f.FlightStatus IN ('Scheduled','Delayed')
         AND f.DepartureTime>LOCALTIMESTAMP FOR UPDATE OF b""",(booking,)).fetchone()
        if not row or row[0]=="Cancelled" or row[1] not in ("Pending","Paid"):
            return jsonify(error="An active reservation and payment request are required."),409
        if row[2]:
            cur.execute("UPDATE Payment SET PaymentStatus='Paid' WHERE BookingID=%s",(booking,))
            return jsonify(ok=True,ticket=row[2])
        cur.execute("UPDATE Booking SET RequestedSeat=%s,BookingStatus='Confirmed' WHERE BookingID=%s",(seat,booking))
        ticket=insert(cur,"Ticket",{"BookingID":booking,"SeatNumber":seat},"TicketID")
        cur.execute("UPDATE Payment SET PaymentStatus='Paid' WHERE BookingID=%s",(booking,))
    return jsonify(ok=True,ticket=ticket)


@app.post("/api/portal/employee/<int:employee>")
def provision_employee(employee):
    if not operator_signed_in():
        return operator_required()
    body=request.get_json(silent=True) or {}
    password=body.get("password")
    if not isinstance(password,str) or not 8<=len(password)<=128:
        return jsonify(error="Choose a password of 8 to 128 characters."),400
    with connect() as con, con.cursor() as cur:
        row=cur.execute("SELECT lower(Email) FROM Employee e JOIN Person p ON e.EmployeeID=p.PersonID WHERE EmployeeID=%s",(employee,)).fetchone()
        if not row or not valid_email(row[0]):
            return jsonify(error="Employee needs a valid email."),400
        cur.execute("""INSERT INTO Account(Email,PasswordHash,Role,EmployeeID) VALUES (%s,%s,'employee',%s)
             ON CONFLICT(EmployeeID) DO UPDATE SET PasswordHash=EXCLUDED.PasswordHash""",
             (row[0],generate_password_hash(password),employee))
    return jsonify(ok=True)


@app.get("/login")
@app.get("/register")
def login_page():
    return send_from_directory(HERE, "login.html")


@app.get("/api/schema")
def schema():
    return jsonify(list(TABLES.items()))


@app.get("/api/access")
def access():
    account = signed_in_account()
    return jsonify(operator=bool(account and account["role"] == "admin"), account=account)


@app.get("/api/summary/<table>")
def public_summary(table):
    if table not in PUBLIC_SUMMARIES:
        return jsonify(error="Unknown summary."), 404
    columns, sql = PUBLIC_SUMMARIES[table]
    with connect() as con, con.cursor() as cur:
        rows = cur.execute(sql).fetchall()
    return jsonify(columns=columns, rows=[[str(value) for value in row] for row in rows])


@app.get("/api/bookable-flights")
def bookable_flights():
    with connect() as con, con.cursor() as cur:
        rows = cur.execute("""
            SELECT f.FlightID, d.City, a.City, f.DepartureTime, al.AirlineName,
                   f.ArrivalTime, f.FlightStatus,
                   ac.Capacity - (SELECT count(*) FROM Booking b WHERE b.FlightID=f.FlightID
                                  AND b.BookingStatus <> 'Cancelled') AS SeatsAvailable
            FROM Flight f JOIN Airport d ON d.AirportID=f.DepartureAirportID
            JOIN Airport a ON a.AirportID=f.ArrivalAirportID
            JOIN Aircraft ac USING (AircraftID) JOIN Airline al USING (AirlineID)
            WHERE f.DepartureTime > LOCALTIMESTAMP AND f.FlightStatus IN ('Scheduled','Delayed')
            AND (SELECT count(*) FROM Booking b WHERE b.FlightID=f.FlightID
                 AND b.BookingStatus <> 'Cancelled') < ac.Capacity
            ORDER BY f.DepartureTime
        """).fetchall()
    return jsonify([[str(value) for value in row] for row in rows])


@app.get("/api/flight-search")
def flight_search():
    with connect() as con, con.cursor() as cur:
        rows = cur.execute("""
            SELECT f.FlightID, d.City, a.City, f.DepartureTime, al.AirlineName,
                   f.ArrivalTime, f.FlightStatus,
                   GREATEST(ac.Capacity - (SELECT count(*) FROM Booking b WHERE b.FlightID=f.FlightID
                                  AND b.BookingStatus <> 'Cancelled'), 0), f.StatusNote
            FROM Flight f JOIN Airport d ON d.AirportID=f.DepartureAirportID
            JOIN Airport a ON a.AirportID=f.ArrivalAirportID
            JOIN Aircraft ac USING (AircraftID) JOIN Airline al USING (AirlineID)
            WHERE f.DepartureTime > LOCALTIMESTAMP ORDER BY f.DepartureTime
        """).fetchall()
    return jsonify([[str(value) for value in row] for row in rows])


@app.get("/api/seat-map/<int:booking_id>")
def seat_map(booking_id):
    if not operator_signed_in():
        return operator_required()
    if booking_id > 2147483647:
        return jsonify(error="Booking not found."), 404
    with connect() as con, con.cursor() as cur:
        record = cur.execute("""
            SELECT b.FlightID, b.BookingStatus, ac.Capacity, ac.BusinessCapacity,b.CabinClass,b.RequestedSeat
            FROM Booking b JOIN Flight f USING (FlightID) JOIN Aircraft ac USING (AircraftID)
            WHERE b.BookingID=%s
        """, (booking_id,)).fetchone()
        if not record:
            return jsonify(error="Booking not found."), 404
        if record[1] != "Confirmed":
            return jsonify(error="Confirm the booking before assigning a seat."), 409
        occupied = cur.execute("""
            SELECT b.RequestedSeat,t.SeatNumber FROM Booking b LEFT JOIN Ticket t USING (BookingID)
            WHERE b.FlightID=%s AND b.BookingID<>%s AND b.BookingStatus <> 'Cancelled'
        """, (record[0], booking_id)).fetchall()
    occupied = {seat for row in occupied for seat in row if seat}
    # This demo uses six seats per row, A to F, for each aircraft model.
    seats = [f"{i // 6 + 1}{'ABCDEF'[i % 6]}" for i in range(min(record[2], 59994))]
    return jsonify(seats=[{"seat": seat, "available": seat not in occupied and (not record[5] or seat == record[5]) and ((i >= record[2]-record[3]) == (record[4]=="Business"))} for i,seat in enumerate(seats)])


def guest_passenger_id(cur, email, code):
    digest = hashlib.sha256(code.encode()).hexdigest()
    passenger = cur.execute("""
        SELECT p.PassengerID FROM PassengerAccess pa JOIN Passenger p USING (PassengerID)
        JOIN Person person ON person.PersonID=p.PassengerID
        WHERE lower(person.Email)=%s AND pa.AccessHash=%s
    """, (email.lower(), digest)).fetchone()
    return passenger[0] if passenger else None


def guest_credentials():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return None
    email, code = body.get("email"), body.get("accessCode")
    if not isinstance(email, str) or not isinstance(code, str):
        return None
    email, code = email.strip(), code.strip()
    if not 1 <= len(email) <= 100 or not 1 <= len(code) <= 80:
        return None
    return email, code


@app.post("/api/my-bookings")
def my_bookings():
    account = signed_in_account()
    passenger_id = account["passengerId"] if account and account["role"] == "passenger" else None
    credentials = guest_credentials() if passenger_id is None else None
    if passenger_id is None and not credentials:
        return jsonify(error="Enter your booking email and access code."), 400
    with connect() as con, con.cursor() as cur:
        if passenger_id is None:
            passenger_id = guest_passenger_id(cur, *credentials)
        if not passenger_id:
            return jsonify(error="Email or booking access code is incorrect."), 403
        rows = cur.execute("""
            SELECT b.BookingID, b.BookingDate, b.BookingStatus, f.FlightID,
                   al.AirlineName, d.City, a.City, f.DepartureTime, f.ArrivalTime,
                   f.FlightStatus, t.SeatNumber, p.PaymentStatus, p.Amount, t.TicketID, p.PaymentMethod, f.StatusNote, b.CabinClass, b.RequestedSeat, b.FareAmount,
                   (b.BookingStatus = 'Pending' AND t.TicketID IS NULL AND p.PaymentID IS NULL
                    AND f.DepartureTime > LOCALTIMESTAMP AND f.FlightStatus IN ('Scheduled','Delayed'))
            FROM Booking b JOIN Flight f USING (FlightID)
            JOIN Aircraft ac USING (AircraftID) JOIN Airline al USING (AirlineID)
            JOIN Airport d ON d.AirportID=f.DepartureAirportID
            JOIN Airport a ON a.AirportID=f.ArrivalAirportID
            LEFT JOIN Ticket t USING (BookingID) LEFT JOIN Payment p USING (BookingID)
            WHERE b.PassengerID=%s ORDER BY f.DepartureTime DESC, b.BookingID DESC
        """, (passenger_id,)).fetchall()
    columns = ("id", "date", "status", "flight", "airline", "from", "to", "departure",
               "arrival", "flightStatus", "seat", "paymentStatus", "amount", "ticketId", "paymentMethod", "statusNote", "cabin", "requestedSeat", "fare", "canCancel")
    bookings = [
        dict(zip(columns, [str(value) if value is not None else None for value in row[:-1]] + [row[-1]]))
        for row in rows
    ]
    return jsonify(bookings=bookings)


@app.post("/api/my-bookings/<int:booking_id>/cancel")
def cancel_my_booking(booking_id):
    account = signed_in_account()
    passenger_id = account["passengerId"] if account and account["role"] == "passenger" else None
    credentials = guest_credentials() if passenger_id is None else None
    if passenger_id is None and not credentials:
        return jsonify(error="Enter your booking email and access code."), 400
    if booking_id > 2147483647:
        return jsonify(error="Booking not found."), 404
    with connect() as con, con.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(621314)")
        if passenger_id is None:
            passenger_id = guest_passenger_id(cur, *credentials)
        if not passenger_id:
            return jsonify(error="Email or booking access code is incorrect."), 403
        booking = cur.execute("""
            SELECT b.BookingStatus, (f.DepartureTime > LOCALTIMESTAMP
                       AND f.FlightStatus IN ('Scheduled','Delayed'))
            FROM Booking b JOIN Flight f USING (FlightID)
            WHERE b.BookingID=%s AND b.PassengerID=%s FOR UPDATE OF b
        """, (booking_id, passenger_id)).fetchone()
        if not booking:
            return jsonify(error="Booking not found."), 404
        if booking[0] == "Cancelled":
            return jsonify(ok=True)
        if booking[0] != "Pending" or not booking[1] or cur.execute("""
            SELECT 1 FROM Ticket WHERE BookingID=%s
            UNION ALL SELECT 1 FROM Payment WHERE BookingID=%s
        """, (booking_id, booking_id)).fetchone():
            return jsonify(error="This reservation requires operator assistance to cancel."), 409
        cur.execute("UPDATE Booking SET BookingStatus='Cancelled' WHERE BookingID=%s", (booking_id,))
    return jsonify(ok=True)


@app.post("/api/guest-booking")
def guest_booking():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Enter valid booking details."), 400
    limits = {"name": 100, "email": 100, "phone": 20, "passport": 20, "accessCode": 80}
    values = {}
    for field, maximum in limits.items():
        value = body.get(field, "")
        if not isinstance(value, str) or len(value.strip()) > maximum:
            return jsonify(error="Check your passenger details."), 400
        values[field] = value.strip()
    account = signed_in_account()
    passenger_id = account["passengerId"] if account and account["role"] == "passenger" else None
    email = values["email"].lower()
    code = values["accessCode"]
    flight = body.get("flight")
    cabin = body.get("cabin", "Economy")
    seat = body.get("seat", "")
    if cabin not in ("Economy", "Business") or not isinstance(seat, str) or (seat and not re.fullmatch(r"[1-9][0-9]{0,3}[A-F]", seat)):
        return jsonify(error="Choose a valid cabin and seat."), 400
    if (passenger_id is None and not valid_email(email)) or not isinstance(flight, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", flight) or int(flight) > 2147483647:
        return jsonify(error="Choose a flight and enter a valid email address."), 400
    if passenger_id is None and not code and not all(values[field] for field in ("name", "phone", "passport")):
        return jsonify(error="Complete your passenger details to make a first booking."), 400

    with connect() as con, con.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(621314)")
        available = cur.execute("""
            SELECT ac.Capacity, f.EconomyFare, f.BusinessFare FROM Flight f JOIN Aircraft ac USING (AircraftID)
            WHERE f.FlightID=%s AND f.DepartureTime > LOCALTIMESTAMP
                AND f.FlightStatus IN ('Scheduled','Delayed') FOR UPDATE OF f
        """, (int(flight),)).fetchone()
        if not available:
            return jsonify(error="This flight is no longer available for booking."), 409
        total = cur.execute("SELECT count(*) FROM Booking WHERE FlightID=%s AND BookingStatus <> 'Cancelled'",
                            (int(flight),)).fetchone()[0]
        if total >= available[0]:
            return jsonify(error="This flight is full. Choose another flight."), 409

        if passenger_id is not None:
            pass
        elif code:
            passenger_id = guest_passenger_id(cur, email, code)
            if not passenger_id:
                return jsonify(error="Email or booking access code is incorrect."), 403
        else:
            found = cur.execute("SELECT 1 FROM Person WHERE lower(Email)=%s", (email,)).fetchone()
            if found:
                return jsonify(error="An existing passenger must use their access code or contact the operator."), 409
            passenger_id = insert(cur, "Person", {"FullName": values["name"], "Email": email,
                                                   "Phone": values["phone"]}, "PersonID")
            insert(cur, "Passenger", {"PassengerID": passenger_id, "PassportNo": values["passport"]}, "PassengerID")
            code = secrets.token_urlsafe(24)
            cur.execute("INSERT INTO PassengerAccess (PassengerID, AccessHash) VALUES (%s, %s)",
                        (passenger_id, hashlib.sha256(code.encode()).hexdigest()))

        existing = cur.execute("""
            SELECT BookingID FROM Booking WHERE PassengerID=%s AND FlightID=%s
            AND BookingStatus <> 'Cancelled'
        """, (passenger_id, int(flight))).fetchone()
        if existing:
            return jsonify(error="You already have an active booking for this flight."), 409
        booking_id = insert(cur, "Booking", {"PassengerID": passenger_id, "FlightID": int(flight), "CabinClass": cabin, "RequestedSeat": seat, "FareAmount": available[1 if cabin == "Economy" else 2]}, "BookingID")
    result = {"id": booking_id, "status": "Pending"}
    if code and not values["accessCode"]:
        result["accessCode"] = code
    return jsonify(result), 201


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
                   f.ArrivalTime, f.FlightStatus, f.StatusNote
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
    if not operator_signed_in() and (request.method != "GET" or table not in PUBLIC_TABLES):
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

        if table in {"Flight", "Aircraft", "Booking", "Ticket"}:
            cur.execute("SELECT pg_advisory_xact_lock(621314)")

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
        data = {column: value for column, value in data.items() if value != "" or column in {"StatusNote", "RequestedSeat"}}
        if table == "Booking" and request.method == "POST" and "FareAmount" not in data and data.get("FlightID"):
            fare = cur.execute("SELECT CASE WHEN %s='Business' THEN BusinessFare ELSE EconomyFare END FROM Flight WHERE FlightID=%s",
                               (data.get("CabinClass", "Economy"), data["FlightID"])).fetchone()
            if fare:
                data["FareAmount"] = fare[0]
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
