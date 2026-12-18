# AeroDesk

AeroDesk is a university database project built as a Flask airline operations app with a Neon Postgres database and an OpenRouter assistant. The overview summarizes the network and flight schedule. Operators can search, add, edit, and delete records across nine operational tables.

## Database design

The project models airline operations with foreign keys between flights, aircraft, airports, bookings, tickets, and payments. A shared Person table stores the fields common to employees and passengers. The PostgreSQL schema includes integrity checks and views for both person roles. See [design notes and the ER diagram](REPORT.md).

## Run locally

In PowerShell from the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python app.py
```

Copy the environment template only if you do not have a local `.env`. Set `DATABASE_URL` to the pooled connection string from the Neon Connect dialog. Open [localhost:5000](http://127.0.0.1:5000).

For a **new, empty** Neon database, apply `postgres.sql` first through the Neon SQL Editor. Optionally apply `demo.sql` once to load made-up example records. The original SQL Server script and project report are kept for reference. Existing SQL Server data requires a separate export and import.

## Passenger journey

- Search flights by departure city, arrival city, and date. Results show departure and arrival times, availability, and remaining seats.
- Book a flight with fictional passenger details. Keep the booking ID and private access code shown in the confirmation.
- Open **My bookings** with the booking email and access code to view reservation status, flight status, seat and payment status. You can cancel pending, upcoming reservations that have no ticket or payment record. Other changes require an operator.
- Schedule times are displayed as recorded in the university database. The app models airline operations and does not issue real airline tickets or collect payments.

## Flight assistant

Set `OPENROUTER_API_KEY` in your local `.env` and restart Flask. The default model is `openrouter/free`. Set `OPENROUTER_MODEL` to choose a specific model available to your account. The assistant explains the app and airline terminology. It receives the chat conversation and has no database access. [OpenRouter API documentation](https://openrouter.ai/docs/api/reference/overview)

## Operator access

The development server binds to localhost. For a hosted instance, set a strong `AIRLINE_ADMIN_PASSWORD` and serve the app over HTTPS. The overview, network tables, de-identified operational summaries, weather and suggested answers are public. Guests can request a pending booking using fictional passenger details and a private access code for repeat reservations. Choose **Operator sign-in** and sign in as `operator` to manage records and send OpenRouter questions. Keep `.env` private. The database contains passenger and employee fields, and the assistant uses your OpenRouter account.

Hero photo by Hieu. [Unsplash](https://unsplash.com/photos/airplane-wing-with-sunrise-over-clouds-vaoKLg5kcR8)

## Weather

Search for a city from the overview or ask the flight assistant, for example, “Weather in Peshawar, Pakistan.” The city lookup shows current modeled conditions and a three-day forecast in local time. It uses Open-Meteo directly and does not require an OpenRouter key. The default Open-Meteo endpoint is for non-commercial use. [Open-Meteo terms](https://open-meteo.com/en/terms)

## Deploy to Vercel

Import the repository as a Flask project. Set the production environment variables `DATABASE_URL`, `OPENROUTER_API_KEY`, and `AIRLINE_ADMIN_PASSWORD` in Vercel. Set `OPENROUTER_MODEL` only if you want to override the default. For an existing Neon database, apply `migrations/001_passenger_access.sql` to add the guest-access table. Use the pooled Neon connection string and sign in as `operator`. Static assets are served from `public/static`.
