# FuelFare — Operations Guide

How to start, check, diagnose, recover and safely stop the **final release** of FuelFare.

This guide builds on the Milestone 3 [operations runbook](https://github.com/tobinchisholm-svg/DBAS3200/blob/master/myapp/docs/operations-runbook.md), which recorded the original recovery drills. Where this guide differs, it's because the final release is standalone FuelFare with its own image (`fuelfare:1.0`), archive and Compose project name (`fuelfare-release`).

---

## Release at a glance

| Item | Value |
|---|---|
| Compose file | `compose.assessment.yaml` |
| Compose project | `fuelfare-release` |
| Services | `web` (Django, image `fuelfare:1.0`), `db` (`postgres:16`) |
| Image archive | `fuelfare-image.tar` |
| Data volume | `fuelfare-release_pgdata` → `/var/lib/postgresql/data` |
| URL | http://127.0.0.1:8000 (bound to localhost only) |
| Configuration | `.env` (copy of `.env.example`; never committed) |

Every command below uses `-f compose.assessment.yaml`. To save typing in PowerShell:

```powershell
function fc { docker compose -f compose.assessment.yaml @args }
# then: fc ps, fc logs web --tail 40, fc exec web python manage.py check ...
```

## 1. Startup

```powershell
docker compose stop                                   # only if the dev stack is running (frees port 8000)
docker load -i fuelfare-image.tar                        # Loaded image: fuelfare:1.0
docker compose -f compose.assessment.yaml up -d --no-build
docker compose -f compose.assessment.yaml ps          # wait for db "(healthy)" and web "Up"
```

`web` waits for the db health check (`pg_isready`) before starting.

**First start on an empty volume:**

```powershell
docker compose -f compose.assessment.yaml exec web python manage.py migrate
docker compose -f compose.assessment.yaml exec web python manage.py seed_fuelfare
```

## 2. Health checks

Run these after every start, image change or recovery:

| # | Command (`docker compose -f compose.assessment.yaml exec web python manage.py ...`) | Expected |
|---|---|---|
| 1 | `check` | `System check identified no issues (0 silenced).` |
| 2 | `shell -c "from django.db import connection; connection.ensure_connection(); print('Database connection OK')"` | `Database connection OK` |
| 3 | `migrate --check` | No output, exit code 0 (`echo $LASTEXITCODE`) |
| 4 | `makemigrations --check --dry-run` | `No changes detected` |
| 5 | `test fuelfare` | `Ran 15 tests ... OK` |
| 6 | Browser: http://127.0.0.1:8000/vehicles/ | Vehicle list with costs |

Record counts, useful before and after any risky step:

```powershell
docker compose -f compose.assessment.yaml exec web python manage.py shell -c "from fuelfare.models import Trip, GarageVehicle; print('Trips:', Trip.objects.count(), 'Garage:', GarageVehicle.objects.count())"
```

## 3. Diagnosis

Start with `docker compose -f compose.assessment.yaml ps -a`, then the logs:

```powershell
docker compose -f compose.assessment.yaml logs web --tail 100
docker compose -f compose.assessment.yaml logs db --tail 100
```

Read the **last** exception first, then find the first traceback line under `/app/fuelfare/` or `/app/config/`.

| Symptom | Likely cause | Go to |
|---|---|---|
| HTTP 500; log shows `OperationalError ... 'db'` | Database container stopped or not ready | Recovery A |
| Browser can't connect | Web container stopped, wrong stack running, or port clash | Recovery B |
| `port is already allocated` | The dev stack is still running on 8000 | `docker compose stop`, then start again |
| `password authentication failed` | The volume was created with different credentials than `.env` | Recovery C |
| `No such image: fuelfare:1.0` / `pull access denied` | The archive hasn't been loaded | `docker load -i fuelfare-image.tar` |
| Demo users can't log in | `FUELFARE_DEMO_PASSWORD` was missing when the seed ran | Recovery D |
| Business-rule messages in forms | Expected behaviour, not a fault | [User guide](user-guide.md#validation-messages) |

Never paste `.env` contents, passwords or connection strings into issues, logs or commits.

## 4. Recovery

**A. Database stopped or crashed**

```powershell
docker compose -f compose.assessment.yaml start db
docker compose -f compose.assessment.yaml ps      # wait for (healthy)
```

Pages recover without restarting web. The Milestone 3 outage drill proved this: the trip and garage counts were the same before and after ([M3 outage evidence](https://github.com/tobinchisholm-svg/DBAS3200/tree/master/myapp/docs/evidence/m3)).

**B. Web stopped, broken or needing a new image: replace web only**

```powershell
docker compose -f compose.assessment.yaml up -d --no-build --no-deps --force-recreate web
```

`--no-deps` keeps the db container as it is. The web container holds no data, so replacing it is always safe. Re-run the health checks afterwards.

**C. Credentials don't match the volume**

PostgreSQL only reads `POSTGRES_USER` / `POSTGRES_PASSWORD` when it first creates the volume. Don't delete the volume. Change the password inside PostgreSQL to match `.env`:

```powershell
docker compose -f compose.assessment.yaml exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
# then in psql:  ALTER USER <user> WITH PASSWORD '<value from .env>';
```

**D. Demo login doesn't work**

```powershell
docker compose -f compose.assessment.yaml exec web python manage.py changepassword sample_driver
```

Or set `FUELFARE_DEMO_PASSWORD` in `.env`, recreate web (step B) so it reads the new value, and run `seed_fuelfare` again.

**E. Escalation**

1. Capture `ps -a` and the last 100 lines of the `web` and `db` logs, with no secrets.
2. Restart only the affected service, then re-run the health checks.
3. If it still fails, record the symptom, the steps tried and the log excerpt as a GitHub issue on this repository.
4. Never touch volumes while diagnosing.

## 5. Data persistence and backup

- All trips, users and garage data live in the `fuelfare-release_pgdata` volume. Stopping, removing or recreating containers doesn't affect it.
- **The image archive isn't a backup.** `fuelfare-image.tar` holds Python, Django and FuelFare's code. Loading it on a new machine gives a working app with an **empty** database.
- To make a manual backup before risky work (not automated):

  ```powershell
  docker compose -f compose.assessment.yaml exec db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /tmp/fuelfare-backup.sql'
  docker compose -f compose.assessment.yaml cp db:/tmp/fuelfare-backup.sql ..\fuelfare-backup.sql
  ```

  The dump is written inside the container and then copied out. Redirecting with `>` in Windows PowerShell 5.1 would save it as UTF-16, which `psql` can't restore.

  The example saves the backup one folder **above** the repository because `.gitignore` doesn't cover `.sql` files. Restoring from a backup hasn't been tested yet.

## 6. Safe shutdown

```powershell
docker compose -f compose.assessment.yaml stop    # pause: containers and data kept
docker compose -f compose.assessment.yaml down    # remove containers: data volume kept
```

> **Never run `docker compose down -v`, `docker volume rm` or `docker system prune --volumes`.** They permanently delete the database volume.

To start again after `stop` or `down`, use the Startup step without `migrate` or `seed_fuelfare`.

## 7. Development stack vs. release stack

| | Development | Release |
|---|---|---|
| File | `compose.yaml` | `compose.assessment.yaml` |
| Web image | Built from source | `fuelfare:1.0`, `--no-build`, `pull_policy: never` |
| Source bind mount | Yes (`.:/app`) | No |
| Volume | `<folder>_pgdata` | `fuelfare-release_pgdata` |
| Port | 8000 | 8000. Only one stack can run at a time. |
