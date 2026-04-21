"""High-level operations backing the CLI subcommands.

These functions combine the pure :mod:`protocol` layer with the hardware-touching :mod:`device` layer and the persistent :mod:`state` layer. Each prints human-readable progress to stdout and returns an ``int`` exit code, which the CLI plumbs into :func:`sys.exit`.

.. note::
    This module is **CLI-facing** and NOT part of the public embedding API. A future release will split it into a structured-result ``core`` module (for GUI / library embedding) and a thin ``cli_format`` layer (for this current stdout + exit-code flavour). In the meantime, if you're building a GUI or embedding ``aula-keybind`` as a library:

    * The **pure** layers are already embedding-friendly today:
      :mod:`aula_keybind.protocol`, :mod:`aula_keybind.state`,
      :mod:`aula_keybind.slots`, :mod:`aula_keybind.outputs`,
      :mod:`aula_keybind.templates`. Build the 520-byte blob yourself
      via :func:`aula_keybind.state.compose_layer_blob`.
    * For device I/O, call :mod:`aula_keybind.device` directly — :func:`send_feature_try_all` / :func:`open_read_device` accept a log callback so you can route progress into your own UI.
    * For a WebHID frontend, none of this Python runs: port the pure layers to TypeScript using ``docs/PROTOCOL.md`` and ``docs/STATE.md`` as the contract.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Literal, Optional, Tuple

from . import slots as slots_mod
from . import state as state_mod
from .device import (
    open_read_device,
    send_feature_try_all,
)
from .outputs import (
    UnknownOutput,
    known_outputs,
    resolve_output,
)
from .protocol import (
    FEATURE_REPORT_ID,
    PAYLOAD_SIZE,
    BlobError,
    blob_layer,
    validate_blob,
)
from .state import State, StateError
from .templates import Layer

ResetTarget = Literal["base", "fn", "both"]


def _log(verbose: bool):
    return print if verbose else (lambda _: None)


def _layer_label(byte: int) -> str:
    return "base" if byte == 0x00 else "fn" if byte == 0x01 else f"0x{byte:02X}"


def _load_state_or_die(state_path: Optional[Path]) -> Optional[State]:
    try:
        return state_mod.load_state(state_path)
    except StateError as e:
        print(f"Cannot load state file: {e}")
        return None


def _save_state_reporting(st: State, state_path: Optional[Path]) -> None:
    p = state_mod.save_state(st, state_path)
    print(f"State: {st.summary()}  -> {p}")


def _write_layer(blob: bytes, layer: Layer, *, verbose: bool,
                 dry_run: bool) -> bool:
    """Return True on success, False on write failure. Prints progress."""
    log = _log(verbose)
    if dry_run:
        print(f"[dry-run] Would send {len(blob)} B to the {layer} layer "
              f"(Feature Report 0x{FEATURE_REPORT_ID:02X}).")
        return True
    accepted = send_feature_try_all(blob, log=log)
    if accepted is None:
        print(f"No HID collection accepted the {layer}-layer write. "
              f"Re-run with --verbose.")
        return False
    print(f"Wrote {layer} layer via iface={accepted.get('interface_number')} "
          f"page=0x{accepted.get('usage_page', 0):04x}")
    return True


# ---------------------------------------------------------------------------
# bind read / write
# ---------------------------------------------------------------------------

def op_read(out_path: Optional[Path], *, verbose: bool = False) -> int:
    """Try to read the live 520-byte keybind blob off the keyboard."""
    log = _log(verbose)
    dev = open_read_device(log=log)
    if dev is None:
        print()
        print("Could not read the keybind blob from the keyboard.")
        print("This firmware does not expose Feature Report 0x06 for "
              "GET_REPORT on any collection that looks like a keybind "
              "table — it is write-only.")
        print()
        print("Workaround: rely on the local state file (see `bind export` /")
        print("`bind import`) instead of reading from the device.")
        print()
        print("Re-run `bind read --verbose` to see every collection probed.")
        return 1
    info = dev.info
    print(f"Opened {info.get('path')!r}")
    print(f"  iface={info.get('interface_number')}  "
          f"usage_page=0x{info.get('usage_page', 0):04x}  "
          f"usage=0x{info.get('usage', 0):04x}")
    try:
        blob = dev.get_feature(PAYLOAD_SIZE)
    finally:
        dev.close()
    print(f"Read {len(blob)} B  head={blob[:8].hex()}  tail={blob[-2:].hex()}")
    if out_path:
        out_path.write_bytes(blob)
        print(f"Saved to {out_path}")
    return 0


def op_write(blob_path: Path, *, verbose: bool = False) -> int:
    """Flash a raw 520-byte blob verbatim (bypasses state file)."""
    try:
        blob = blob_path.read_bytes()
        validate_blob(blob)
    except (OSError, BlobError) as e:
        print(f"Cannot read blob: {e}")
        return 1
    layer_b = blob_layer(blob)
    layer_str: Layer = "base" if layer_b == 0x00 else "fn"
    print(f"Writing {len(blob)} bytes (layer={layer_str}) to Feature Report "
          f"0x{FEATURE_REPORT_ID:02X}...")
    ok = _write_layer(blob, layer_str, verbose=verbose, dry_run=False)
    if not ok:
        return 1
    print("Note: `bind write` bypasses the state file. Run `bind sync` "
          "(not yet implemented) or manually edit the state file to keep "
          "it consistent.")
    return 0


# ---------------------------------------------------------------------------
# bind set / reset
# ---------------------------------------------------------------------------

def op_set(key: str, output_name: str, *,
           state_path: Optional[Path] = None,
           use_state: bool = True,
           dry_run: bool = False,
           verbose: bool = False) -> int:
    """Remap a single slot to a new output, merging into the state file."""
    try:
        resolve_output(output_name)  # early validation
    except UnknownOutput as e:
        print(str(e))
        return 1
    try:
        layer, slot = slots_mod.resolve_slot(key)
    except slots_mod.UnknownSlot as e:
        print(str(e))
        return 1

    # Load (or skip) state.
    if use_state:
        st = _load_state_or_die(state_path)
        if st is None:
            return 1
    else:
        st = State()

    layer_key = slots_mod.canonicalize_key(key)
    if layer_key.startswith("fn+"):
        layer_key = layer_key[3:]
    st.upsert(layer, layer_key, output_name)

    try:
        blob = state_mod.compose_layer_blob(st, layer)
    except StateError as e:
        print(str(e))
        return 1

    page_off, usage_off = slot
    out = resolve_output(output_name)
    print(f"Slot {key}  layer={layer}  @0x{page_off:04X}/0x{usage_off:04X}")
    print(f"  after : page=0x{out.page:02X} usage=0x{out.usage:02X}   "
          f"({output_name})")
    if use_state:
        print(f"  state after this edit: {st.summary()}")

    ok = _write_layer(blob, layer, verbose=verbose, dry_run=dry_run)
    if not ok:
        return 1
    if use_state and not dry_run:
        _save_state_reporting(st, state_path)
    elif dry_run:
        print("[dry-run] State file NOT updated.")
    return 0


def op_reset(target: ResetTarget = "both", *,
             state_path: Optional[Path] = None,
             use_state: bool = True,
             dry_run: bool = False,
             verbose: bool = False) -> int:
    """Reset one or both layers to factory defaults, clearing state."""
    layers: Tuple[Layer, ...]
    if target == "both":
        layers = ("base", "fn")
    elif target == "base":
        layers = ("base",)
    elif target == "fn":
        layers = ("fn",)
    else:  # pragma: no cover - argparse validates
        print(f"Unknown reset target {target!r} (base|fn|both)")
        return 1

    st = None
    if use_state:
        st = _load_state_or_die(state_path)
        if st is None:
            return 1

    failures = 0
    for layer in layers:
        # A "reset" is composing the blob from an EMPTY state for that layer.
        empty = State()
        blob = state_mod.compose_layer_blob(empty, layer)
        ok = _write_layer(blob, layer, verbose=verbose, dry_run=dry_run)
        if not ok:
            failures += 1
            continue
        if st is not None:
            st.clear_layer(layer)

    if st is not None and not dry_run and failures == 0:
        _save_state_reporting(st, state_path)
    elif dry_run:
        print("[dry-run] State file NOT updated.")
    return 1 if failures else 0


# ---------------------------------------------------------------------------
# bind apply / import / export
# ---------------------------------------------------------------------------

def _parse_config_file(path: Path) -> State:
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except OSError as e:
        raise StateError(f"Cannot read config {path}: {e}") from e
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise StateError(f"Config {path} is not valid JSON: {e}") from e
    return state_mod.parse_state(data)


def op_apply(config_path: Path, *,
             state_path: Optional[Path] = None,
             use_state: bool = True,
             dry_run: bool = False,
             verbose: bool = False) -> int:
    """Merge ``config_path`` into the local state, and push both layers
    (only the ones touched)."""
    try:
        incoming = _parse_config_file(config_path)
    except StateError as e:
        print(str(e))
        return 1

    if use_state:
        current = _load_state_or_die(state_path)
        if current is None:
            return 1
    else:
        current = State()
    state_mod.merge_into(current, incoming)

    touched = state_mod.affected_layers(incoming)
    if not touched:
        print("Config has no bindings; nothing to apply.")
        return 0

    print(f"Applying config from {config_path}:")
    for layer in touched:
        entries = incoming.layer(layer)
        print(f"  {layer} layer: {len(entries)} binding(s)")
        for k, v in sorted(entries.items()):
            print(f"    {k!r:<10s} -> {v}")

    failures = 0
    for layer in touched:
        try:
            blob = state_mod.compose_layer_blob(current, layer)
        except StateError as e:
            print(str(e))
            failures += 1
            continue
        ok = _write_layer(blob, layer, verbose=verbose, dry_run=dry_run)
        if not ok:
            failures += 1

    if use_state and not dry_run and failures == 0:
        _save_state_reporting(current, state_path)
    elif dry_run:
        print("[dry-run] State file NOT updated.")
    return 1 if failures else 0


def op_import(config_path: Path, *,
              state_path: Optional[Path] = None,
              use_state: bool = True,
              dry_run: bool = False,
              verbose: bool = False) -> int:
    """Replace local state wholesale with ``config_path`` and push both layers.

    Any bindings not mentioned in the config are removed (layers reset to
    factory defaults before applying the config).
    """
    try:
        incoming = _parse_config_file(config_path)
    except StateError as e:
        print(str(e))
        return 1

    print(f"Importing (replacing local state) from {config_path}:")
    for layer in ("base", "fn"):
        entries = incoming.layer(layer)
        print(f"  {layer} layer: {len(entries)} binding(s)")
        for k, v in sorted(entries.items()):
            print(f"    {k!r:<10s} -> {v}")

    # Always push BOTH layers so the firmware is fully in sync with the
    # imported config (layers not mentioned get reset).
    failures = 0
    for layer in ("base", "fn"):
        try:
            blob = state_mod.compose_layer_blob(incoming, layer)
        except StateError as e:
            print(str(e))
            failures += 1
            continue
        ok = _write_layer(blob, layer, verbose=verbose, dry_run=dry_run)
        if not ok:
            failures += 1

    if use_state and not dry_run and failures == 0:
        _save_state_reporting(incoming, state_path)
    elif dry_run:
        print("[dry-run] State file NOT updated.")
    return 1 if failures else 0


def op_export(out_path: Optional[Path], *,
              state_path: Optional[Path] = None) -> int:
    """Print or save the current state as JSON."""
    st = _load_state_or_die(state_path)
    if st is None:
        return 1
    payload = json.dumps(st.to_dict(), indent=2, ensure_ascii=False) + "\n"
    if out_path is None:
        print(payload, end="")
    else:
        out_path.write_text(payload, encoding="utf-8")
        print(f"Wrote {len(st.base) + len(st.fn)} binding(s) to {out_path}")
    return 0


def op_state(*, state_path: Optional[Path] = None) -> int:
    """Human-readable view of the current state file."""
    p = state_path or state_mod.default_state_path()
    print(f"State file: {p}")
    if not p.exists():
        print("  (does not exist — no bindings recorded)")
        return 0
    st = _load_state_or_die(state_path)
    if st is None:
        return 1
    print(f"  {st.summary()}")
    for layer in ("base", "fn"):
        entries = st.layer(layer)  # type: ignore[arg-type]
        if not entries:
            continue
        print(f"  [{layer}]")
        for k, v in sorted(entries.items()):
            print(f"    {k!r:<10s} -> {v}")
    return 0


# ---------------------------------------------------------------------------
# bind list-* / discover
# ---------------------------------------------------------------------------

def op_list_keys() -> int:
    print("Each key is bindable on both the base layer ('key') and the "
          "Fn layer ('fn+key').")
    print()
    print(f"{'Key':<12s}  page offset  usage offset")
    print("-" * 42)
    for k in slots_mod.known_keys():
        po, uo = slots_mod.SLOT_OFFSETS[k]
        print(f"{k:<12s}  0x{po:04X}       0x{uo:04X}")
    if not slots_mod.SLOT_OFFSETS:
        print("(none yet — capture OEM bindings and add to SLOT_OFFSETS)")
    return 0


def op_list_outputs() -> int:
    page_label = {0x00: "kb   ", 0x02: "media"}
    print(f"{'Name':<18s}  page  usage")
    print("-" * 36)
    for name, page, usage in known_outputs():
        lbl = page_label.get(page, f"0x{page:02x}")
        print(f"{name:<18s}  {lbl}  0x{usage:02X}")
    return 0


def op_discover(key: str, capture: Path, *, verbose: bool = False) -> int:
    """Compare a user-captured ``*.setreport.bin`` against the matching
    factory-default template to derive the slot offsets for ``key``.
    """
    del verbose  # reserved for future use
    from .templates import factory_blob
    try:
        candidate = capture.read_bytes()
        validate_blob(candidate)
    except (OSError, BlobError) as e:
        print(f"Cannot read capture: {e}")
        return 1
    layer_byte = blob_layer(candidate)
    layer: Layer = "base" if layer_byte == 0x00 else "fn"
    template = factory_blob(layer)
    IGNORE = {2, 6, 7}
    diffs = [i for i in range(PAYLOAD_SIZE)
             if candidate[i] != template[i] and i not in IGNORE]
    if not diffs:
        print("Capture is identical to the factory-default template — "
              "nothing to derive.")
        return 1
    if len(diffs) == 1:
        usage_off = diffs[0]
        page_off = usage_off - 3
        if page_off < 0:
            print(f"Single diff at 0x{usage_off:04X} has no room for a "
                  f"page byte 3 bytes before.")
            return 1
        print(f"Note: only the usage byte differs (page stayed at default). "
              f"Inferring page offset 3 bytes earlier.")
    elif len(diffs) == 2:
        a, b = diffs
        if abs(b - a) != 3:
            print(f"Two diffs at 0x{a:04X} and 0x{b:04X} are not 3 bytes "
                  f"apart — unexpected slot layout.")
            return 1
        page_off, usage_off = (a, b) if b > a else (b, a)
    else:
        print(f"Capture differs at {len(diffs)} offsets (expected 1 or 2 "
              f"for a single-key remap on the {layer} layer): "
              f"{', '.join(f'0x{o:04X}' for o in diffs)}")
        print("Isolate to a single change before running `bind discover`.")
        return 1
    print(f"Derived slot for '{key}' on layer {layer}:")
    print(f"  page_offset  = 0x{page_off:04X}")
    print(f"  usage_offset = 0x{usage_off:04X}")
    print(f"  page byte    = 0x{candidate[page_off]:02X} "
          f"(was 0x{template[page_off]:02X})")
    print(f"  usage byte   = 0x{candidate[usage_off]:02X} "
          f"(was 0x{template[usage_off]:02X})")
    print()
    print("Add this pair to src/aula_keybind/slots.py SLOT_OFFSETS:")
    key_lit = key.strip().lower().replace(" ", "")
    if key_lit.startswith("fn+"):
        key_lit = key_lit[3:]
    print(f'    "{key_lit}": (0x{page_off:04X}, 0x{usage_off:04X}),')
    return 0


# ---------------------------------------------------------------------------
# scan
# ---------------------------------------------------------------------------

def op_scan() -> int:
    from .device import scan as scan_devices
    found = scan_devices()
    if not found:
        print("No AULA HID collections found. Is the keyboard plugged in?")
        return 1
    print(f"{'iface':<6} {'page':<8} {'usage':<8} product / path")
    print("-" * 70)
    for d in found:
        iface = d.get("interface_number", -1)
        page = d.get("usage_page", 0)
        usage = d.get("usage", 0)
        product = d.get("product_string") or "?"
        path = d.get("path")
        path_str = path.decode(errors="replace") if isinstance(path, bytes) else str(path)
        short = path_str if len(path_str) <= 40 else ("..." + path_str[-37:])
        print(f"{iface:<6} 0x{page:04x}   0x{usage:04x}   {product} | {short}")
    return 0
