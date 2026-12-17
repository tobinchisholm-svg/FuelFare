"""
Start FuelFare on an online host, like Render. Don't use this on your own computer.

It updates the database, loads the data the first time, keeps gas prices up to date,
and then runs the site with gunicorn.
"""
import os
import subprocess

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand

from fuelfare.models import Vehicle, ZoneArea
from fuelfare.services import add_to_garage

# Same schedule as the prices service in compose.yaml
PRICE_CHECKS = (
    "while true; do "
    "if python manage.py update_prices; then sleep 10800; else sleep 600; fi; "
    "done"
)


ADMIN_USERNAME = "fuelfare_admin"


class Command(BaseCommand):
    help = "Set up the database if needed, then run FuelFare online."

    def add_arguments(self, parser):
        parser.add_argument("--setup-only", action="store_true", help="Don't start the site.")

    def handle(self, *args, **options):
        call_command("migrate", interactive=False)
        # Every command here is safe to repeat, so a setup that was cut off starts over.
        if Vehicle.objects.count() < 20000 or ZoneArea.objects.count() < 2000:
            self.set_up()
        self.set_demo_password()
        self.set_up_admin()
        if options["setup_only"]:
            return

        subprocess.Popen(["sh", "-c", PRICE_CHECKS])
        port = os.environ.get("PORT", "10000")
        # Replaces this process, so the host can tell if the site stops.
        os.execvp("gunicorn", [
            "gunicorn", "config.wsgi", "--bind", f"0.0.0.0:{port}",
            "--workers", "1", "--threads", "8", "--timeout", "60", "--access-logfile", "-",
        ])

    def set_demo_password(self):
        """Use the current FUELFARE_DEMO_PASSWORD, even if it was added after the first start."""
        password = os.environ.get("FUELFARE_DEMO_PASSWORD")
        if not password:
            self.stdout.write("FUELFARE_DEMO_PASSWORD is blank, so the sample drivers can't log in.")
            return
        names = ["sample_driver", "sample_commuter"]
        for driver in get_user_model().objects.filter(username__in=names):
            # Saving a password logs people out, so only do it when it's different.
            if not driver.check_password(password):
                driver.set_password(password)
                driver.save()

    def set_up_admin(self):
        """Make the admin login from FUELFARE_ADMIN_PASSWORD. Free hosts have no terminal for it."""
        password = os.environ.get("FUELFARE_ADMIN_PASSWORD")
        if not password:
            self.stdout.write("FUELFARE_ADMIN_PASSWORD is blank, so no admin login was set up.")
            return
        try:
            validate_password(password)
            if password == os.environ.get("FUELFARE_DEMO_PASSWORD"):
                raise ValidationError("It can't be the same as FUELFARE_DEMO_PASSWORD.")
        except ValidationError as error:
            problems = " ".join(error.messages)
            self.stdout.write(f"FUELFARE_ADMIN_PASSWORD wasn't used. {problems}")
            return
        admin, _ = get_user_model().objects.get_or_create(username=ADMIN_USERNAME)
        admin.is_staff = admin.is_superuser = admin.is_active = True
        if not admin.check_password(password):
            admin.set_password(password)
        admin.save()

    def set_up(self):
        for command in ["seed_fuelfare", "load_board_prices", "load_places", "load_vehicles"]:
            self.stdout.write(f"Running {command}...")
            call_command(command)
        # A second car, so Trip Results has something to compare.
        driver = get_user_model().objects.get(username="sample_driver")
        if driver.garage_vehicles.count() < 2:
            elantra = Vehicle.objects.get(
                year=2013, make="Hyundai", model="Elantra", transmission="AS6"
            )
            add_to_garage(driver, elantra, nickname="Family Elantra", tank_litres=48)
