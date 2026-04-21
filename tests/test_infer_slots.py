"""End-to-end smoke test for ``aula_keybind.capture.infer_slots``.

We patch known slot positions in the packaged factory templates to create
"captures" that simulate single-key OEM remaps, then verify the inferred
table matches the real stride-of-4 formula.
"""

from __future__ import annotations

import json
from pathlib import Path

from aula_keybind.capture.infer_slots import run
from aula_keybind.protocol import patch_slot, slot_for_led
from aula_keybind.slots import KEY_TO_LED
from aula_keybind.templates import factory_blob


def test_infer_fits_stride_of_4(tmp_path: Path, capsys):
    # Mix of base- and Fn-layer samples for keys with distinct LED indices.
    # The key "a" (LED 9), "g" (33), "0" (61), "right" (101) cover a wide
    # span so a linear fit is well-constrained.
    samples = [
        ("esc", "base"),    # LED 0
        ("a", "base"),      # LED 9
        ("g", "base"),      # LED 33
        ("right", "base"),  # LED 101
        ("a", "fn"),        # LED 9 (same offsets as base)
        ("0", "fn"),        # LED 61
    ]
    manifest: dict = {"samples": []}
    for i, (key, layer) in enumerate(samples):
        led = KEY_TO_LED[key]
        page_off, usage_off = slot_for_led(led)
        template = factory_blob(layer)
        # Rebind to consumer page + a unique usage so we get a 2-byte diff.
        blob = patch_slot(template, (page_off, usage_off), 0x02, 0x10 + i)
        file_name = f"{layer}-{key}.bin"
        (tmp_path / file_name).write_bytes(blob)
        manifest["samples"].append(
            {"key": key, "layer": layer, "file": file_name})
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    rc = run(manifest_path)
    out = capsys.readouterr().out
    assert rc == 0, f"expected exact fit, got rc={rc}\n{out}"

    # Every sampled key appears in the emitted table at the correct offsets.
    for key, _layer in samples:
        po, uo = slot_for_led(KEY_TO_LED[key])
        assert f'"{key}": (0x{po:04X}, 0x{uo:04X})' in out

    # And a non-sampled key gets extrapolated — space (LED 35) wasn't
    # captured here but should still appear.
    po, uo = slot_for_led(KEY_TO_LED["space"])
    assert f'"space": (0x{po:04X}, 0x{uo:04X})' in out

    # F1-F12 must NOT appear (they're excluded from LED_TO_KEY).
    for banned in (f"f{i}" for i in range(1, 13)):
        assert f'"{banned}":' not in out


def test_infer_rejects_layer_mismatch(tmp_path: Path, capsys):
    # Manifest claims layer="base" but capture is the unmodified Fn template.
    cap_path = tmp_path / "wrong.bin"
    cap_path.write_bytes(factory_blob("fn"))
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({
        "samples": [{"key": "a", "layer": "base", "file": "wrong.bin"}],
    }), encoding="utf-8")
    rc = run(manifest_path)
    err = capsys.readouterr().err
    assert rc == 1
    assert "manifest" in err and "layer" in err
