"""
Read the Energy Board's current price PDF and save the prices.

Run with:
    docker compose exec web python manage.py update_prices

Options:
    --dry-run          show the prices without saving them
    --file prices.pdf  read a saved PDF instead of downloading the current one

Safe to run as often as you like. If anything looks wrong, nothing is saved and
FuelFare keeps using the prices it has.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fuelfare.board_prices import BoardPriceError, download_pdf, parse_prices, pdf_to_text
from fuelfare.models import FuelType, GasPrice, PriceZone


class Command(BaseCommand):
    help = "Save the current gas prices from the Nova Scotia Energy Board's PDF."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Don't save anything.")
        parser.add_argument("--file", type=Path, help="Read this PDF instead of downloading.")

    def handle(self, *args, **options):
        try:
            pdf = options["file"].read_bytes() if options["file"] else download_pdf()
            effective, prices = parse_prices(pdf_to_text(pdf))
        except (BoardPriceError, OSError) as error:
            raise CommandError(f"{error} No prices were changed.") from error

        self.stdout.write(f"Prices effective {effective} (cents per litre):")
        for (zone, fuel), (low, high) in sorted(prices.items()):
            self.stdout.write(f"  Zone {zone} {fuel:<8} {low} to {high}")

        if options["dry_run"]:
            self.stdout.write("Dry run: nothing was saved.")
            return
        changed = self.save(effective, prices)
        if changed:
            self.stdout.write(self.style.SUCCESS(f"{changed} prices saved."))
        else:
            self.stdout.write(self.style.SUCCESS("Already up to date."))

    @transaction.atomic
    def save(self, effective, prices):
        """Save the prices that are new or different, and return how many there were."""
        changed = 0
        for (zone_number, fuel_name), (low, high) in prices.items():
            zone, _ = PriceZone.objects.get_or_create(name=f"NS Zone {zone_number}")
            fuel, _ = FuelType.objects.get_or_create(name=fuel_name)
            values = {"min_price_per_litre": low / 100, "price_per_litre": high / 100}
            if GasPrice.objects.filter(
                zone=zone, fuel_type=fuel, week_start=effective, **values
            ).exists():
                continue
            GasPrice.objects.update_or_create(
                zone=zone, fuel_type=fuel, week_start=effective,
                defaults={**values, "source": GasPrice.Source.IMPORT},
            )
            changed += 1
        return changed
