"""Output name resolution."""

from __future__ import annotations

import pytest

from aula_keybind.outputs import (
    AULA_PAGE_CONSUMER,
    AULA_PAGE_KEYBOARD,
    HID_CONSUMER,
    HID_KEYBOARD,
    UnknownOutput,
    known_outputs,
    resolve_output,
)


def test_every_letter_resolves():
    for c in "abcdefghijklmnopqrstuvwxyz":
        out = resolve_output(c)
        assert out.page == AULA_PAGE_KEYBOARD
        assert out.usage == HID_KEYBOARD[c]


def test_function_keys_full_range():
    # F1..F12 on standard HID usage ids.
    for i in range(1, 13):
        out = resolve_output(f"f{i}")
        assert out.page == AULA_PAGE_KEYBOARD
        assert out.usage == 0x3A + i - 1
    # F13..F24.
    for i in range(13, 25):
        out = resolve_output(f"f{i}")
        assert out.page == AULA_PAGE_KEYBOARD
        assert out.usage == 0x68 + i - 13


def test_digits_zero_and_one_nine():
    assert resolve_output("0").usage == 0x27
    for i in range(1, 10):
        assert resolve_output(str(i)).usage == 0x1E + i - 1


def test_media_keys():
    assert resolve_output("media_play").page == AULA_PAGE_CONSUMER
    assert resolve_output("media_play").usage == 0xCD
    assert resolve_output("media_next").usage == 0xB5
    assert resolve_output("mute").usage == 0xE2
    assert resolve_output("volup").usage == 0xE9


def test_raw_kb_override():
    assert resolve_output("kb:0x68").usage == 0x68
    assert resolve_output("kb:0x68").page == AULA_PAGE_KEYBOARD
    assert resolve_output("keyboard:104").usage == 104


def test_raw_media_override():
    assert resolve_output("media:0xCD").page == AULA_PAGE_CONSUMER
    assert resolve_output("media:0xCD").usage == 0xCD
    assert resolve_output("consumer:205").usage == 205


def test_unknown_output_errors():
    with pytest.raises(UnknownOutput):
        resolve_output("mega_super_special")


def test_truncated_consumer_rejected():
    # media_calc usage is 0x192 which would truncate to 0x92 — we refuse it
    # explicitly so users don't silently bind the wrong thing.
    with pytest.raises(UnknownOutput):
        resolve_output("media_calc")


def test_known_outputs_covers_every_name():
    pairs = {(n, p, u) for n, p, u in known_outputs()}
    for n in HID_KEYBOARD:
        assert (n, AULA_PAGE_KEYBOARD, HID_KEYBOARD[n]) in pairs
    for n in HID_CONSUMER:
        assert (n, AULA_PAGE_CONSUMER, HID_CONSUMER[n]) in pairs


def test_none_aliases_clear_slot():
    for name in ("none", "unbound", "disabled"):
        out = resolve_output(name)
        assert out.page == AULA_PAGE_KEYBOARD
        assert out.usage == 0x00
