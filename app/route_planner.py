"""Trip planning for the CopilotKit route example.

A small built-in gazetteer answers for common cities at once; the public
Photon search (OpenStreetMap data) finds every other place. Road routes come
from an OSRM-compatible API (the public demo server the map component also
uses); when it cannot be reached the route falls back to straight lines with
an estimated distance and duration.
"""

import itertools
import logging
import math
import re
from collections.abc import Sequence

import httpx2
from pydantic import BaseModel

logger = logging.getLogger(__name__)

ROUTING_URL = "https://router.project-osrm.org"
PLACE_SEARCH_URL = "https://photon.komoot.io/api"
HTTP_TIMEOUT_S = 8.0
EARTH_RADIUS_KM = 6371.0
ESTIMATED_SPEED_KMH = 80.0
DEFAULT_BOUNDS = [[5.9, 47.3], [15.0, 55.1]]
"""Germany: the map view before any route exists."""
PLACE_MARGIN_DEG = 0.15


class PlaceSearchError(Exception):
    """The place search cannot be reached or answers nonsense."""


class Place(BaseModel):
    name: str
    lng: float
    lat: float


class TripState(BaseModel):
    """Shared state between the route agent and the page."""

    stops: list[Place] = []
    path: list[list[float]] = []
    distance_km: float = 0.0
    duration_min: float = 0.0
    estimated: bool = False


# name, longitude, latitude, other spellings
_PLACES: tuple[tuple[str, float, float, tuple[str, ...]], ...] = (
    ("Berlin", 13.4050, 52.5200, ()),
    ("Hamburg", 9.9937, 53.5511, ()),
    ("Munich", 11.5820, 48.1351, ("münchen", "muenchen")),
    ("Cologne", 6.9603, 50.9375, ("köln", "koeln")),
    ("Frankfurt", 8.6821, 50.1109, ()),
    ("Stuttgart", 9.1829, 48.7758, ()),
    ("Düsseldorf", 6.7735, 51.2277, ("dusseldorf", "duesseldorf")),
    ("Leipzig", 12.3731, 51.3397, ()),
    ("Dresden", 13.7373, 51.0504, ()),
    ("Hannover", 9.7320, 52.3759, ("hanover",)),
    ("Nuremberg", 11.0767, 49.4521, ("nürnberg", "nuernberg")),
    ("Bremen", 8.8017, 53.0793, ()),
    ("Freiburg", 7.8421, 47.9990, ()),
    ("Kiel", 10.1228, 54.3233, ()),
    ("Rostock", 12.0991, 54.0924, ()),
    ("Heidelberg", 8.6724, 49.3988, ()),
    ("Innsbruck", 11.4041, 47.2692, ()),
    ("Salzburg", 13.0550, 47.8095, ()),
    ("Vienna", 16.3738, 48.2082, ("wien",)),
    ("Zurich", 8.5417, 47.3769, ("zürich", "zuerich")),
    ("Prague", 14.4378, 50.0755, ("prag",)),
    ("Amsterdam", 4.9041, 52.3676, ()),
    ("Brussels", 4.3517, 50.8503, ("brüssel", "bruessel")),
    ("Luxembourg", 6.1296, 49.6116, ("luxemburg",)),
    ("Strasbourg", 7.7521, 48.5734, ("straßburg", "strassburg")),
    ("Paris", 2.3522, 48.8566, ()),
    ("Lyon", 4.8357, 45.7640, ()),
    ("Milan", 9.1900, 45.4642, ("mailand",)),
    ("Venice", 12.3155, 45.4408, ("venedig",)),
    ("Copenhagen", 12.5683, 55.6761, ("kopenhagen",)),
)


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", "", name.casefold())).strip()


GAZETTEER: dict[str, Place] = {}
for _name, _lng, _lat, _aliases in _PLACES:
    _place = Place(name=_name, lng=_lng, lat=_lat)
    for _alias in (_name, *_aliases):
        GAZETTEER[_key(_alias)] = _place


def find_place(name: str) -> Place | None:
    """A common city by name (English or German spelling, any case)."""
    return GAZETTEER.get(_key(name))


async def _search_place(query: str) -> Place | None:
    try:
        async with http_client() as client:
            response = await client.get(
                PLACE_SEARCH_URL, params={"q": query, "limit": 1, "lang": "en"}
            )
        response.raise_for_status()
        features = response.json()["features"]
        if not features:
            return None
        lng, lat = features[0]["geometry"]["coordinates"]
        name = features[0]["properties"].get("name") or query.strip()
        return Place(name=name, lng=lng, lat=lat)
    except (httpx2.HTTPError, KeyError, TypeError, ValueError) as exc:
        logger.warning("Place search failed: %s", exc)
        raise PlaceSearchError from exc


async def locate(query: str) -> Place | None:
    """Find any place in the world; ``None`` if there is no match.

    Raises:
        PlaceSearchError: If the search service does not answer.
    """
    if not query.strip():
        return None
    return find_place(query) or await _search_place(query)


def stop_on_route(stops: Sequence[Place], name: str) -> Place | None:
    """The stop called ``name``, in the spelling of the route or a known alias."""
    known = find_place(name)
    keys = {_key(name), _key(known.name) if known else _key(name)}
    return next((stop for stop in stops if _key(stop.name) in keys), None)


async def resolve_places(
    names: list[str], stops: Sequence[Place] = ()
) -> tuple[list[Place], list[str]]:
    """Resolve names in order; returns the places and the unknown names.

    A name that is already in ``stops`` keeps its position on the map.
    """
    places: list[Place] = []
    unknown: list[str] = []
    for name in names:
        place = stop_on_route(stops, name) or await locate(name)
        if place is None:
            unknown.append(name.strip())
        else:
            places.append(place)
    return places, unknown


def unknown_places_message(unknown: list[str]) -> str:
    return (
        f"I could not find {', '.join(unknown)}. "
        "Try another spelling or add the region or country."
    )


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


def http_client() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(timeout=HTTP_TIMEOUT_S)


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
            async with http_client() as own_client:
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


def format_duration(minutes: float) -> str:
    total = round(minutes)
    hours, rest = divmod(total, 60)
    return f"{hours} h {rest:02d} min" if hours else f"{rest} min"


def describe(trip: TripState) -> str:
    """One-line summary of the trip for the chat."""
    if not trip.stops:
        return "There is no route yet."
    names = " → ".join(stop.name for stop in trip.stops)
    if len(trip.stops) < 2:  # noqa: PLR2004
        return f"Only a start is set: {names}. Add a destination."
    kind = "straight-line estimate" if trip.estimated else "by road"
    return (
        f"{names}: {trip.distance_km:.0f} km, about "
        f"{format_duration(trip.duration_min)} ({kind})."
    )


def bounds_for(points: list[list[float]]) -> list[list[float]]:
    """``[[west, south], [east, north]]`` around ``points`` ([lng, lat] pairs)."""
    if not points:
        return [list(corner) for corner in DEFAULT_BOUNDS]
    lngs = [p[0] for p in points]
    lats = [p[1] for p in points]
    return [[min(lngs), min(lats)], [max(lngs), max(lats)]]


def place_bounds(place: Place) -> list[list[float]]:
    """A small box around ``place`` to show it with its surroundings."""
    margin = PLACE_MARGIN_DEG
    return [
        [place.lng - margin, place.lat - margin],
        [place.lng + margin, place.lat + margin],
    ]
