# FuelFare Release Manifest — Final Release

> **This page describes v1.0 only.** The repo has had a lot added since. See [changes since v1.0](changes-since-v1.0.md).

> Results come from the final build and verification run on 2026-12-14 ([evidence/final/](evidence/final/README.md)). The release commit below is the application code commit; the evidence and this manifest were committed right after it.

## Release

| Item | Value |
|---|---|
| Application | FuelFare: Nova Scotia trip gas-cost planner (Django + PostgreSQL) |
| Release | Final Project: Data-Driven Application, Professional Portfolio and Presentation |
| Repository | https://github.com/tobinchisholm-svg/FuelFare |
| Final tag | `v1.0.0` (annotated) |
| Release commit (Git SHA) | `9d0bdead48a847b018cafb697fdaf38571219895`. All application code and configuration in `fuelfare:1.0` was built from this commit. The `v1.0.0` tag points to the commit right after it, which adds only the final evidence and this filled-in manifest. |
| Date | 2026-12-14 |
| Author | Tobin Chisholm |
| Earlier milestones | Developed in https://github.com/tobinchisholm-svg/DBAS3200 (tags `milestone-1` – `milestone-3`) |

## Image

| Item | Value |
|---|---|
| Image tag | `fuelfare:1.0` |
| Image ID | `sha256:fa184b3a765324b6b40f25f5b2aa12656306726ce3062b368f8773c51d3a4b4e` |
| Base image | `python:3.12-slim` |
| Archive | `fuelfare-image.tar`, 56,349,184 bytes. A new archive, separate from every earlier milestone export. |
| Build | `docker build -t fuelfare:1.0 .` |
| Save | `docker save -o fuelfare-image.tar fuelfare:1.0` |
| Load | `docker load -i fuelfare-image.tar` |

## Compose (`compose.assessment.yaml`)

| Item | Value |
|---|---|
| Project name | `fuelfare-release` |
| Services | `web` (image `fuelfare:1.0`, `pull_policy: never`), `db` (`postgres:16`, health check `pg_isready`) |
| Volume | `fuelfare-release_pgdata` at `/var/lib/postgresql/data` |
| Port | `127.0.0.1:8000 → 8000` |
| Config | `.env` from `.env.example` (not shipped) |
| Start | `docker compose -f compose.assessment.yaml up -d --no-build` |
| Build / bind mount | None |

## Versions

| Component | Version |
|---|---|
| Python | 3.12 (`python:3.12-slim`) |
| Django | 5.2.20 (`Django>=5.2,<5.3`) |
| psycopg | 3.x (`psycopg[binary]>=3.2,<4`) |
| PostgreSQL | 16 (`postgres:16`) |
| Docker / Compose | Docker 29.9.3, Docker Compose 5.7.0 |

## Migration status

| App | Migrations |
|---|---|
| fuelfare | `0001_initial`, `0002_remove_garagevehicle_garage_tank_above_0_and_more` |
| Django built-ins | admin, auth, contenttypes, sessions |

| Check | Result |
|---|---|
| `migrate` | All applied on a new volume, including `fuelfare.0001` and `0002` |
| `migrate --check` | Exit code 0 |
| `makemigrations --check --dry-run` | `No changes detected` |

## Changes since Milestone 3

FuelFare's models, services, views, forms, tests and migrations are unchanged. This release makes FuelFare a standalone application:

| Change | Files |
|---|---|
| Removed the course-workshop Announcements app (`core`) and its templates | `core/`, `templates/announcements/`, `templates/core/` |
| Removed `core` from installed apps | `config/settings.py` |
| Home page served by Django's `TemplateView` instead of the workshop view; `/announcements/` route removed | `config/urls.py` |
| Removed the Announcements link from the navigation bar | `templates/base.html` |
| New release image name, archive and Compose project | `compose.assessment.yaml` |
| Example database names `fuelfare_db` / `fuelfare_user` | `.env.example` |

**Pre-release check (development build, 2026-12-14):** on a fresh database the following all passed: `check`, `migrate`, `makemigrations --check --dry-run` and `seed_fuelfare`, and `test` ran 15 tests OK. A page-by-page smoke test as `sample_driver` returned 200 for the home, search, garage, trip list/detail/new/edit pages. Planning the example trip saved 41.04 L / $65.29. An unknown zone and a duplicate garage vehicle were rejected with their messages. Another driver's trip and the removed `/announcements/` URL returned 404, and anonymous access to `/trips/` redirected to login. The final release image results are recorded below.

## Verification

| Check | Result | Evidence |
|---|---|---|
| `docker load` | `Loaded image: fuelfare:1.0` (local tag removed first) | `evidence/final/01-load.txt` |
| `up -d --no-build` | New network and volume `fuelfare-release_pgdata`; db `(healthy)`, web `Up` on `127.0.0.1:8000` | `evidence/final/02-up.txt` |
| Image used, no source bind mount | Images `postgres:16` and `fuelfare:1.0`; web container mounts `[]` (none) | `evidence/final/03-config.txt` |
| `check`, migrations, seed | No issues; all migrations applied; no drift; seed loaded (3 trips, 2 garage, 4 vehicles, 9 prices) | `evidence/final/04-checks.txt` |
| Automated tests | `Ran 15 tests ... OK` inside the release image | `evidence/final/05-tests.txt` |
| Persistence: web recreated, db kept | Web `2c9e11425f88` → `f5b2894e1553` (recreated); db `b793fde6d71a` unchanged; Trips 3 / Garage 2 with the same trip names before and after | `evidence/final/06`–`08` |

## Automated tests

`docker compose -f compose.assessment.yaml exec web python manage.py test` runs the 15 tests in `fuelfare/tests.py` against a separate, temporary test database.

| Requirement | Test |
|---|---|
| Valid operation | `test_1_create_trip_through_form` |
| Valid operation (search) | `test_2_vehicle_search_filters_by_make` |
| Invalid form data | `test_3_missing_destination_is_rejected` |
| Service rule rejection (tank) | `test_4_starting_fuel_over_tank_is_rejected` |
| Service rule rejection (zone) | `test_service_rejects_unknown_zone` |
| Transaction success | `test_5_trip_and_stops_save_together` |
| Transaction failure (rollback) | `test_6_failed_stop_rolls_back_the_whole_trip` |
| Authorized request | `test_authorized_driver_can_view_own_trip` |
| Unauthorized request (404) | `test_other_driver_cannot_see_my_trip` |
| DB constraint (unique) | `test_database_blocks_duplicate_garage_entry` |
| DB constraint (protected FK) | `test_vehicle_used_by_a_trip_cannot_be_deleted` |
| Cascade delete | `test_deleting_trip_deletes_its_stops` |
| Service duplicate check | `test_same_car_cannot_be_added_to_garage_twice` |
| Unchanged state after failure | `test_rejected_edit_leaves_trip_unchanged` |
| Regression (Defect 1) | `test_regression_update_trip_reads_tank_from_vehicle` |

**Relationship to earlier QA:** these are the same tests reported in the [Milestone 3 QA report](https://github.com/tobinchisholm-svg/DBAS3200/blob/master/myapp/docs/evidence/DBAS3200_M3_QA_Report.docx). That report also covers the regression proof for Defect 1 and the controlled database-outage drill. They aren't repeated here. The final run confirms that the suite still passes inside the new standalone release image. The only fix since Milestone 3 is the removal of the workshop module listed above.

## Known issues

1. Release runs Django `runserver`. Public use needs gunicorn, `DEBUG=0`, `ALLOWED_HOSTS` and HTTPS.
2. `SECRET_KEY` is hard-coded in `config/settings.py`. `DJANGO_SECRET_KEY` from `.env` isn't read yet.
3. Database outages show a raw 500 page, with no friendly message, retry or alerting.
4. No automated `pg_dump` backup or tested restore. The image archive isn't a backup.
5. Price zones are matched from typed location text. Gas prices are seeded, not imported live.
6. Gas stops can be stored but can't be added in the UI. Route edits delete a trip's stops.
7. FuelFare models aren't registered in Django admin.
8. `fuelfare/reports.py` isn't called by any view.
9. No browser end-to-end or load tests.

## Documentation index

| Document | Path |
|---|---|
| Project README | [../README.md](../README.md) |
| Architecture and data design | [architecture.md](architecture.md) |
| User guide | [user-guide.md](user-guide.md) |
| Operations guide | [operations-guide.md](operations-guide.md) |
| Portfolio summary | [portfolio-summary.md](portfolio-summary.md) |
| Release manifest (this file) | [release-manifest.md](release-manifest.md) |
| Final evidence | [evidence/final/README.md](evidence/final/README.md) |
| Milestone 3 operations runbook (reference) | [DBAS3200 repo](https://github.com/tobinchisholm-svg/DBAS3200/blob/master/myapp/docs/operations-runbook.md) |
| Milestone 3 QA report (reference) | [DBAS3200 repo](https://github.com/tobinchisholm-svg/DBAS3200/blob/master/myapp/docs/evidence/DBAS3200_M3_QA_Report.docx) |
