"""Pure-Python blob helpers."""

from __future__ import annotations

import pytest

from aula_keybind.protocol import (
    LAYER_BASE,
    LAYER_FN,
    MAX_LED_INDEX,
    PAYLOAD_SIZE,
    SLOT_PAGE_BASE,
    SLOT_STRIDE,
    SLOT_USAGE_BASE,
    TRAILER,
    BlobError,
    blob_layer,
    is_readable_nonkeybind,
    looks_like_keybind,
    patch_slot,
    read_slot,
    set_layer,
    slot_for_led,
    validate_blob,
)


def test_factory_templates_are_valid(factory_base_blob, factory_fn_blob):
    for blob in (factory_base_blob, factory_fn_blob):
        assert len(blob) == PAYLOAD_SIZE
        validate_blob(blob)


def test_factory_templates_declare_correct_layer(
        factory_base_blob, factory_fn_blob):
    assert blob_layer(factory_base_blob) == LAYER_BASE
    assert blob_layer(factory_fn_blob) == LAYER_FN


def test_factory_templates_pass_keybind_heuristic(
        factory_base_blob, factory_fn_blob):
    assert looks_like_keybind(factory_base_blob)
    assert looks_like_keybind(factory_fn_blob)
    assert not is_readable_nonkeybind(factory_base_blob)
    assert not is_readable_nonkeybind(factory_fn_blob)


def test_validate_rejects_wrong_length():
    with pytest.raises(BlobError):
        validate_blob(b"\x00" * 100)


def test_validate_rejects_bad_header(factory_base_blob):
    broken = b"\xff" * 8 + factory_base_blob[8:]
    with pytest.raises(BlobError):
        validate_blob(broken)


def test_validate_rejects_unknown_layer_byte(factory_base_blob):
    buf = bytearray(factory_base_blob)
    buf[2] = 0x05
    with pytest.raises(BlobError):
        validate_blob(bytes(buf))


def test_validate_rejects_bad_trailer(factory_base_blob):
    broken = factory_base_blob[:-2] + b"\x00\x00"
    with pytest.raises(BlobError):
        validate_blob(broken)


def test_set_layer_flips_byte_2(factory_base_blob):
    flipped = set_layer(factory_base_blob, LAYER_FN)
    assert blob_layer(flipped) == LAYER_FN
    # Only byte 2 changed.
    for i in range(PAYLOAD_SIZE):
        if i == 2:
            continue
        assert flipped[i] == factory_base_blob[i]


def test_set_layer_rejects_unknown(factory_base_blob):
    with pytest.raises(BlobError):
        set_layer(factory_base_blob, 0x03)


def test_slot_for_led_matches_stride_formula():
    for led in (0, 1, 9, 58, 101, MAX_LED_INDEX):
        page, usage = slot_for_led(led)
        assert page == SLOT_PAGE_BASE + SLOT_STRIDE * led
        assert usage == SLOT_USAGE_BASE + SLOT_STRIDE * led
        assert usage - page == 3


def test_slot_for_led_rejects_out_of_range():
    with pytest.raises(BlobError):
        slot_for_led(-1)
    with pytest.raises(BlobError):
        slot_for_led(MAX_LED_INDEX + 1)


def test_patch_slot_round_trip(factory_fn_blob):
    slot = (0xF0, 0xF3)
    patched = patch_slot(factory_fn_blob, slot, 0x00, 0x68)
    assert read_slot(patched, slot) == (0x00, 0x68)
    for i in range(PAYLOAD_SIZE):
        if i in slot:
            continue
        assert patched[i] == factory_fn_blob[i], f"byte {i:#x} changed"


def test_patch_slot_preserves_trailer(factory_base_blob):
    patched = patch_slot(factory_base_blob, (0xF0, 0xF3), 0x02, 0xCD)
    assert patched[-2:] == TRAILER
    # Layer byte preserved too.
    assert blob_layer(patched) == LAYER_BASE


def test_patch_slot_rejects_oversize_byte(factory_base_blob):
    with pytest.raises(BlobError):
        patch_slot(factory_base_blob, (0xF0, 0xF3), 0x100, 0)
    with pytest.raises(BlobError):
        patch_slot(factory_base_blob, (0xF0, 0xF3), 0, 0x100)


def test_looks_like_keybind_rejects_wrong_size():
    assert not looks_like_keybind(b"\x00" * 100)


def test_looks_like_keybind_rejects_firmware_dump(factory_base_blob):
    # Dense body + wrong trailer = AULA header prefix but not a keybind table.
    header = factory_base_blob[:8]
    body = bytes(range(1, 255)) * 3
    fake = header + body[: PAYLOAD_SIZE - 8 - 2] + b"\x2f\xf5"
    assert len(fake) == PAYLOAD_SIZE
    assert not looks_like_keybind(fake)
    assert is_readable_nonkeybind(fake)


def test_both_layer_byte_values_accepted_by_looks_like_keybind(
        factory_base_blob, factory_fn_blob):
    assert looks_like_keybind(factory_base_blob)
    assert looks_like_keybind(factory_fn_blob)
