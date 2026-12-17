"""The data FuelFare can update, from the terminal or the Updates page in the admin site."""
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from .models import Update

# Update.Kind: the command that does it
COMMANDS = {
    Update.Kind.PRICES: "update_prices",
    Update.Kind.PLACES: "load_places",
    Update.Kind.VEHICLES: "load_vehicles",
}


def record_update(kind, message, worked):
    values = {"last_run": timezone.now(), "worked": worked, "message": message}
    if worked:
        values["last_worked"] = values["last_run"]
    Update.objects.update_or_create(kind=kind, defaults=values)


class UpdateCommand(BaseCommand):
    """
    A command that remembers how its last run went, for the Updates page.

    update() does the work and returns a message, or None to leave no record.
    """
    kind = None

    def handle(self, *args, **options):
        try:
            message = self.update(**options)
        except CommandError as error:
            if not options.get("dry_run"):
                record_update(self.kind, str(error), worked=False)
            raise
        if message:
            record_update(self.kind, message, worked=True)
            self.stdout.write(self.style.SUCCESS(message))
