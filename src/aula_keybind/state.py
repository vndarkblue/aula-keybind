"""Local "intended state" for aula-keybind.

The AULA firmware is write-only for Feature Report 0x06 on every tested
collection (see ``docs/PROTOCOL.md``). That means the CLI cannot read
back what's currently bound. To support cumulative edits — binding a new
key without wiping every other binding — we maintain a local JSON state
file that mirrors what the user has told us to bind.

File layout (``~/.aula-keybind/state.json`` by default):

    {
      "version": 1,
      "base": {
        "q": "a",
        "tab": "f24"
      },
      "fn": {
        ".": "f13",
        "'": "f14",
        "pgdn": "media_next"
      }
    }

Values are the user-typed output names (same strings ``bind set``
accepts). They round-trip through :func:`outputs.resolve_output` at load
time, so the on-disk representation stays human-readable.

Contract:
* Every successful ``bind set`` / ``bind apply`` / ``bind import``
  upserts into this state and writes it atomically.
* ``bind reset`` clears the entries for the affected layer(s).
* Writes are atomic (temp file + ``os.replace``).
* The state file is the source of truth for the "next blob we send" —
  the CLI composes the full 520-byte blob by starting from the packaged
  factory-default template and replaying every entry.

The SAME format also works as an input to ``bind apply`` / ``bind
import``, so exports are always importable.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

from .outputs import UnknownOutput, resolve_output
from .protocol import (
    LAYER_BASE,
    LAYER_FN,
    patch_slot,
    set_layer,
)
from .slots import SLOT_OFFSETS, UnknownSlot, canonicalize_key, parse_spec
from .templates import Layer, factory_blob

STATE_VERSION = 1


def default_state_path() -> Path:
    """Return the default state file location (~/.aula-keybind/state.json)."""
    return Path.home() / ".aula-keybind" / "state.json"


class StateError(ValueError):
    """Raised for malformed / unparseable state files or config blobs."""


@dataclass
class State:
    """In-memory view of the local state file.

    ``base`` and ``fn`` map canonicalized base-key-name (no ``fn+`` prefix)
    to the user-typed output string. An entry ``"a": "a"`` is a no-op
    binding (same as default) and should normally NOT be stored — the
    CLI prunes those automatically.
    """

    base: Dict[str, str] = field(default_factory=dict)
    fn: Dict[str, str] = field(default_factory=dict)

    # ----- accessors -----

    def layer(self, which: Layer) -> Dict[str, str]:
        return self.base if which == "base" else self.fn

    def layers_touched(self) -> Tuple[Layer, ...]:
        """Return the layers that currently have at least one binding."""
        out = []
        if self.base:
            out.append("base")
        if self.fn:
            out.append("fn")
        return tuple(out)  # type: ignore[return-value]

    def upsert(self, layer: Layer, key_name: str, output_name: str) -> None:
        _validate_entry(key_name, output_name)
        self.layer(layer)[key_name] = output_name

    def remove(self, layer: Layer, key_name: str) -> None:
        self.layer(layer).pop(key_name, None)

    def clear_layer(self, layer: Layer) -> None:
        self.layer(layer).clear()

    def clear_all(self) -> None:
        self.base.clear()
        self.fn.clear()

    def is_empty(self) -> bool:
        return not self.base and not self.fn

    def to_dict(self) -> Dict:
        return {
            "version": STATE_VERSION,
            "base": dict(sorted(self.base.items())),
            "fn": dict(sorted(self.fn.items())),
        }

    def summary(self) -> str:
        nb = len(self.base)
        nf = len(self.fn)
        if nb == 0 and nf == 0:
            return "(no bindings)"
        bits = []
        if nb:
            bits.append(f"{nb} base binding{'' if nb == 1 else 's'}")
        if nf:
            bits.append(f"{nf} fn binding{'' if nf == 1 else 's'}")
        return ", ".join(bits)


# ---------------------------------------------------------------------------
# Parsing / validation.
# ---------------------------------------------------------------------------

def _validate_entry(key_name: str, output_name: str) -> None:
    if key_name not in SLOT_OFFSETS:
        raise StateError(
            f"Unknown key name {key_name!r}; expected a base-key name like "
            f"'a', 'esc', '.' (without the 'fn+' prefix)."
        )
    try:
        resolve_output(output_name)
    except UnknownOutput as e:
        raise StateError(
            f"Unknown output {output_name!r} for key {key_name!r}: {e}"
        ) from e


def _parse_layer_dict(raw: object, layer_name: str) -> Dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise StateError(
            f"'{layer_name}' must be an object mapping key -> output "
            f"(got {type(raw).__name__}).")
    out: Dict[str, str] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise StateError(
                f"'{layer_name}' entries must be string key -> string output "
                f"(got {k!r} -> {v!r}).")
        kc = canonicalize_key(k)
        # Config files accept ``"fn+a"`` in the "fn" block for ergonomics,
        # but internally we always strip the prefix.
        if kc.startswith("fn+"):
            kc = kc[3:]
        _validate_entry(kc, v)
        out[kc] = v
    return out


def parse_state(data: Dict) -> State:
    """Parse a parsed-JSON dict into a :class:`State`.

    Unknown top-level keys are ignored (forward-compat). The ``version``
    field is tolerated for any value <= STATE_VERSION.
    """
    if not isinstance(data, dict):
        raise StateError(
            f"State file must contain a JSON object, got {type(data).__name__}.")
    version = data.get("version", STATE_VERSION)
    if not isinstance(version, int) or version < 1:
        raise StateError(f"Bad 'version' field: {version!r}")
    if version > STATE_VERSION:
        raise StateError(
            f"State file version {version} is newer than this CLI "
            f"(supports up to {STATE_VERSION}). Upgrade aula-keybind.")
    base = _parse_layer_dict(data.get("base"), "base")
    fn = _parse_layer_dict(data.get("fn"), "fn")
    return State(base=base, fn=fn)


# ---------------------------------------------------------------------------
# Load / save.
# ---------------------------------------------------------------------------

def load_state(path: Optional[Path] = None) -> State:
    """Load state from ``path`` or the default location.

    Returns an empty :class:`State` if the file doesn't exist. Raises
    :class:`StateError` on malformed content.
    """
    p = path or default_state_path()
    if not p.exists():
        return State()
    try:
        raw = p.read_text(encoding="utf-8-sig")
    except OSError as e:
        raise StateError(f"Cannot read state file {p}: {e}") from e
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise StateError(f"State file {p} is not valid JSON: {e}") from e
    return parse_state(data)


def save_state(state: State, path: Optional[Path] = None) -> Path:
    """Write ``state`` to ``path`` atomically; return the actual path used."""
    p = path or default_state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    payload = json.dumps(
        state.to_dict(), indent=2, ensure_ascii=False, sort_keys=False) + "\n"
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, p)
    return p


# ---------------------------------------------------------------------------
# Blob composition.
# ---------------------------------------------------------------------------

def compose_layer_blob(state: State, layer: Layer) -> bytes:
    """Build the 520-byte blob that encodes the given ``layer`` of ``state``.

    The blob starts from the packaged factory-default template for that
    layer and applies every entry in the state. Unknown entries are
    rejected — :func:`parse_state` should have caught them earlier.
    """
    blob = factory_blob(layer)
    blob = set_layer(blob, LAYER_BASE if layer == "base" else LAYER_FN)
    for key_name, output_name in state.layer(layer).items():
        try:
            page_off, usage_off = SLOT_OFFSETS[key_name]
        except KeyError as e:
            raise StateError(
                f"State references unknown key {key_name!r} on layer "
                f"{layer}.") from e
        out = resolve_output(output_name)
        blob = patch_slot(blob, (page_off, usage_off), out.page, out.usage)
    return blob


# ---------------------------------------------------------------------------
# Merge helpers.
# ---------------------------------------------------------------------------

def merge_into(target: State, source: State) -> None:
    """In-place: copy all entries from ``source`` over corresponding entries
    in ``target``, overwriting on conflict.
    """
    for layer in ("base", "fn"):
        for k, v in source.layer(layer).items():  # type: ignore[arg-type]
            target.layer(layer)[k] = v  # type: ignore[arg-type]


def affected_layers(source: State) -> Tuple[Layer, ...]:
    """Layers that ``source`` touches (i.e. that have at least one entry)."""
    out = []
    if source.base:
        out.append("base")
    if source.fn:
        out.append("fn")
    return tuple(out)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Key-spec convenience: accept "fn+X" / "X" and produce (layer, base_key).
# ---------------------------------------------------------------------------

def split_spec(spec: str) -> Tuple[Layer, str]:
    """Thin wrapper for symmetry with ``parse_spec`` but also validates
    that the base key name is known.
    """
    layer, name = parse_spec(spec)
    if name not in SLOT_OFFSETS:
        known = ", ".join(sorted(SLOT_OFFSETS))
        raise UnknownSlot(
            f"Unknown key {name!r} in spec {spec!r}. Known keys: {known}")
    return layer, name


# ---------------------------------------------------------------------------
# Tiny iteration helpers used by commands.py / tests.
# ---------------------------------------------------------------------------

def iter_entries(state: State) -> Iterable[Tuple[Layer, str, str]]:
    """Yield ``(layer, key_name, output_name)`` for every entry in ``state``."""
    for layer in ("base", "fn"):
        for k, v in sorted(state.layer(layer).items()):  # type: ignore[arg-type]
            yield layer, k, v  # type: ignore[misc]
