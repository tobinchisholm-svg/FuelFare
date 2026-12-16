"""
Load the Nova Scotia Energy Board's regulated self-service prices for the week
of December 11, 2026, and the counties that belong to each zone.

Run with:
    docker compose exec web python manage.py load_board_prices

Safe to run more than once. Run seed_fuelfare first if you also want the sample
vehicles and drivers.

Prices: https://nserbt.ca/sites/default/files/documents/gas/gasprice.pdf
Zones:  https://www.novascotia.ca/just/regulations/regs/ppprice.htm (s. 13)

Colchester and Annapolis counties are split between zones, so they are left out
until their communities are added one at a time.
"""
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from fuelfare.models import FuelType, GasPrice, PriceZone, ZoneArea

WEEK = date(2026, 12, 11)

# Zone number: {fuel: (minimum, maximum)} in cents per litre
PRICES = {
    1: {"Regular": ("151.7", "154.7"), "Premium": ("158.7", "161.7"), "Diesel": ("202.7", "205.7")},
    2: {"Regular": ("152.3", "155.2"), "Premium": ("159.3", "162.2"), "Diesel": ("203.3", "206.2")},
    3: {"Regular": ("152.7", "155.7"), "Premium": ("159.7", "162.7"), "Diesel": ("203.7", "206.7")},
    4: {"Regular": ("152.8", "155.8"), "Premium": ("159.8", "162.8"), "Diesel": ("203.8", "206.8")},
    5: {"Regular": ("152.8", "155.8"), "Premium": ("159.8", "162.8"), "Diesel": ("203.8", "206.8")},
    6: {"Regular": ("153.6", "156.6"), "Premium": ("160.6", "163.6"), "Diesel": ("204.6", "207.6")},
}

# Zone number: (county, community). A blank community means the whole county.
AREAS = {
    1: [("Halifax", ""), ("Hants", "")],
    2: [("Kings", ""), ("Lunenburg", "")],
    3: [("Queens", ""), ("Shelburne", ""), ("Yarmouth", ""), ("Digby", "")],
    4: [("Cumberland", "")],
    5: [("Antigonish", ""), ("Guysborough", ""), ("Guysborough", "Canso"),
        ("Pictou", ""), ("Inverness", "Port Hawkesbury")],
    6: [("Inverness", ""), ("Cape Breton", ""), ("Cape Breton", "Sydney"),
        ("Victoria", ""), ("Richmond", "")],
}


class Command(BaseCommand):
    help = "Load the Energy Board's prices for the week of December 11, 2026."

    @transaction.atomic
    def handle(self, *args, **options):
        for number, fuels in PRICES.items():
            zone, _ = PriceZone.objects.get_or_create(name=f"NS Zone {number}")
            for county, community in AREAS[number]:
                ZoneArea.objects.get_or_create(
                    province="NS", county=county, community=community,
                    defaults={"zone": zone},
                )
            for fuel_name, (minimum, maximum) in fuels.items():
                fuel, _ = FuelType.objects.get_or_create(name=fuel_name)
                GasPrice.objects.update_or_create(
                    zone=zone, fuel_type=fuel, week_start=WEEK,
                    defaults={
                        "min_price_per_litre": Decimal(minimum) / 100,
                        "price_per_litre": Decimal(maximum) / 100,
                        "source": GasPrice.Source.MANUAL,
                    },
                )
        self.stdout.write(self.style.SUCCESS(f"Energy Board prices loaded for {WEEK}."))
