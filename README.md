# AeroDesk — Airline Management System

A university database project with a responsive airline operations dashboard, passenger self-service and administrator controls. Built using Flask, Neon PostgreSQL, OpenRouter, Open-Meteo and Vercel.

**[Visit the live application](https://aero-desk-airline.vercel.app)** · [Source code](https://github.com/muhammmadnaheel-ai-dev/AeroDesk_Airline)

## Features

| Passenger portal | Administration |
| --- | --- |
| Register and sign in with email and password | Role-protected administrator sign-in |
| Search routes, departure dates and available seats | Create, read, update and delete operational records |
| Book flights and view personal reservations | Manage airline schedules, delays, cancellations and status notes |
| Track flight, ticket and payment status | Allocate available seats, issue tickets and monitor payments and revenue |
| Cancel eligible pending reservations | View registered accounts and recent sign-in audit history |

The live site opens with the sign-in page. Visitors may choose Explore flights without an account to browse the public travel portal, which displays flight schedules, cabin availability, status notes and weather forecasts. After sign-in, passengers, employees and administrators are directed to their own portal. The administrative records dashboard is accessible only to administrators. Administrators can check current city weather for both airports before recording a schedule or flight-status change. Forecasts are informative and do not automatically make aviation decisions. The flight assistant supports quick answers, city forecasts and OpenRouter-powered admin questions.

### Role-based portals

- **Passenger** — search flights, check Economy and Business capacity, select seats, submit demo payments, view booking status and electronic tickets.
- **Administrator** — manage cabin capacities and fares, update flight schedules and weather disruption notes, approve payments and issue tickets in one transaction, manage employee login access, and review accounts and sign-in activity.
- **Employee** — sign in with administrator-created credentials and view the assigned airline’s flight schedule.

New airlines appear immediately in the public airline directory, even before their first flight is scheduled. From the administrator's Airline records, choose **Schedule flight**, select or create aircraft for that carrier, choose two airports, set departure and arrival times and cabin fares, and publish the flight. Available flights then appear in flight search and bookings. Booking, payment and ticket administration displays the associated airline and route rather than an isolated record number. Open passenger pages refresh on focus and check for updates periodically.

Seat holds and cabin capacities are enforced in PostgreSQL. Payment submission is a simulation, with no real financial processing. An administrator can set fares and Business capacity through the classic dashboard.

## Database design

The normalized PostgreSQL schema separates airline network, passenger and employee, reservation and account data. Transactional database rules prevent overbooking, duplicate active bookings and duplicate seat assignments, and guard aircraft capacity changes. Ticket issuance requires a confirmed reservation. The app uses a simplified six-seat row layout (A through F). Primary and foreign keys enforce relationships between the tables. Common personal attributes are stored in Person. Passenger and Employee reference that shared record, and views combine their details for the application. Account stores password hashes and roles, while SignInEvent records successful and unsuccessful sign-in attempts. Guest access codes are hashed in PassengerAccess.

- [PostgreSQL schema](postgres.sql)
- [Database design and ER diagram](REPORT.md)
- [Sample records](demo.sql)
- [Schema migrations](migrations/)

## Deployment

The application is hosted on Vercel and uses a Neon PostgreSQL database. Production environment variables are configured in the Vercel project settings.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Pooled Neon PostgreSQL connection string |
| `SESSION_SECRET` | Private signing key for authenticated sessions |
| `OPENROUTER_API_KEY` | Server-side OpenRouter credential |
| `OPENROUTER_MODEL` | Optional model override; defaults to `openrouter/free` |

Install the dependencies from `requirements.txt`. For a fresh database, apply `postgres.sql`, then optionally `demo.sql`. For an existing database, apply the migrations in order when needed. An administrator account is provisioned separately with a password hash.

## Technology stack

- **Frontend:** HTML, CSS and JavaScript
- **Backend:** Python and Flask
- **Database:** Neon PostgreSQL with psycopg
- **AI assistant:** OpenRouter
- **Weather:** [Open-Meteo](https://open-meteo.com/)
- **Hosting:** Vercel

AeroDesk models the workflow of an airline management system for educational use. Use fictional passenger details. It does not issue real airline tickets or collect payments.

Hero photograph by Hieu, [Unsplash](https://unsplash.com/photos/airplane-wing-with-sunrise-over-clouds-vaoKLg5kcR8).
