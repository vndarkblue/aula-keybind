"""Output name tables — user-typed output -> ``(AULA page byte, usage id)``.

AULA encodes the target HID usage page as a single byte inside each slot:

    0x00 -> HID Usage Page 0x07 (Keyboard/Keypad)
    0x02 -> HID Usage Page 0x0C (Consumer)

Usage IDs are the standard HID ones. See USB HID Usage Tables 1.12 §10/§15.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

AULA_PAGE_KEYBOARD = 0x00
AULA_PAGE_CONSUMER = 0x02


# ---------------------------------------------------------------------------
# Keyboard/Keypad usage IDs (HID page 0x07).
# ---------------------------------------------------------------------------

HID_KEYBOARD: Dict[str, int] = {
    # Letters a..z
    **{chr(0x61 + i): 0x04 + i for i in range(26)},
    # Digits 1..9
    **{str(i): 0x1E + (i - 1) for i in range(1, 10)},
    "0": 0x27,
    # Function row
    **{f"f{i}": 0x3A + (i - 1) for i in range(1, 13)},    # f1..f12
    **{f"f{i}": 0x68 + (i - 13) for i in range(13, 25)},  # f13..f24
    # Whitespace / editing
    "enter": 0x28, "return": 0x28,
    "esc": 0x29, "escape": 0x29,
    "bksp": 0x2A, "backspace": 0x2A,
    "tab": 0x2B,
    "space": 0x2C, "spacebar": 0x2C,
    # Punctuation (US layout)
    "-": 0x2D, "minus": 0x2D,
    "=": 0x2E, "equal": 0x2E, "equals": 0x2E,
    "[": 0x2F, "lbracket": 0x2F,
    "]": 0x30, "rbracket": 0x30,
    "\\": 0x31, "backslash": 0x31,
    ";": 0x33, "semicolon": 0x33,
    "'": 0x34, "quote": 0x34, "apostrophe": 0x34,
    "`": 0x35, "grave": 0x35, "tilde": 0x35,
    ",": 0x36, "comma": 0x36,
    ".": 0x37, "period": 0x37, "dot": 0x37,
    "/": 0x38, "slash": 0x38,
    # Locks
    "caps": 0x39, "capslock": 0x39,
    "numlock": 0x53,
    "scrlk": 0x47, "scrolllock": 0x47,
    # Prtsc / pause
    "prtsc": 0x46, "printscreen": 0x46, "sysrq": 0x46,
    "pause": 0x48, "break": 0x48,
    # Nav cluster
    "ins": 0x49, "insert": 0x49,
    "home": 0x4A,
    "pgup": 0x4B, "pageup": 0x4B,
    "del": 0x4C, "delete": 0x4C,
    "end": 0x4D,
    "pgdn": 0x4E, "pagedown": 0x4E,
    # Arrows
    "right": 0x4F,
    "left": 0x50,
    "down": 0x51,
    "up": 0x52,
    # Menu/app key
    "app": 0x65, "menu": 0x65,
    # Clear the slot (unbind)
    "none": 0x00, "unbound": 0x00, "disabled": 0x00,
}


# ---------------------------------------------------------------------------
# Consumer usage IDs (HID page 0x0C).
#
# Note: the AULA blob only carries ONE byte for the usage id, so consumer
# usages > 0xFF are truncated. In practice, only media_calc / mail / browser
# have ids > 0xFF and we warn about this in ``resolve_output``.
# ---------------------------------------------------------------------------

HID_CONSUMER: Dict[str, int] = {
    "media_play": 0xCD, "media_playpause": 0xCD, "playpause": 0xCD,
    "media_next": 0xB5, "next_track": 0xB5, "next": 0xB5,
    "media_prev": 0xB6, "media_previous": 0xB6, "prev": 0xB6,
    "media_stop": 0xB7, "stop": 0xB7,
    "media_eject": 0xB8, "eject": 0xB8,
    "media_mute": 0xE2, "mute": 0xE2,
    "media_volup": 0xE9, "volup": 0xE9, "volume_up": 0xE9,
    "media_voldn": 0xEA, "voldn": 0xEA, "volume_down": 0xEA,
}


# Consumer usages that would otherwise truncate to 0x92/0x96/0x8A and be
# interpreted as something else. We explicitly drop them from v1 rather
# than silently misbinding.
_TRUNCATED_CONSUMER: Dict[str, int] = {
    "media_calc": 0x192, "calc": 0x192, "calculator": 0x192,
    "media_browser": 0x196, "browser": 0x196,
    "media_mail": 0x18A, "mail": 0x18A,
}


# ---------------------------------------------------------------------------
# Output resolution.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Output:
    page: int         # AULA page byte (0x00 keyboard, 0x02 consumer)
    usage: int        # HID usage id (0..255)
    source_name: str  # user-visible name for logging


class UnknownOutput(ValueError):
    """Raised by ``resolve_output`` for unrecognised output names."""


def resolve_output(name: str) -> Output:
    """Turn a user-typed output name into an ``Output``.

    Accepts:
      * names in ``HID_KEYBOARD`` (e.g. ``"f13"``, ``"a"``, ``"space"``),
      * names in ``HID_CONSUMER`` (e.g. ``"media_play"``),
      * raw overrides ``"kb:0xNN"`` / ``"media:0xNN"``.
    """
    raw = name
    s = name.strip().lower()
    if s.startswith("kb:") or s.startswith("keyboard:"):
        val = int(s.split(":", 1)[1], 0)
        return Output(AULA_PAGE_KEYBOARD, val & 0xFF, raw)
    if s.startswith("media:") or s.startswith("consumer:"):
        val = int(s.split(":", 1)[1], 0)
        return Output(AULA_PAGE_CONSUMER, val & 0xFF, raw)
    if s in HID_KEYBOARD:
        return Output(AULA_PAGE_KEYBOARD, HID_KEYBOARD[s], raw)
    if s in HID_CONSUMER:
        return Output(AULA_PAGE_CONSUMER, HID_CONSUMER[s], raw)
    if s in _TRUNCATED_CONSUMER:
        raise UnknownOutput(
            f"'{name}' has a consumer usage id > 0xFF which the AULA blob "
            f"cannot represent in v1. Sorry — defer to a future release."
        )
    raise UnknownOutput(
        f"Unknown output '{name}'. Try f1..f24, a..z, 0..9, space, enter, "
        f"media_play, media_next, or 'kb:0xNN' / 'media:0xNN'."
    )


def known_outputs() -> List[Tuple[str, int, int]]:
    """Return ``(name, page, usage)`` for every known output, sorted."""
    out: List[Tuple[str, int, int]] = []
    for n, u in sorted(HID_KEYBOARD.items(), key=lambda x: (x[1], x[0])):
        out.append((n, AULA_PAGE_KEYBOARD, u))
    for n, u in sorted(HID_CONSUMER.items(), key=lambda x: (x[1], x[0])):
        out.append((n, AULA_PAGE_CONSUMER, u))
    return out
