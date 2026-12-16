"""
Load every community in Nova Scotia with its county and price zone.

Run with:
    docker compose exec web python manage.py load_places

Safe to run more than once. The list is in fuelfare/data/ns_places.csv. To fix a
zone, change it in that file and run this again.

Names, counties, and coordinates come from the Canadian Geographical Names
Database (Open Government Licence - Canada). Zones follow section 13 of the
Petroleum Products Pricing Regulations. Places with something in the "check"
column are close to a zone boundary, so their zone is a best estimate.
"""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from fuelfare.models import PriceZone, ZoneArea

PLACES_FILE = Path(__file__).resolve().parents[2] / "data" / "ns_places.csv"


class Command(BaseCommand):
    help = "Load Nova Scotia communities and their price zones."

    @transaction.atomic
    def handle(self, *args, **options):
        with PLACES_FILE.open(encoding="utf-8-sig", newline="") as file:
            places = list(csv.DictReader(file))

        zones = {
            number: PriceZone.objects.get_or_create(name=f"NS Zone {number}")[0]
            for number in {place["zone"] for place in places}
        }
        # Adds new places, and updates the zone and position of ones that already exist.
        ZoneArea.objects.bulk_create(
            [
                ZoneArea(
                    zone=zones[place["zone"]], province="NS",
                    county=place["county"], community=place["name"],
                    latitude=float(place["latitude"]), longitude=float(place["longitude"]),
                )
                for place in places
            ],
            update_conflicts=True,
            unique_fields=["province", "county", "community"],
            update_fields=["zone", "latitude", "longitude"],
        )
        self.stdout.write(self.style.SUCCESS(f"{len(places)} places loaded."))
