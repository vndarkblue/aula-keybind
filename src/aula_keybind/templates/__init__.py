"""Packaged factory-default keybind blobs for both layers.

These templates were reconstructed from user-supplied OEM captures (April
2026) by rolling back the single rebound slot in each capture. See
``tools/gen_factory_templates.py``.

Use :func:`factory_blob` for programmatic access (returns the raw 520-byte
blob), or :func:`factory_source` for a human-readable label used in
warnings/logs.
"""

from __future__ import annotations

from importlib.resources import files
from typing import Literal

from ..protocol import LAYER_BASE, LAYER_FN, validate_blob

Layer = Literal["base", "fn"]

_FILES = {
    "base": "factory-base.bin",
    "fn": "factory-fn.bin",
}


def factory_blob(layer: Layer) -> bytes:
    """Return the packaged factory-default blob for ``layer`` ('base' or 'fn')."""
    if layer not in _FILES:
        raise ValueError(f"Unknown layer {layer!r}; use 'base' or 'fn'.")
    blob = files(__package__).joinpath(_FILES[layer]).read_bytes()
    validate_blob(blob)
    want_layer = LAYER_BASE if layer == "base" else LAYER_FN
    if blob[2] != want_layer:
        raise RuntimeError(
            f"Template layer byte mismatch for {layer}: expected "
            f"0x{want_layer:02X}, got 0x{blob[2]:02X}")
    return blob


def factory_source(layer: Layer) -> str:
    """Return a printable description of the factory template for ``layer``."""
    return f"packaged factory-{layer} template"
