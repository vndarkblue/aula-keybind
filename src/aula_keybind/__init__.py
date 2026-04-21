"""aula-keybind — remap keys on AULA F87 keyboards over USB HID.

Public API (stable for embedding; the CLI layer in ``commands``/``cli``
is NOT part of this API and may change without notice):

* Pure protocol   : :mod:`aula_keybind.protocol`
* Key tables      : :mod:`aula_keybind.slots`, :mod:`aula_keybind.outputs`
* Persistent state: :mod:`aula_keybind.state`
* Factory blobs   : :mod:`aula_keybind.templates`

All of the above are I/O-free (or file-I/O only for :mod:`state`) and
can be exercised without a keyboard attached. Device I/O lives in
:mod:`aula_keybind.device` and depends on ``hidapi``.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version as _pkg_version

try:
    __version__ = _pkg_version("aula-keybind")
except PackageNotFoundError:  # editable / source checkout without install
    __version__ = "0.0.0+local"

from .outputs import UnknownOutput, known_outputs, resolve_output
from .protocol import (
    BlobError,
    FEATURE_REPORT_ID,
    LAYER_BASE,
    LAYER_FN,
    LAYER_OFFSET,
    PAYLOAD_SIZE,
    blob_layer,
    patch_slot,
    read_slot,
    set_layer,
    slot_for_led,
    validate_blob,
)
from .slots import (
    SLOT_OFFSETS,
    UnknownSlot,
    known_keys,
    parse_spec,
    resolve_slot,
)
from .state import (
    STATE_VERSION,
    State,
    StateError,
    compose_layer_blob,
    default_state_path,
    load_state,
    parse_state,
    save_state,
)
from .templates import Layer, factory_blob, factory_source

__all__ = [
    "__version__",
    # protocol
    "BlobError",
    "FEATURE_REPORT_ID",
    "LAYER_BASE",
    "LAYER_FN",
    "LAYER_OFFSET",
    "PAYLOAD_SIZE",
    "blob_layer",
    "patch_slot",
    "read_slot",
    "set_layer",
    "slot_for_led",
    "validate_blob",
    # slots
    "SLOT_OFFSETS",
    "UnknownSlot",
    "known_keys",
    "parse_spec",
    "resolve_slot",
    # outputs
    "UnknownOutput",
    "known_outputs",
    "resolve_output",
    # state
    "STATE_VERSION",
    "State",
    "StateError",
    "compose_layer_blob",
    "default_state_path",
    "load_state",
    "parse_state",
    "save_state",
    # templates
    "Layer",
    "factory_blob",
    "factory_source",
]
