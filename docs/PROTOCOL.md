# AULA keybind wire protocol

Reverse-engineered from USB captures of the OEM Windows app (Wireshark + USBPcap) on an AULA F87; confirmed on F75 (same firmware family).
`aula-keybind` implements exactly this protocol — RGB, per-key color, and audio-visualizer protocols live elsewhere (see `Aula-F87-Controller`) and are intentionally out of scope here.

## USB identifiers

| Mode                   | VID      | PID      |
|------------------------|----------|----------|
| Wired                  | `0x258A` | `0x010C` |
| 2.4 GHz dongle         | `0x258A` | `0x010D` |

Both variants respond to the same Feature Report described below.

## Transport — HID Feature Report 0x06

The keybind table for a single layer is pushed as **one** USB control
transfer:

| Field            | Value                                                 |
|------------------|-------------------------------------------------------|
| `bmRequestType`  | `0x21` (host -> device, class, recipient=interface)   |
| `bRequest`       | `0x09` (`SET_REPORT`)                                 |
| `wValue`         | `0x0306` (type = Feature, report id = 6)              |
| `wIndex`         | `1` (HID interface #1)                                |
| `wLength`        | `520`                                                 |

`hidapi`'s `send_feature_report` wraps this directly, so `aula-keybind` never builds the setup packet by hand.

**There are TWO blobs** — one for the base layer and one for the Fn layer. They share the same 520-byte layout and are selected by byte 2 of the header (see [Payload layout](#payload-layout-520-bytes) below).

### Read quirk

On most F87 / F75 firmwares, the collection that accepts the keybind `SET_REPORT` is **NOT readable** via `GET_REPORT(0x06)` — the same report id returns flash / status data from an unrelated endpoint. The CLI tolerates this: when it can't find a collection whose `GET` returns a valid keybind blob, it seeds its read-modify-write cycle from the
packaged factory-default template for the target layer (or from a file the user passes with `--base`). Other collections that expose `Report ID 0x06` for `GET` are deprioritised but still tried for `SET`, because empirically they are the same collection the OEM app pushes to.

## Payload layout (520 bytes)

```
offset 0x000 .. 0x007   header     06 03 LL 00 01 00 FF FF
offset 0x008 .. 0x207   slot data  128 four-byte slots (one per LED index)
offset 0x208 .. 0x209   trailer    5a a5
```

Header fields:

| Byte | Name        | Values observed             | Notes                          |
|------|-------------|-----------------------------|--------------------------------|
| 0    | report id   | `0x06`                      | Fixed.                         |
| 1    | const       | `0x03`                      | Fixed.                         |
| 2    | **layer**   | `0x00` (base), `0x01` (fn)  | Selects which layer the firmware applies. |
| 3    | const       | `0x00`                      | Fixed.                         |
| 4    | const       | `0x01`                      | Fixed.                         |
| 5    | const       | `0x00`                      | Fixed.                         |
| 6/7  | flags       | varies (`0x00..`, `0x02..`) | Not validated; copied verbatim from template. |

### Slots — one 4-byte entry per LED

Each bindable key is identified by its keyboard matrix index (its "LED index" in the BCF lighting map). Slot geometry:

```
slot_page_offset  (led) = 0x08 + 4 * led
slot_usage_offset (led) = 0x0B + 4 * led
```

So consecutive keys are 4 bytes apart; within a slot the page byte and usage id are 3 bytes apart.

| slot offset   | meaning                                                    |
|---------------|------------------------------------------------------------|
| `+0`          | AULA page byte. `0x00` = Keyboard/Keypad, `0x02` = Consumer. |
| `+1`, `+2`    | Modifier / reserved. Always `0x00` in Keyboard bindings.   |
| `+3`          | HID usage id on the page above (0..255).                   |

Base-layer and Fn-layer blobs use the IDENTICAL slot offsets — which layer is being written is determined solely by byte 2 of the header.

### Layer templates

`src/aula_keybind/templates/` ships two blobs reconstructed from user captures:

- `factory-base.bin` — base layer with every slot at its factory default.
- `factory-fn.bin`   — Fn layer with every slot unbound (`0x00`).

The CLI seeds its read-modify-write cycle from whichever template matches the layer of the key the user is rebinding.

### Excluded keys (F1–F12)

The OEM software refuses to rebind the F1..F12 row; the firmware appears to reserve it for device functions. `slots.LED_TO_KEY` omits these LEDs (12, 18, 24, 30, 36, 42, 48, 54, 60, 66, 72, 78) and the CLI rejects attempts to bind `f1`..`f12` as sources.

## Output encoding

Outputs are HID usages, **not** Windows VK codes.

| Output name  | AULA page | usage id       | HID page    |
|--------------|-----------|----------------|-------------|
| `f1`..`f12`  | `0x00`    | `0x3A`..`0x45` | Keyboard    |
| `f13`..`f24` | `0x00`    | `0x68`..`0x73` | Keyboard    |
| `a`..`z`     | `0x00`    | `0x04`..`0x1D` | Keyboard    |
| `media_play` | `0x02`    | `0xCD`         | Consumer    |
| `media_next` | `0x02`    | `0xB5`         | Consumer    |
| Reset/unbind | `0x00`    | `0x00`         | —           |

Although F1–F12 cannot be rebound as *source* keys, they ARE valid *output* usages — you can bind `fn+.` to produce F13 output, for example.

AULA page -> HID Usage Page mapping:

```
AULA page 0x00  ->  HID Usage Page 0x07 (Keyboard/Keypad)
AULA page 0x02  ->  HID Usage Page 0x0C (Consumer)
```

Because only one byte carries the usage id, consumer usages with ids above `0xFF` (Calculator `0x192`, Browser `0x196`, Mail `0x18A`) cannot be represented in v1. `aula-keybind bind list-outputs` reports only the
outputs that fit.

## References

- HID Usage Tables 1.12, §10 (Keyboard) and §15 (Consumer).
- `Aula-F87-Controller/` — the lighting/effect/per-key protocols that   this repo deliberately leaves out.
