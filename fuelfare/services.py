import math
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction, IntegrityError

from .models import GarageVehicle, GasPrice, PriceZone, Trip, TripFuelStop, ZoneArea

CENT = Decimal("0.01")

# Trips are planned so the tank never goes below this share of its size.
FUEL_RESERVE = Decimal("0.10")

ROUTE_FIELDS = ["vehicle", "start_location", "destination",
                "distance_km", "is_round_trip", "trip_date"]

class TripSaveError(Exception):
    """A business rule stopped the trip from being saved."""

def find_tank_size(user, vehicle):
    """Return the tank size in litres, or None if it isn't known."""
    car = GarageVehicle.objects.filter(user=user, vehicle=vehicle).first()
    return car.tank_size if car else vehicle.tank_litres

def check_starting_fuel(user, vehicle, starting_fuel_litres):
    """Rule 12: starting fuel can't exceed the tank size when it's known."""
    tank = find_tank_size(user, vehicle)
    if tank and starting_fuel_litres is not None and starting_fuel_litres > tank:
        raise TripSaveError(
            f"Starting fuel can't be more than the {vehicle}'s {tank} L tank."
        )

def plan_fuel(trip):
    """Work out whether a trip needs gas stops. Returns None if the tank size isn't known.

    A trip without a starting fuel amount is assumed to leave with a full tank.
    """
    tank = find_tank_size(trip.user, trip.vehicle)
    if not tank:
        return None
    reserve = tank * FUEL_RESERVE
    start = tank if trip.starting_fuel_litres is None else trip.starting_fuel_litres
    usable = max(start - reserve, Decimal(0))
    short = trip.litres_used - usable
    range_km = usable * 100 / trip.vehicle.combined_l_100km
    return {
        "tank": tank,
        "reserve": reserve.quantize(Decimal("0.1")),
        "start": start,
        "full_tank": trip.starting_fuel_litres is None,
        "stops": math.ceil(short / (tank - reserve)) if short > 0 else 0,
        # How far the car can go before it's down to the reserve.
        "range_km": int(range_km),
        "reaches_destination": range_km >= trip.distance_km,
        "destination": trip.destination.split(",")[0],
        "left": max(start - trip.litres_used, Decimal(0)).quantize(Decimal("0.1")),
    }

def find_gas_price(zone, vehicle, trip_date):
    """Return the newest GasPrice for this zone and fuel on or before the date (rule 9)."""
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
    return gas_price

def save_trip_with_stops(*, user, vehicle, zone, start_location, destination,
                         distance_km, trip_date, is_round_trip=False,
                         people_count=1, starting_fuel_litres=None,
                         name="", description="", custom_price=None, stops=()):
    """Save a trip and its selected gas stops as one unit of work.

    custom_price is the $/L the driver typed in. None means use the zone price.
    """
    distance_km = Decimal(distance_km)
    if distance_km <= 0:
        raise TripSaveError("Distance must be above 0.")
    if people_count < 1:
        raise TripSaveError("A trip needs at least 1 person.")

    if starting_fuel_litres is not None:
        starting_fuel_litres = Decimal(starting_fuel_litres)
    check_starting_fuel(user, vehicle, starting_fuel_litres)

    price, litres, total_cost = calculate_cost(
        zone, vehicle, distance_km, is_round_trip, trip_date, custom_price
    )

    # Transaction boundary: the trip and all its stops commit or roll back together.
    with transaction.atomic():
        trip = Trip.objects.create(
            user=user, vehicle=vehicle, zone=zone, name=name,
            description=description, start_location=start_location,
            destination=destination, distance_km=distance_km,
            is_round_trip=is_round_trip, people_count=people_count,
            starting_fuel_litres=starting_fuel_litres,
            price_per_litre=price, price_source=price_source(custom_price),
            litres_used=litres,
            total_cost=total_cost, trip_date=trip_date,
        )
        for order, stop in enumerate(stops, start=1):
            TripFuelStop.objects.create(trip=trip, stop_order=order, **stop)

    return trip

def simplify(text):
    """Lowercase letters and numbers only, so 'Chéticamp' matches 'cheticamp'."""
    text = unicodedata.normalize("NFKD", text).lower()
    return "".join(c for c in text if c.isalnum())

def find_zone(location):
    """Find the price zone for a location, like 'Mulgrave, Guysborough County'.

    Names must match exactly, so 'Sydney Mines' is never mistaken for 'Sydney'.
    """
    communities = {}  # name: [(county, zone id), ...]
    counties = {}     # whole counties only: {name: zone id}
    for county, community, zone_id in ZoneArea.objects.values_list(
        "county", "community", "zone_id"
    ):
        if community:
            communities.setdefault(simplify(community), []).append((county, zone_id))
        else:
            counties[simplify(county)] = zone_id

    parts = [simplify(part) for part in location.split(",")]

    # Try each part as a community. This also handles '12 Main St, Truro, NS'.
    for position, part in enumerate(parts):
        matches = communities.get(part, [])
        # If a county comes after the name, only keep the match in that county.
        rest = [p.removesuffix("county") for p in parts[position + 1:]]
        in_county = [match for match in matches if simplify(match[0]) in rest]
        matches = in_county or matches
        zone_ids = {zone_id for _, zone_id in matches}
        if len(zone_ids) == 1:
            return PriceZone.objects.get(pk=zone_ids.pop())
        if zone_ids:
            names = ", ".join(sorted({county for county, _ in matches}))
            raise TripSaveError(
                f"There's more than one {location.split(',')[position].strip()}. "
                f"Add the county: {names}."
            )

    # Otherwise, use the county if the whole county is in one zone.
    for part in parts:
        zone_id = counties.get(part.removesuffix("county"))
        if zone_id:
            return PriceZone.objects.get(pk=zone_id)

    raise TripSaveError(
        "FuelFare doesn't have a price zone for that location yet. "
        "Pick a place from the list."
    )

def price_source(custom_price):
    if custom_price is None:
        return Trip.PriceSource.ZONE
    return Trip.PriceSource.DRIVER

def calculate_cost(zone, vehicle, distance_km, is_round_trip, trip_date, custom_price=None):
    """Return (price per litre, litres, total cost) for a trip."""
    if custom_price is None:
        price = find_gas_price(zone, vehicle, trip_date).price_per_litre
    else:
        price = custom_price
    total_km = distance_km * 2 if is_round_trip else distance_km
    litres = (total_km * vehicle.combined_l_100km / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    return price, litres, (litres * price).quantize(CENT, rounding=ROUND_HALF_UP)

def update_trip(trip, custom_price=None):
    """Save a driver's edits. `trip` has the edits applied but isn't saved yet.

    custom_price is the $/L the driver typed in. None means use the zone price.
    """
    original = Trip.objects.get(pk=trip.pk)
    route_changed = any(getattr(original, f) != getattr(trip, f) for f in ROUTE_FIELDS)

    check_starting_fuel(trip.user, trip.vehicle, trip.starting_fuel_litres)

    # The price changes if the driver typed one, or went back to the zone price.
    price_changed = (
        custom_price is not None or original.price_source == Trip.PriceSource.DRIVER
    )

    # Rule 10: a changed route gets a new zone, price, and cost.
    if route_changed:
        trip.zone = find_zone(trip.start_location)
    if route_changed or price_changed:
        trip.price_source = price_source(custom_price)
        trip.price_per_litre, trip.litres_used, trip.total_cost = calculate_cost(
            trip.zone, trip.vehicle, trip.distance_km, trip.is_round_trip, trip.trip_date,
            custom_price,
        )

    with transaction.atomic():
        trip.save()
        if route_changed:
            trip.fuel_stops.all().delete()
    return trip

class GarageError(Exception):
    """A business rule stopped a garage change."""

def add_to_garage(user, vehicle, nickname="", tank_litres=None):
    """Add a catalogue vehicle to a driver's garage."""
    if GarageVehicle.objects.filter(user=user, vehicle=vehicle).exists():
        raise GarageError("This vehicle is already in your garage.")
    try:
        with transaction.atomic():
            return GarageVehicle.objects.create(
                user=user, vehicle=vehicle, nickname=nickname, tank_litres=tank_litres
            )
    except IntegrityError:
        # Two requests passed the check above at the same time;
        # the database's unique constraint stopped the second one.
        raise GarageError("This vehicle is already in your garage.")
