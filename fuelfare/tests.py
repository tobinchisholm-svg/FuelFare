import json
from datetime import date
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from .board_prices import BoardPriceError, parse_prices
from .driving import wait_for_turn
from .management.commands import start_online
from .models import (
    ContactMessage,
    DrivingRoute,
    FuelType,
    GarageVehicle,
    GasPrice,
    PriceZone,
    Trip,
    TripFuelStop,
    Update,
    Vehicle,
    ZoneArea,
)
from .services import (
    GarageError,
    TripSaveError,
    add_to_garage,
    find_spot,
    find_zone,
    plan_fuel,
    save_trip_with_stops,
    update_trip,
)


class FuelFareTestCase(TestCase):
    """Synthetic data shared by every test."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.driver = User.objects.create_user("driver", password="test-pass-123")
        cls.other = User.objects.create_user("other", password="test-pass-123")

        regular = FuelType.objects.create(name="Regular")
        cls.zone5 = PriceZone.objects.create(name="NS Zone 5")
        ZoneArea.objects.create(zone=cls.zone5, county="Inverness", community="Port Hawkesbury")
        GasPrice.objects.create(
            zone=cls.zone5,
            fuel_type=regular,
            week_start=date(2026, 11, 6),
            price_per_litre=Decimal("1.591"),
        )

        vehicle_info = dict(
            fuel_type=regular, cylinders=4, city_l_100km=Decimal("8.5"),
            highway_l_100km=Decimal("6.4"),
        )
        cls.civic = Vehicle.objects.create(
            year=2015, make="Honda", model="Civic", engine_litres=Decimal("1.8"),
            transmission="A5", combined_l_100km=Decimal("7.6"),
            tank_litres=Decimal("50.0"), **vehicle_info,
        )
        cls.corolla = Vehicle.objects.create(
            year=2019, make="Toyota", model="Corolla", engine_litres=Decimal("1.8"),
            transmission="AV", combined_l_100km=Decimal("6.9"),
            tank_litres=Decimal("50.0"), **vehicle_info,
        )

    def trip_form(self, **changes):
        data = {
            "name": "Weekend in Halifax",
            "description": "",
            "vehicle": self.civic.pk,
            "start_location": "Port Hawkesbury, NS",
            "destination": "Halifax, NS",
            "distance_km": "270",
            "is_round_trip": "on",
            "people_count": "2",
            "starting_fuel_litres": "18",
            "trip_date": "2026-12-08",
        }
        data.update(changes)
        return data

    def trip_values(self, **changes):
        values = dict(
            user=self.driver, vehicle=self.civic, zone=self.zone5,
            start_location="Port Hawkesbury, NS", destination="Antigonish, NS",
            distance_km="58", trip_date=date(2026, 12, 8),
        )
        values.update(changes)
        return values

    def stop(self, **changes):
        values = dict(
            zone=self.zone5, station_name="Sample Station", address="Main Street",
            km_from_start=Decimal("10.0"), litres_to_buy=Decimal("20.00"),
            price_per_litre=Decimal("1.591"),
        )
        values.update(changes)
        return values


class RequiredBehaviourTests(FuelFareTestCase):
    """The six behaviours Requirement F asks for."""

    def setUp(self):
        add_to_garage(self.driver, self.civic)
        self.client.login(username="driver", password="test-pass-123")

    def test_1_create_trip_through_form(self):
        response = self.client.post(reverse("trip-create"), self.trip_form())

        trip = Trip.objects.get(name="Weekend in Halifax")
        self.assertRedirects(response, reverse("trip-detail", args=[trip.pk]))
        self.assertEqual(trip.user, self.driver)
        self.assertEqual(trip.zone, self.zone5)
        # 270 km x 2 = 540 km x 7.6 L/100 km = 41.04 L x $1.591 = $65.29
        self.assertEqual(trip.litres_used, Decimal("41.04"))
        self.assertEqual(trip.total_cost, Decimal("65.29"))

    def test_2_vehicle_search_filters_by_make(self):
        response = self.client.get(reverse("vehicle-search"), {"make": "Honda"})

        self.assertEqual(list(response.context["vehicles"]), [self.civic])

    def test_3_missing_destination_is_rejected(self):
        response = self.client.post(reverse("trip-create"), self.trip_form(destination=""))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors["destination"])
        self.assertFalse(Trip.objects.exists())

    def test_4_starting_fuel_over_tank_is_rejected(self):
        response = self.client.post(
            reverse("trip-create"), self.trip_form(starting_fuel_litres="60")
        )

        self.assertContains(response, "50.0 L tank")
        self.assertFalse(Trip.objects.exists())

    def test_5_trip_and_stops_save_together(self):
        trip = save_trip_with_stops(
            **self.trip_values(),
            stops=[self.stop(), self.stop(km_from_start=Decimal("40.0"))],
        )

        self.assertEqual(Trip.objects.count(), 1)
        self.assertEqual(
            list(trip.fuel_stops.values_list("stop_order", flat=True)), [1, 2]
        )

    def test_6_failed_stop_rolls_back_the_whole_trip(self):
        trips_before = Trip.objects.count()
        stops_before = TripFuelStop.objects.count()

        # The second stop breaks the "litres above 0" constraint.
        with self.assertRaises(IntegrityError):
            save_trip_with_stops(
                **self.trip_values(),
                stops=[self.stop(), self.stop(litres_to_buy=Decimal("0"))],
            )

        self.assertEqual(Trip.objects.count(), trips_before)
        self.assertEqual(TripFuelStop.objects.count(), stops_before)


class ExtraTests(FuelFareTestCase):
    """Deletion, protection, access, and concurrency checks."""

    def test_other_driver_cannot_see_my_trip(self):
        trip = save_trip_with_stops(**self.trip_values())
        self.client.login(username="other", password="test-pass-123")

        response = self.client.get(reverse("trip-detail", args=[trip.pk]))

        self.assertEqual(response.status_code, 404)

    def test_vehicle_used_by_a_trip_cannot_be_deleted(self):
        save_trip_with_stops(**self.trip_values())

        with self.assertRaises(ProtectedError):
            self.civic.delete()

    def test_deleting_trip_deletes_its_stops(self):
        trip = save_trip_with_stops(**self.trip_values(), stops=[self.stop()])
        self.client.login(username="driver", password="test-pass-123")

        self.client.post(reverse("trip-delete", args=[trip.pk]))

        self.assertFalse(Trip.objects.filter(pk=trip.pk).exists())
        self.assertFalse(TripFuelStop.objects.filter(trip_id=trip.pk).exists())

    def test_same_car_cannot_be_added_to_garage_twice(self):
        add_to_garage(self.driver, self.corolla)

        with self.assertRaises(GarageError):
            add_to_garage(self.driver, self.corolla)
        self.assertEqual(
            GarageVehicle.objects.filter(user=self.driver, vehicle=self.corolla).count(), 1
        )


class Milestone3Tests(FuelFareTestCase):
    """Authorization, constraints, unchanged state, and regression."""

    def test_authorized_driver_can_view_own_trip(self):
        trip = save_trip_with_stops(**self.trip_values(name="My trip"))
        self.client.login(username="driver", password="test-pass-123")

        response = self.client.get(reverse("trip-detail", args=[trip.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My trip")

    def test_database_blocks_duplicate_garage_entry(self):
        GarageVehicle.objects.create(user=self.driver, vehicle=self.civic)

        # Skip the service: PostgreSQL's unique constraint must still stop it.
        with self.assertRaises(IntegrityError), transaction.atomic():
            GarageVehicle.objects.create(user=self.driver, vehicle=self.civic)

    def test_service_rejects_unknown_zone(self):
        with self.assertRaises(TripSaveError):
            find_zone("Truro, NS")

    def test_rejected_edit_leaves_trip_unchanged(self):
        trip = save_trip_with_stops(**self.trip_values())
        before = (trip.distance_km, trip.starting_fuel_litres, trip.total_cost)
        self.client.login(username="driver", password="test-pass-123")

        response = self.client.post(
            reverse("trip-update", args=[trip.pk]),
            self.trip_form(distance_km="500", starting_fuel_litres="60"),
        )

        self.assertContains(response, "50.0 L tank")
        trip.refresh_from_db()
        after = (trip.distance_km, trip.starting_fuel_litres, trip.total_cost)
        self.assertEqual(after, before)

    def test_regression_update_trip_reads_tank_from_vehicle(self):
        """Defect 1: update_trip crashed with AttributeError after tank_litres moved to Vehicle."""
        trip = save_trip_with_stops(**self.trip_values())
        trip.starting_fuel_litres = Decimal("60")

        with self.assertRaises(TripSaveError):
            update_trip(trip)


class GasPriceFillTests(FuelFareTestCase):
    """The zone price lookup, and drivers typing in their own price."""

    def setUp(self):
        add_to_garage(self.driver, self.civic)
        self.client.login(username="driver", password="test-pass-123")
        self.lookup = {
            "start_location": "Port Hawkesbury, NS",
            "vehicle": self.civic.pk,
            "trip_date": "2026-12-08",
        }

    def saved_trip(self, **prices):
        self.client.post(reverse("trip-create"), self.trip_form(**prices))
        return Trip.objects.get()

    def edit(self, trip, **changes):
        response = self.client.post(
            reverse("trip-update", args=[trip.pk]), self.trip_form(**changes)
        )
        self.assertEqual(response.status_code, 302)
        trip.refresh_from_db()

    def test_lookup_returns_zone_price(self):
        GasPrice.objects.update(min_price_per_litre=Decimal("1.561"))
        response = self.client.get(reverse("trip-price"), self.lookup)

        self.assertEqual(response.json(), {
            "zone": "NS Zone 5", "fuel_type": "Regular", "min_cents": "156.1",
            "max_cents": "159.1", "week_start": "2026-11-06",
        })

    def test_lookup_errors(self):
        for changes, status in [
            ({"start_location": "Truro, NS"}, 404),
            ({"trip_date": "2026-01-01"}, 404),
            ({"trip_date": "2026-02-31"}, 400),
            ({"vehicle": ""}, 400),
            ({"vehicle": "abc"}, 400),
        ]:
            with self.subTest(changes):
                response = self.client.get(reverse("trip-price"), self.lookup | changes)
                self.assertEqual(response.status_code, status)
                self.assertTrue(response.json()["error"])

    def test_lookup_needs_login(self):
        self.client.logout()
        response = self.client.get(reverse("trip-price"), self.lookup)
        self.assertEqual(response.status_code, 302)

    def test_unchanged_auto_price_uses_zone_price(self):
        # A stale filled-in price is ignored. Django works the price out again.
        trip = self.saved_trip(price_cents="150.0", auto_price_cents="150.0")
        self.assertEqual(trip.price_per_litre, Decimal("1.591"))
        self.assertEqual(trip.price_source, "zone")

    def test_driver_price_is_used_for_that_trip_only(self):
        trip = self.saved_trip(price_cents="154.9", auto_price_cents="159.1")
        # 41.04 L x $1.549 = $63.57
        self.assertEqual(trip.total_cost, Decimal("63.57"))
        self.assertEqual(trip.price_source, "driver")
        self.assertEqual(GasPrice.objects.get().price_per_litre, Decimal("1.591"))

    def test_price_in_dollars_is_rejected(self):
        for price in ["1.5", "0", "-5", "1566"]:
            with self.subTest(price):
                response = self.client.post(
                    reverse("trip-create"), self.trip_form(price_cents=price)
                )
                self.assertTrue(response.context["form"].errors["price_cents"])
        self.assertFalse(Trip.objects.exists())

    def test_editing_keeps_driver_price(self):
        trip = self.saved_trip(price_cents="154.9")
        self.edit(trip, price_cents="154.9", distance_km="100")
        # 100 km x 2 x 7.6 / 100 = 15.20 L x $1.549 = $23.54
        self.assertEqual(trip.total_cost, Decimal("23.54"))
        self.assertEqual(trip.price_source, "driver")

    def test_blank_price_goes_back_to_zone_price(self):
        trip = self.saved_trip(price_cents="154.9")
        self.edit(trip, price_cents="")
        self.assertEqual(trip.total_cost, Decimal("65.29"))
        self.assertEqual(trip.price_source, "zone")

    def test_price_edit_keeps_gas_stops(self):
        trip = self.saved_trip()
        trip.fuel_stops.create(stop_order=1, **self.stop())
        self.edit(trip, price_cents="154.9", auto_price_cents="159.1")
        self.assertEqual(trip.total_cost, Decimal("63.57"))
        self.assertEqual(trip.fuel_stops.count(), 1)

    def test_name_edit_keeps_old_zone_price(self):
        trip = self.saved_trip()
        GasPrice.objects.update(price_per_litre=Decimal("1.700"))
        self.edit(trip, name="Renamed", price_cents="159.1", auto_price_cents="159.1")
        self.assertEqual(trip.price_per_litre, Decimal("1.591"))


class PlaceTests(TestCase):
    """Every Nova Scotia community gets the right price zone."""

    @classmethod
    def setUpTestData(cls):
        call_command("load_board_prices", verbosity=0, stdout=StringIO())
        call_command("load_places", verbosity=0, stdout=StringIO())

    def assertZone(self, location, number):
        self.assertEqual(find_zone(location).name, f"NS Zone {number}", location)

    def test_known_places(self):
        for location, number in [
            ("Halifax, NS", 1), ("Stewiacke", 1), ("Windsor, Hants County", 1),
            ("Wolfville", 2), ("Lunenburg", 2), ("Middleton, Annapolis County", 2),
            ("Yarmouth", 3), ("Annapolis Royal", 3), ("Liverpool", 3),
            ("Amherst", 4), ("Mulgrave", 5), ("Afton", 5), ("Canso", 5),
            ("Truro, NS", 5), ("New Glasgow", 5), ("Port Hawkesbury, NS", 5),
            ("Sydney, NS", 6), ("Inverness, NS", 6), ("Baddeck", 6), ("Arichat", 6),
        ]:
            with self.subTest(location):
                self.assertZone(location, number)

    def test_every_listed_place_finds_its_own_zone(self):
        areas = list(ZoneArea.objects.exclude(community="").select_related("zone"))
        self.assertGreater(len(areas), 2800)
        # One in 20 keeps the test quick.
        for area in areas[::20]:
            location = f"{area.community}, {area.county} County"
            with self.subTest(location):
                self.assertEqual(find_zone(location), area.zone)

    def test_spelling_is_forgiving(self):
        self.assertZone("cheticamp", 6)
        self.assertZone("  MULGRAVE , ns", 5)
        self.assertZone("12 Main St, Truro, NS", 5)
        self.assertZone("Some Farm, Antigonish County", 5)

    def test_name_in_two_zones_asks_for_county(self):
        with self.assertRaisesMessage(TripSaveError, "Add the county: Annapolis, Antigonish"):
            find_zone("Middleton")

    def test_partial_name_is_not_matched(self):
        for location in ["Syd", "Mulgrav", ""]:
            with self.subTest(location), self.assertRaises(TripSaveError):
                find_zone(location)

    def test_loading_twice_adds_nothing(self):
        before = ZoneArea.objects.count()
        call_command("load_places", stdout=StringIO())
        self.assertEqual(ZoneArea.objects.count(), before)

    def test_trip_form_lists_places(self):
        self.client.force_login(get_user_model().objects.create_user("driver"))
        response = self.client.get(reverse("trip-create"))
        self.assertContains(response, '<option value="Mulgrave, Guysborough County">')


class BoardPriceTests(TestCase):
    """Reading the Energy Board's price sheet. The sample is from October 9, 2026."""

    sample = (
        Path(__file__).parent / "test_data" / "board_prices_2026-10-09.txt"
    ).read_text(encoding="utf-8")

    def update(self, text, **options):
        """Run update_prices as if the PDF contained this text."""
        output = StringIO()
        command = "fuelfare.management.commands.update_prices"
        with patch(f"{command}.download_pdf"), patch(f"{command}.pdf_to_text", return_value=text):
            call_command("update_prices", stdout=output, **options)
        return output.getvalue()

    def test_reads_every_zone_and_fuel(self):
        effective, prices = parse_prices(self.sample)

        self.assertEqual(effective, date(2026, 10, 9))
        self.assertEqual(len(prices), 18)
        self.assertEqual(prices[1, "Regular"], (Decimal("192.9"), Decimal("195.8")))
        self.assertEqual(prices[5, "Premium"], (Decimal("213.2"), Decimal("216.2")))
        self.assertEqual(prices[6, "Diesel"], (Decimal("262.5"), Decimal("265.4")))

    def test_bad_sheets_are_refused(self):
        lines = self.sample.splitlines()
        for problem, text in {
            "empty": "",
            "no date": self.sample.replace("effective on and after", ""),
            "bad date": self.sample.replace("October 9", "Octember 9"),
            "missing zone": self.sample.replace("Zone 6", ""),
            "zone listed twice": self.sample.replace("Zone 6", "Zone 5"),
            "missing row": "\n".join(lines[:15] + lines[16:]),
            "missing number": self.sample.replace("161.19", "", 1),
            "misread number": self.sample.replace("145.69", "148.69", 1),
            "min above max": self.sample.replace("192.9       195.8", "195.8       192.9", 1),
            "price in dollars": self.sample.replace("192.9       195.8", "1.929       1.958", 1),
        }.items():
            with self.subTest(problem), self.assertRaises(BoardPriceError):
                parse_prices(text)

    def test_saves_prices_once(self):
        self.assertIn("18 prices saved", self.update(self.sample))
        self.assertIn("Already up to date", self.update(self.sample))

        self.assertEqual(GasPrice.objects.count(), 18)
        price = GasPrice.objects.get(zone__name="NS Zone 5", fuel_type__name="Regular")
        self.assertEqual(price.min_price_per_litre, Decimal("1.940"))
        self.assertEqual(price.price_per_litre, Decimal("1.970"))
        self.assertEqual(price.week_start, date(2026, 10, 9))
        self.assertEqual(price.source, "import")

    def test_dry_run_saves_nothing(self):
        self.assertIn("nothing was saved", self.update(self.sample, dry_run=True))
        self.assertFalse(GasPrice.objects.exists())

    def test_bad_sheet_keeps_old_prices(self):
        self.update(self.sample)
        newer = self.sample.replace("October 9", "October 16").replace("Zone 6", "")

        with self.assertRaisesMessage(CommandError, "No prices were changed"):
            self.update(newer)
        self.assertEqual(GasPrice.objects.count(), 18)


class TankTests(FuelFareTestCase):
    """Tank size in the garage, and whether a trip needs gas stops."""

    def setUp(self):
        self.client.login(username="driver", password="test-pass-123")
        Vehicle.objects.update(tank_litres=None)
        self.civic.refresh_from_db()

    def plan(self, **changes):
        return plan_fuel(save_trip_with_stops(**self.trip_values(**changes)))

    def test_tank_size_is_optional(self):
        self.client.post(reverse("garage-add", args=[self.civic.pk]), {"nickname": "", "tank_litres": ""})
        car = GarageVehicle.objects.get()
        self.assertIsNone(car.tank_size)

        trip = save_trip_with_stops(**self.trip_values(starting_fuel_litres=Decimal("90")))
        self.assertIsNone(plan_fuel(trip))
        response = self.client.get(reverse("trip-detail", args=[trip.pk]))
        self.assertContains(response, "Add your tank size")

    def test_driver_tank_size_wins(self):
        Vehicle.objects.filter(pk=self.civic.pk).update(tank_litres=Decimal("50.0"))
        self.client.post(reverse("garage-add", args=[self.civic.pk]), {"tank_litres": "47"})

        self.assertEqual(GarageVehicle.objects.get().tank_size, Decimal("47"))
        with self.assertRaisesMessage(TripSaveError, "47.0 L tank"):
            save_trip_with_stops(**self.trip_values(starting_fuel_litres=Decimal("48")))

    def test_unlikely_tank_sizes_are_refused(self):
        for size in ["0", "-5", "5", "900"]:
            with self.subTest(size):
                response = self.client.post(
                    reverse("garage-add", args=[self.civic.pk]), {"tank_litres": size}
                )
                self.assertTrue(response.context["form"].errors["tank_litres"])

    def test_gas_stops(self):
        # 50 L tank with a 5 L reserve leaves 45 L to use: 592 km at 7.6 L/100 km.
        add_to_garage(self.driver, self.civic, tank_litres=Decimal("50"))
        for km, start, stops in [
            ("416", None, 0), ("592", None, 0), ("593", None, 1),
            ("1184", None, 1), ("1185", None, 2),
            ("416", Decimal("40"), 0), ("416", Decimal("10"), 1), ("10", Decimal("0"), 1),
        ]:
            with self.subTest(km=km, start=start):
                plan = self.plan(distance_km=km, starting_fuel_litres=start)
                self.assertEqual(plan["stops"], stops)

    def test_trip_page_explains_gas_stops(self):
        add_to_garage(self.driver, self.civic, tank_litres=Decimal("50"))
        for km, round_trip, start, message in [
            ("416", False, None, "You won't need to stop for gas"),
            ("416", True, None, "You have enough to reach Antigonish, but not to get home"),
            ("592", True, None, "You'll need gas for the way back"),
            ("593", True, None, "at least 2 times"),
            ("416", False, Decimal("10"), "Fill up in the first 65 km"),
            ("1300", False, None, "at least 2 times"),
            ("416", False, Decimal("3"), "Fill up before you leave"),
        ]:
            with self.subTest(km=km, round_trip=round_trip, start=start):
                trip = save_trip_with_stops(**self.trip_values(
                    distance_km=km, is_round_trip=round_trip, starting_fuel_litres=start
                ))
                response = self.client.get(reverse("trip-detail", args=[trip.pk]))
                self.assertContains(response, message, html=False)

    def test_trip_form_only_offers_my_cars(self):
        add_to_garage(self.driver, self.civic, nickname="Daily")
        add_to_garage(self.other, self.corolla)
        response = self.client.get(reverse("trip-create"))
        self.assertContains(response, "Daily (2015 Honda Civic 1.8L)")
        self.assertNotContains(response, "Corolla")

        response = self.client.post(
            reverse("trip-create"), self.trip_form(vehicle=self.corolla.pk)
        )
        self.assertTrue(response.context["form"].errors["vehicle"])

    def test_trip_can_be_edited_after_its_car_leaves_the_garage(self):
        trip = save_trip_with_stops(**self.trip_values())
        response = self.client.post(
            reverse("trip-update", args=[trip.pk]), self.trip_form(name="Edited")
        )
        self.assertEqual(response.status_code, 302)


class VehicleCatalogueTests(TestCase):
    """Loading the official ratings, and finding a car in them."""

    @classmethod
    def setUpTestData(cls):
        call_command("load_vehicles", stdout=StringIO())

    def search(self, **picks):
        return self.client.get(reverse("vehicle-search"), picks).context

    def test_every_vehicle_is_loaded_once(self):
        self.assertEqual(Vehicle.objects.count(), 28044)
        call_command("load_vehicles", stdout=StringIO())
        self.assertEqual(Vehicle.objects.count(), 28044)

    def test_ratings_match_the_official_files(self):
        car = Vehicle.objects.get(
            year=2010, make="Toyota", model="Corolla", engine_litres=Decimal("1.8"),
            transmission="A4",
        )
        self.assertEqual(
            (car.city_l_100km, car.highway_l_100km, car.combined_l_100km),
            (Decimal("8.8"), Decimal("6.8"), Decimal("7.9")),
        )
        self.assertEqual(car.fuel_type.name, "Regular")
        self.assertEqual(car.transmission_name, "Automatic, 4-speed")

    def test_vehicle_listed_twice_keeps_the_higher_rating(self):
        truck = Vehicle.objects.get(
            year=1995, make="Chevrolet", model="C1500", engine_litres=Decimal("5.7"),
            transmission="M5",
        )
        self.assertEqual(truck.combined_l_100km, Decimal("18.8"))

    def test_lists_narrow_down(self):
        context = self.search(year=2013, make="Hyundai", model="Elantra")
        models = [value for value, _ in context["form"].fields["model"].choices]
        self.assertIn("Elantra GT", models)
        self.assertNotIn("Civic", models)
        self.assertEqual(context["match_count"], 2)

    def test_pick_that_no_longer_fits_is_cleared(self):
        # Pontiac closed before 2015, so it can't stay picked.
        context = self.search(year=2015, make="Pontiac", model="Vibe")
        self.assertEqual(context["form"].cleaned_data["make"], "")
        self.assertEqual(context["form"].cleaned_data["model"], "")

    def test_empty_search_lists_nothing(self):
        self.assertIsNone(self.search()["match_count"])
        self.assertEqual(len(self.search(make="Toyota")["vehicles"]), 100)

    def test_unused_sample_cars_are_removed(self):
        call_command("seed_fuelfare", stdout=StringIO())
        call_command("load_vehicles", stdout=StringIO())
        fake = Vehicle.objects.filter(year=2018, model="Golf GTI", fuel_type__name="Premium")
        self.assertFalse(fake.exists())
        self.assertTrue(Vehicle.objects.filter(model="Civic", transmission="A5", year=2015).exists())


class ResultsPageTests(FuelFareTestCase):
    """Seeing a trip's results before saving it, and comparing cars."""

    def setUp(self):
        add_to_garage(self.driver, self.civic, nickname="Daily")
        add_to_garage(self.driver, self.corolla, nickname="Other")
        self.client.login(username="driver", password="test-pass-123")

    def results(self, **changes):
        return self.client.get(reverse("trip-results"), self.trip_form(**changes))

    def test_results_do_not_save_the_trip(self):
        response = self.results()
        self.assertContains(response, "$65.29")
        self.assertContains(response, "Save Trip")
        self.assertFalse(Trip.objects.exists())

    def test_save_button_saves_what_was_shown(self):
        response = self.results(price_cents="154.9", auto_price_cents="159.1")
        shown = response.context["shown"]
        self.client.post(reverse("trip-create"), response.context["fields"])
        trip = Trip.objects.get()
        for field in ["total_cost", "litres_used", "price_source", "is_round_trip",
                      "starting_fuel_litres", "people_count", "trip_date", "name"]:
            self.assertEqual(getattr(trip, field), getattr(shown, field), field)

    def test_home_calculator_needs_no_date_or_people(self):
        data = self.trip_form()
        for name in ("trip_date", "people_count", "is_round_trip", "starting_fuel_litres"):
            del data[name]
        response = self.client.get(reverse("trip-results"), data)
        # 270 km x 7.6 / 100 = 20.52 L x $1.591 = $32.65
        self.assertEqual(response.context["shown"].total_cost, Decimal("32.65"))

    def test_problems_go_back_to_the_form(self):
        for changes, message in [
            ({"destination": ""}, "This field is required"),
            ({"start_location": "Nowhere"}, "have a price zone for that location"),
            ({"starting_fuel_litres": "60"}, "50.0 L tank"),
        ]:
            with self.subTest(changes):
                response = self.results(**changes)
                self.assertTemplateUsed(response, "fuelfare/trip_form.html")
                self.assertContains(response, message)

    def test_login_is_needed_and_keeps_the_trip(self):
        self.client.logout()
        response = self.results()
        self.assertEqual(response.status_code, 302)
        self.assertIn("distance_km%3D270", response.url)

    def test_other_car_costs_match_their_own_results(self):
        other = self.results().context["other_cars"][0]
        # 540 km x 6.9 / 100 = 37.26 L x $1.591 = $59.28
        self.assertEqual(other.cost, Decimal("59.28"))
        self.assertContains(self.client.get(other.url), "$59.28")

    def test_car_with_another_fuel_uses_that_fuels_price(self):
        diesel = FuelType.objects.create(name="Diesel")
        Vehicle.objects.filter(pk=self.corolla.pk).update(fuel_type=diesel)
        self.assertContains(self.results(price_cents="150"), "No price")
        GasPrice.objects.create(zone=self.zone5, fuel_type=diesel, week_start=date(2026, 11, 6),
                                price_per_litre=Decimal("2.000"))
        other = self.results(price_cents="150").context["other_cars"][0]
        self.assertEqual(other.cost, Decimal("74.52"))
        self.assertContains(self.client.get(other.url), "$74.52")

    def test_looking_at_another_version_keeps_the_saved_trip(self):
        trip = save_trip_with_stops(**self.trip_values())
        url = reverse("trip-detail", args=[trip.pk])
        response = self.client.get(url, {"vehicle": self.corolla.pk, "round_trip": "1"})
        # 116 km x 6.9 / 100 = 8.00 L x $1.591 = $12.73
        self.assertContains(response, "$12.73")
        self.assertContains(response, "This is just a look")
        before = trip.total_cost
        trip.refresh_from_db()
        self.assertEqual((trip.total_cost, trip.vehicle), (before, self.civic))

    def test_odd_addresses_show_the_saved_trip(self):
        trip = save_trip_with_stops(**self.trip_values())
        for vehicle in ["", "abc", "999999", "-1"]:
            with self.subTest(vehicle):
                response = self.client.get(
                    reverse("trip-detail", args=[trip.pk]), {"vehicle": vehicle}
                )
                self.assertFalse(response.context["is_other_version"])

    def test_map_position(self):
        area = ZoneArea.objects.get(community="Port Hawkesbury")
        area.latitude, area.longitude = 45.6, -61.4
        area.save()
        self.assertEqual(find_spot("Port Hawkesbury, Inverness County"), (45.6, -61.4))
        self.assertIsNone(find_spot("Nowhere"))


class NewPageTests(FuelFareTestCase):
    """Gas prices, a car you type in, the account page, and contact."""

    def setUp(self):
        self.client.login(username="driver", password="test-pass-123")

    def own_car(self, **changes):
        data = {"year": "1988", "make": "Ford", "model": "Ranger", "combined_l_100km": "13.2",
                "fuel_type": FuelType.objects.get().pk, "nickname": "Old truck"}
        return self.client.post(reverse("garage-own"), data | changes)

    def test_every_page_opens_logged_in_and_out(self):
        public = ["home", "vehicle-search", "gas-prices", "help", "contact"]
        private = ["trip-list", "trip-create", "garage-list", "garage-own", "account"]
        for name in public + private:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.client.logout()
        for name in public:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        for name in private:
            with self.subTest(name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_gas_prices_use_the_newest_week(self):
        regular = FuelType.objects.get()
        for week, price in [(date(2026, 11, 13), "1.612"), (date(2099, 1, 2), "9.000")]:
            GasPrice.objects.create(zone=self.zone5, fuel_type=regular, week_start=week,
                                    price_per_litre=Decimal(price))
        response = self.client.get(reverse("gas-prices"), {"town": "Port Hawkesbury"})
        self.assertContains(response, "161.2¢/L")
        self.assertNotContains(response, "159.1¢/L")
        self.assertNotContains(response, "900.0¢/L")
        self.assertContains(response, "is in Zone 5")

    def test_gas_prices_unknown_town(self):
        response = self.client.get(reverse("gas-prices"), {"town": "Nowhere"})
        self.assertContains(response, "have a price zone for that location")

    def test_own_car_stays_out_of_the_shared_list(self):
        self.assertRedirects(self.own_car(), reverse("garage-list"))
        car = GarageVehicle.objects.get()
        self.assertTrue(car.vehicle.is_custom)
        self.assertEqual(str(car.vehicle), "1988 Ford Ranger")

        self.client.login(username="other", password="test-pass-123")
        response = self.client.get(reverse("vehicle-search"), {"make": "Ford"})
        self.assertNotContains(response, "Ranger")
        response = self.client.get(reverse("garage-add", args=[car.vehicle_id]))
        self.assertEqual(response.status_code, 404)

    def test_own_car_works_for_a_trip(self):
        self.own_car()
        vehicle = GarageVehicle.objects.get().vehicle
        self.client.post(reverse("trip-create"), self.trip_form(vehicle=vehicle.pk))
        # 540 km x 13.2 / 100 = 71.28 L x $1.591 = $113.41
        self.assertEqual(Trip.objects.get().total_cost, Decimal("113.41"))

    def test_unlikely_own_cars_are_refused(self):
        for changes in [{"year": "1850"}, {"year": "2999"}, {"combined_l_100km": "0"}, {"make": ""}]:
            with self.subTest(changes):
                self.assertTrue(self.own_car(**changes).context["form"].errors)
        self.assertFalse(GarageVehicle.objects.exists())

    def test_removing_an_own_car(self):
        self.own_car()
        car = GarageVehicle.objects.get()
        trip = save_trip_with_stops(**self.trip_values(vehicle=car.vehicle))
        self.client.post(reverse("garage-delete", args=[car.pk]))
        self.assertTrue(Vehicle.objects.filter(is_custom=True).exists())  # the trip needs it

        trip.delete()
        Vehicle.objects.filter(is_custom=True).delete()
        self.own_car()
        self.client.post(reverse("garage-delete", args=[GarageVehicle.objects.get().pk]))
        self.assertFalse(Vehicle.objects.filter(is_custom=True).exists())

    def test_catalogue_car_survives_removal(self):
        car = add_to_garage(self.driver, self.civic)
        self.client.post(reverse("garage-delete", args=[car.pk]))
        self.assertTrue(Vehicle.objects.filter(pk=self.civic.pk).exists())

    def test_account_details(self):
        url = reverse("account")
        details = {"username": "driver2", "email": "d@example.com"}
        self.assertRedirects(self.client.post(url, details), url)
        self.driver.refresh_from_db()
        self.assertEqual(self.driver.username, "driver2")
        self.assertContains(self.client.post(url, details | {"username": "other"}), "already exists")

    def test_reset_password(self):
        url = reverse("account-password")
        passwords = {"new_password1": "Zebra-run-88", "new_password2": "Zebra-run-88"}
        wrong = self.client.post(url, passwords | {"old_password": "nope"})
        self.assertContains(wrong, "entered incorrectly")
        self.driver.refresh_from_db()
        self.assertTrue(self.driver.check_password("test-pass-123"))

        # The redirect only works if the driver is still logged in.
        right = self.client.post(url, passwords | {"old_password": "test-pass-123"})
        self.assertRedirects(right, reverse("account"))
        self.driver.refresh_from_db()
        self.assertTrue(self.driver.check_password("Zebra-run-88"))

    def test_theme_stays_after_logging_out(self):
        url = reverse("account-theme")
        self.assertContains(self.client.get(reverse("home")), 'data-theme="light"')
        self.client.post(url, {"theme": "dark"})
        self.assertContains(self.client.get(reverse("home")), 'data-theme="dark"')
        self.assertEqual(self.client.post(url, {"theme": "pink"}).status_code, 400)
        self.client.post(reverse("logout"))
        self.assertContains(self.client.get(reverse("login")), 'data-theme="dark"')

    def test_home_town_and_usual_car_fill_in_new_trips(self):
        add_to_garage(self.driver, self.civic)
        car = add_to_garage(self.driver, self.corolla)
        details = {"username": "driver", "email": "", "home_town": "Port Hawkesbury",
                   "usual_car": car.pk}
        self.client.post(reverse("account"), details)
        form = self.client.get(reverse("trip-create")).context["form"]
        self.assertEqual(form["start_location"].value(), "Port Hawkesbury")
        self.assertEqual(form["vehicle"].value(), self.corolla.pk)
        # A trip that's already filled in keeps its own values.
        asked = {"start_location": "Antigonish", "vehicle": self.civic.pk}
        form = self.client.get(reverse("trip-create"), asked).context["form"]
        self.assertEqual(form["start_location"].value(), "Antigonish")
        self.assertEqual(form["vehicle"].value(), str(self.civic.pk))
        # Removing the car only clears that setting.
        self.client.post(reverse("garage-delete", args=[car.pk]))
        self.driver.driver_settings.refresh_from_db()
        self.assertIsNone(self.driver.driver_settings.usual_car)

    def test_settings_refuse_unknown_towns_and_other_drivers_cars(self):
        theirs = add_to_garage(self.other, self.civic)
        details = {"username": "driver", "email": ""}
        for changes, name in [({"home_town": "Nowhere"}, "home_town"),
                              ({"usual_car": theirs.pk}, "usual_car")]:
            with self.subTest(name):
                response = self.client.post(reverse("account"), details | changes)
                self.assertTrue(response.context["settings_form"].errors[name])

    def test_local_price_shows_before_a_trip_is_filled_in(self):
        self.assertContains(self.client.get(reverse("trip-create")), "159.1¢/L")
        GasPrice.objects.all().delete()
        self.assertContains(self.client.get(reverse("trip-create")), "Pick a car and a start town")

    def test_delete_account(self):
        url = reverse("account-delete")
        self.own_car()
        own = GarageVehicle.objects.get().vehicle
        save_trip_with_stops(**self.trip_values(vehicle=own), stops=[self.stop()])
        theirs = save_trip_with_stops(**self.trip_values(user=self.other))
        self.client.post(reverse("account-theme"), {"theme": "dark"})

        self.assertContains(self.client.post(url, {"password": "nope"}), "your password")
        self.assertTrue(get_user_model().objects.filter(pk=self.driver.pk).exists())

        self.assertRedirects(self.client.post(url, {"password": "test-pass-123"}), reverse("home"))
        self.assertFalse(get_user_model().objects.filter(pk=self.driver.pk).exists())
        self.assertEqual(list(Trip.objects.all()), [theirs])
        self.assertFalse(Vehicle.objects.filter(pk=own.pk).exists())

    def test_admin_account_is_not_deleted(self):
        get_user_model().objects.filter(pk=self.driver.pk).update(is_staff=True)
        response = self.client.post(reverse("account-delete"), {"password": "test-pass-123"})
        self.assertContains(response, "admin site")
        self.assertTrue(get_user_model().objects.filter(pk=self.driver.pk).exists())

    def test_contact_message_is_saved(self):
        data = {"name": "T", "email": "t@example.com", "topic": "idea", "message": "Hi"}
        self.assertRedirects(self.client.post(reverse("contact"), data), reverse("contact"))
        self.assertEqual(ContactMessage.objects.get().message, "Hi")
        response = self.client.post(reverse("contact"), data | {"email": "nope"})
        self.assertTrue(response.context["form"].errors["email"])


class CarPageTests(FuelFareTestCase):
    """Clicking a car in My Garage."""

    def setUp(self):
        self.client.login(username="driver", password="test-pass-123")
        self.car = add_to_garage(self.driver, self.civic, nickname="Daily", tank_litres=Decimal("50"))
        self.url = reverse("garage-detail", args=[self.car.pk])

    def test_shows_details_and_only_this_cars_trips(self):
        save_trip_with_stops(**self.trip_values(name="Round", is_round_trip=True))
        save_trip_with_stops(**self.trip_values(name="One way"))
        save_trip_with_stops(**self.trip_values(name="Other car", vehicle=self.corolla))
        save_trip_with_stops(**self.trip_values(name="Not mine", user=self.other))
        response = self.client.get(self.url)
        self.assertEqual({trip.name for trip in response.context["trips"]}, {"Round", "One way"})
        # 50 L less 10% is 45 L: 592 km at 7.6 L/100 km. The trips are 116 km and 58 km.
        self.assertContains(response, "About 592 km")
        self.assertContains(response, "174 km")
        self.assertEqual(response.context["totals"]["trip_count"], 2)

    def test_other_drivers_cannot_open_it(self):
        self.client.login(username="other", password="test-pass-123")
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_cards_link_to_their_pages(self):
        trip = save_trip_with_stops(**self.trip_values())
        self.assertContains(self.client.get(reverse("garage-list")), f'href="{self.url}"')
        page = self.client.get(reverse("trip-list"))
        self.assertContains(page, f'href="{reverse("trip-detail", args=[trip.pk])}"')


class DrivingRouteTests(FuelFareTestCase):
    """Driving distances. Nothing here contacts the routing server."""

    def setUp(self):
        self.client.login(username="driver", password="test-pass-123")
        ZoneArea.objects.update(latitude=45.61, longitude=-61.36)
        ZoneArea.objects.create(zone=self.zone5, county="Antigonish", community="Antigonish",
                                latitude=45.62, longitude=-61.99)
        self.places = {"start_location": "Port Hawkesbury", "destination": "Antigonish"}

    def lookup(self, answer=None, error=None, **changes):
        """Look up a route as if the routing server gave this answer."""
        if answer is None:
            answer = {"code": "Ok", "routes": [{
                "distance": 57849.3, "duration": 2460.2,
                "geometry": {"coordinates": [[-61.36, 45.61], [-61.7, 45.65], [-61.99, 45.62]]},
            }]}
        body = BytesIO(json.dumps(answer).encode())
        with (
            patch("fuelfare.driving.urlopen", side_effect=error, return_value=body) as self.asked,
            patch("fuelfare.driving.wait_for_turn"),
        ):
            return self.client.get(reverse("trip-route"), self.places | changes)

    def test_returns_the_driving_distance(self):
        self.assertEqual(self.lookup().json(), {"km": "57.8", "minutes": 41})
        request = self.asked.call_args.args[0]
        # Longitude comes first, and the request says it's from FuelFare.
        self.assertIn("/driving/-61.36,45.61;-61.99,45.62?", request.full_url)
        self.assertIn("FuelFare", request.get_header("User-agent"))

    def test_map_gets_the_road_with_latitude_first(self):
        line = self.lookup(line="1").json()["line"]
        self.assertEqual(line, [[45.61, -61.36], [45.65, -61.7], [45.62, -61.99]])

    def test_same_route_is_only_asked_for_once(self):
        self.lookup()
        response = self.lookup(error=AssertionError("asked again"))
        self.assertEqual(response.json()["km"], "57.8")

    def test_problems_ask_the_driver_to_type_it(self):
        refused = HTTPError("", 429, "", {}, BytesIO(b"too many"))
        no_road = HTTPError("", 400, "", {}, BytesIO(b'{"code": "NoRoute"}'))
        for problem in [{"error": refused}, {"error": no_road}, {"error": TimeoutError()},
                        {"answer": {}}, {"answer": {"routes": []}}]:
            with self.subTest(problem), self.assertLogs("fuelfare.driving"):
                response = self.lookup(**problem)
                self.assertEqual(response.status_code, 404)
                self.assertIn("ype i", response.json()["error"])
        self.assertFalse(DrivingRoute.objects.exists())

    def test_bad_places_are_never_sent(self):
        for changes in [{"destination": "Nowhere"}, {"destination": ""},
                        {"destination": "Port Hawkesbury"}]:
            with self.subTest(changes):
                self.assertEqual(self.lookup(**changes).status_code, 404)
                self.asked.assert_not_called()

    def test_lookups_are_a_second_apart(self):
        with patch("fuelfare.driving.time") as clock:
            clock.monotonic.return_value = 100.2
            with patch("fuelfare.driving.last_request", 100.0):
                wait_for_turn()
        self.assertAlmostEqual(clock.sleep.call_args.args[0], 0.8)

    def test_login_is_needed(self):
        self.client.logout()
        self.assertEqual(self.lookup().status_code, 302)
        self.asked.assert_not_called()


class SignUpTests(FuelFareTestCase):
    """Creating an account."""

    url = "/accounts/signup/"

    def sign_up(self, **changes):
        data = {"username": "newdriver", "email": "", "password1": "Zebra-run-88",
                "password2": "Zebra-run-88"}
        return self.client.post(self.url, data | changes)

    def test_creates_a_normal_account_and_logs_in(self):
        response = self.sign_up(email="new@example.com", is_staff="on", is_superuser="on")
        self.assertRedirects(response, reverse("vehicle-search"))
        user = get_user_model().objects.get(username="newdriver")
        self.assertEqual(user.email, "new@example.com")
        self.assertTrue(user.check_password("Zebra-run-88"))
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(self.client.get(reverse("garage-list")).status_code, 200)

    def test_bad_details_are_refused(self):
        for changes, name in [
            ({"username": "driver"}, "username"), ({"username": "DRIVER"}, "username"),
            ({"username": ""}, "username"), ({"email": "nope"}, "email"),
            ({"password2": "different-88"}, "password2"),
            ({"password1": "12345678", "password2": "12345678"}, "password2"),
            ({"password1": "newdriver", "password2": "newdriver"}, "password2"),
        ]:
            with self.subTest(changes):
                before = get_user_model().objects.count()
                self.assertTrue(self.sign_up(**changes).context["form"].errors[name])
                self.assertEqual(get_user_model().objects.count(), before)

    def test_goes_on_to_the_page_they_wanted(self):
        page = self.client.get(reverse("login"), {"next": "/trips/new/?vehicle=1&people_count=2"})
        self.assertContains(page, "signup/?next=%2Ftrips%2Fnew%2F%3Fvehicle%3D1%26people_count%3D2")
        self.assertRedirects(self.sign_up(next="/garage/"), "/garage/")

    def test_never_leaves_the_site(self):
        response = self.sign_up(next="https://example.com/")
        self.assertRedirects(response, reverse("vehicle-search"))

    def test_logged_in_drivers_are_sent_home(self):
        self.client.login(username="driver", password="test-pass-123")
        self.assertRedirects(self.client.get(self.url), reverse("home"))


class UpdatesPageTests(FuelFareTestCase):
    """The Updates page in the admin site, and the online admin login."""

    page = "/admin/fuelfare/update/"
    download = "fuelfare.management.commands.update_prices.download_pdf"
    to_text = "fuelfare.management.commands.update_prices.pdf_to_text"

    def setUp(self):
        self.boss = get_user_model().objects.create_superuser("boss", password="test-pass-123")
        self.client.force_login(self.boss)

    def run_update(self, kind):
        return self.client.post(f"{self.page}run/{kind}/", follow=True)

    def test_price_button_saves_the_new_prices(self):
        with patch(self.download), patch(self.to_text, return_value=BoardPriceTests.sample):
            response = self.run_update("prices")
            self.assertContains(response, "18 prices saved.")
            # Pressing it again changes nothing.
            self.assertContains(self.run_update("prices"), "Already up to date.")
        self.assertEqual(GasPrice.objects.filter(source="import").count(), 18)

    def test_failed_check_is_shown_and_keeps_the_old_prices(self):
        before = list(GasPrice.objects.values())
        with patch(self.download, side_effect=BoardPriceError("The site is down.")):
            response = self.run_update("prices")
        self.assertContains(response, "Last run failed")
        self.assertContains(response, "The site is down. No prices were changed.")
        self.assertEqual(list(GasPrice.objects.values()), before)

    def test_failure_keeps_the_last_time_it_worked(self):
        with patch(self.download), patch(self.to_text, return_value=BoardPriceTests.sample):
            self.run_update("prices")
        worked = Update.objects.get(kind="prices").last_worked
        with patch(self.download, side_effect=BoardPriceError("Down.")):
            self.run_update("prices")
        update = Update.objects.get(kind="prices")
        self.assertFalse(update.worked)
        self.assertEqual(update.last_worked, worked)

    def test_automatic_checks_show_on_the_page(self):
        with patch(self.download, side_effect=BoardPriceError("Down.")):
            with self.assertRaises(CommandError):
                call_command("update_prices", stdout=StringIO())
        self.assertContains(self.client.get(self.page), "Last run failed")

    def test_dry_run_leaves_no_record(self):
        with patch(self.download), patch(self.to_text, return_value=BoardPriceTests.sample):
            call_command("update_prices", dry_run=True, stdout=StringIO())
        self.assertFalse(Update.objects.exists())

    def test_places_button(self):
        self.assertContains(self.run_update("places"), "places loaded.")
        self.assertGreater(ZoneArea.objects.count(), 2000)

    def test_only_superusers_can_use_it(self):
        staff = get_user_model().objects.create_user("staff", password="x", is_staff=True)
        for user, status in [(staff, 403), (self.driver, 302), (None, 302)]:
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.assertEqual(self.client.get(self.page).status_code, status)
            response = self.client.post(f"{self.page}run/places/")
            self.assertEqual(response.status_code, status)
        self.assertFalse(Update.objects.exists())

    def test_updates_need_the_button(self):
        self.assertEqual(self.client.get(f"{self.page}run/places/").status_code, 405)
        self.assertEqual(self.client.post(f"{self.page}run/nope/").status_code, 404)

    def set_up_admin(self, password, demo=""):
        environ = {"FUELFARE_ADMIN_PASSWORD": password, "FUELFARE_DEMO_PASSWORD": demo}
        with patch.dict("os.environ", environ):
            start_online.Command(stdout=StringIO()).set_up_admin()
        return get_user_model().objects.filter(username="fuelfare_admin").first()

    def test_online_admin_login(self):
        admin = self.set_up_admin("Long-Enough-Pass-1")
        self.assertTrue(admin.is_superuser and admin.is_staff)
        self.assertTrue(admin.check_password("Long-Enough-Pass-1"))
        self.assertTrue(self.set_up_admin("A-Newer-Pass-2").check_password("A-Newer-Pass-2"))

    def test_online_admin_needs_a_good_password(self):
        for password, demo in [("", ""), ("password", ""), ("Shared-Pass-12", "Shared-Pass-12")]:
            self.assertIsNone(self.set_up_admin(password, demo))
