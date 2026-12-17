"""
Load every gas and diesel vehicle from Natural Resources Canada's fuel
consumption ratings (1995 to 2026).

Run with:
    docker compose exec web python manage.py load_vehicles

Safe to run more than once. To add a new model year, download its English CSV
from the page below, put it in fuelfare/data/vehicles/, and run this again.
https://open.canada.ca/data/en/dataset/98f1a129-f628-4ce4-b24d-6f16bf24dd64

Use the 5-cycle file for 1995 to 2014. The 2-cycle ratings are too low.
"""
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import CommandError
from django.db import transaction

from fuelfare.models import FuelType, Update, Vehicle
from fuelfare.updates import UpdateCommand

VEHICLES_FOLDER = Path(__file__).resolve().parents[2] / "data" / "vehicles"

# Ethanol (E) and natural gas (N) are skipped because there are no prices for them.
FUELS = {"X": "Regular", "Z": "Premium", "D": "Diesel"}

KEY_FIELDS = ["year", "make", "model", "engine_litres", "cylinders", "transmission", "fuel_type"]
RATING_FIELDS = ["city_l_100km", "highway_l_100km", "combined_l_100km"]


def read_rows(path):
    """Yield one dictionary per row. Some of the files aren't UTF-8."""
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    for row in csv.DictReader(text.splitlines()):
        yield {name: " ".join((value or "").split()) for name, value in row.items() if name}


def build_vehicle(row, fuel_types):
    return Vehicle(
        year=int(row["Model year"]),
        make=row["Make"],
        model=row["Model"],
        engine_litres=Decimal(row["Engine size (L)"]),
        cylinders=int(row["Cylinders"]),
        transmission=row["Transmission"],
        fuel_type=fuel_types[row["Fuel type"]],
        city_l_100km=Decimal(row["City (L/100 km)"]),
        highway_l_100km=Decimal(row["Highway (L/100 km)"]),
        combined_l_100km=Decimal(row["Combined (L/100 km)"]),
    )


class Command(UpdateCommand):
    kind = Update.Kind.VEHICLES
    help = "Load vehicles from Natural Resources Canada's fuel consumption ratings."

    @transaction.atomic
    def update(self, **options):
        files = sorted(VEHICLES_FOLDER.glob("*.csv"))
        if not files:
            raise CommandError(f"No CSV files found in {VEHICLES_FOLDER}.")

        fuel_types = {
            code: FuelType.objects.get_or_create(name=name)[0] for code, name in FUELS.items()
        }
        vehicles = {}
        skipped = 0
        for path in files:
            for number, row in enumerate(read_rows(path), start=2):
                try:
                    if row["Fuel type"] not in FUELS:
                        skipped += 1
                        continue
                    vehicle = build_vehicle(row, fuel_types)
                except (KeyError, ValueError, InvalidOperation) as error:
                    raise CommandError(
                        f"{path.name} line {number} couldn't be read. Nothing was saved."
                    ) from error
                key = tuple(getattr(vehicle, field) for field in KEY_FIELDS)
                # A few vehicles are listed twice with different ratings. Keep the
                # higher one, so a trip's cost isn't underestimated.
                other = vehicles.get(key)
                if other is None or vehicle.combined_l_100km > other.combined_l_100km:
                    vehicles[key] = vehicle

        Vehicle.objects.bulk_create(
            vehicles.values(),
            batch_size=2000,
            update_conflicts=True,
            unique_fields=KEY_FIELDS,
            update_fields=RATING_FIELDS,
        )
        # Sample vehicles from seed_fuelfare are the only ones with a tank size. Remove
        # any that aren't real versions, unless a driver is using them.
        for sample in Vehicle.objects.filter(
            tank_litres__isnull=False, garage_entries=None, trips=None
        ):
            if tuple(getattr(sample, field) for field in KEY_FIELDS) not in vehicles:
                sample.delete()

        return f"{len(vehicles)} vehicles loaded. {skipped} ethanol and natural gas rows skipped."
