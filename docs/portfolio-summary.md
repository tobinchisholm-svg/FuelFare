# FuelFare — Portfolio Summary

**Tobin Chisholm** · DBAS 3200 Data-Driven Application Development · NSCC · Fall 2026

## The challenge

Drivers in Nova Scotia pay regulated gas prices that change weekly and differ by price zone. There's no simple way to answer *"what will this trip cost in my car?"* or *"what have I been spending per vehicle?"*. FuelFare answers both. It combines a vehicle's fuel-consumption rating with the price zone where the trip starts and the gas price in effect on the trip date. Then it keeps a trustworthy history: a trip planned last month still shows what it cost then.

The technical challenge was to make that history **reliable**:
- every cost calculated the same way
- each driver's data private to them
- no half-saved trips
- no rule that a race or a direct database write could bypass
- an application that someone else can load and run from an image without building anything

## My contribution

I designed and built FuelFare across the course's three milestones and this final release:

| Stage | What I delivered |
|---|---|
| Database foundation | Domain research, an ERD for eight models, Django models with unique and check constraints, migrations, and an idempotent synthetic seed |
| Application integration | Trip create, list, view, edit and delete; vehicle search ranked by cost per 100 km with a `Subquery` annotation; a garage with per-vehicle spending aggregates; a service layer with explicit transactions; and ownership rules |
| QA and deployment readiness | A 15-test suite mapped to requirements, a reproduced regression, a controlled database-outage drill, a release image tested without a bind mount, and runbooks |
| Final release | A standalone FuelFare repository, a new release image, the architecture, user and operations guides, the release manifest, and fresh verification evidence |

## Technologies

Python 3.12 · Django 5.2 (class-based views, ModelForms, ORM, migrations, auth) · PostgreSQL 16 (constraints, foreign keys, transactions) · psycopg 3 · Docker and Docker Compose (health checks, named volumes, image archives) · Git and GitHub (tags, release manifests) · Mermaid (diagrams) · PowerShell on Windows 11 with WSL 2

## A technical challenge I resolved: Defect 1

**Problem:** I moved `tank_litres` from the driver's garage entry to the vehicle, because tank size is a property of the vehicle model (migration `0002`). Afterwards, editing a trip crashed with `AttributeError: 'GarageVehicle' object has no attribute 'tank_litres'`, and so did creating one.

**Diagnosis:** Django's traceback pointed to the starting-fuel rule (rule 12) in `services.py`. My first fix covered `update_trip()`, but creating a trip still crashed, because `save_trip_with_stops()` had the same stale lookup. The old code had a second, quieter failure as well: when a driver had no garage row, the rule was skipped completely, so 60 L could be put into a 50 L tank.

**Fix:** both service functions now read `vehicle.tank_litres`, and the error message names the vehicle and its tank size.

**Proof:** I put the broken code back and wrote `test_regression_update_trip_reads_tank_from_vehicle`. It failed on the old code and passed on the fix, and the full suite stayed green. The test is still in the suite and runs in every final test run. (The original failing and passing transcripts are in the [Milestone 3 evidence](https://github.com/tobinchisholm-svg/DBAS3200/tree/master/myapp/docs/evidence/m3), along with the [defect log](https://github.com/tobinchisholm-svg/DBAS3200/blob/master/myapp/docs/defect-log.md).)

**What I learned:** when a model field moves, search the whole project for the old name, and give every business rule its own test so a refactor can't silently remove it.

## Evidence

| Claim | Evidence |
|---|---|
| The release runs from an image with no build or source bind mount | [Final evidence](evidence/final/README.md) `01`–`03` |
| Migrations are applied with no drift; synthetic seed loads | Final evidence `04` |
| All 15 automated tests pass inside the release image | Final evidence `05`; [test matrix](release-manifest.md#automated-tests) |
| Data survives replacing the web container | Final evidence `06`–`08` |
| Drivers can't see each other's data; trips and stops commit or roll back together; constraints hold | Tests in `fuelfare/tests.py` (see the test matrix) |
| Earlier QA, regression proof and outage recovery | [Milestone 3 QA report](https://github.com/tobinchisholm-svg/DBAS3200/blob/master/myapp/docs/evidence/DBAS3200_M3_QA_Report.docx), [M3 evidence](https://github.com/tobinchisholm-svg/DBAS3200/tree/master/myapp/docs/evidence/m3) |
| Design and data model | [Architecture and data design](architecture.md) |

## Skills demonstrated

- **Relational data design:** normalized schema, choice of `PROTECT` vs `CASCADE`, and deliberate denormalization (price snapshots) for historical accuracy
- **Data integrity in depth:** service-level rules backed by database unique and check constraints, with `IntegrityError` handled for concurrent requests
- **Transactions:** an explicit `transaction.atomic()` boundary around multi-row writes, proven with rollback tests
- **Advanced ORM:** `Subquery` with `OuterRef`, `ExpressionWrapper`, filtered `Count`/`Sum` aggregates, `select_related`/`prefetch_related`
- **Secure-by-default access:** login-required views and per-user querysets that return 404 for other drivers' records
- **Testing and debugging:** a requirement-mapped test matrix, regression testing, and traceback-driven diagnosis
- **Containerized delivery and operations:** environment-based configuration, health checks, named volumes, image archives, an operations guide, and persistence drills
- **Professional documentation:** README, architecture, user and operations guides, and a release manifest
