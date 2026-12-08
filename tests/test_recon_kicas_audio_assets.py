"""Focused checks for bundled Recon/KICAS radio phrase assets."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "resources/plugins/base"


def test_every_phrase_has_a_unique_audio_resource_and_duration() -> None:
    phrases = json.loads(
        (PLUGIN / "recon_kicas_audio_phrases.json").read_text(encoding="utf-8")
    )
    lua = (PLUGIN / "recon_kicas_audio.lua").read_text(encoding="utf-8")
    clip_entries = re.findall(
        r'([a-z_]+) = \{ file = "([^"]+\.ogg)", duration = ([0-9.]+) \}',
        lua,
    )
    clips = {
        key: (filename, float(duration)) for key, filename, duration in clip_entries
    }
    assert set(clips) == set(phrases)
    filenames = [filename for filename, _ in clips.values()]
    assert len(filenames) == len(set(filenames))
    assert all(filename.startswith("dr_recon_kicas_") for filename in filenames)
    plugin = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    packaged = plugin["otherResourceFiles"]
    assert set(packaged) == {f"SoundFiles/{filename}" for filename, _ in clips.values()}
    assert len(packaged) == len(set(packaged))
    for filename, duration in clips.values():
        path = PLUGIN / "SoundFiles" / filename
        assert path.is_file()
        assert path.stat().st_size > 1000
        assert duration > 0


def test_audio_loads_after_moose_and_before_reporting_and_kicas() -> None:
    plugin = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    work_orders = [order["file"] for order in plugin["scriptsWorkOrders"]]
    assert work_orders.index("Moose.lua") < work_orders.index("recon_kicas_audio.lua")
    assert work_orders.index("recon_kicas_audio.lua") < work_orders.index(
        "recon_reporting.lua"
    )
    assert work_orders.index("recon_reporting.lua") < work_orders.index("kicas.lua")


def test_phrase_text_has_no_unsafe_recall_claim() -> None:
    phrases = json.loads(
        (PLUGIN / "recon_kicas_audio_phrases.json").read_text(encoding="utf-8")
    )
    recall = phrases["recall"].lower()
    assert "cannot be recalled" in recall
    assert "weapons already released" in recall
