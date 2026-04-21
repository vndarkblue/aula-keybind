"""Wire-protocol constants and pure-Python blob helpers.

The AULA F87 / F75 firmware stores its keybind table as TWO 520-byte
HID Feature Reports (Report ID 0x06) pushed over USB SET_REPORT control
transfers on HID interface #1 — one blob for the **base layer** and one
for the **Fn layer**. The two blobs share the same layout; byte 2 of the
header selects which layer the firmware applies.

This module contains ZERO device I/O and ZERO hid-library imports, so it
can be unit-tested without a keyboard and later mirrored in TypeScript
for a WebHID frontend.

Blob layout (520 bytes):

    0x000..0x007   header
        byte 0  = 0x06  (Feature Report ID)
        byte 1  = 0x03
        byte 2  = 0x00 (base layer) or 0x01 (Fn layer)  -- see LAYER_OFFSET
        byte 3  = 0x00
        byte 4  = 0x01
        byte 5  = 0x00
        bytes 6/7  = flag/version bytes (observed 0x00 and 0x02, ignored)

    0x008..0x207   slot data — one 4-byte slot per keyboard matrix index:
                       page byte  at  SLOT_PAGE_BASE  + 4*led_index
                       filler     at  SLOT_PAGE_BASE  + 4*led_index + 1
                       filler     at  SLOT_PAGE_BASE  + 4*led_index + 2
                       usage id   at  SLOT_USAGE_BASE + 4*led_index

    0x208..0x209   trailer        0x5a 0xa5
"""

from __future__ import annotations

from typing import Tuple

# ---------------------------------------------------------------------------
# USB / HID transport.
# ---------------------------------------------------------------------------

FEATURE_REPORT_ID = 0x06
PAYLOAD_SIZE = 520
CONFIG_INTERFACE = 1  # wIndex observed in OEM captures.

# AULA VID/PID (wired and 2.4 GHz dongle) observed in the wild.
WIRED_VID = 0x258A
WIRED_PID = 0x010C
WIRELESS_VID = 0x258A
WIRELESS_PID = 0x010D

# ---------------------------------------------------------------------------
# Blob shape.
# ---------------------------------------------------------------------------

HEADER_SIZE = 8
TRAILER = bytes.fromhex("5aa5")

# Byte 2 of the 520-byte blob selects which layer the firmware applies.
LAYER_OFFSET = 2
LAYER_BASE = 0x00
LAYER_FN = 0x01

# Bytes that must match exactly in any valid keybind blob (positions 0/1/3/4/5
# of the header, excluding the layer byte at index 2 and the trailing flag
# bytes at 6/7 which carry firmware/revision-specific values).
_HEADER_FIXED: Tuple[Tuple[int, int], ...] = (
    (0, 0x06), (1, 0x03), (3, 0x00), (4, 0x01), (5, 0x00),
)

# Slot table geometry — validated against 12 user captures (April 2026).
SLOT_STRIDE = 4
SLOT_PAGE_BASE = 0x08    # offset of slot 0's page byte
SLOT_USAGE_BASE = 0x0B   # offset of slot 0's usage byte

# Highest LED index that still has a slot ending before the trailer.
MAX_LED_INDEX = (PAYLOAD_SIZE - len(TRAILER) - SLOT_USAGE_BASE - 1) // SLOT_STRIDE


class BlobError(ValueError):
    """Raised when a blob fails shape/header/trailer validation."""


def validate_blob(blob: bytes) -> None:
    """Raise ``BlobError`` unless ``blob`` is a well-formed 520-byte payload.

    Accepts both base-layer (byte 2 = 0x00) and Fn-layer (byte 2 = 0x01)
    blobs. Other variants of byte 2 are rejected as unknown firmware.
    """
    if len(blob) != PAYLOAD_SIZE:
        raise BlobError(
            f"Blob must be {PAYLOAD_SIZE} bytes (got {len(blob)}).")
    for off, want in _HEADER_FIXED:
        if blob[off] != want:
            raise BlobError(
                f"Blob header mismatch at byte {off}: expected 0x{want:02X}, "
                f"got 0x{blob[off]:02X}.")
    if blob[LAYER_OFFSET] not in (LAYER_BASE, LAYER_FN):
        raise BlobError(
            f"Unknown layer byte 0x{blob[LAYER_OFFSET]:02X} at offset "
            f"{LAYER_OFFSET}; expected 0x00 (base) or 0x01 (fn).")
    if blob[-len(TRAILER):] != TRAILER:
        raise BlobError(
            f"Blob trailer mismatch: expected {TRAILER.hex()}, "
            f"got {blob[-len(TRAILER):].hex()}.")


def blob_layer(blob: bytes) -> int:
    """Return ``LAYER_BASE`` or ``LAYER_FN`` as declared in the blob header."""
    validate_blob(blob)
    return blob[LAYER_OFFSET]


def set_layer(blob: bytes, layer: int) -> bytes:
    """Return a copy of ``blob`` with the layer byte set to ``layer``."""
    if layer not in (LAYER_BASE, LAYER_FN):
        raise BlobError(
            f"Layer must be LAYER_BASE (0x00) or LAYER_FN (0x01), "
            f"got 0x{layer:02X}.")
    validate_blob(blob)
    buf = bytearray(blob)
    buf[LAYER_OFFSET] = layer
    return bytes(buf)


# ---------------------------------------------------------------------------
# Slot maths.
# ---------------------------------------------------------------------------

def slot_for_led(led_index: int) -> Tuple[int, int]:
    """Return ``(page_offset, usage_offset)`` for the given keyboard
    matrix ``led_index`` (0..MAX_LED_INDEX)."""
    if not (0 <= led_index <= MAX_LED_INDEX):
        raise BlobError(
            f"LED index {led_index} out of range 0..{MAX_LED_INDEX}.")
    return (SLOT_PAGE_BASE + SLOT_STRIDE * led_index,
            SLOT_USAGE_BASE + SLOT_STRIDE * led_index)


def patch_slot(blob: bytes, slot: Tuple[int, int],
               page: int, usage: int) -> bytes:
    """Return a copy of ``blob`` with ``slot`` overwritten.

    ``slot`` is ``(page_byte_offset, usage_byte_offset)``.
    ``page`` is the AULA page byte (0x00 keyboard, 0x02 consumer).
    ``usage`` is the HID usage id on that page (0..255).
    """
    validate_blob(blob)
    page_off, usage_off = slot
    if not (0 <= page_off < PAYLOAD_SIZE) or not (
            0 <= usage_off < PAYLOAD_SIZE):
        raise BlobError(f"Slot offsets out of range: {slot!r}")
    if not (0 <= page <= 0xFF) or not (0 <= usage <= 0xFF):
        raise BlobError(
            f"Page/usage must be 0..255 (got {page:#x}, {usage:#x}).")
    buf = bytearray(blob)
    buf[page_off] = page
    buf[usage_off] = usage
    return bytes(buf)


def read_slot(blob: bytes, slot: Tuple[int, int]) -> Tuple[int, int]:
    """Return ``(page, usage)`` bytes at ``slot`` within ``blob``."""
    validate_blob(blob)
    page_off, usage_off = slot
    return blob[page_off], blob[usage_off]


# ---------------------------------------------------------------------------
# Write-candidate heuristics (used by device.py to rank HID collections).
# ---------------------------------------------------------------------------

def looks_like_keybind(data: bytes) -> bool:
    """Heuristic: does ``data`` look like a real keybind blob?

    We use this to tell real keybind buffers apart from firmware/flash
    dumps some AULA HID collections return on ``GET_REPORT(0x06)``.
    Matches either layer variant.
    """
    if len(data) != PAYLOAD_SIZE:
        return False
    # Same fixed positions as validate_blob, minus the trailer check below.
    for off, want in _HEADER_FIXED:
        if data[off] != want:
            return False
    if data[LAYER_OFFSET] not in (LAYER_BASE, LAYER_FN):
        return False
    if data[-len(TRAILER):] != TRAILER:
        return False
    zeros = sum(1 for b in data[8:72] if b == 0)
    return zeros >= 32


def is_readable_nonkeybind(data: bytes) -> bool:
    """GET returned a buffer that has the AULA header prefix but NOT keybind
    shape. On F87/F75 this is usually the write-only target collection —
    same Report ID serves different data on GET vs SET.
    """
    if len(data) != PAYLOAD_SIZE:
        return False
    if data[0] != 0x06 or data[1] != 0x03:
        return False
    return not looks_like_keybind(data)
