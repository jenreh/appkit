"""Road routes from an OSRM-compatible API.

The public demo server is the one the map component also uses. When it cannot
be reached the route falls back to straight lines with an estimated distance
and duration.
"""

import itertools
import logging
import math

import httpx2

from appkit_copilotkit_demo.route_planner import web
from appkit_copilotkit_demo.route_planner.trip import Place, TripState

logger = logging.getLogger(__name__)

ROUTING_URL = "https://router.project-osrm.org"
EARTH_RADIUS_KM = 6371.0
ESTIMATED_SPEED_KMH = 80.0


def haversine_km(a: Place, b: Place) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    d_lat = lat2 - lat1
    d_lng = math.radians(b.lng - a.lng)
    h = (
        math.sin(d_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(d_lng / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def _osrm_url(stops: list[Place]) -> str:
    coordinates = ";".join(f"{stop.lng},{stop.lat}" for stop in stops)
    return f"{ROUTING_URL}/route/v1/driving/{coordinates}"


async def _fetch_road_route(
    stops: list[Place], client: httpx2.AsyncClient
) -> tuple[list[list[float]], float, float]:
    response = await client.get(
        _osrm_url(stops),
        params={"overview": "simplified", "geometries": "geojson"},
    )
    response.raise_for_status()
    route = response.json()["routes"][0]
    path = [[float(lng), float(lat)] for lng, lat in route["geometry"]["coordinates"]]
    return path, route["distance"] / 1000, route["duration"] / 60


def _straight_route(stops: list[Place]) -> tuple[list[list[float]], float, float]:
    distance = sum(haversine_km(a, b) for a, b in itertools.pairwise(stops))
    duration = distance / ESTIMATED_SPEED_KMH * 60
    return [[stop.lng, stop.lat] for stop in stops], distance, duration


async def update_route(
    trip: TripState, client: httpx2.AsyncClient | None = None
) -> TripState:
    """Recompute ``path``, distance and duration of ``trip`` from its stops."""
    if len(trip.stops) < 2:  # noqa: PLR2004
        trip.path, trip.distance_km, trip.duration_min = [], 0.0, 0.0
        trip.estimated = False
        return trip
    try:
        if client is None:
            async with web.http_client() as own_client:
                route = await _fetch_road_route(trip.stops, own_client)
        else:
            route = await _fetch_road_route(trip.stops, client)
        trip.estimated = False
    except (httpx2.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("Routing failed, using straight lines: %s", exc)
        route = _straight_route(trip.stops)
        trip.estimated = True
    trip.path, trip.distance_km, trip.duration_min = route
    return trip
