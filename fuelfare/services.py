from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction, IntegrityError

from .models import GarageVehicle, GasPrice, Trip, TripFuelStop, ZoneArea

CENT = Decimal("0.01")

ROUTE_FIELDS = ["vehicle", "start_location", "destination",
                "distance_km", "is_round_trip", "trip_date"]

class TripSaveError(Exception):
    """A business rule stopped the trip from being saved."""

def save_trip_with_stops(*, user, vehicle, zone, start_location, destination,
                         distance_km, trip_date, is_round_trip=False,
                         people_count=1, starting_fuel_litres=None,
                         name="", description="", stops=()):
    """Save a trip and its selected gas stops as one unit of work."""
    distance_km = Decimal(distance_km)
    if distance_km <= 0:
        raise TripSaveError("Distance must be above 0.")
    if people_count < 1:
        raise TripSaveError("A trip needs at least 1 person.")

    # Rule 9: a gas price must exist on or before the trip date.
    gas_price = (
        GasPrice.objects.filter(
            zone=zone,
            fuel_type_id=vehicle.fuel_type_id,
            week_start__lte=trip_date,
        )
        .order_by("-week_start")
        .first()
    )
    if gas_price is None:
        raise TripSaveError("No gas price for this zone and fuel type on that date.")

    # Rule 12: starting fuel can't exceed the tank size when it's known.
    if starting_fuel_litres is not None:
        starting_fuel_litres = Decimal(starting_fuel_litres)
        if vehicle.tank_litres and starting_fuel_litres > vehicle.tank_litres:
            raise TripSaveError(
                f"Starting fuel can't be more than the {vehicle}'s {vehicle.tank_litres} L tank."
            )

    total_km = distance_km * 2 if is_round_trip else distance_km
    litres = (total_km * vehicle.combined_l_100km / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    price = gas_price.price_per_litre
    total_cost = (litres * price).quantize(CENT, rounding=ROUND_HALF_UP)

    # Transaction boundary: the trip and all its stops commit or roll back together.
    with transaction.atomic():
        trip = Trip.objects.create(
            user=user, vehicle=vehicle, zone=zone, name=name,
            description=description, start_location=start_location,
            destination=destination, distance_km=distance_km,
            is_round_trip=is_round_trip, people_count=people_count,
            starting_fuel_litres=starting_fuel_litres,
            price_per_litre=price, litres_used=litres,
            total_cost=total_cost, trip_date=trip_date,
        )
        for order, stop in enumerate(stops, start=1):
            TripFuelStop.objects.create(trip=trip, stop_order=order, **stop)

    return trip

def find_zone(location):
    """Find the price zone for a typed location, like 'Port Hawkesbury, NS'."""
    text = location.lower()

    # Check communities first, since they're more specific than counties.
    for area in ZoneArea.objects.exclude(community="").select_related("zone"):
        if area.community.lower() in text:
            return area.zone

    for area in ZoneArea.objects.filter(community="").select_related("zone"):
        if area.county.lower() in text:
            return area.zone

    raise TripSaveError("FuelFare doesn't have a price zone for that location yet.")

def calculate_cost(zone, vehicle, distance_km, is_round_trip, trip_date):
    """Return (price per litre, litres, total cost) for a trip."""
    gas_price = (
        GasPrice.objects.filter(
            zone=zone,
            fuel_type_id=vehicle.fuel_type_id,
            week_start__lte=trip_date,
        )
        .order_by("-week_start")
        .first()
    )
    if gas_price is None:
        raise TripSaveError("No gas price for this zone and fuel type on that date.")
    total_km = distance_km * 2 if is_round_trip else distance_km
    litres = (total_km * vehicle.combined_l_100km / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    price = gas_price.price_per_litre
    return price, litres, (litres * price).quantize(CENT, rounding=ROUND_HALF_UP)

def update_trip(trip):
    """Save a driver's edits. `trip` has the edits applied but isn't saved yet."""
    original = Trip.objects.get(pk=trip.pk)
    route_changed = any(getattr(original, f) != getattr(trip, f) for f in ROUTE_FIELDS)

    # Rule 12: starting fuel can't exceed the tank size when it's known.
    if trip.starting_fuel_litres is not None:
        if trip.vehicle.tank_litres and trip.starting_fuel_litres > trip.vehicle.tank_litres:
            raise TripSaveError(
                f"Starting fuel can't be more than the {trip.vehicle}'s {trip.vehicle.tank_litres} L tank."
            )

    # Rule 10: a changed route gets a new zone, price, and cost.
    if route_changed:
        trip.zone = find_zone(trip.start_location)
        trip.price_per_litre, trip.litres_used, trip.total_cost = calculate_cost(
            trip.zone, trip.vehicle, trip.distance_km, trip.is_round_trip, trip.trip_date
        )

    with transaction.atomic():
        trip.save()
        if route_changed:
            trip.fuel_stops.all().delete()
    return trip

class GarageError(Exception):
    """A business rule stopped a garage change."""

def add_to_garage(user, vehicle, nickname=""):
    """Add a catalogue vehicle to a driver's garage."""
    if GarageVehicle.objects.filter(user=user, vehicle=vehicle).exists():
        raise GarageError("This vehicle is already in your garage.")
    try:
        with transaction.atomic():
            return GarageVehicle.objects.create(
                user=user, vehicle=vehicle, nickname=nickname
            )
    except IntegrityError:
        # Two requests passed the check above at the same time;
        # the database's unique constraint stopped the second one.
        raise GarageError("This vehicle is already in your garage.")