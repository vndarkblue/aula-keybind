"""Slot offset table + key-name resolution."""

from __future__ import annotations

import pytest

from aula_keybind.protocol import PAYLOAD_SIZE
from aula_keybind.slots import (
    KEY_TO_LED,
    LED_TO_KEY,
    SLOT_OFFSETS,
    UnknownSlot,
    canonicalize_key,
    known_keys,
    parse_spec,
    resolve_slot,
)


def test_slot_offsets_in_range():
    for key, (po, uo) in SLOT_OFFSETS.items():
        assert 8 <= po < PAYLOAD_SIZE - 2, f"{key} page_off {po:#x} out of range"
        assert 8 <= uo < PAYLOAD_SIZE - 2, f"{key} usage_off {uo:#x} out of range"


def test_slot_offsets_stride_within_slot():
    for key, (po, uo) in SLOT_OFFSETS.items():
        assert uo - po == 3, (
            f"{key}: expected usage 3 bytes after page, got {po:#x}/{uo:#x}")


def test_slot_offsets_stride_between_slots():
    """Consecutive LED indices are 4 bytes apart in the blob."""
    # Sort LEDs that are present in SLOT_OFFSETS.
    keyed_leds = sorted(led for led, k in LED_TO_KEY.items()
                        if k in SLOT_OFFSETS)
    for i in range(1, len(keyed_leds)):
        a_led = keyed_leds[i - 1]
        b_led = keyed_leds[i]
        a_uo = SLOT_OFFSETS[LED_TO_KEY[a_led]][1]
        b_uo = SLOT_OFFSETS[LED_TO_KEY[b_led]][1]
        assert b_uo - a_uo == 4 * (b_led - a_led), (
            f"{LED_TO_KEY[a_led]}->{LED_TO_KEY[b_led]}: "
            f"usage_off gap {b_uo - a_uo} != 4*(LED gap {b_led - a_led})")


def test_slot_offsets_unique_offsets():
    pairs = list(SLOT_OFFSETS.values())
    assert len(pairs) == len(set(pairs))


def test_fn_dot_slot_matches_verified_offsets():
    """User's proven ``fn+.`` -> F13 binding targeted (0xF0, 0xF3); keep it."""
    assert SLOT_OFFSETS["."] == (0xF0, 0xF3)


def test_f_row_excluded_from_slot_offsets():
    for banned in (f"f{i}" for i in range(1, 13)):
        assert banned not in SLOT_OFFSETS
        assert banned not in KEY_TO_LED


def test_canonicalize_key():
    assert canonicalize_key("Fn + .") == "fn+."
    assert canonicalize_key("FN+.  ") == "fn+."
    assert canonicalize_key("A") == "a"
    assert canonicalize_key("  fn+space  ") == "fn+space"


def test_parse_spec():
    assert parse_spec("a") == ("base", "a")
    assert parse_spec("Fn+A") == ("fn", "a")
    assert parse_spec("FN + space") == ("fn", "space")
    assert parse_spec("esc") == ("base", "esc")


def test_resolve_slot_fn_layer():
    layer, slot = resolve_slot("fn+.")
    assert layer == "fn"
    assert slot == (0xF0, 0xF3)


def test_resolve_slot_base_layer():
    layer, slot = resolve_slot("a")
    assert layer == "base"
    # LED 9 -> 0x08+4*9=0x2C page, 0x0B+4*9=0x2F usage.
    assert slot == (0x2C, 0x2F)


def test_resolve_slot_unknown_lists_known():
    with pytest.raises(UnknownSlot) as excinfo:
        resolve_slot("fn+unknownkey")
    assert "Known keys" in str(excinfo.value)


def test_resolve_slot_rejects_f_row():
    with pytest.raises(UnknownSlot):
        resolve_slot("f12")
    with pytest.raises(UnknownSlot):
        resolve_slot("fn+f1")


def test_known_keys_sorted():
    ks = known_keys()
    assert ks == sorted(ks)
