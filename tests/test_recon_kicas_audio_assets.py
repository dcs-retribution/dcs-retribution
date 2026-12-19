"""Decoded asset, manifest, packaging, and runtime-contract checks."""
from __future__ import annotations
import json
from pathlib import Path
import soundfile
ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "resources/plugins/base"
SOUND = PLUGIN / "SoundFiles"


def test_fragment_banks_have_stable_keys_and_runtime_contract() -> None:
    banks = json.loads((PLUGIN / "recon_kicas_audio_phrases.json").read_text())
    assert set(banks) == {"aircraft", "warden", "common"}
    assert len(banks["common"]) >= 40
    for bank in banks.values():
        assert bank
        assert all(key.isidentifier() and text.strip() for key, text in bank.items())
    lua = (PLUGIN / "recon_kicas_audio.lua").read_text()
    assert "SetSenderUnitName" in lua
    assert "function recon_kicas_audio.exchange" in lua
    assert "logical.text" in lua and "logical.total" in lua
    assert "index==1 and logical.text or nil" in lua
    assert "type(duration) ~= \"number\"" in lua
    assert 'dofile("l10n/DEFAULT/recon_kicas_audio_durations.lua")' not in lua
    assert "recon_kicas_audio_durations" in lua
    assert "function recon_kicas_audio.report_lines" in lua
    assert "0.5" not in lua


def test_every_generated_ogg_is_mono_24khz_and_matches_manifest() -> None:
    manifest = json.loads((PLUGIN / "recon_kicas_audio_durations.json").read_text())
    assets = sorted(SOUND.glob("dr_warden_*.ogg"))
    assert len(assets) == len(manifest)
    for asset in assets:
        role_key = asset.stem.removeprefix("dr_warden_").replace("_", ":", 1)
        data, rate = soundfile.read(asset, dtype="float32", always_2d=True)
        assert rate == 24000
        assert data.shape[1] == 1
        assert data.shape[0] > 0
        assert abs(data.shape[0] / rate - manifest[role_key]) <= 1 / rate


def test_package_resources_match_generated_assets_and_manifest() -> None:
    plugin = json.loads((PLUGIN / "plugin.json").read_text())
    packaged = set(plugin["otherResourceFiles"])
    expected = {str(path.relative_to(PLUGIN)) for path in SOUND.glob("dr_warden_*.ogg")}
    expected.add("recon_kicas_audio_durations.json")
    assert packaged == expected


def test_generated_lua_duration_artifact_matches_json_manifest() -> None:
    import re
    manifest = json.loads((PLUGIN / "recon_kicas_audio_durations.json").read_text())
    lua = (PLUGIN / "recon_kicas_audio_durations.lua").read_text()
    assert "recon_kicas_audio_durations = {" in lua
    entries = {match.group(2): float(match.group(3)) for match in re.finditer(r"\[(['\"])([^'\"]+)\1\] = ([0-9.]+),", lua)}
    assert set(entries) == set(manifest)
    for key, value in entries.items():
        assert abs(value - manifest[key]) <= 1e-9


def test_plugin_load_order_keeps_existing_shared_queue_owner() -> None:
    plugin = json.loads((PLUGIN / "plugin.json").read_text())
    work_orders = [order["file"] for order in plugin["scriptsWorkOrders"]]
    assert work_orders.index("Moose.lua") < work_orders.index("recon_kicas_audio_durations.lua")
    assert work_orders.index("recon_kicas_audio_durations.lua") < work_orders.index("recon_kicas_audio.lua")
    assert work_orders.index("recon_kicas_audio.lua") < work_orders.index("recon_reporting.lua")
    assert work_orders.index("recon_reporting.lua") < work_orders.index("kicas.lua")
