from types import SimpleNamespace

from game.missiongenerator.reportingmetadata import ReportingMetadataGenerator


def test_waypoint2_uses_generated_cockpit_route_position() -> None:
    flight_data = SimpleNamespace(
        cockpit_waypoint2=(30.0, 40.0),
        # The planning list may differ from the generated DCS group route.
        waypoints=(SimpleNamespace(position=SimpleNamespace(x=10.0, y=20.0)),),
    )
    generator = object.__new__(ReportingMetadataGenerator)
    assert generator._waypoint2(flight_data) == (30.0, 40.0)


def test_waypoint2_is_absent_when_generated_route_has_no_second_point() -> None:
    flight_data = SimpleNamespace(cockpit_waypoint2=None)
    generator = object.__new__(ReportingMetadataGenerator)
    assert generator._waypoint2(flight_data) == (None, None)
