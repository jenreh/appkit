"""Fake OSRM routing server for the route planner tests."""

import httpx

ROAD_PATH = [[9.99, 53.55], [10.5, 52.0], [11.58, 48.14]]


def osrm_handler(_request: httpx.Request) -> httpx.Response:
    """Fake OSRM: one route of 600 km / 6 h, whatever was asked."""
    route = {
        "distance": 600_000,
        "duration": 21_600,
        "geometry": {"type": "LineString", "coordinates": ROAD_PATH},
    }
    return httpx.Response(200, json={"code": "Ok", "routes": [route]})


def failing_handler(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(503)
