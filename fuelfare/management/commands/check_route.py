"""
Check that driving routes work, and show why if they don't.

Run with:
    docker compose exec web python manage.py check_route
    docker compose exec web python manage.py check_route "Canso" "Halifax"
"""
from django.core.management.base import BaseCommand, CommandError

from fuelfare.driving import RouteError, find_route


class Command(BaseCommand):
    help = "Look up one driving route."

    def add_arguments(self, parser):
        parser.add_argument("start", nargs="?", default="Port Hawkesbury")
        parser.add_argument("destination", nargs="?", default="Antigonish, Antigonish County")

    def handle(self, *args, **options):
        try:
            route = find_route(options["start"], options["destination"])
        except RouteError as error:
            raise CommandError(f"{error} The reason is in the line above, if there is one.")
        self.stdout.write(self.style.SUCCESS(
            f"{options['start']} to {options['destination']}: {route.km} km, "
            f"{route.minutes} minutes, {len(route.line)} points on the map."
        ))
