"""The trip that the route agent and the page share."""

from pydantic import BaseModel

DEFAULT_BOUNDS = [[5.9, 47.3], [15.0, 55.1]]
"""Germany: the map view before any route exists."""
PLACE_MARGIN_DEG = 0.15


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
