# aula-keybind

CLI tool to remap keys on AULA F87 keyboards over USB HID, including the Fn-layer and F13–F24 function keys that the official OEM app does not expose.

Key remaps are stored in the keyboard's flash, so you don't need a background app running. Supports single-key outputs (A–Z, 0–9, F1–F24, symbols, navigation, whitespace) and  media keys (play/pause, next, prev, volume, mute, calculator, browser, mail).

## Status

> [!WARNING]
> **Linux support is untested on real hardware.** The code compiles and the full pytest suite runs on Linux in CI (hardware-free), and PyInstaller builds a Linux binary on every release, but no maintainer has actually flashed a binding to an AULA keyboard from Linux yet. The Linux transport path is a straight port of the Windows one via `hidapi`, so in principle it should work — but please treat the first few tries as an experiment, keep a Windows machine handy to `bind reset` if something goes sideways, and open an issue with a USB capture if it doesn't.
>
> **Tested platform:** Windows 10/11 with an AULA F87 (wired, VID/PID `258A:010C`).
> **Unverified:** Linux, AULA F75, the 2.4 GHz wireless dongle (`258A:010D`).

## Install

### From binary release

Download the latest `aula-keybind-windows.exe` or `aula-keybind-linux` from the [Releases page](https://github.com/vndarkblue/aula-keybind/releases) and place it on your `PATH`.

### From source

```sh
git clone https://github.com/vndarkblue/aula-keybind.git
cd aula-keybind
pip install .
```

On Linux you also need `libhidapi-hidraw0` and a udev rule so non-root users can talk to the keyboard:

```sh
sudo apt install libhidapi-hidraw0
sudo aula-keybind install-udev
```

See [docs/LINUX.md](docs/LINUX.md) for details. **Heads-up: Linux has not been validated on real hardware yet** — see the [Status](#status) note above.

## Quick start

```sh
# Bind Fn + . to F13:
aula-keybind bind set "fn+." f13

# Bind Fn + ' to F14 — the previous Fn+. -> F13 binding is preserved:
aula-keybind bind set "fn+'" f14

# Bind A (base layer) to F24:
aula-keybind bind set a f24

# Bind Fn + Space to Media Play/Pause:
aula-keybind bind set "fn+space" media_play

# See every key the CLI can remap:
aula-keybind bind list-keys

# See every output name the CLI accepts:
aula-keybind bind list-outputs

# Factory-reset every bind on both layers:
aula-keybind bind reset
```

All `bind` commands default to writing to the keyboard. Pass `--dry-run` to preview the change without touching the hardware.

### Applying many bindings at once

Put them in a JSON file and run `bind apply`:

```json
{
  "base": { "q": "a" },
  "fn":   { ".": "f13", "'": "f14", "pgdn": "media_next" }
}
```

```sh
aula-keybind bind apply my-config.json
```

`bind apply` sends at most one blob per layer touched, so all bindings land in the keyboard at the same time. It *merges* the config into existing bindings; use `bind import my-config.json` if you want an exact snapshot (bindings not mentioned in the file are wiped).

### The local state file

The AULA firmware does not let us read back the live keybind table, so the CLI maintains a JSON mirror of "what you've told the keyboard to bind" at `~/.aula-keybind/state.json`. Every `bind set` / `bind apply` / `bind import` updates it; every subsequent edit reads it back and composes a fresh 520-byte blob that preserves your earlier bindings.

```sh
aula-keybind bind state                  # show current bindings
aula-keybind bind export                 # print state as JSON
aula-keybind bind export --out backup.json
aula-keybind bind import my-config.json  # replace state + push
aula-keybind bind reset --layer fn       # clear fn bindings only
```

Use `--no-state` on any write-ish command to bypass the state file (expert: the write then wipes every other binding in that layer). See [docs/STATE.md](docs/STATE.md) for the full model.

## How it works

The keybind table is stored on the keyboard as two 520-byte buffers (one per layer), each pushed over a USB HID **Feature Report 0x06** (`SET_REPORT`) on HID interface #1. Each bindable key occupies a fixed slot within the buffer; within its slot, two bytes hold the output as `HID Usage Page + Usage ID`. Because the keyboard is write-only for this report, setting a new bind is a state-modify-write: we compose the 520-byte blob from the local state file (seeded by packaged factory defaults) and flash the whole thing.

See [docs/PROTOCOL.md](docs/PROTOCOL.md) for the wire-level protocol details and [docs/DISCOVERY.md](docs/DISCOVERY.md) for how slot offsets were reverse- engineered from USB captures.

## Adding support for more keys

`aula-keybind bind list-keys` shows which slots the built-in table knows. If your key is missing, capture an OEM binding change of it and run:

```sh
aula-keybind bind discover <key-name> --capture path/to/capture.setreport.bin
```

…which prints the offsets to add. See [docs/DISCOVERY.md](docs/DISCOVERY.md).

## License

MIT — see [LICENSE](LICENSE).
