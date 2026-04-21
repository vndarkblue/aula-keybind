"""Slot table — bindable key name to ``(page_off, usage_off)`` in the blob.

The AULA F87 / F75 firmware stores one 4-byte slot per keyboard matrix
index, starting at offset 0x08. Within a slot: bytes 0/1/2 include the
page byte and modifier flags, byte 3 is the HID usage id. The slot
offsets are IDENTICAL for both layers — which layer the firmware applies
is selected by byte 2 of the 520-byte blob (see :mod:`protocol`).

User-facing key specs accept both bare keys (``"a"``) for the base layer
and ``"fn+a"`` for the Fn layer. Both resolve to the same slot offsets
but different template/layer bytes.

The F1..F12 function-row keys are OMITTED from :data:`SLOT_OFFSETS`
because the official OEM software refuses to rebind them; the firmware
appears to reserve that row for device functions and attempting to
rebind it via our SET_REPORT path has not been proven safe.
"""

from __future__ import annotations

from typing import Dict, List, Literal, Tuple

from .protocol import slot_for_led

# ``(page_byte_offset, usage_byte_offset)`` in the 520-byte blob.
SlotOffsets = Tuple[int, int]
Layer = Literal["base", "fn"]

# ---------------------------------------------------------------------------
# Keyboard matrix — LED index per bindable key (87-key TKL).
#
# The F-row (F1..F12) is intentionally excluded per OEM policy. Esc,
# PrtSc/ScrLk/Pause, and all non-F-row keys remain bindable.
# ---------------------------------------------------------------------------

LED_TO_KEY: Dict[int, str] = {
    # Top row
    0: "esc",
    84: "prtsc", 90: "scrlk", 96: "pause",
    # Number row
    1: "`", 7: "1", 13: "2", 19: "3", 25: "4", 31: "5", 37: "6", 43: "7",
    49: "8", 55: "9", 61: "0", 67: "-", 73: "=", 79: "bksp",
    85: "ins", 91: "home", 97: "pgup",
    # QWERTY
    2: "tab", 8: "q", 14: "w", 20: "e", 26: "r", 32: "t", 38: "y", 44: "u",
    50: "i", 56: "o", 62: "p", 68: "[", 74: "]", 80: "\\",
    86: "del", 92: "end", 98: "pgdn",
    # Home
    3: "caps", 9: "a", 15: "s", 21: "d", 27: "f", 33: "g", 39: "h", 45: "j",
    51: "k", 57: "l", 63: ";", 69: "'", 81: "enter",
    # Shift
    4: "lshift", 10: "z", 16: "x", 22: "c", 28: "v", 34: "b", 40: "n",
    46: "m", 52: ",", 58: ".", 64: "/", 82: "rshift", 94: "up",
    # Bottom
    5: "lctrl", 11: "lwin", 17: "lalt", 35: "space",
    53: "ralt", 59: "fn", 65: "app", 83: "rctrl",
    89: "left", 95: "down", 101: "right",
}

KEY_TO_LED: Dict[str, int] = {k: i for i, k in LED_TO_KEY.items()}


def _build_offsets() -> Dict[str, SlotOffsets]:
    table: Dict[str, SlotOffsets] = {}
    for led, name in LED_TO_KEY.items():
        table[name] = slot_for_led(led)
    return table


#: Canonical base-key-name -> (page_off, usage_off). Same table serves both
#: layers; the consumer chooses which template (base or fn) to patch.
SLOT_OFFSETS: Dict[str, SlotOffsets] = _build_offsets()


# ---------------------------------------------------------------------------
# Spec parsing.
# ---------------------------------------------------------------------------

class UnknownSlot(KeyError):
    """Raised when ``resolve_slot`` cannot find the requested key."""


def canonicalize_key(key_spec: str) -> str:
    """Normalize a user-typed key spec into the canonical lookup form.

    Examples::

        "Fn + ."   -> "fn+."
        "FN+.  "   -> "fn+."
        "A"        -> "a"
        "fn+space" -> "fn+space"
    """
    return key_spec.strip().lower().replace(" ", "")


def parse_spec(key_spec: str) -> Tuple[Layer, str]:
    """Split a key spec into ``(layer, base_key_name)``.

    ``"a"``        -> ``("base", "a")``
    ``"fn+space"`` -> ``("fn", "space")``
    """
    k = canonicalize_key(key_spec)
    if k.startswith("fn+"):
        return "fn", k[3:]
    return "base", k


def resolve_slot(key_spec: str) -> Tuple[Layer, SlotOffsets]:
    """Look up ``(layer, (page_off, usage_off))`` for ``key_spec``.

    Raises ``UnknownSlot`` with a helpful message when the key is unknown.
    """
    layer, name = parse_spec(key_spec)
    if not name:
        raise UnknownSlot(f"Empty key name in spec {key_spec!r}.")
    if name not in SLOT_OFFSETS:
        known = ", ".join(sorted(SLOT_OFFSETS))
        raise UnknownSlot(
            f"Unknown key {name!r} in spec {key_spec!r}. "
            f"Known keys: {known}"
        )
    return layer, SLOT_OFFSETS[name]


def known_keys() -> List[str]:
    """All canonical key names (base-layer form) the CLI can bind.

    Each name also works with the ``fn+`` prefix for the Fn layer.
    """
    return sorted(SLOT_OFFSETS.keys())
