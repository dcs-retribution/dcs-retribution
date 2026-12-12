"""Debrief parsing and unit-map resolution tests for the Recon/KICAS reporting
payload (tk dr-vcrn).

Covers the additive ``recon_reporting`` state key: old payloads without it,
malformed payloads, authoritative unit-map resolution, unknown alive/health
preservation, and targeted-sortie records.
"""

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock
from uuid import UUID, uuid4

from dcs.terrain import Terrain
from dcs.unit import Unit
from dcs.vehicles import AirDefence

from game.debriefing import UNKNOWN_UNIT_TYPE, Debriefing, StateData
from game.point_with_heading import PointWithHeading
from game.theater.theatergroundobject import TheaterGroundObject
from game.theater.theatergroup import TheaterUnit
from game.utils import Heading
from game.unitmap import UnitMap

SITE_A = uuid4()
SITE_B = uuid4()


def make_unit_map(include_unseen: bool = False) -> UnitMap:
    """Two sites: site A has two units, site B has one. Unit ids 100+."""
    unit_map = UnitMap()
    sites = (
        (
            SITE_A,
            ("Site A radar", "Site A launcher")
            + (("Site A unseen",) if include_unseen else ()),
        ),
        (SITE_B, ("Site B radar",)),
    )
    for site_id, unit_names in sites:
        for idx, name in enumerate(unit_names):
            theater_unit = TheaterUnit(
                id=100 + idx,
                name=name,
                type=AirDefence.CHAP_PantsirS1,
                position=PointWithHeading(
                    0, 0, Heading.from_degrees(0), MagicMock(spec=Terrain)
                ),
                ground_object=cast(TheaterGroundObject, SimpleNamespace(id=site_id)),
            )
            unit_map.add_theater_unit_mapping(
                theater_unit, cast(Unit, SimpleNamespace(name=name))
            )
    return unit_map


def make_debriefing(
    payload: dict[str, Any], include_unseen: bool = False
) -> Debriefing:
    """A Debriefing carrying the given recon payload, built without the heavy
    __init__: recon accessors only read state_data and unit_map."""
    unit_map = make_unit_map(include_unseen)
    debriefing = Debriefing.__new__(Debriefing)
    debriefing.state_data = StateData.from_json(
        {"mission_ended": True, **payload}, unit_map
    )
    debriefing.unit_map = unit_map
    return debriefing


def site_unit(
    name: str,
    alive: bool | None = None,
    health: float | None = None,
    unit_type: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"name": name}
    if unit_type is not None:
        entry["type"] = unit_type
    if alive is not None:
        entry["alive"] = alive
    if health is not None:
        entry["health"] = health
    return entry


def report_payload(
    site: UUID, units: list[dict[str, Any]], flights: list[Any] | None = None
) -> dict[str, Any]:
    return {
        "recon_reporting": {
            "reports": [
                {
                    "site": str(site),
                    "x": 1.5,
                    "z": 2.5,
                    "flights": flights if flights is not None else ["Recon 1"],
                    "units": units,
                }
            ],
            "targeted_sorties": [],
        }
    }


def test_old_payload_without_recon_key_has_no_records() -> None:
    debriefing = make_debriefing({})
    assert debriefing.recon_site_reports() == []
    assert debriefing.targeted_sorties() == []


def test_malformed_payload_yields_no_records() -> None:
    debriefing = make_debriefing({"recon_reporting": "not a dict"})
    assert debriefing.recon_site_reports() == []
    assert debriefing.targeted_sorties() == []

    debriefing = make_debriefing(
        {"recon_reporting": {"reports": "nope", "targeted_sorties": 42}}
    )
    assert debriefing.recon_site_reports() == []
    assert debriefing.targeted_sorties() == []

    debriefing = make_debriefing({"recon_reporting": {"reports": [None, 3, "x"]}})
    assert debriefing.recon_site_reports() == []


def test_report_resolves_through_unit_map() -> None:
    debriefing = make_debriefing(
        report_payload(
            SITE_A,
            [
                site_unit("Site A radar", alive=True, health=0.5, unit_type="SA-10"),
                site_unit("Site A launcher", alive=False),
            ],
            flights=["Recon 1", 7, None],
        )
    )
    reports = debriefing.recon_site_reports()
    assert len(reports) == 1
    report = reports[0]
    assert report.site_id == SITE_A
    assert report.position == (1.5, 2.5)
    assert report.reporting_flights == ("Recon 1",)
    assert len(report.units) == 2
    radar = report.units[0]
    assert radar.name == "Site A radar"
    assert radar.unit_id == 100
    assert radar.unit_type == "SA-10"
    assert radar.alive is True
    assert radar.health_fraction == 0.5
    launcher = report.units[1]
    assert launcher.unit_id == 101
    assert launcher.alive is False
    assert launcher.health_fraction is None


def test_missing_type_falls_back_to_theater_unit_type() -> None:
    debriefing = make_debriefing(
        report_payload(SITE_A, [site_unit("Site A radar", alive=True)])
    )
    report = debriefing.recon_site_reports()[0]
    assert report.units[0].unit_type == AirDefence.CHAP_PantsirS1.id


def test_unknown_type_marker_is_preserved() -> None:
    debriefing = make_debriefing(
        report_payload(
            SITE_A, [site_unit("Site A radar", alive=True, unit_type=UNKNOWN_UNIT_TYPE)]
        )
    )
    report = debriefing.recon_site_reports()[0]
    assert report.units[0].unit_type == UNKNOWN_UNIT_TYPE


def test_missing_alive_and_health_stay_unknown() -> None:
    debriefing = make_debriefing(
        report_payload(SITE_A, [site_unit("Site A radar", unit_type="SA-10")])
    )
    report = debriefing.recon_site_reports()[0]
    assert report.units[0].alive is None
    assert report.units[0].health_fraction is None


def test_units_of_other_sites_are_dropped() -> None:
    debriefing = make_debriefing(
        report_payload(
            SITE_A,
            [
                site_unit("Site A radar", alive=True),
                site_unit("Site B radar", alive=True),
            ],
        )
    )
    report = debriefing.recon_site_reports()[0]
    assert [unit.name for unit in report.units] == ["Site A radar"]


def test_report_for_site_without_matching_units_is_dropped() -> None:
    # Claims an unmapped site, and every listed unit belongs to site A or B:
    # the unit map is authoritative, no proximity guessing.
    debriefing = make_debriefing(
        report_payload(uuid4(), [site_unit("Site A radar", alive=True)])
    )
    assert debriefing.recon_site_reports() == []


def test_report_with_only_unmapped_units_is_dropped() -> None:
    debriefing = make_debriefing(
        report_payload(SITE_A, [site_unit("Convoy truck 7", alive=True)])
    )
    assert debriefing.recon_site_reports() == []


def test_malformed_report_entries_are_dropped() -> None:
    debriefing = make_debriefing(
        {
            "recon_reporting": {
                "reports": [
                    {"site": "not-a-uuid", "x": "1", "z": "2", "units": []},
                    {"site": str(SITE_A), "units": []},  # missing position
                    {"site": str(SITE_A), "x": "1", "z": "2"},  # missing units
                    {
                        "site": str(SITE_A),
                        "x": "1",
                        "z": "2",
                        "units": "not-a-list",
                    },
                ]
            }
        }
    )
    assert debriefing.recon_site_reports() == []


def test_targeted_sortie_minimal_record() -> None:
    debriefing = make_debriefing(
        {
            "recon_reporting": {
                "reports": [],
                "targeted_sorties": [{"group": "Recon 1", "site": str(SITE_A)}],
            }
        }
    )
    sorties = debriefing.targeted_sorties()
    assert len(sorties) == 1
    sortie = sorties[0]
    assert sortie.group == "Recon 1"
    assert sortie.site_id == SITE_A
    assert sortie.position is None
    assert sortie.units == ()


def test_targeted_sortie_with_end_state() -> None:
    debriefing = make_debriefing(
        {
            "recon_reporting": {
                "reports": [],
                "targeted_sorties": [
                    {
                        "group": "Recon 1",
                        "site": str(SITE_A),
                        "x": 1.5,
                        "z": 2.5,
                        "units": [site_unit("Site A radar", alive=True, health=0.25)],
                    }
                ],
            }
        }
    )
    sortie = debriefing.targeted_sorties()[0]
    assert sortie.position == (1.5, 2.5)
    assert sortie.units[0].unit_id == 100
    assert sortie.units[0].alive is True
    assert sortie.units[0].health_fraction == 0.25


def test_targeted_sortie_units_of_other_sites_dropped() -> None:
    debriefing = make_debriefing(
        {
            "recon_reporting": {
                "reports": [],
                "targeted_sorties": [
                    {
                        "group": "Recon 1",
                        "site": str(SITE_A),
                        "units": [
                            site_unit("Site B radar", alive=True),
                            "garbage",
                        ],
                    },
                    {"group": "Recon 1", "site": "not-a-uuid"},
                    {"group": 4, "site": str(SITE_B)},
                ],
            }
        }
    )
    sorties = debriefing.targeted_sorties()
    assert len(sorties) == 1
    assert sorties[0].site_id == SITE_A
    assert sorties[0].units == ()
