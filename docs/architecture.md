# FuelFare — Architecture and Data Design

This document explains how FuelFare is put together: the running components, the data model, where business rules and transactions live, and the main design decisions with their reasons.

---

## 1. Component diagram

```mermaid
flowchart LR
    B["Browser<br/>(driver)"] -- "HTTP<br/>127.0.0.1:8000" --> W

    subgraph Compose["Docker Compose project (fuelfare-release)"]
        subgraph W["web container — image fuelfare:1.0"]
            direction TB
            U["URLconf<br/>config/urls.py + fuelfare/urls.py"]
            V["Views<br/>fuelfare/views.py<br/>(login + ownership mixins)"]
            F["Forms<br/>fuelfare/forms.py"]
            S["Services<br/>fuelfare/services.py<br/>(business rules + transactions)"]
            M["Models / ORM<br/>fuelfare/models.py"]
            U --> V
            V --> F
            V --> S
            V -- "read-only queries" --> M
            S --> M
        end
        D["db container<br/>PostgreSQL 16<br/>constraints + FKs"]
        M -- "SQL over host 'db':5432" --> D
    end

    D --> VOL[("pgdata named volume<br/>/var/lib/postgresql/data")]
    ENV[".env (not committed)"] -. "settings + secrets" .-> W
    ENV -. "DB name, user, password" .-> D
```

| Component | Responsibility |
|---|---|
| Browser | Server-rendered HTML pages. No client-side JavaScript framework. |
| URLconf | Sends `/vehicles/`, `/garage/...` and `/trips/...` to FuelFare views. Sends `/accounts/` to Django's built-in login and logout, and `/admin/` to the Django admin. The home page is a plain `TemplateView`. |
| Views | Class-based views. `DriverTripMixin` and `DriverGarageMixin` require login and filter every queryset to `request.user`. |
| Forms | `TripForm`, `GarageVehicleForm` and `VehicleSearchForm` check input types and required fields. |
| Services | `save_trip_with_stops`, `update_trip`, `find_zone`, `calculate_cost` and `add_to_garage`. Business rules live here, and so does every multi-row write. |
| Models / ORM | Eight FuelFare models plus Django's built-in User, declared constraints and relationships. |
| PostgreSQL | The final authority on integrity: unique, check and foreign-key constraints. |
| `pgdata` volume | The only place data persists. The web container holds no state. |

**Deployment views:** in the **release stack** (`compose.assessment.yaml`), the web image is loaded from `fuelfare-image.tar` and started with `--no-build`, with no source bind mount. In the **development stack** (`compose.yaml`), the image is built from source and the source folder is bind-mounted into `/app`.

## 2. Request flow: planning a trip

```mermaid
sequenceDiagram
    actor Driver
    participant View as TripCreateView
    participant Form as TripForm
    participant Svc as services.py
    participant DB as PostgreSQL

    Driver->>View: POST /trips/new/
    View->>Form: is_valid()
    alt form invalid (e.g. missing destination)
        Form-->>Driver: page re-rendered with field errors, nothing saved
    end
    View->>Svc: find_zone(start_location)
    Svc->>DB: SELECT zone areas (communities, then counties)
    View->>Svc: save_trip_with_stops(user, zone, ...)
    Svc->>DB: SELECT latest gas price ≤ trip_date
    Note over Svc: Rules checked BEFORE any write:<br/>distance > 0, people ≥ 1,<br/>price exists (rule 9),<br/>starting fuel ≤ tank (rule 12)
    alt rule broken
        Svc-->>View: TripSaveError
        View-->>Driver: form error message, nothing saved
    end
    Svc->>DB: BEGIN (transaction.atomic)
    Svc->>DB: INSERT trip
    Svc->>DB: INSERT each fuel stop
    Svc->>DB: COMMIT (or ROLLBACK if any insert fails)
    View-->>Driver: 302 → /trips/<id>/
```

## 3. Entity-relationship diagram

This ERD matches the current models after migration `fuelfare 0002`, which moved `tank_litres` from `GarageVehicle` to `Vehicle`.
```mermaid
erDiagram
    USER ||--o{ GARAGE_VEHICLE : "saves"
    VEHICLE ||--o{ GARAGE_VEHICLE : "is saved as"
    USER ||--o{ TRIP : "records"
    VEHICLE ||--o{ TRIP : "is used on"
    FUEL_TYPE ||--o{ VEHICLE : "powers"
    FUEL_TYPE ||--o{ GAS_PRICE : "is priced in"
    PRICE_ZONE ||--o{ GAS_PRICE : "has"
    PRICE_ZONE ||--o{ ZONE_AREA : "covers"
    PRICE_ZONE ||--o{ TRIP : "is starting zone for"
    PRICE_ZONE ||--o{ TRIP_FUEL_STOP : "prices"
    TRIP ||--o{ TRIP_FUEL_STOP : "includes"

    USER {
        bigint id PK
        varchar username UK "Django built-in auth user"
    }
    FUEL_TYPE {
        bigint id PK
        varchar name UK "Regular, Premium, Diesel"
    }
    VEHICLE {
        bigint id PK
        bigint fuel_type_id FK
        smallint year
        varchar make
        varchar model
        decimal engine_litres
        smallint cylinders
        varchar transmission
        decimal city_l_100km "> 0"
        decimal highway_l_100km "> 0"
        decimal combined_l_100km "> 0; used for trip cost"
        decimal tank_litres "optional; > 0"
    }
    PRICE_ZONE {
        bigint id PK
        varchar name UK "e.g. NS Zone 5"
        text description
    }
    ZONE_AREA {
        bigint id PK
        bigint zone_id FK
        varchar province "default NS"
        varchar county
        varchar community "blank = whole county"
    }
    GAS_PRICE {
        bigint id PK
        bigint zone_id FK
        bigint fuel_type_id FK
        date week_start
        decimal price_per_litre "> 0"
        varchar source "manual | import"
        timestamp updated_at
    }
    GARAGE_VEHICLE {
        bigint id PK
        bigint user_id FK
        bigint vehicle_id FK
        varchar nickname "optional"
    }
    TRIP {
        bigint id PK
        bigint user_id FK
        bigint vehicle_id FK
        bigint zone_id FK "starting zone"
        varchar name
        text description
        varchar start_location
        varchar destination
        decimal distance_km "one way; > 0"
        boolean is_round_trip
        smallint people_count ">= 1"
        decimal starting_fuel_litres "optional; >= 0"
        decimal price_per_litre "snapshot; > 0"
        decimal litres_used "snapshot; > 0"
        decimal total_cost "snapshot; > 0"
        date trip_date
        timestamp created_at
    }
    TRIP_FUEL_STOP {
        bigint id PK
        bigint trip_id FK
        bigint zone_id FK
        smallint stop_order ">= 1; unique per trip"
        varchar station_name
        varchar address
        decimal km_from_start ">= 0"
        decimal litres_to_buy "> 0"
        decimal price_per_litre "snapshot; > 0"
    }
```

## 4. Model relationships and integrity rules

| Relationship | On delete | Why |
|---|---|---|
| Vehicle → FuelType | `PROTECT` | A fuel type in use can't disappear. |
| GasPrice → PriceZone, FuelType | `PROTECT` | Prices must always belong to a real zone and fuel. |
| ZoneArea → PriceZone | `PROTECT` | A zone that still covers areas can't be deleted. |
| GarageVehicle → User | `CASCADE` | Deleting a driver removes their garage. |
| GarageVehicle → Vehicle | `PROTECT` | A catalogue vehicle that someone has saved can't be deleted. |
| Trip → User | `CASCADE` | Deleting a driver removes their trips. |
| Trip → Vehicle, PriceZone | `PROTECT` | Trip history must keep its vehicle and zone. |
| TripFuelStop → Trip | `CASCADE` | Stops belong to their trip and go with it. |
| TripFuelStop → PriceZone | `PROTECT` | Each stop keeps the zone it was priced in. |

**Unique constraints:** `unique_vehicle_configuration` (year, make, model, engine, cylinders, transmission, fuel type); `unique_zone_area` (province, county, community); `unique_gas_price_per_week` (zone, fuel type, week); `unique_garage_vehicle_per_user` (user, vehicle); `unique_stop_order_per_trip` (trip, stop order); unique names for FuelType and PriceZone.

**Check constraints:** all fuel ratings, tank size, gas prices, trip distance, litres, cost, stop litres and stop prices must be above 0. `people_count` must be at least 1. Starting fuel and `km_from_start` can't be negative. `stop_order` must be at least 1. `source` must be `manual` or `import`.

## 5. Service and transaction boundary

Every business rule, and every create or edit that needs one, goes through `fuelfare/services.py`. Simple single-record changes with no rule attached use Django's generic views directly: renaming or removing a garage entry, and deleting a trip. Django runs the trip's cascading stop delete in its own transaction.

| Service function | Rules enforced | Transaction |
|---|---|---|
| `save_trip_with_stops()` | Distance > 0; people ≥ 1; a gas price exists on or before the trip date (rule 9); starting fuel ≤ the vehicle's tank (rule 12); litres and cost calculated and rounded to the cent | `transaction.atomic()` wraps the trip INSERT and every stop INSERT. If any stop fails, the trip is rolled back too. |
| `update_trip()` | Rule 12 re-checked. If a route field changed (vehicle, start, destination, distance, round trip, date), the zone, price, litres and cost are recalculated (rule 10). | `atomic()` wraps the trip UPDATE and the deletion of its now-outdated stops. |
| `find_zone()` | The start location must match a known community (checked first) or county | Read-only |
| `calculate_cost()` | A gas price must exist | Read-only |
| `add_to_garage()` | One of each vehicle per driver | `atomic()` around the INSERT. An `IntegrityError` from the unique constraint (two requests at once) is turned into the same friendly `GarageError`. |

**Layered enforcement:** each important rule is checked in two places. The service gives the driver a clear message. The database constraint stops anything that gets past the service (the admin site, the shell, or two requests at once). Tests cover both layers (see the [test matrix](release-manifest.md#automated-tests)).

**Errors:** services raise `TripSaveError` or `GarageError`. Views catch these and show them as form errors, so a rejected rule produces a message, not a 500.

## 6. Major design decisions

| Decision | Reason | Trade-off |
|---|---|---|
| **Store a price snapshot on each trip** (`price_per_litre`, `litres_used`, `total_cost`) | A past trip should show what it actually cost, even after prices change. | Stored values are deliberately denormalized. Edits that change the route recalculate them. |
| **A service layer for rules and writes** | Keeps business rules in one place that views, tests and the seed can share. Makes the transaction boundary explicit. | One more layer than plain Django CRUD views. |
| **Database constraints behind every service check** | The database is the last line of defence against races and writes that bypass the app. | Each rule is written twice and needs tests at both layers. |
| **Ownership through filtered querysets** | Another driver's record is simply not found (404), so the app never reveals that it exists. | Every new view must use a driver mixin. |
| **Match price zones from typed text** | Simple, testable, and works offline without a geocoding API. | Locations must include a known name. GPS or address lookup would be better. |
| **`PROTECT` on catalogue and pricing foreign keys** | Reference data can't vanish from under saved trips and garages. | Retiring old vehicles or prices needs a deliberate clean-up. |
| **Move `tank_litres` to `Vehicle`** (migration 0002) | Tank size is a property of the vehicle model, not of a driver's garage entry. This allows rule 12 for vehicles not in a garage. | Caused Defect 1, which is now fixed and regression-tested ([portfolio summary](portfolio-summary.md#a-technical-challenge-i-resolved-defect-1)). |
| **Configuration from environment variables** | No secrets in Git. The same image runs anywhere with a different `.env`. | Operators must create `.env` before the first start. |
| **Stateless web container, named volume for data** | The web container can be replaced or upgraded without losing data. Proven by the persistence check in the [final evidence](evidence/final/README.md). | The volume isn't a backup. That needs `pg_dump`. |
| **Release as an image archive, no build or bind mount** | The assessor runs exactly the tested artefact, with no build tools or source needed. | Each release needs a new image tag and archive. |
