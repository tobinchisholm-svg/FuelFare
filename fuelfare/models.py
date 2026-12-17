from django.conf import settings
from django.db import models
from django.db.models import F, Q


# FuelType
# What it is: a kind of fuel, such as Regular, Premium, or Diesel.
# What it does: links each vehicle to the fuel it uses, and lets gas prices be
# stored separately for each fuel.
# Rules: each fuel type name can only exist once.
class FuelType(models.Model):
    name = models.CharField(max_length=30, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# Vehicle
# What it is: one vehicle in the shared catalogue, loaded from Natural
# Resources Canada's fuel consumption data.
# What it does: supplies the fuel ratings used in trip calculations. 
# The combined rating (L/100 km) is the one used for trip fuel use and range.
# tank_litres is the fuel tank size, used for gas stops and rule 12.
# is_custom marks a vehicle a driver entered themselves because it isn't in the
# official data. Those never show up in the shared catalogue, and the details
# the driver isn't asked for are left blank.
# Rules: each exact vehicle configuration can only exist once, and all fuel
# ratings must be above 0. A vehicle can't be deleted while a garage entry or
# trip uses it.
class Vehicle(models.Model):
    fuel_type = models.ForeignKey(
        FuelType,
        on_delete=models.PROTECT,
        related_name="vehicles",
    )
    year = models.PositiveSmallIntegerField()
    make = models.CharField(max_length=50)
    model = models.CharField(max_length=80)
    engine_litres = models.DecimalField(
        max_digits=3, decimal_places=1, null=True, blank=True
    )
    cylinders = models.PositiveSmallIntegerField(null=True, blank=True)
    transmission = models.CharField(max_length=20, blank=True)
    city_l_100km = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True
    )
    highway_l_100km = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True
    )
    combined_l_100km = models.DecimalField(max_digits=4, decimal_places=1)
    tank_litres = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
    )
    is_custom = models.BooleanField(default=False)

    class Meta:
        ordering = ["-year", "make", "model"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "year",
                    "make",
                    "model",
                    "engine_litres",
                    "cylinders",
                    "transmission",
                    "fuel_type",
                ],
                name="unique_vehicle_configuration",
            ),
            models.CheckConstraint(
                condition=Q(city_l_100km__gt=0),
                name="vehicle_city_rating_above_0",
            ),
            models.CheckConstraint(
                condition=Q(highway_l_100km__gt=0),
                name="vehicle_highway_rating_above_0",
            ),
            models.CheckConstraint(
                condition=Q(combined_l_100km__gt=0),
                name="vehicle_combined_rating_above_0",
            ),
            models.CheckConstraint(
                condition=Q(tank_litres__gt=0),
                name="vehicle_tank_above_0",
            ),
        ]

    def __str__(self):
        name = f"{self.year} {self.make} {self.model}"
        return f"{name} {self.engine_litres}L" if self.engine_litres else name

    @property
    def transmission_name(self):
        """Turn Natural Resources Canada's code into words: 'AS6' is 'Automatic, 6-speed'."""
        kinds = {"A": "Automatic", "AS": "Automatic", "AM": "Automated manual",
                 "AV": "CVT", "M": "Manual"}
        letters = self.transmission.rstrip("0123456789")
        speeds = self.transmission[len(letters):]
        name = kinds.get(letters, self.transmission)
        return f"{name}, {speeds}-speed" if speeds and letters in kinds else name


# PriceZone
# What it is: a gas pricing zone, such as NS Zone 1.
# What it does: groups the areas that share the same regulated gas prices.
# Trips, gas prices, and fuel stops all point to a zone.
# Rules: each zone name can only exist once.
class PriceZone(models.Model):
    name = models.CharField(max_length=60, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# ZoneArea
# What it is: a county or community that belongs to a price zone.
# What it does: lets the app work out which zone a location is in, so it can
# price a trip's starting point and each suggested gas station. A community is
# only needed for counties that are split between zones. The latitude and
# longitude put the community on the route map.
# Rules: each province, county, and community combination can only exist once.
class ZoneArea(models.Model):
    zone = models.ForeignKey(
        PriceZone,
        on_delete=models.PROTECT,
        related_name="areas",
    )
    province = models.CharField(max_length=2, default="NS")
    county = models.CharField(max_length=60)
    # A blank community means the area covers the whole county.
    community = models.CharField(max_length=80, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["province", "county", "community"]
        constraints = [
            models.UniqueConstraint(
                fields=["province", "county", "community"],
                name="unique_zone_area",
            ),
        ]

    def __str__(self):
        area = f"{self.community}, {self.county}" if self.community else self.county
        return f"{area}, {self.province}"


# GasPrice
# What it is: the regulated prices for one fuel type, in one zone, for one week.
# price_per_litre is the maximum, and min_price_per_litre is the minimum.
# What it does: provides the prices used for trip costs, gas stop suggestions,
# and the cost-today comparison. "source" records whether the price was typed
# in by an admin or imported automatically.
# Rules: only one price per zone, fuel type, and week. The price must be above
# 0, the minimum can't be more than the maximum, and source must be manual or
# import.
class GasPrice(models.Model):
    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        IMPORT = "import", "Import"

    zone = models.ForeignKey(
        PriceZone,
        on_delete=models.PROTECT,
        related_name="gas_prices",
    )
    fuel_type = models.ForeignKey(
        FuelType,
        on_delete=models.PROTECT,
        related_name="gas_prices",
    )
    week_start = models.DateField()
    # Stores the regulated maximum price for the zone and fuel type.
    price_per_litre = models.DecimalField(max_digits=5, decimal_places=3)
    # The regulated minimum. Blank for older prices that only had a maximum.
    min_price_per_litre = models.DecimalField(
        max_digits=5,
        decimal_places=3,
        null=True,
        blank=True,
    )
    source = models.CharField(
        max_length=10,
        choices=Source.choices,
        default=Source.MANUAL,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-week_start", "zone", "fuel_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["zone", "fuel_type", "week_start"],
                name="unique_gas_price_per_week",
            ),
            models.CheckConstraint(
                condition=Q(price_per_litre__gt=0),
                name="gas_price_above_0",
            ),
            models.CheckConstraint(
                condition=Q(min_price_per_litre__gt=0)
                & Q(min_price_per_litre__lte=F("price_per_litre")),
                name="gas_price_min_between_0_and_max",
            ),
            models.CheckConstraint(
                condition=Q(source__in=["manual", "import"]),
                name="gas_price_valid_source",
            ),
        ]

    def __str__(self):
        return (
            f"{self.zone} {self.fuel_type} ({self.week_start}): "
            f"${self.price_per_litre}/L"
        )


# GarageVehicle
# What it is: a vehicle that a driver has saved to their own garage.
# What it does: connects drivers to catalogue vehicles, and stores the
# driver's nickname for each one. It also stores the tank size the driver entered,
# because the official ratings don't include it.
# Rules: a driver can only save the same vehicle once. Deleting a driver
# removes their garage.
class GarageVehicle(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="garage_vehicles",
    )
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.PROTECT,
        related_name="garage_entries",
    )
    nickname = models.CharField(max_length=40, blank=True)
    tank_litres = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["user", "nickname"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "vehicle"],
                name="unique_garage_vehicle_per_user",
            ),
            models.CheckConstraint(
                condition=Q(tank_litres__gt=0),
                name="garage_tank_litres_above_0",
            ),
        ]

    def __str__(self):
        return self.nickname or str(self.vehicle)

    @property
    def tank_size(self):
        """The driver's own tank size, or the catalogue's if they didn't enter one."""
        return self.tank_litres or self.vehicle.tank_litres


# Trip
# What it is: a trip that a driver has saved.
# What it does: stores the route, vehicle, starting zone, passengers, and the
# driver's description of the trip. It also keeps the price, litres, and total
# cost from when the trip was calculated, so past trips show what they
# originally cost. The cost today is worked out when the trip is viewed.
# price_source records whether the price came from the zone or was typed in by
# the driver.
# Rules: distance, price, litres, and total cost must be above 0, there must be
# at least 1 person, and starting fuel can't be negative. Deleting a driver
# removes their trips.
class Trip(models.Model):
    class PriceSource(models.TextChoices):
        ZONE = "zone", "Zone price"
        DRIVER = "driver", "Entered by driver"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trips",
    )
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.PROTECT,
        related_name="trips",
    )
    zone = models.ForeignKey(
        PriceZone,
        on_delete=models.PROTECT,
        related_name="trips",
        help_text="Starting zone used for the full-trip cost.",
    )
    name = models.CharField(max_length=60, blank=True)
    description = models.TextField(blank=True)
    start_location = models.CharField(max_length=200)
    destination = models.CharField(max_length=200)
    distance_km = models.DecimalField(
        max_digits=7,
        decimal_places=1,
        help_text="One-way distance in kilometres.",
    )
    is_round_trip = models.BooleanField(default=False)
    people_count = models.PositiveSmallIntegerField(default=1)
    starting_fuel_litres = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        null=True,
        blank=True,
    )
    # These values are copied when calculated so later price changes
    # do not alter the driver's trip history.
    price_per_litre = models.DecimalField(max_digits=5, decimal_places=3)
    price_source = models.CharField(
        max_length=10,
        choices=PriceSource.choices,
        default=PriceSource.ZONE,
    )
    litres_used = models.DecimalField(max_digits=7, decimal_places=2)
    total_cost = models.DecimalField(max_digits=8, decimal_places=2)
    trip_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-trip_date", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(distance_km__gt=0),
                name="trip_distance_above_0",
            ),
            models.CheckConstraint(
                condition=Q(people_count__gte=1),
                name="trip_people_at_least_1",
            ),
            models.CheckConstraint(
                condition=Q(starting_fuel_litres__gte=0),
                name="trip_starting_fuel_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(price_per_litre__gt=0),
                name="trip_price_above_0",
            ),
            models.CheckConstraint(
                condition=Q(price_source__in=["zone", "driver"]),
                name="trip_valid_price_source",
            ),
            models.CheckConstraint(
                condition=Q(litres_used__gt=0),
                name="trip_litres_above_0",
            ),
            models.CheckConstraint(
                condition=Q(total_cost__gt=0),
                name="trip_total_cost_above_0",
            ),
        ]

    def __str__(self):
        if self.name:
            return self.name
        # Just the towns: "Lunenburg, Lunenburg County" is too long for a title.
        start, end = (place.split(",")[0] for place in (self.start_location, self.destination))
        return f"{start} to {end}"


# TripFuelStop
# What it is: a gas stop that a driver selected for a saved trip.
# What it does: records the station, how far along the route it is, the order
# of the stop, how much gas to buy, and the price when it was selected. Each
# stop has its own zone because a trip can cross into other price zones.
# Rules: stop numbers start at 1 and can't repeat within a trip, litres and
# price must be above 0, and the distance can't be negative. Deleting a trip
# removes its stops.
class TripFuelStop(models.Model):
    trip = models.ForeignKey(
        Trip,
        on_delete=models.CASCADE,
        related_name="fuel_stops",
    )
    zone = models.ForeignKey(
        PriceZone,
        on_delete=models.PROTECT,
        related_name="fuel_stops",
    )
    stop_order = models.PositiveSmallIntegerField()
    station_name = models.CharField(max_length=120)
    address = models.CharField(max_length=200)
    km_from_start = models.DecimalField(max_digits=7, decimal_places=1)
    litres_to_buy = models.DecimalField(max_digits=6, decimal_places=2)
    # Copied when selected so the saved stop keeps its original price.
    price_per_litre = models.DecimalField(max_digits=5, decimal_places=3)

    class Meta:
        ordering = ["trip", "stop_order"]
        constraints = [
            models.UniqueConstraint(
                fields=["trip", "stop_order"],
                name="unique_stop_order_per_trip",
            ),
            models.CheckConstraint(
                condition=Q(stop_order__gte=1),
                name="stop_order_at_least_1",
            ),
            models.CheckConstraint(
                condition=Q(km_from_start__gte=0),
                name="stop_km_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(litres_to_buy__gt=0),
                name="stop_litres_above_0",
            ),
            models.CheckConstraint(
                condition=Q(price_per_litre__gt=0),
                name="stop_price_above_0",
            ),
        ]

    def __str__(self):
        return f"Stop {self.stop_order}: {self.station_name}"


# ContactMessage
# What it is: a message someone sent from the Contact page.
# What it does: keeps the message so it can be read in the admin site.
class ContactMessage(models.Model):
    class Topic(models.TextChoices):
        PROBLEM = "problem", "Something isn't working"
        PRICE = "price", "A gas price looks wrong"
        CAR = "car", "A car is missing or wrong"
        IDEA = "idea", "I have an idea"
        OTHER = "other", "Something else"

    name = models.CharField(max_length=80)
    email = models.EmailField()
    topic = models.CharField(max_length=10, choices=Topic.choices)
    message = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_topic_display()} ({self.name})"


# DriverSettings
# What it is: the choices a driver makes on the Account page.
# What it does: sets the site's colours, and fills in the driver's home town and
# usual car on a new trip.
# Rules: one per driver. Deleting a driver removes it. Removing the usual car
# from the garage only clears that choice.
class DriverSettings(models.Model):
    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"
        AUTO = "auto", "Match my device"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="driver_settings",
    )
    theme = models.CharField(max_length=5, choices=Theme.choices, default=Theme.LIGHT)
    home_town = models.CharField(max_length=200, blank=True)
    usual_car = models.ForeignKey(
        GarageVehicle,
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name_plural = "driver settings"

    def __str__(self):
        return f"{self.user}'s settings"


# DrivingRoute
# What it is: the driving route between two places, from OpenStreetMap's roads.
# What it does: fills in a trip's distance and draws the roads on the map. Saving
# it means the same route is only looked up once.
# Rules: one route for each pair of places, and the distance must be above 0.
class DrivingRoute(models.Model):
    start_lat = models.FloatField()
    start_lon = models.FloatField()
    end_lat = models.FloatField()
    end_lon = models.FloatField()
    km = models.DecimalField(max_digits=7, decimal_places=1)
    minutes = models.PositiveIntegerField()
    # Points along the road: [[latitude, longitude], ...]
    line = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["start_lat", "start_lon", "end_lat", "end_lon"],
                name="unique_driving_route",
            ),
            models.CheckConstraint(condition=Q(km__gt=0), name="driving_route_km_above_0"),
        ]

    def __str__(self):
        return f"{self.km} km, {self.minutes} min"


# Update
# What it is: how the last gas price, place, or vehicle update went.
# What it does: fills in the Updates page in the admin site, including for the
# gas price checks that run by themselves.
# Rules: one row for each kind of update.
class Update(models.Model):
    class Kind(models.TextChoices):
        PRICES = "prices", "Gas prices"
        PLACES = "places", "Places"
        VEHICLES = "vehicles", "Vehicles"

    kind = models.CharField(max_length=10, choices=Kind.choices, unique=True)
    last_run = models.DateTimeField()
    last_worked = models.DateTimeField(null=True, blank=True)
    worked = models.BooleanField()
    message = models.TextField()

    def __str__(self):
        return self.get_kind_display()
