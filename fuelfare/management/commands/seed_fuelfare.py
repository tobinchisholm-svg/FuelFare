"""
Seed FuelFare with realistic, synthetic sample data.

Run with:
    docker compose exec web python manage.py seed_fuelfare

Safe to run more than once: get_or_create / update_or_create find existing
rows instead of creating duplicates. All values are sample data for testing,
not official ratings or regulated prices.
"""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from fuelfare.models import (
    FuelType,
    GarageVehicle,
    GasPrice,
    PriceZone,
    Trip,
    TripFuelStop,
    Vehicle,
    ZoneArea,
)

import os

WEEK = date(2026, 11, 6)
CENT = Decimal("0.01")


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class Command(BaseCommand):
    help = "Load synthetic sample data for FuelFare."

    @transaction.atomic
    def handle(self, *args, **options):
        # Fuel types
        regular, _ = FuelType.objects.get_or_create(name="Regular")
        premium, _ = FuelType.objects.get_or_create(name="Premium")
        diesel, _ = FuelType.objects.get_or_create(name="Diesel")

        # Price zones
        zone1, _ = PriceZone.objects.get_or_create(
            name="NS Zone 1",
            defaults={"description": "Halifax, Hants, and southern Colchester"},
        )
        zone5, _ = PriceZone.objects.get_or_create(
            name="NS Zone 5",
            defaults={"description": "Pictou, Antigonish, Guysborough, and the "
                      "Port Hawkesbury area"},
        )
        zone6, _ = PriceZone.objects.get_or_create(
            name="NS Zone 6",
            defaults={"description": "Most of Cape Breton Island"},
        )

        # Zone areas (Inverness County is split between zones 5 and 6)
        areas = [
            (zone1, "Halifax", ""),
            (zone5, "Antigonish", ""),
            (zone5, "Inverness", "Port Hawkesbury"),
            (zone6, "Inverness", ""),
            (zone6, "Cape Breton", ""),
            (zone6, "Cape Breton", "Sydney"),
        ]
        for zone, county, community in areas:
            ZoneArea.objects.get_or_create(
                province="NS",
                county=county,
                community=community,
                defaults={"zone": zone},
            )

        # Weekly gas prices (sample maximums, $/L)
        prices = [
            (zone1, regular, "1.580"), (zone1, premium, "1.756"),
            (zone1, diesel, "1.742"),
            (zone5, regular, "1.591"), (zone5, premium, "1.767"),
            (zone5, diesel, "1.754"),
            (zone6, regular, "1.599"), (zone6, premium, "1.775"),
            (zone6, diesel, "1.762"),
        ]
        for zone, fuel, price in prices:
            GasPrice.objects.update_or_create(
                zone=zone,
                fuel_type=fuel,
                week_start=WEEK,
                defaults={"price_per_litre": Decimal(price)},
            )

        # Vehicle catalogue (sample ratings in L/100 km)
        vehicles = [
            (2015, "Honda", "Civic", "1.8", 4, "A5", regular,
             "8.5", "6.4", "7.6"),
            (2019, "Toyota", "Corolla", "1.8", 4, "AV", regular,
             "7.7", "6.0", "6.9"),
            (2020, "Ford", "F-150", "3.5", 6, "A10", regular,
             "14.6", "10.6", "12.8"),
            (2018, "Volkswagen", "Golf GTI", "2.0", 4, "M6", premium,
             "9.9", "7.3", "8.7"),
        ]
        catalogue = {}
        for (year, make, model, engine, cyl, trans, fuel,
             city, hwy, comb) in vehicles:
            vehicle, _ = Vehicle.objects.get_or_create(
                year=year,
                make=make,
                model=model,
                engine_litres=Decimal(engine),
                cylinders=cyl,
                transmission=trans,
                fuel_type=fuel,
                defaults={
                    "city_l_100km": Decimal(city),
                    "highway_l_100km": Decimal(hwy),
                    "combined_l_100km": Decimal(comb),
                },
            )
            catalogue[model] = vehicle

        # Sample tank sizes (L)
        tank_sizes = {"Civic": "50.0", "Corolla": "50.0", "F-150": "98.0", "Golf GTI": "50.0"}
        for model, tank in tank_sizes.items():
            Vehicle.objects.filter(pk=catalogue[model].pk).update(tank_litres=Decimal(tank))

        # Sample drivers
        User = get_user_model()
        drivers = {}
        for username, email in [
            ("sample_driver", "sample.driver@example.com"),
            ("sample_commuter", "sample.commuter@example.com"),
        ]:
            user, created = User.objects.get_or_create(
                username=username, defaults={"email": email}
            )
            # Demo logins use FUELFARE_DEMO_PASSWORD from .env.
            # Without it, the sample drivers can't log in.
            demo_password = os.environ.get("FUELFARE_DEMO_PASSWORD")
            if demo_password:
                user.set_password(demo_password)
                user.save()
            elif created:
                user.set_unusable_password()
                user.save()
            drivers[username] = user

        # Garage vehicles
        GarageVehicle.objects.get_or_create(
            user=drivers["sample_driver"],
            vehicle=catalogue["Civic"],
            defaults={"nickname": "Daily Civic",}
        )
        GarageVehicle.objects.get_or_create(
            user=drivers["sample_commuter"],
            vehicle=catalogue["F-150"],
            defaults={"nickname": "Work Truck",}
        )

        # Trips: litres and cost are calculated the same way the app will
        trips = [
            (drivers["sample_driver"], catalogue["Civic"], zone5,
             "Weekend in Halifax", "Visiting friends for the weekend.",
             "Port Hawkesbury, NS", "Halifax, NS", "270.0", True, 2, "18.0"),
            (drivers["sample_driver"], catalogue["Civic"], zone5,
             "StFX visit", "Campus tour in Antigonish.",
             "Port Hawkesbury, NS", "Antigonish, NS", "58.0", True, 1, "40.0"),
            (drivers["sample_commuter"], catalogue["F-150"], zone6,
             "Sydney job site", "",
             "Sydney, NS", "Port Hawkesbury, NS", "165.0", False, 1, "60.0"),
        ]
        for (user, vehicle, zone, name, description, start, end,
             km, round_trip, people, fuel_in_tank) in trips:
            price = GasPrice.objects.get(
                zone=zone, fuel_type=vehicle.fuel_type, week_start=WEEK
            ).price_per_litre
            distance = Decimal(km)
            total_km = distance * 2 if round_trip else distance
            litres = money(total_km * vehicle.combined_l_100km / 100)
            Trip.objects.get_or_create(
                user=user,
                name=name,
                defaults={
                    "vehicle": vehicle,
                    "zone": zone,
                    "description": description,
                    "start_location": start,
                    "destination": end,
                    "distance_km": distance,
                    "is_round_trip": round_trip,
                    "people_count": people,
                    "starting_fuel_litres": Decimal(fuel_in_tank),
                    "price_per_litre": price,
                    "litres_used": litres,
                    "total_cost": money(litres * price),
                    "trip_date": date(2026, 11, 7),
                },
            )

        # A selected gas stop in Antigonish (Zone 5) on the Halifax trip
        halifax_trip = Trip.objects.get(
            user=drivers["sample_driver"], name="Weekend in Halifax"
        )
        TripFuelStop.objects.get_or_create(
            trip=halifax_trip,
            stop_order=1,
            defaults={
                "zone": zone5,
                "station_name": "Sample Station Antigonish",
                "address": "Main Street, Antigonish, NS",
                "km_from_start": Decimal("58.0"),
                "litres_to_buy": Decimal("25.00"),
                "price_per_litre": Decimal("1.591"),
            },
        )

        counts = {
            model.__name__: model.objects.count()
            for model in (FuelType, PriceZone, ZoneArea, GasPrice, Vehicle,
                          GarageVehicle, Trip, TripFuelStop)
        }
        for name, count in counts.items():
            self.stdout.write(f"{name}: {count}")
        self.stdout.write(self.style.SUCCESS("FuelFare sample data loaded."))