"""Place search of the route planner.

A small built-in gazetteer answers for common cities at once; the public
Photon search (OpenStreetMap data) finds every other place.
"""

import logging
import re
from collections.abc import Sequence

import httpx2

from appkit_copilotkit_demo.route_planner import web
from appkit_copilotkit_demo.route_planner.trip import Place

logger = logging.getLogger(__name__)

PLACE_SEARCH_URL = "https://photon.komoot.io/api"


class PlaceSearchError(Exception):
    """The place search cannot be reached or answers nonsense."""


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
        async with web.http_client() as client:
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
