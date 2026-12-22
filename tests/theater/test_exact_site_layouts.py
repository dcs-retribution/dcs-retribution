"""A FIXED-prefixed campaign group generates exactly as drawn.

Builds a real New Game from a copy of Black Sea with drawn sites added
next to one of its red SAM markers.
"""

from __future__ import annotations

import copy
import shutil
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import dcs
import pytest
from dcs.mapping import Point
from dcs.vehicles import AirDefence, Unarmed

from game import persistency
from game.armedforces.armedforces import ArmedForces
from game.campaignloader.campaign import Campaign
from game.campaignloader.mizcampaignloader import MizCampaignLoader
from game.data.groups import GroupTask
from game.factions import FACTIONS
from game.settings import Settings
from game.theater.exactsite import (
    EXTRA_CLEARANCE_M,
    LAUNCHER_CLASSES,
    RADAR_CLASSES,
    _clear_overlapping_extras,
    classify,
    faction_group_for,
    fit_faction_system,
)
from game.point_with_heading import PointWithHeading
from game.theater.iadsnetwork.iadsrole import IadsRole
from game.theater.player import Player
from game.theater.start_generator import GameGenerator, GeneratorSettings, ModSettings
from game.theater.theatergroundobject import TheaterGroundObject
from game.theater.theatergroup import IadsGroundGroup
from game.utils import Heading

CAMPAIGN = Path("resources/campaigns/black_sea.yaml")

#: (type, east offset m, north offset m, heading deg) from the site's anchor.
SA11 = [
    (AirDefence.SA_11_Buk_SR_9S18M1, 0, 0, 10),
    (AirDefence.SA_11_Buk_CC_9S470M1, 40, 15, 200),
    (AirDefence.SA_11_Buk_LN_9A310M1, 150, 90, 45),
    (AirDefence.SA_11_Buk_LN_9A310M1, -140, 110, 315),
    (AirDefence.ZSU_23_4_Shilka, 0, -250, 180),
    (Unarmed.Ural_375, -60, -40, 90),
]
#: A Patriot radar and launchers: nothing the red Russian faction can field.
PATRIOT = [
    (AirDefence.Patriot_str, 0, 0, 0),
    (AirDefence.Patriot_ln, 120, 40, 0),
    (AirDefence.Patriot_ln, -120, 40, 0),
    (Unarmed.Ural_375, 0, -80, 0),
]
#: The SA-11 site with a Hawk CWAR the red faction cannot field.
SA11_WITH_CWAR = SA11[:4] + [(AirDefence.Hawk_cwar, 60, -60, 0)]


def _add_site(mission: dcs.Mission, name: str, anchor: Point, units: list[Any]) -> None:
    country = mission.country(MizCampaignLoader.RED_COUNTRY.name)
    assert country is not None
    first_type, east, north, heading = units[0]
    group = mission.vehicle_group(
        country,
        name,
        first_type,
        Point(anchor.x + north, anchor.y + east, mission.terrain),
        heading=heading,
        group_size=1,
    )
    for unit_type, east, north, heading in units[1:]:
        unit = mission.vehicle(f"{name} {len(group.units)}", unit_type)
        unit.position = Point(anchor.x + north, anchor.y + east, mission.terrain)
        unit.heading = heading
        group.add_unit(unit)


@pytest.fixture(scope="module")
def game(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("campaign")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(persistency, "_dcs_saved_game_folder", str(folder))
        yield _generate(folder)


@pytest.fixture(scope="module")
def game_without_sams(tmp_path_factory: pytest.TempPathFactory) -> Any:
    """Red's faction edited, as in the New Game faction editor, to field no SAM."""
    folder = tmp_path_factory.mktemp("campaign_without_sams")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(persistency, "_dcs_saved_game_folder", str(folder))
        enemy = copy.deepcopy(FACTIONS["Russia 2010"])
        for preset in list(enemy.preset_groups):
            if {GroupTask.LORAD, GroupTask.MERAD} & set(preset.tasks):
                enemy.remove_preset(preset.name)
        for unit_type, *_ in SA11 + PATRIOT:
            if unit_type is not Unarmed.Ural_375:
                enemy.remove_vehicle(unit_type.id)
        # The New Game faction editor drops this cache after every edit too.
        enemy.__dict__.pop("accessible_units", None)
        yield _generate(folder, enemy)


def _generate(folder: Path, enemy: Any = None) -> Any:
    shutil.copy(CAMPAIGN, folder / CAMPAIGN.name)
    mission = dcs.Mission()
    mission.load_file(str(CAMPAIGN.with_suffix(".miz")))
    red = mission.country(MizCampaignLoader.RED_COUNTRY.name)
    assert red is not None
    marker = next(
        g
        for g in red.vehicle_group
        if g.units[0].type in MizCampaignLoader.MEDIUM_RANGE_SAM_UNIT_TYPES
    )
    anchor = marker.position
    _add_site(
        mission,
        "FIXED SA-11 test",
        Point(anchor.x + 3000, anchor.y, mission.terrain),
        SA11,
    )
    _add_site(
        mission,
        "fixed-patriot test",
        Point(anchor.x - 3000, anchor.y, mission.terrain),
        PATRIOT,
    )
    _add_site(
        mission,
        "FIXED SA-11 cwar test",
        Point(anchor.x, anchor.y + 3000, mission.terrain),
        SA11_WITH_CWAR,
    )
    mission.save(str(folder / CAMPAIGN.with_suffix(".miz").name))

    campaign = Campaign.from_file(folder / CAMPAIGN.name)
    theater = campaign.load_theater(campaign.advanced_iads)
    settings = Settings()
    if campaign.settings:
        settings.__dict__.update(Settings.deserialize_state_dict(campaign.settings))
    return GameGenerator(
        player=FACTIONS[campaign.recommended_player_faction],
        enemy=enemy or FACTIONS[campaign.recommended_enemy_faction],
        theater=theater,
        air_wing_config=campaign.load_air_wing_config(theater),
        settings=settings,
        generator_settings=GeneratorSettings(
            start_date=datetime(2000, 1, 1),
            start_time=campaign.recommended_start_time,
            player_budget=campaign.recommended_player_money,
            enemy_budget=campaign.recommended_enemy_money,
            inverted=False,
            advanced_iads=campaign.advanced_iads,
            no_carrier=False,
            no_lha=False,
            no_player_navy=False,
            no_enemy_navy=False,
            tgo_config=campaign.load_ground_forces_config(),
            carrier_config=campaign.load_carrier_config(),
            squadrons_start_full=True,
        ),
        mod_settings=ModSettings(),
        campaign_name=campaign.name,
    ).generate()


def _tgo(game: Any, name: str) -> TheaterGroundObject:
    return next(
        tgo
        for cp in game.theater.controlpoints
        for tgo in cp.connected_objectives
        if tgo.original_name == name
    )


def test_prefix_needs_a_word_break() -> None:
    def named(name: str) -> Any:
        return type("G", (), {"name": name})()

    assert MizCampaignLoader.is_exact_site(named("FIXED SA-6"))
    assert MizCampaignLoader.is_exact_site(named("fixed-2"))
    assert not MizCampaignLoader.is_exact_site(named("FIXEDWING"))
    assert not MizCampaignLoader.is_exact_site(named("SA-6 FIXED"))


def test_drawn_site_keeps_every_unit_where_it_was_drawn(game: Any) -> None:
    tgo = _tgo(game, "FIXED SA-11 test")
    assert tgo.control_point.captured.is_red
    assert tgo.task is GroupTask.MERAD
    drawn = {
        (
            unit.type_id,
            round(unit.position.x),
            round(unit.position.y),
            round(unit.heading),
        )
        for preset in tgo.control_point.preset_locations.exact_air_defenses
        if preset.original_name == tgo.original_name
        for unit in preset.units
    }
    placed = {
        (
            u.type.id,
            round(u.position.x),
            round(u.position.y),
            round(u.position.heading.degrees),
        )
        for u in tgo.units
    }
    assert len(drawn) == len(SA11)
    # Every drawn unit is there as drawn; anything else is a template extra.
    assert drawn <= placed
    extras = {
        u.unit_type.unit_class.value
        for u in tgo.units
        if u.unit_type
        and (
            u.type.id,
            round(u.position.x),
            round(u.position.y),
            round(u.position.heading.degrees),
        )
        not in drawn
    }
    assert extras <= {"Logistics", "Power", "SHORAD", "AAA", "Manpad"}


def test_drawn_guns_are_the_sites_point_defense(game: Any) -> None:
    tgo = _tgo(game, "FIXED SA-11 test")
    roles = {
        u.type.id: group.iads_role
        for group in tgo.groups
        if isinstance(group, IadsGroundGroup)
        for u in group.units
    }
    assert roles[AirDefence.ZSU_23_4_Shilka.id] is IadsRole.POINT_DEFENSE
    assert roles[AirDefence.SA_11_Buk_LN_9A310M1.id] is IadsRole.SAM
    assert roles[AirDefence.SA_11_Buk_SR_9S18M1.id] is IadsRole.SAM


def _placed(tgo: TheaterGroundObject) -> dict[tuple[int, int], set[str]]:
    placed: dict[tuple[int, int], set[str]] = {}
    for u in tgo.units:
        placed.setdefault((round(u.position.x), round(u.position.y)), set()).add(
            u.type.id
        )
    return placed


def _drawn(tgo: TheaterGroundObject) -> list[Any]:
    return [
        unit
        for preset in tgo.control_point.preset_locations.exact_air_defenses
        if preset.original_name == tgo.original_name
        for unit in preset.units
    ]


def test_support_the_faction_cannot_field_is_left_out(game: Any) -> None:
    tgo = _tgo(game, "FIXED SA-11 cwar test")
    placed = _placed(tgo)
    for unit in _drawn(tgo):
        spot = (round(unit.position.x), round(unit.position.y))
        if unit.type_id == AirDefence.Hawk_cwar.id:
            assert spot not in placed
        else:
            assert unit.type_id in placed[spot]


def test_the_factions_own_system_takes_the_drawn_spots(game: Any) -> None:
    tgo = _tgo(game, "fixed-patriot test")
    assert tgo.control_point.captured.is_red
    placed = _placed(tgo)
    all_ids = set().union(*placed.values())
    assert AirDefence.Patriot_str.id not in all_ids
    assert AirDefence.Patriot_ln.id not in all_ids
    classes = {u.type.id: u.unit_type.unit_class for u in tgo.units if u.unit_type}
    for unit in _drawn(tgo):
        spot = (round(unit.position.x), round(unit.position.y))
        if unit.type_id == AirDefence.Patriot_ln.id:
            assert {classes[t] for t in placed[spot]} & LAUNCHER_CLASSES
        elif unit.type_id == AirDefence.Patriot_str.id:
            assert {classes[t] for t in placed[spot]} & RADAR_CLASSES
        else:
            assert unit.type_id in placed[spot]


def test_single_unit_systems_classify_by_unit_class() -> None:
    # Factions field EWRs and SA-8s from single units; no preset group names them.
    assert classify([AirDefence.x_1L13_EWR]) is GroupTask.EARLY_WARNING_RADAR
    assert classify([AirDefence.Osa_9A33_ln]) is GroupTask.SHORAD
    assert classify([Unarmed.Ural_375]) is None


@pytest.mark.parametrize("name", ["FIXED SA-11 test", "fixed-patriot test"])
def test_a_faction_with_no_system_gets_a_stock_site_there(
    game_without_sams: Any, name: str
) -> None:
    tgo = _tgo(game_without_sams, name)
    drawn = {u.type_id for u in _drawn(tgo)} - {Unarmed.Ural_375.id}
    assert tgo.units
    assert not drawn & {u.type.id for u in tgo.units}
    assert tgo.position.distance_to_point(_drawn(tgo)[0].position) < 1


def test_a_shared_search_radar_does_not_pick_the_fitted_system(game: Any) -> None:
    # An SA-2 site's P-19 is also in SA-6; Russia 2010 fields no SA-2, so any of
    # its MERAD systems may take the spots, not SA-6 every time.
    sa2 = [AirDefence.p_19_s_125_sr, AirDefence.SNR_75V, AirDefence.S_75M_Volhov]
    forces = ArmedForces(FACTIONS["Russia 2010"])
    picked = {
        group.name
        for _ in range(40)
        if (group := faction_group_for(forces, GroupTask.MERAD, sa2))
    }
    assert len(picked) > 1


def test_a_shared_launcher_picks_the_matching_system(game: Any) -> None:
    sa11 = [unit_type for unit_type, *_ in SA11]
    forces = ArmedForces(FACTIONS["Russia 2010"])
    for _ in range(10):
        group = faction_group_for(forces, GroupTask.MERAD, sa11)
        assert group is not None and group.name == "SA-11"


def test_a_sam_site_with_heavy_gun_cover_stays_a_sam_site(game: Any) -> None:
    # Three guns match a flak preset; the SA-2 radar and launcher still decide.
    vietnam_sa2 = [
        AirDefence.SNR_75V,
        AirDefence.S_75M_Volhov,
        AirDefence.S_60_Type59_Artillery,
        AirDefence.KS_19,
        AirDefence.flak18,
    ]
    assert classify(vietnam_sa2) is GroupTask.MERAD


def test_fixed_groups_are_never_read_as_other_campaign_objects() -> None:
    mission = dcs.Mission()
    loader = MizCampaignLoader.__new__(MizCampaignLoader)
    loader.mission = mission
    mission.coalition["blue"].add_country(MizCampaignLoader.BLUE_COUNTRY)
    mission.coalition["red"].add_country(MizCampaignLoader.RED_COUNTRY)
    origin = Point(0, 0, mission.terrain)
    blue, red = loader.blue, loader.red
    # Each FIXED site is led by the unit type that otherwise marks a FOB.
    for country, name, unit_type in (
        (blue, "FIXED Hawk", Unarmed.M_818),
        (blue, "Invisible FOB", Unarmed.M_818),
        (red, "FIXED SA-2", Unarmed.KrAZ6322),
        (red, "Neutral FOB", Unarmed.KrAZ6322),
    ):
        mission.vehicle_group(country, name, unit_type, origin)
    assert [g.name for g in loader.invisible_fobs(Player.BLUE)] == ["Invisible FOB"]
    assert [g.name for g in loader.neutral_fobs] == ["Neutral FOB"]
    assert {g.name for g in loader.exact_air_defenses} == {"FIXED Hawk", "FIXED SA-2"}


def test_fitting_keeps_the_drawn_guns_the_faction_fields(game: Any) -> None:
    terrain = game.theater.terrain
    spot = lambda east: PointWithHeading.from_point(  # noqa: E731
        Point(0, east, terrain), Heading.from_degrees(0)
    )
    drawn = [
        (spot(0), AirDefence.Osa_9A33_ln),
        (spot(100), AirDefence.ZU_23_Emplacement),
        (spot(200), AirDefence.ZU_23_Emplacement),
    ]
    forces = ArmedForces(FACTIONS["Russia 2010"])
    force_group = faction_group_for(forces, GroupTask.SHORAD, [AirDefence.Tor_9A331])
    assert force_group is not None
    fitted = fit_faction_system(
        drawn, GroupTask.SHORAD, force_group, {AirDefence.ZU_23_Emplacement}
    )
    assert fitted is not None
    by_east = {round(p.y): t for p, t in fitted}
    assert by_east[100] is AirDefence.ZU_23_Emplacement
    assert by_east[200] is AirDefence.ZU_23_Emplacement
    assert by_east[0] in {u.dcs_unit_type for u in force_group.units}


def test_layout_extras_never_stand_on_a_drawn_unit(game: Any) -> None:
    terrain = game.theater.terrain

    def unit(east: float) -> Any:
        return SimpleNamespace(
            position=Point(0, east, terrain), type=SimpleNamespace(id="extra")
        )

    radar, launcher = unit(0), unit(200)
    on_radar, clear, on_clear = unit(5), unit(100), unit(100 + EXTRA_CLEARANCE_M / 2)
    sam = SimpleNamespace(units=[radar, launcher, on_radar])
    extras = SimpleNamespace(units=[clear, on_clear])
    lone = SimpleNamespace(units=[unit(195)])
    go: Any = SimpleNamespace(name="site", groups=[sam, extras, lone])
    _clear_overlapping_extras(go, {id(radar), id(launcher)})
    assert sam.units == [radar, launcher]
    assert extras.units == [clear]
    assert go.groups == [sam, extras]
