"""Reconstruct factory-default templates for both layers from user captures.

The OEM app always sends the entire 520-byte blob on Apply, even if only
one slot was touched. We leverage two captures where exactly one slot has
been rebound, and roll that single slot back to its default. The rest of
the blob IS the factory default for that layer.

Inputs (hardcoded relative to the repo root):

    wireshark records/02-~-to-a.setreport.bin   (base layer; ` was remapped to a)
    wireshark records/11-fn-esc-to-a.setreport.bin  (fn layer; fn+esc was remapped to a)

Outputs:
    src/aula_keybind/templates/factory-base.bin
    src/aula_keybind/templates/factory-fn.bin
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAPTURES = ROOT.parent / "wireshark records"
OUT_DIR = ROOT / "src" / "aula_keybind" / "templates"

# HID keyboard default usage ids for the keys we'll revert.
DEFAULT_BACKTICK_USAGE = 0x35  # `
DEFAULT_BACKTICK_PAGE_OFF = 0x0C
DEFAULT_BACKTICK_USAGE_OFF = 0x0F

DEFAULT_ESC_USAGE = 0x29       # Esc — base-layer default
DEFAULT_ESC_PAGE_OFF = 0x08
DEFAULT_ESC_USAGE_OFF = 0x0B


def _revert(blob: bytes, page_off: int, usage_off: int,
            new_page: int, new_usage: int) -> bytes:
    buf = bytearray(blob)
    buf[page_off] = new_page
    buf[usage_off] = new_usage
    return bytes(buf)


def main() -> None:
    base_src = CAPTURES / "02-~-to-a.setreport.bin"
    fn_src = CAPTURES / "11-fn-esc-to-a.setreport.bin"
    for p in (base_src, fn_src):
        if not p.exists():
            raise SystemExit(f"missing capture: {p}")

    # Base layer: revert `'s slot (LED 1) back to the keyboard default.
    base_raw = base_src.read_bytes()
    assert len(base_raw) == 520, f"unexpected length {len(base_raw)}"
    assert base_raw[2] == 0x00, (
        f"expected base-layer marker 0x00 at byte 2, got 0x{base_raw[2]:02x}")
    base = _revert(base_raw,
                   DEFAULT_BACKTICK_PAGE_OFF,
                   DEFAULT_BACKTICK_USAGE_OFF,
                   0x00, DEFAULT_BACKTICK_USAGE)

    # Fn layer: revert esc's slot (LED 0) back to unbound (0x00).
    # Observed in 13-fn-space-to-a / 15-fn-right-to-a where fn+esc is default:
    # byte at 0x0B is 0x00, byte at 0x08 is 0x00.
    fn_raw = fn_src.read_bytes()
    assert len(fn_raw) == 520, f"unexpected length {len(fn_raw)}"
    assert fn_raw[2] == 0x01, (
        f"expected fn-layer marker 0x01 at byte 2, got 0x{fn_raw[2]:02x}")
    fn = _revert(fn_raw,
                 DEFAULT_ESC_PAGE_OFF,
                 DEFAULT_ESC_USAGE_OFF,
                 0x00, 0x00)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "factory-base.bin").write_bytes(base)
    (OUT_DIR / "factory-fn.bin").write_bytes(fn)

    print(f"Wrote {OUT_DIR / 'factory-base.bin'} ({len(base)} B)")
    print(f"Wrote {OUT_DIR / 'factory-fn.bin'} ({len(fn)} B)")
    print(f"  base head={base[:8].hex()} tail={base[-2:].hex()}")
    print(f"  fn   head={fn[:8].hex()} tail={fn[-2:].hex()}")


if __name__ == "__main__":
    main()
