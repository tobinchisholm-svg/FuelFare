# Final Release Evidence

Capture these from the repository root. `compose.assessment.yaml` already uses image `fuelfare:1.0` and project name `fuelfare-release`. Save every transcript as UTF-8 (`Out-File -Encoding utf8`). PowerShell 5.1's default `>` writes UTF-16, which shows up as spaced-out text on GitHub.

Never include `.env` contents or passwords in a transcript.

```powershell
$f = "compose.assessment.yaml"
$out = "docs\evidence\final"

# 0. Build and save the final image (stop the dev stack first)
docker compose stop
docker build -t fuelfare:1.0 .
docker image inspect fuelfare:1.0 --format "{{.Id}}" | Out-File -Encoding utf8 "$out\00-image-id.txt"
docker save -o fuelfare-image.tar fuelfare:1.0
(Get-Item fuelfare-image.tar).Length | Out-File -Encoding utf8 -Append "$out\00-image-id.txt"

# 1. Prove it loads from the archive (remove the local tag first so the load is real)
docker image rm fuelfare:1.0
docker load -i fuelfare-image.tar 2>&1 | Out-File -Encoding utf8 "$out\01-load.txt"

# 2. Start without building
docker compose -f $f up -d --no-build 2>&1 | Out-File -Encoding utf8 "$out\02-up.txt"
docker compose -f $f ps 2>&1 | Out-File -Encoding utf8 -Append "$out\02-up.txt"

# 3. Resolved config: shows image, no build, no bind mount (check it has no secrets before committing)
docker compose -f $f config --images 2>&1 | Out-File -Encoding utf8 "$out\03-config.txt"
docker inspect fuelfare-release-web-1 --format "{{json .Mounts}}" 2>&1 | Out-File -Encoding utf8 -Append "$out\03-config.txt"

# 4. Migrate, verify, seed
& { docker compose -f $f exec web python manage.py migrate
    docker compose -f $f exec web python manage.py migrate --check; "migrate --check exit code: $LASTEXITCODE"
    docker compose -f $f exec web python manage.py makemigrations --check --dry-run
    docker compose -f $f exec web python manage.py check
    docker compose -f $f exec web python -m django --version
    docker compose -f $f exec web python manage.py seed_fuelfare } 2>&1 | Out-File -Encoding utf8 "$out\04-checks.txt"

# 5. Automated tests inside the release image
& { docker compose -f $f exec web python manage.py test -v 2
  } 2>&1 | Out-File -Encoding utf8 "$out\05-tests.txt"

# 6. Persistence: record state, create a marker trip in the browser named "Final persistence check", then:
$count = "from fuelfare.models import Trip, GarageVehicle; print('Trips:', Trip.objects.count(), 'Garage:', GarageVehicle.objects.count()); print(list(Trip.objects.values_list('name', flat=True)))"
& { docker compose -f $f ps -q web; docker compose -f $f ps -q db
    docker compose -f $f exec web python manage.py shell -c $count } 2>&1 | Out-File -Encoding utf8 "$out\06-persist-before.txt"

# 7. Recreate only the web container
docker compose -f $f up -d --no-build --no-deps --force-recreate web 2>&1 | Out-File -Encoding utf8 "$out\07-recreate-web.txt"

# 8. Same data, new web container ID, same db container ID
& { docker compose -f $f ps -q web; docker compose -f $f ps -q db
    docker compose -f $f exec web python manage.py shell -c $count } 2>&1 | Out-File -Encoding utf8 "$out\08-persist-after.txt"
```

Optional screenshots: `09-home.png` (the app running), `10-marker-trip-after-recreate.png`.

Then copy the image ID, archive size, versions and results into [../../release-manifest.md](../../release-manifest.md).

| File | Proves |
|---|---|
| `00-image-id.txt` | Final image ID and archive size |
| `01-load.txt` | The archive loads |
| `02-up.txt` | The stack starts with `--no-build`; db healthy |
| `03-config.txt` | Prebuilt image used; only the db volume is mounted, no source bind mount |
| `04-checks.txt` | Checks pass; migrations applied with no drift; synthetic seed loaded |
| `05-tests.txt` | Automated suite results inside the release image |
| `06`–`08` | Web container replaced, db container and data kept |
