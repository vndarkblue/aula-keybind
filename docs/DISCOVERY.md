# Slot discovery runbook

> **Status (April 2026)**: the slot table shipped in `slots.py` has been
> verified against 9 real OEM captures on the AULA F87 and fits the formula
> `usage_off = 0x0B + 4 * led_index` exactly, with zero residual. You only
> need this runbook if you're porting to a different AULA model or want to
> reconfirm from scratch.

The keybind blob the firmware stores is a flat 520-byte table of slots,
one 4-byte slot per bindable key. Within a slot the page byte sits at
offset 0 and the HID usage id at offset 3; consecutive slots are 4 bytes
apart. The **base layer** (no Fn held) and the **Fn layer** use the
IDENTICAL slot offsets — they differ only in byte 2 of the 520-byte
header (`0x00` = base, `0x01` = fn).

Overall workflow:

1. Capture ~8–10 USB traffic samples with the OEM app, one key per
   capture, **resetting between each one** (see the warning below).
2. Extract the 520-byte payload from each capture.
3. Feed the labelled extracts to `infer_slots.py`, which fits a single
   linear stride across all samples and extrapolates offsets for every
   key in `slots.LED_TO_KEY`.
4. Verify a few non-sampled keys. If they match, paste the result into
   `slots.py`.

All capture tools live in `src/aula_keybind/capture/` and can be invoked
via `python -m aula_keybind.capture.<name>`.

## Prerequisites

- Wireshark with the USBPcap driver (Windows). See the capture README in
  the `Aula-F87-Controller` reference repo for installation + interface
  selection hints.
- `tshark` on `PATH`, or `TSHARK=<path>` env var pointing at it.
- The OEM keybind software running on the same machine so you can
  produce "bind key X" clicks and capture the SET_REPORT.

> **F1–F12 are off-limits.** The OEM software refuses to rebind the
> function row; the firmware reserves it for device functions. The keys
> are omitted from `slots.py`'s `LED_TO_KEY` and cannot be targeted via
> the CLI.

## 1. Choose the sample set

You need at least two samples covering two distinct LED indices. More is
better (the fit is over-determined and catches mistakes). A suggested
set spanning the full keyboard:

| #  | Key      | LED | Layer | Rationale                   |
|----|----------|-----|-------|-----------------------------|
| 1  | Esc      | 0   | base  | Top-left edge               |
| 2  | \`       | 1   | base  | Number row, left edge       |
| 3  | Tab      | 2   | base  | QWERTY row, left edge       |
| 4  | A        | 9   | base  | Home row                    |
| 5  | G        | 33  | base  | Dead centre of alpha block  |
| 6  | Space    | 35  | base  | Bottom row                  |
| 7  | 0        | 61  | base  | Number row, right of centre |
| 8  | Right    | 101 | base  | Arrow, far right edge       |
| 9  | Fn+Esc   | 0   | fn    | Fn-layer anchor             |

Use any unique output per key (e.g. bind everything to `A`) so each
capture isolates a single-byte change from the factory default.

## 2. Capture protocol

> **Critical: reset the keybinds between every capture.** The OEM app
> pushes the entire current state on every *Apply* click, so if you bind
> key A then key B without resetting, the second capture contains BOTH
> changes. `infer_slots.py` expects each capture to differ from the
> factory template in exactly 1 or 2 bytes.

For each key in the table above:

1. In the OEM app, click **Factory Reset** (or use
   `aula-keybind bind reset` once you trust the table) so only one
   binding will differ from default.
2. Open Wireshark, start capturing on the keyboard's USBPcap interface.
3. Select the key in the OEM app, bind it to the target output, click
   **Apply**.
4. Stop capture. Save as e.g. `base-esc.pcapng`, `fn-esc.pcapng`, …

Put them all in one folder, e.g. `captures/keybind-samples/`.

## 3. Extract SET_REPORT payloads

```
python -m aula_keybind.capture.extract captures/keybind-samples/
```

This drops a `<stem>.setreport.bin` (and a `.hex` dump) next to each
`.pcapng`. Only the `.bin` files are consumed by the next step.

## 4. Write the manifest

Create `captures/keybind-samples/manifest.json`:

```json
{
  "samples": [
    {"key": "esc",   "layer": "base", "file": "base-esc.setreport.bin"},
    {"key": "`",     "layer": "base", "file": "base-grave.setreport.bin"},
    {"key": "tab",   "layer": "base", "file": "base-tab.setreport.bin"},
    {"key": "a",     "layer": "base", "file": "base-a.setreport.bin"},
    {"key": "g",     "layer": "base", "file": "base-g.setreport.bin"},
    {"key": "0",     "layer": "base", "file": "base-0.setreport.bin"},
    {"key": "right", "layer": "base", "file": "base-right.setreport.bin"},
    {"key": "space", "layer": "base", "file": "base-space.setreport.bin"},
    {"key": "esc",   "layer": "fn",   "file": "fn-esc.setreport.bin"}
  ]
}
```

`key` values are the canonical names from
`aula_keybind.slots.LED_TO_KEY`. `file` can be relative to the manifest
or absolute.

## 5. Run inference

```
python -m aula_keybind.capture.infer_slots captures/keybind-samples/manifest.json
```

If all samples fit a single linear stride, the script prints a complete
`SLOT_OFFSETS` Python literal and exits 0. Paste it into
`src/aula_keybind/slots.py` (replacing `_build_offsets()` with the
literal if you want a static table, or leave the formula-driven builder
in place and just trust that `LED_TO_KEY` is complete).

If the script reports non-integer stride or residuals > 0.5, the
firmware layout isn't what we expect. Double-check the captures are
isolated (reset between each) and re-run.

## 6. Spot-check on hardware

Pick two or three keys that were NOT in the sample set (e.g. `q`,
`fn+d`, `fn+pgdn`) and try:

```
aula-keybind bind set q a --dry-run --verbose
aula-keybind bind set q a --verbose
```

Verify on keyboard-test.space that the key now produces the new output.
If a spot-checked key works, the inferred table is correct.

## Single-key fallback

If you only need ONE extra key and don't want to go through the full
workflow, the CLI has a one-shot helper:

```
python -m aula_keybind.capture.extract path/to/single-capture.pcapng
aula-keybind bind discover fn+pgdn --capture path/to/single-capture.setreport.bin
```

This prints just the two offsets for that key, which you can append to
`SLOT_OFFSETS` by hand.
