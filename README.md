# AeroDesk | Airline Management System

AeroDesk is a university database management system project for managing airline operations, passenger reservations, tickets, payments and employee access. It combines a responsive web interface with a normalized Neon PostgreSQL database, an OpenRouter flight assistant and live weather forecasts.

## Application links

| Resource | Link |
| --- | --- |
| Live application | [aero-desk-airline.vercel.app](https://aero-desk-airline.vercel.app) |
| Run locally | [http://127.0.0.1:5000](http://127.0.0.1:5000) |
| GitHub repository | [AeroDesk_Airline](https://github.com/muhammmadnaheel-ai-dev/AeroDesk_Airline) |
| Cloud database | [Neon Console](https://console.neon.tech) |
| Deployment | [Vercel Dashboard](https://vercel.com/dashboard) |
| AI provider | [OpenRouter](https://openrouter.ai) |
| Weather data | [Open-Meteo](https://open-meteo.com) |

The local URL becomes available after starting the Flask server on your computer. The live application is hosted online and can be opened directly.

## Features

### Passenger portal

- Create an account and sign in securely.
- Browse registered airlines and search flights by airline, route and date.
- Compare Economy and Business fares and available seats.
- Select a seat, create a reservation and submit a demo payment.
- View booking confirmations, payment status and printable electronic tickets.
- Cancel eligible pending reservations and check flight disruption notices.
- View current weather and three-day forecasts.

### Administrator portal

- Manage airlines, airports, aircraft, flights, passengers, employees, bookings, tickets and payments through CRUD operations.
- Publish flights with their airline, aircraft, route, departure and arrival times, cabin capacities and fares.
- Confirm reservations, approve demo payments and issue tickets in a connected workflow.
- Manage flight delays, cancellations, status notes and seat availability.
- Create employee accounts and review registered users and recent sign-in activity.

### Employee portal

- Sign in using credentials created by an administrator.
- View the assigned airline's flight schedule, available seats and operational notices.
- Check destination weather.

### Additional capabilities

- Role-based access with separate passenger, administrator and employee interfaces.
- Mobile-responsive flight search, booking forms and administration tables.
- Automatic updates to passenger flight availability and reservation status.
- OpenRouter-powered administrator assistant, quick help answers and Open-Meteo forecasts.

## Run AeroDesk locally

### Prerequisites

- Python 3.10 or newer
- Git
- A Neon PostgreSQL database
- An OpenRouter API key for AI-generated assistant responses

### 1. Clone the repository

```bash
git clone https://github.com/muhammmadnaheel-ai-dev/AeroDesk_Airline.git
cd AeroDesk_Airline
```

### 2. Install dependencies

On Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 3. Configure environment variables

Copy the example environment file.

```powershell
Copy-Item .env.example .env
```

On macOS or Linux, use `cp .env.example .env`.

Open `.env` and enter your own credentials.

```dotenv
DATABASE_URL=your_neon_pooled_connection_string
DIRECT_DATABASE_URL=your_neon_direct_connection_string
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_MODEL=openrouter/free
SESSION_SECRET=your_generated_session_secret
```

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Required PostgreSQL connection string used by Flask. |
| `DIRECT_DATABASE_URL` | Optional direct connection for database administration. |
| `OPENROUTER_API_KEY` | Enables OpenRouter-generated assistant responses. |
| `OPENROUTER_MODEL` | Optional AI model selection. |
| `SESSION_SECRET` | Private key used to sign login sessions. |

Generate a session secret with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Keep the `.env` file, API keys and database credentials private.

### 4. Set up Neon PostgreSQL

1. Open [Neon Console](https://console.neon.tech) and create a PostgreSQL project and database.
2. Copy the database connection strings into `.env`.
3. For a new database, open the SQL Editor, select the database and execute [postgres.sql](postgres.sql).
4. Optionally execute [demo.sql](demo.sql) to populate the database with sample records.

For an existing AeroDesk database, apply only the outstanding [schema migrations](migrations/) in numerical order.

To create an initial administrator account for your own database, run the following command with the virtual environment activated. Enter your chosen email and password when prompted.

```bash
python -c "from app import connect; from getpass import getpass; from werkzeug.security import generate_password_hash; email=input('Admin email: ').strip().lower(); password=getpass('Admin password: '); con=connect(); con.execute('INSERT INTO Account (Email, PasswordHash, Role) VALUES (%s, %s, %s)', (email, generate_password_hash(password), 'admin')); con.commit(); con.close()"
```

Use a unique administrator email and a strong password. Passenger accounts can be created through the application's registration page.

### 5. Start the application

```bash
python app.py
```

Open **[http://127.0.0.1:5000](http://127.0.0.1:5000)** in your browser.

## Booking workflow

1. Sign in as an administrator and open **Airlines → Add airline**.
2. Choose **Schedule flight**, select or create an aircraft, select the airports, enter future flight timings and cabin fares, and publish the flight.
3. Sign in as a passenger, search for the flight, choose a cabin and reserve an available seat.
4. Open **My bookings** and submit a demo payment.
5. Sign in as an administrator and select **Confirm & issue** in the reservation queue.
6. The passenger receives a confirmed reservation and can view the electronic ticket.

## Database design

AeroDesk uses a normalized relational schema. Person is the common entity for Passenger and Employee. Flights link aircraft to departure and arrival airports, while bookings connect passengers to flights. Tickets and payments reference their associated bookings.

| Table | Purpose |
| --- | --- |
| Airline | Airline name and country |
| Airport | Airport location and country |
| Aircraft | Airline, aircraft model and cabin capacity |
| Flight | Route, schedule, status and cabin fares |
| Person | Shared passenger and employee information |
| Passenger | Passenger identification |
| Employee | Airline assignment and job information |
| Booking | Reservation, cabin and requested seat |
| Ticket | Issued ticket and seat assignment |
| Payment | Payment amount, method and status |
| Account | Email, password hash and user role |
| SignInEvent | Login activity and audit history |
| PassengerAccess | Hashed guest booking access codes |

PostgreSQL constraints and transactional rules enforce primary and foreign keys, unique seat assignments, cabin capacity and valid booking transitions.

### View database records

In the Neon SQL Editor, select the AeroDesk database and execute individual queries such as:

```sql
SELECT * FROM Airline;
SELECT * FROM Flight;
SELECT * FROM Booking;
SELECT * FROM Payment;
SELECT * FROM Ticket;
```

View linked reservations, airlines, payments and tickets with:

```sql
SELECT
    al.AirlineName,
    p.FullName AS Passenger,
    b.BookingID,
    b.CabinClass,
    b.BookingStatus,
    t.SeatNumber,
    t.TicketID,
    pay.Amount,
    pay.PaymentStatus
FROM Booking b
JOIN Passenger ps USING (PassengerID)
JOIN Person p ON p.PersonID = ps.PassengerID
JOIN Flight f USING (FlightID)
JOIN Aircraft ac USING (AircraftID)
JOIN Airline al USING (AirlineID)
LEFT JOIN Ticket t USING (BookingID)
LEFT JOIN Payment pay USING (BookingID);
```

### Database documentation

- [PostgreSQL schema](postgres.sql)
- [Database design and ER diagram](REPORT.md)
- [Sample records](demo.sql)
- [Database migrations](migrations/)

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | HTML5, CSS3, JavaScript |
| Backend | Python, Flask |
| Database | Neon PostgreSQL, psycopg |
| Authentication | Flask sessions, hashed passwords, role-based authorization |
| AI assistant | OpenRouter |
| Weather forecasts | Open-Meteo |
| Hosting and deployment | Vercel |
| Version control | Git and GitHub |

## Online deployment

The production site runs on Vercel and connects to Neon PostgreSQL. To deploy a copy, import the GitHub repository into Vercel, configure the environment variables above in the project settings and deploy the application.

## Academic use

AeroDesk demonstrates database normalization, relational queries, CRUD operations, booking transactions, authentication and full-stack web development. The ticket and payment workflows are simulations intended for educational use.

Hero photograph by Hieu via [Unsplash](https://unsplash.com/photos/airplane-wing-with-sunrise-over-clouds-vaoKLg5kcR8).
