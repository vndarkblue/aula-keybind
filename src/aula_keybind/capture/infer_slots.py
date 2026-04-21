"""Infer a full ``SLOT_OFFSETS`` table from a handful of captured samples.

The AULA firmware lays out one fixed 4-byte slot per bindable keyboard
matrix index. Within a slot: page byte at ``0x08 + 4*led_index``, usage
id at ``0x0B + 4*led_index``. We **hypothesize** this is strictly linear
and verify the fit against the samples the user captured; if all samples
match with integer residuals we extrapolate offsets for every key in
:data:`aula_keybind.slots.LED_TO_KEY` and emit a ready-to-paste
``SLOT_OFFSETS`` dict.

Because the base layer and Fn layer use IDENTICAL slot offsets on this
firmware (they differ only in byte 2 of the blob, the layer selector),
samples from either layer can be mixed freely when inferring the stride.

Input manifest (JSON), one entry per captured key/layer pair::

    {
      "samples": [
        {"key": "a",   "layer": "base", "file": "04-a-to-1.setreport.bin"},
        {"key": "esc", "layer": "base", "file": "01-esc-to-a.setreport.bin"},
        {"key": "a",   "layer": "fn",   "file": "12-fn-a-to-0.setreport.bin"},
        ...
      ]
    }

Usage::

    python -m aula_keybind.capture.infer_slots <manifest.json>

The captured files must be the output of
``aula_keybind.capture.extract`` — raw 520-byte payloads that each differ
from the matching factory-default template in EXACTLY 1 or 2 bytes.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..protocol import PAYLOAD_SIZE, BlobError, blob_layer, validate_blob
from ..slots import KEY_TO_LED, LED_TO_KEY
from ..templates import Layer, factory_blob

# Bytes we ignore when diffing a capture against its factory template:
# byte 2 is the layer selector, bytes 6/7 are firmware flag/version bytes.
_IGNORE = {2, 6, 7}


@dataclass
class Sample:
    key: str
    layer: Layer
    file: Path
    led_index: int
    page_off: int
    usage_off: int


# ---------------------------------------------------------------------------
# Extraction — per-sample offset derivation.
# ---------------------------------------------------------------------------

def _extract_offsets(capture_path: Path, template: bytes
                     ) -> Tuple[int, int]:
    try:
        data = capture_path.read_bytes()
        validate_blob(data)
    except (OSError, BlobError) as e:
        raise ValueError(f"Invalid capture {capture_path}: {e}") from e
    diffs = [i for i in range(PAYLOAD_SIZE)
             if data[i] != template[i] and i not in _IGNORE]
    if len(diffs) == 2:
        a, b = diffs
        if abs(b - a) != 3:
            raise ValueError(
                f"{capture_path.name}: diff offsets {a:#x}, {b:#x} are not "
                f"3 bytes apart — unexpected slot layout."
            )
        return (a, b) if b > a else (b, a)
    if len(diffs) == 1:
        # Only the usage byte changed (new output shares the keyboard page
        # with the factory default, so the page byte stayed the same).
        usage_off = diffs[0]
        page_off = usage_off - 3
        if page_off < 0:
            raise ValueError(
                f"{capture_path.name}: single diff at {usage_off:#x} has no "
                f"room for a page byte 3 bytes before — unexpected.")
        return page_off, usage_off
    raise ValueError(
        f"{capture_path.name}: expected 1 or 2 differing bytes vs the "
        f"factory-default template (for a single-key remap), got "
        f"{len(diffs)}: {[hex(o) for o in diffs]}. Make sure the capture "
        f"isolates ONE key remap."
    )


def load_samples(manifest_path: Path) -> List[Sample]:
    # ``utf-8-sig`` transparently handles both plain UTF-8 and UTF-8 with a
    # BOM (PowerShell's default for ``Out-File utf8``).
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    base_dir = manifest_path.parent
    templates: Dict[Layer, bytes] = {
        "base": factory_blob("base"),
        "fn": factory_blob("fn"),
    }
    samples: List[Sample] = []
    for entry in manifest.get("samples", []):
        key = entry["key"].strip().lower()
        layer_str = entry["layer"].strip().lower()
        if layer_str not in ("base", "fn"):
            raise ValueError(
                f"layer must be 'base' or 'fn' (got {layer_str!r})")
        layer: Layer = layer_str  # type: ignore[assignment]
        raw_file = entry["file"]
        file_path_obj = Path(raw_file)
        if not file_path_obj.is_absolute():
            file_path_obj = base_dir / file_path_obj
        file_path = file_path_obj.resolve()
        if not file_path.exists():
            raise FileNotFoundError(f"Sample file missing: {file_path}")
        # Cross-check the capture's layer byte against the manifest.
        cap_layer = blob_layer(file_path.read_bytes())
        want = 0x00 if layer == "base" else 0x01
        if cap_layer != want:
            raise ValueError(
                f"{file_path.name}: manifest says layer={layer} but the "
                f"capture's header byte 2 = 0x{cap_layer:02X}. "
                f"(base=0x00, fn=0x01)")
        led = KEY_TO_LED.get(key)
        if led is None:
            raise ValueError(
                f"Unknown key name '{key}' — no LED index in layout table. "
                f"Known keys: {', '.join(sorted(KEY_TO_LED))}")
        page_off, usage_off = _extract_offsets(file_path, templates[layer])
        samples.append(Sample(
            key=key, layer=layer, file=file_path,
            led_index=led, page_off=page_off, usage_off=usage_off,
        ))
    return samples


# ---------------------------------------------------------------------------
# Linear stride fit: usage_off = stride * led_index + intercept.
# Both layers share the same offsets on this firmware, so we fit once
# across all samples.
# ---------------------------------------------------------------------------

@dataclass
class Fit:
    samples: int
    stride: float
    intercept: float
    max_residual: float
    exact: bool


def _fit(samples: List[Sample]) -> Optional[Fit]:
    if len(samples) < 2:
        return None
    xs = [s.led_index for s in samples]
    ys = [s.usage_off for s in samples]
    distinct_x = len(set(xs))
    if distinct_x < 2:
        return None
    n = len(xs)
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den = sum((x - mean_x) ** 2 for x in xs)
    if den == 0:
        return None
    stride = num / den
    intercept = mean_y - stride * mean_x
    residuals = [abs(stride * x + intercept - y) for x, y in zip(xs, ys)]
    max_r = max(residuals)
    exact = (all(r < 0.5 for r in residuals)
             and abs(stride - round(stride)) < 1e-6
             and abs(intercept - round(intercept)) < 1e-6)
    return Fit(
        samples=n,
        stride=stride,
        intercept=intercept,
        max_residual=max_r,
        exact=exact,
    )


def extrapolate(fit: Fit) -> Dict[str, Tuple[int, int]]:
    out: Dict[str, Tuple[int, int]] = {}
    stride = int(round(fit.stride))
    intercept = int(round(fit.intercept))
    for led, key in LED_TO_KEY.items():
        usage_off = stride * led + intercept
        page_off = usage_off - 3
        if not (0 <= page_off < PAYLOAD_SIZE and 0 <= usage_off < PAYLOAD_SIZE):
            continue
        out[key] = (page_off, usage_off)
    return out


# ---------------------------------------------------------------------------
# Main flow.
# ---------------------------------------------------------------------------

def _emit_python(slots: Dict[str, Tuple[int, int]]) -> str:
    lines = ["SLOT_OFFSETS: Dict[str, SlotOffsets] = {"]
    for key in sorted(slots.keys()):
        po, uo = slots[key]
        lines.append(f'    "{key}": (0x{po:04X}, 0x{uo:04X}),')
    lines.append("}")
    return "\n".join(lines)


def run(manifest_path: Path, *, out_path: Optional[Path] = None) -> int:
    try:
        samples = load_samples(manifest_path)
    except (ValueError, FileNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 1
    if not samples:
        print("No samples in manifest.", file=sys.stderr)
        return 1

    print(f"Loaded {len(samples)} sample(s) from {manifest_path}")
    print()
    print(f"{'layer':<6} {'key':<10} {'led':<4} {'page_off':<10} {'usage_off'}")
    print("-" * 44)
    for s in sorted(samples, key=lambda s: (s.layer, s.led_index)):
        print(f"{s.layer:<6} {s.key:<10} {s.led_index:<4} "
              f"0x{s.page_off:04X}     0x{s.usage_off:04X}")

    fit = _fit(samples)
    if fit is None:
        print()
        print(f"Need at least 2 samples covering 2 distinct LED indices "
              f"(have {len(samples)}). Capture more keys and try again.")
        return 1

    print()
    print(f"Combined fit from {fit.samples} samples (both layers share "
          f"offsets on this firmware):")
    print(f"  usage_off = {fit.stride:.6g} * led_index + {fit.intercept:.6g}")
    print(f"  max residual: {fit.max_residual:.3g}  exact: {fit.exact}")
    if not fit.exact:
        print()
        print("Fit is non-integer or has residuals > 0.5 — capture more "
              "samples before trusting the extrapolation.")
        return 2

    extrapolated = extrapolate(fit)
    for s in samples:
        got = extrapolated.get(s.key)
        if got != (s.page_off, s.usage_off):
            print(f"  ! {s.key} verification failed: fit says {got}, "
                  f"sample says ({s.page_off:#x}, {s.usage_off:#x})")
            return 2

    print()
    print("All samples verified — extrapolated table below is safe to paste "
          "into src/aula_keybind/slots.py. (Same table serves both layers.)")
    print()
    body = _emit_python(extrapolated)
    print(body)

    if out_path is not None:
        out_path.write_text(body + "\n", encoding="utf-8")
        print()
        print(f"Wrote {out_path}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="aula-keybind.capture.infer_slots",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("manifest", type=Path,
                    help="JSON manifest describing captured samples.")
    ap.add_argument("--out", type=Path, default=None,
                    help="Write the generated SLOT_OFFSETS Python literal "
                         "to this file as well as stdout.")
    args = ap.parse_args(argv)
    return run(args.manifest, out_path=args.out)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
