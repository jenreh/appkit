"""Route planner: gazetteer, routing with fallback, summaries and map view."""

import httpx2
import pytest
from _route_test_support import ROAD_PATH

from appkit_copilotkit_demo.route_planner.places import (
    PlaceSearchError,
    find_place,
    locate,
    resolve_places,
    stop_on_route,
    unknown_places_message,
)
from appkit_copilotkit_demo.route_planner.routing import haversine_km, update_route
from appkit_copilotkit_demo.route_planner.trip import (
    DEFAULT_BOUNDS,
    Place,
    TripState,
    bounds_for,
    describe,
    format_duration,
    place_bounds,
)


def _trip(*names: str) -> TripState:
    stops = [find_place(name) for name in names]
    return TripState(stops=[stop for stop in stops if stop is not None])


class TestGazetteer:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Munich", "Munich"),
            ("münchen", "Munich"),
            ("  KÖLN! ", "Cologne"),
            ("wien", "Vienna"),
            ("Straßburg", "Strasbourg"),
        ],
    )
    def test_find_place(self, name: str, expected: str) -> None:
        place = find_place(name)
        assert place is not None
        assert place.name == expected

    def test_unknown_place(self) -> None:
        assert find_place("Atlantis") is None

    def test_haversine(self) -> None:
        berlin, hamburg = find_place("berlin"), find_place("hamburg")
        assert berlin is not None
        assert hamburg is not None
        assert 250 < haversine_km(berlin, hamburg) < 260


class TestPlaceSearch:
    async def test_common_city_needs_no_request(
        self, road_routing: list[httpx2.Request]
    ) -> None:
        place = await locate("München")
        assert place is not None
        assert place.name == "Munich"
        assert road_routing == []

    async def test_other_places_are_searched(
        self, road_routing: list[httpx2.Request]
    ) -> None:
        place = await locate("Erfurt, Germany")
        assert place is not None
        assert (place.name, place.lng, place.lat) == ("Erfurt", 11.03, 50.98)
        assert road_routing[0].url.params["q"] == "Erfurt, Germany"

    @pytest.mark.usefixtures("road_routing")
    async def test_no_match(self) -> None:
        assert await locate("Atlantis") is None
        assert await locate("  ") is None

    @pytest.mark.usefixtures("broken_routing")
    async def test_search_down(self) -> None:
        with pytest.raises(PlaceSearchError):
            await locate("Erfurt")

    @pytest.mark.usefixtures("road_routing")
    async def test_resolve_keeps_order_and_reports_unknown(self) -> None:
        places, unknown = await resolve_places(["kiel", "Atlantis", "Erfurt"])
        assert [p.name for p in places] == ["Kiel", "Erfurt"]
        assert unknown == ["Atlantis"]
        assert "Atlantis" in unknown_places_message(unknown)

    async def test_resolve_reuses_stops_of_the_route(
        self, road_routing: list[httpx2.Request]
    ) -> None:
        stop = Place(name="Wartburg", lng=10.3, lat=50.97)
        places, unknown = await resolve_places(["wartburg", "kiel"], [stop])
        assert (places[0], unknown) == (stop, [])
        assert road_routing == []

    def test_stop_on_route_knows_aliases(self) -> None:
        stops = _trip("munich", "kiel").stops
        found = stop_on_route(stops, "München")
        assert found is not None
        assert found.name == "Munich"
        assert stop_on_route(stops, "Paris") is None


class TestUpdateRoute:
    async def test_road_route(self, road_routing: list[httpx2.Request]) -> None:
        trip = await update_route(_trip("hamburg", "munich"))
        assert trip.path == ROAD_PATH
        assert (trip.distance_km, trip.duration_min) == (600, 360)
        assert trip.estimated is False
        url = road_routing[0].url
        assert url.path == "/route/v1/driving/9.9937,53.5511;11.582,48.1351"
        assert url.params["overview"] == "simplified"
        assert url.params["geometries"] == "geojson"

    async def test_falls_back_to_straight_lines(
        self, broken_routing: list[httpx2.Request]
    ) -> None:
        trip = await update_route(_trip("berlin", "hamburg", "bremen"))
        assert broken_routing
        assert trip.estimated is True
        assert trip.path == [[s.lng, s.lat] for s in trip.stops]
        assert 340 < trip.distance_km < 360
        assert trip.duration_min == pytest.approx(trip.distance_km / 80 * 60)

    async def test_bad_payload_falls_back(self) -> None:
        transport = httpx2.MockTransport(lambda _r: httpx2.Response(200, json={}))
        async with httpx2.AsyncClient(transport=transport) as client:
            trip = await update_route(_trip("kiel", "rostock"), client)
        assert trip.estimated is True

    async def test_less_than_two_stops_clears_route(self) -> None:
        trip = TripState(
            stops=_trip("kiel").stops,
            path=[[1.0, 2.0]],
            distance_km=5,
            duration_min=5,
            estimated=True,
        )
        trip = await update_route(trip)
        assert (trip.path, trip.distance_km, trip.duration_min) == ([], 0, 0)
        assert trip.estimated is False


class TestDescribe:
    @pytest.mark.parametrize(
        ("minutes", "text"), [(0, "0 min"), (45.4, "45 min"), (125, "2 h 05 min")]
    )
    def test_format_duration(self, minutes: float, text: str) -> None:
        assert format_duration(minutes) == text

    def test_empty(self) -> None:
        assert describe(TripState()) == "There is no route yet."

    def test_single_stop(self) -> None:
        assert describe(_trip("kiel")).startswith("Only a start is set: Kiel.")

    def test_route(self) -> None:
        trip = _trip("hamburg", "hannover", "munich")
        trip.distance_km, trip.duration_min = 778.4, 445
        assert describe(trip) == (
            "Hamburg → Hannover → Munich: 778 km, about 7 h 25 min (by road)."
        )
        trip.estimated = True
        assert describe(trip).endswith("(straight-line estimate).")


class TestBounds:
    def test_default_bounds(self) -> None:
        bounds = bounds_for([])
        assert bounds == DEFAULT_BOUNDS
        assert bounds is not DEFAULT_BOUNDS

    def test_fits_all_points(self) -> None:
        points = [[10.0, 54.0], [12.5, 48.0], [9.0, 50.0]]
        assert bounds_for(points) == [[9.0, 48.0], [12.5, 54.0]]

    def test_place_bounds_surround_the_place(self) -> None:
        kiel = find_place("kiel")
        assert kiel is not None
        (west, south), (east, north) = place_bounds(kiel)
        assert west < kiel.lng < east
        assert south < kiel.lat < north
