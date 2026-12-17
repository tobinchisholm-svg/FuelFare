# FuelFare

FuelFare is a web app that works out what a car trip in Nova Scotia will cost in gas. A driver picks a vehicle from a catalogue, saves it to their garage, and plans trips. FuelFare finds the price zone the trip starts in, looks up the regulated gas price for that zone and fuel type, and calculates the litres used and the total cost. Each saved trip keeps the price from the day it was planned, so a driver's history doesn't change when prices change.

FuelFare is built with Django 5.2 and PostgreSQL 16. It runs as three Docker Compose services: the app, the database and a gas price checker.

> Final Project for DBAS 3200 (Data-Driven Application Development), NSCC, Fall 2026, by Tobin Chisholm.

## Start here

> **This repo has the newest version of FuelFare. Build it from the code to see it.** The older prebuilt image, `fuelfare:1.0` from December 14, 2026, doesn't have the new design or anything else listed in [changes since v1.0](docs/changes-since-v1.0.md).

Docker Desktop must be running, and port 8000 must be free. From the repository root:

```powershell
# 1. Settings. Replace the placeholder values in .env before going on.
Copy-Item .env.example .env

# 2. Build and start
docker compose up -d --build

# 3. Set up the database, the sample drivers, and the official data
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_fuelfare
docker compose exec web python manage.py load_places
docker compose exec web python manage.py load_vehicles
docker compose exec web python manage.py update_prices

# 4. Check it. Expect 103 tests, OK.
docker compose exec web python manage.py test
```

Open **http://127.0.0.1:8000**. Click **Log In**, then **Create an account**, or log in as `sample_driver` with the `FUELFARE_DEMO_PASSWORD` from your `.env`.

If `update_prices` can't reach the Energy Board's site, run `load_board_prices` in its place. It loads saved prices.

To stop it, run `docker compose stop`. The data is kept.

To give people a link in place of running it themselves, see [put it online](docs/put-it-online.md).

---

## Contents

1. [Features](#features)
2. [Prerequisites](#prerequisites)
3. [Safe configuration](#safe-configuration)
4. [Setup and startup (older v1.0 image)](#setup-and-startup-older-v10-image)
5. [Seed data](#seed-data)
6. [Usage](#usage)
7. [Tests](#tests)
8. [Troubleshooting](#troubleshooting)
9. [Shutdown](#shutdown)
10. [Limitations](#limitations)
11. [Development stack](#development-stack-build-from-source)
12. [Repository layout](#repository-layout)
13. [Documentation index](#documentation-index)

---

## Features

| Feature | Where | Notes |
|---|---|---|
| Trip calculator | `/` | Works out a trip from the home page. The results show before anything is saved. |
| Add Vehicle | `/vehicles/` | Pick a year, make, model and engine from 28,044 vehicles and see its ratings. No login needed until you save it. |
| Enter it yourself | `/garage/own/` | For a car that isn't in the list. Only its driver can see it. |
| Garage | `/garage/` | Save catalogue vehicles with a nickname and tank size. Shows trips, litres and spending per vehicle. Adding the same vehicle twice is rejected. |
| Trip planning | `/trips/new/` | Finds the price zone from the start location and prices the trip. Round trips double the distance. |
| Driving distance | Trip forms and results | Fills in the km and draws the roads, from OpenStreetMap's free routing server. No key needed. If it's down, drivers type the distance. Check it with `python manage.py check_route`. |
| Trip Results | `/trips/results/`, `/trips/<id>/` | Cost, gas stop advice, a map, and the same trip in your other cars. |
| Gas Prices | `/prices/` | This week's maximum prices in all six zones, and a town lookup. |
| Create account | `/accounts/signup/` | Logs the new driver in and takes them to add their first car. |
| Account | `/account/` | Light and dark mode, details, home town, usual car, password reset and account deletion. |
| Help, Contact | `/help/`, `/contact/` | Contact messages are read in the admin site. |
| Updates | `/admin/fuelfare/update/` | Superusers only. Buttons to check for new gas prices and reload places or vehicles, and how the last run of each went. |
| Trip history | `/trips/` | List, view, edit and delete your own trips. Changing the route recalculates the zone, price and cost. |
| Ownership | All driver pages | Drivers must log in and can only see or change their own trips and garage. Anyone else's records return 404. |
| Data integrity | Database | Unique and check constraints, protected foreign keys, and transactions back up every business rule. |

## Prerequisites

| Requirement | Version / notes |
|---|---|
| Docker Desktop | With Docker Compose v2. On Windows, use the WSL 2 backend. Must be running before you start. |
| Image archive | Only for v1.0: `fuelfare-image.tar` (supplied separately; it isn't committed to Git) |
| Free port | `127.0.0.1:8000` |
| Shell | PowerShell examples are shown below. Bash works too. |

The v1.0 release stack doesn't need Python, Django, or a copy of the source on the host.

Built and tested on Windows 11 with Docker Desktop (WSL 2), `linux/amd64`.

## Safe configuration

All settings and secrets come from a local `.env` file, which Git ignores. Copy the template and fill in your own values:

```powershell
Copy-Item .env.example .env
```

| Variable | Purpose | Example / guidance |
|---|---|---|
| `DJANGO_DEBUG` | `1` turns on debug pages | `1` for local assessment only |
| `DJANGO_ALLOWED_HOSTS` | Hosts Django will answer | `localhost,127.0.0.1` |
| `DJANGO_SECRET_KEY` | Django secret. FuelFare won't start without it | A long random string |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Database name and login | `fuelfare_db` / `fuelfare_user` / your own password |
| `POSTGRES_HOST` / `POSTGRES_PORT` | Where Django finds PostgreSQL | `db` / `5432` (the Compose service, not `localhost`) |
| `FUELFARE_DEMO_PASSWORD` | Password given to the seeded demo drivers | Choose your own value |

Rules:
- Never commit `.env`, real passwords or real personal data.
- PostgreSQL reads `POSTGRES_USER` and `POSTGRES_PASSWORD` only when it **first creates** an empty volume. Changing them later doesn't change the existing database login. See the [operations guide](docs/operations-guide.md#4-recovery).

## Setup and startup (older v1.0 image)

This runs FuelFare as it was on December 14, 2026. For the newest version, see [Start here](#start-here).

Run every command from the repository root (the folder with `compose.assessment.yaml`).

```powershell
# 1. Configuration (see above)
Copy-Item .env.example .env        # then edit .env

# 2. Load the prebuilt image. No build step.
docker load -i fuelfare-image.tar

# 3. Start the stack from the image, with no source bind mount
docker compose -f compose.assessment.yaml up -d --no-build
docker compose -f compose.assessment.yaml ps        # db (healthy), web Up

# 4. Migrate (safe to repeat; applies only what's missing)
docker compose -f compose.assessment.yaml exec web python manage.py migrate

# 5. Verify
docker compose -f compose.assessment.yaml exec web python manage.py check
docker compose -f compose.assessment.yaml exec web python manage.py migrate --check
docker compose -f compose.assessment.yaml exec web python manage.py makemigrations --check --dry-run
```

Expected: `Loaded image: fuelfare:1.0`; `System check identified no issues`; `migrate --check` prints nothing (exit code 0); `No changes detected`.

Then open **http://127.0.0.1:8000**.

## Seed data

```powershell
docker compose exec web python manage.py seed_fuelfare
```

`seed_fuelfare` loads **synthetic** sample data. It's safe to run more than once because it uses `get_or_create` / `update_or_create`.

| Data | Loaded |
|---|---|
| Fuel types | Regular, Premium, Diesel |
| Price zones | NS Zone 1, NS Zone 5, NS Zone 6 |
| Zone areas | Halifax → Zone 1; Antigonish → Zone 5; Port Hawkesbury → Zone 5; Inverness → Zone 6; Cape Breton → Zone 6 |
| Gas prices | One week (starting 2026-11-06) for every zone and fuel type |
| Vehicles | 2015 Honda Civic, 2019 Toyota Corolla, 2020 Ford F-150, 2018 Volkswagen Golf GTI |
| Drivers | `sample_driver` and `sample_commuter` (`@example.com` addresses) |
| Garage, trips, stops | 2 garage entries, 3 trips, 1 gas stop |

The seed's vehicle ratings and gas prices are samples. `python manage.py load_vehicles` adds Natural Resources Canada's official ratings (Open Government Licence – Canada), and `python manage.py update_prices` adds the regulated prices. Demo drivers log in with the `FUELFARE_DEMO_PASSWORD` that was in `.env` when the seed ran.

## Usage

1. Open http://127.0.0.1:8000 and log in as `sample_driver`.
2. Go to **My Garage**, then **Add Vehicle**. Pick a year, make, model and engine.
3. **Save to My Garage**. Trying to add it again shows *"This vehicle is already in your garage."*
4. **Calculate Trip** from `Port Hawkesbury, NS` to `Halifax, NS`, with a trip date on or after 2026-11-06, then press **Save Trip**.
5. Open it from **Saved Trips**, then **edit** or **delete** it.
6. Log in as `sample_commuter` and try a `sample_driver` trip URL. It returns 404.

The [user guide](docs/user-guide.md) covers every workflow and validation message.

## Tests

```powershell
docker compose exec web python manage.py test
```

The suite has 103 tests in `fuelfare/tests.py`. The original 15 cover valid and invalid input, business-rule rejections, transaction commit and rollback, ownership (authorized and unauthorized), database constraints, cascade deletes, and a regression test for a fixed defect. The v1.0 matrix, and how it relates to the Milestone 3 QA report, is in the [release manifest](docs/release-manifest.md#automated-tests). The rest cover what was [added after v1.0](docs/changes-since-v1.0.md).

Django creates a separate `test_<POSTGRES_DB>` database for each run and destroys it afterwards. Your data isn't touched.

In Windows PowerShell 5.1, red `docker : Creating test database...` lines are normal. They're Docker's progress messages on stderr, not failures.

## Troubleshooting

| Symptom | Check | Fix |
|---|---|---|
| Browser: "can't be reached" | `docker compose -f compose.assessment.yaml ps -a` | Start the stack. Make sure no other stack is using port 8000. |
| `port is already allocated` | `docker ps` | Stop whatever else is using port 8000 (for example the dev stack: `docker compose stop`). |
| Page shows HTTP 500 | `docker compose -f compose.assessment.yaml logs web --tail 40` | Read the last exception. `OperationalError ... 'db'` means the database is down: `docker compose -f compose.assessment.yaml start db`. |
| `password authentication failed` | `logs db` | The volume was created with different credentials. Change the password inside PostgreSQL. **Don't delete the volume.** |
| Demo login fails | Is `FUELFARE_DEMO_PASSWORD` set in `.env`? | Set it, then run `seed_fuelfare` again. |
| *"FuelFare doesn't have a price zone for that location yet."* | Start location text | Pick a community from the list. If the list is empty, run `python manage.py load_places`. |
| *"No gas price for this zone and fuel type on that date."* | Trip date | Use a date on or after 2026-11-06 (the seeded price week). |

Full diagnosis and recovery steps are in the [operations guide](docs/operations-guide.md).

## Shutdown

```powershell
docker compose -f compose.assessment.yaml stop    # pause; containers and data kept
docker compose -f compose.assessment.yaml down    # remove containers; data volume kept
```

> **Never run `docker compose down -v`, `docker volume rm` or `docker system prune --volumes`.** They delete the PostgreSQL volume and every record in it.
>
> **The image archive isn't a database backup.** `fuelfare-image.tar` holds the application only. Trips, users and garage data live in the `pgdata` volume.

## Limitations

- **Development server.** The Docker Compose setups run Django `runserver`, which is only for your own computer. Online, FuelFare uses gunicorn with debug pages off. See [put it online](docs/put-it-online.md).
- **Some zones are estimates.** `python manage.py load_places` loads 2,848 communities. The 42 with a note in the `check` column of `fuelfare/data/ns_places.csv` are near a zone boundary. Place names contain information licensed under the Open Government Licence – Canada.
- **Prices only update while FuelFare is running.** The `prices` container runs `python manage.py update_prices` at startup and every 3 hours, which reads regular, premium and diesel for all six zones from the Energy Board's PDF. Check it with `docker compose logs prices`. The assessment deployment (`compose.assessment.yaml`) doesn't include it.
- **Gas stops.** Trips can store gas stops (the service and seed support them), but there isn't a page for adding them yet. Changing a trip's route deletes its stops.
- **No password reset by email.** FuelFare can't send email. An admin can set a new password in the admin site.
- **Phone and tablet layouts** are basic. The design is finished for desktop.
- **Database outages** show a raw 500 page, with no friendly message, retry or alert.
- **No automated backups.** There's no scheduled `pg_dump` or tested restore.
- **The route map needs internet** for its pictures, which come from OpenStreetMap. The roads come from the FOSSGIS routing server, which is for light, non-commercial use and has no uptime guarantee.
- **No end-to-end tests.** There are no browser or load tests.

## Development stack (build from source)

Setup is in [Start here](#start-here). This stack builds the image locally and bind-mounts the source.

The dev and release stacks both use port 8000, so stop one before starting the other. On machines with GNU Make, the `Makefile` provides shortcuts (`make up`, `make migrate`, `make logs`, ...) for the dev stack.

## Repository layout

```
.
├── config/                  Django project: settings, root URLs, WSGI/ASGI
├── fuelfare/                FuelFare app: models, services, views, forms, tests, seed command
├── templates/               base and home pages, fuelfare/ pages, registration/login
├── Dockerfile               Builds the web image (python:3.12-slim)
├── compose.yaml             Development stack (builds from source, bind mount)
├── compose.assessment.yaml  Release stack (prebuilt image, no build, no bind mount)
├── .env.example             Configuration template (placeholders only)
├── requirements.txt         Django 5.2, psycopg 3
└── docs/                    Guides, architecture, release manifest and final evidence
```

## Documentation index

| Document | Purpose |
|---|---|
| [Architecture and data design](docs/architecture.md) | Component diagram, ERD, relationships, service/transaction boundary, design decisions |
| [User guide](docs/user-guide.md) | Workflows, validation messages, access rules |
| [Operations guide](docs/operations-guide.md) | Start, check, diagnose, recover, shut down |
| [Portfolio summary](docs/portfolio-summary.md) | Project challenge, contribution, skills, evidence |
| [Release manifest](docs/release-manifest.md) | SHA, tag, image, versions, migrations, tests, known issues |
| [Final evidence](docs/evidence/final/README.md) | Image load, startup, checks, tests and persistence transcripts |
