"""Fake routing and place search servers for the route planner tests."""

import httpx2

ROAD_PATH = [[9.99, 53.55], [10.5, 52.0], [11.58, 48.14]]


def osrm_handler(_request: httpx2.Request) -> httpx2.Response:
    """Fake OSRM: one route of 600 km / 6 h, whatever was asked."""
    route = {
        "distance": 600_000,
        "duration": 21_600,
        "geometry": {"type": "LineString", "coordinates": ROAD_PATH},
    }
    return httpx2.Response(200, json={"code": "Ok", "routes": [route]})


def photon_handler(request: httpx2.Request) -> httpx2.Response:
    """Fake Photon: knows Erfurt only."""
    features = []
    if "erfurt" in request.url.params["q"].lower():
        point = {"type": "Point", "coordinates": [11.03, 50.98]}
        features = [{"geometry": point, "properties": {"name": "Erfurt"}}]
    return httpx2.Response(200, json={"features": features})


def web_handler(request: httpx2.Request) -> httpx2.Response:
    if request.url.host == "photon.komoot.io":
        return photon_handler(request)
    return osrm_handler(request)


def failing_handler(_request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(503)
