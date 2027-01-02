from __future__ import annotations

from pathlib import Path

import pytest

from game.pretense.pretensescriptinjector import (
    INJECTED_PRETENSE_SCRIPT,
    PRETENSE_SCRIPT,
    Injection,
    PretenseInjectionError,
    inject_moose_support,
    write_injected_script,
)

PRETENSE_DIR = Path(__file__).resolve().parents[2] / "resources/plugins/pretense"

# This file contains unit tests for the Pretense script injection functionality,
# specifically testing MOOSE (Mission Oriented Scripting Extension) support injection
# into the Pretense game script.

# __Injection Mechanism__
#
# - `inject_moose_support()` - Main function that injects MOOSE support
# - `write_injected_script()` - Writes the injected script to a file
# - `Injection` class - Handles literal text replacements
# - `PretenseInjectionError` - Custom exception for injection errors


@pytest.fixture(scope="module")
def upstream() -> str:
    return (PRETENSE_DIR / PRETENSE_SCRIPT).read_text(encoding="utf-8")


# __Upstream Validation__ (`test_shipped_script_is_unmodified_upstream`)
#
# - Verifies the original script contains expected elements (`mist.`)
# - Ensures it doesn't contain already-injected content (`RetUtils`, `PretenseSEAD`)
def test_shipped_script_is_unmodified_upstream(upstream: str) -> None:
    assert "mist." in upstream
    assert "RetUtils" not in upstream
    assert "PretenseSEAD" not in upstream


# __MOOSE Support Injection__ (`test_mission_classes_are_renamed_but_not_their_labels`)
#
# - Tests renaming of mission classes (SEAD, CSAR)
# - Verifies class creation and usage patterns
# - Checks dependency manager integration
def test_mission_classes_are_renamed_but_not_their_labels(upstream: str) -> None:
    injected = inject_moose_support(upstream)
    for name in ("SEAD", "CSAR"):
        assert f"Pretense{name} = Mission:new()" in injected
        assert f"newmis = Pretense{name}:new(misid, misType)" in injected
        assert f"return Pretense{name}.canCreate()" in injected
        assert f"return '{name}'" in injected
    assert 'DependencyManager.get("CSARTracker")' in injected
    assert "PretenseCSARTracker" not in injected


# __Error Handling__
#
# - `test_missing_injection_target_is_an_error`: Validates error when injection target is missing
# - `test_unhandled_mist_call_is_an_error`: Ensures unknown mist calls cause errors
# - `test_injected_script_cannot_be_injected_twice`: Prevents double injection


def test_missing_injection_target_is_an_error() -> None:
    with pytest.raises(PretenseInjectionError, match="Nothing in the Pretense script"):
        Injection.literal("old(", "new(").apply("other(1)")


def test_unhandled_mist_call_is_an_error(upstream: str) -> None:
    with pytest.raises(PretenseInjectionError, match="mist.somethingNew"):
        inject_moose_support(upstream + "\nmist.somethingNew(1)\n")


def test_injected_script_cannot_be_injected_twice(upstream: str) -> None:
    with pytest.raises(PretenseInjectionError):
        inject_moose_support(inject_moose_support(upstream))


# d. __File Operations__ (`test_write_leaves_the_original_alone`)
#
# - Tests file writing doesn't modify original
# - Handles different line endings (`\n`, `\r\n`)
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_write_leaves_the_original_alone(
    upstream: str, newline: str, tmp_path: Path
) -> None:
    # The line endings of the shipped script depend on the git configuration.
    original = tmp_path / PRETENSE_SCRIPT
    original.write_text(upstream, encoding="utf-8", newline=newline)
    before = original.read_bytes()

    assert write_injected_script(tmp_path) == INJECTED_PRETENSE_SCRIPT

    assert original.read_bytes() == before
    injected = (tmp_path / INJECTED_PRETENSE_SCRIPT).read_text(encoding="utf-8")
    assert injected == inject_moose_support(upstream)
