"""Driving routes from OpenStreetMap's routing server. It's free and needs no key.

https://routing.openstreetmap.de/about.html asks for light, non-commercial use: at most
one request a second, and a user agent that says who's asking. So each route is saved
the first time it's looked up, and lookups take turns.
"""
import json
import logging
import threading
import time
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .models import DrivingRoute
from .services import find_spot

logger = logging.getLogger(__name__)

URL = "https://routing.openstreetmap.de/routed-car/route/v1/driving/"
USER_AGENT = "FuelFare/1.0 (+https://github.com/tobinchisholm-svg/FuelFare)"
TIMEOUT = 10  # seconds
# How far a town's point on the map can be from the nearest road, in metres.
ROAD_DISTANCE = 5000

turn = threading.Lock()
last_request = 0.0


class RouteError(Exception):
    """There's no driving route to show. The message is safe to show the driver."""


def find_route(start_location, destination):
    """Return the DrivingRoute between two places, or raise RouteError."""
    ends = []
    for place in (start_location, destination):
        spot = find_spot(place)
        if spot is None:
            raise RouteError("Pick both towns from the list to fill in the distance.")
        ends.append(spot)
    if ends[0] == ends[1]:
        raise RouteError("From and To are the same place. Type in how far you'll drive.")

    (start_lat, start_lon), (end_lat, end_lon) = ends
    key = dict(start_lat=start_lat, start_lon=start_lon, end_lat=end_lat, end_lon=end_lon)
    route = DrivingRoute.objects.filter(**key).first()
    if route is None:
        details = look_up(*ends)
        # Two lookups can finish at once, so this can't be a plain create.
        route, _ = DrivingRoute.objects.update_or_create(**key, defaults=details)
    return route


def wait_for_turn():
    """Keep lookups at least a second apart."""
    global last_request
    with turn:
        time.sleep(max(0, last_request + 1 - time.monotonic()))
        last_request = time.monotonic()


def look_up(start, end):
    """Ask the routing server. Returns the km, minutes, and line for a DrivingRoute."""
    # They want longitude first.
    points = ";".join(f"{longitude},{latitude}" for latitude, longitude in (start, end))
    request = Request(
        f"{URL}{points}?overview=full&geometries=geojson&radiuses={ROAD_DISTANCE};{ROAD_DISTANCE}",
        headers={"User-Agent": USER_AGENT},
    )
    wait_for_turn()
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            found = json.load(response)["routes"][0]
        km = round(Decimal(found["distance"]) / 1000, 1)
        if km <= 0:
            raise ValueError("The route has no length.")
        return {
            "km": km,
            "minutes": round(found["duration"] / 60),
            "line": [[round(latitude, 5), round(longitude, 5)]
                     for longitude, latitude in found["geometry"]["coordinates"]],
        }
    except HTTPError as error:
        reason = error.read(500).decode(errors="replace")
        logger.warning("The routing server answered %s: %s", error.code, reason)
        if "NoRoute" in reason or "NoSegment" in reason:
            raise RouteError("There's no road between those towns. Type in the distance.") from error
        raise RouteError("Couldn't look up the distance. Type it in instead.") from error
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        # No internet, too slow, or an answer that doesn't make sense
        logger.warning("The route lookup failed: %r", error)
        raise RouteError("Couldn't look up the distance. Type it in instead.") from error
