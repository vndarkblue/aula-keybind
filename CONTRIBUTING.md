# Contributing to aula-keybind

Thanks for helping! This project is small enough that there's no formal process — a focused PR with tests is welcome.

## Setting up a dev environment

```sh
git clone https://github.com/vndarkblue/aula-keybind
cd aula-keybind
python -m venv .venv
# Windows:
.venv\Scripts\Activate.ps1
# Linux:
source .venv/bin/activate

pip install -e ".[dev]"
```

On Linux you additionally need `libhidapi-hidraw0` (and `libhidapi-libusb0` for some distros):

```sh
sudo apt install libhidapi-hidraw0 libhidapi-libusb0
sudo aula-keybind install-udev    # grants non-root access to the HID dev
```

### Important: do NOT install the `hid` PyPI package

The project depends on `hidapi` (cython-hidapi). The similarly named `hid` package on PyPI is a different project (pyhidapi) that shadows the import and breaks every HID call on Windows. If you hit an `ImportError` like `Unable to load any of the following libraries: hidapi.dll`, uninstall the conflicting package:

```sh
pip uninstall -y hid
```

## Running the tests

```sh
pytest
```

The suite is 100% hardware-free — no keyboard needed. There's no `pytest-cov` requirement but `pytest-cov` is in `[dev]` if you want coverage:

```sh
pytest --cov=aula_keybind --cov-report=term-missing
```

## Smoke-testing the CLI without hardware

Every write-ish command accepts `--dry-run`, which exercises the full pipeline up to (but not including) the USB write:

```sh
aula-keybind bind set "fn+." f13 --dry-run --verbose
aula-keybind bind apply examples/config.json --dry-run
```

## Project layout (what lives where)

- `src/aula_keybind/protocol.py` — wire protocol, pure Python, zero I/O.
  This is the module to port to TypeScript for WebHID.
- `src/aula_keybind/slots.py`, `outputs.py` — lookup tables.
- `src/aula_keybind/state.py` — local state file model.
- `src/aula_keybind/templates/` — packaged factory-default blobs.
- `src/aula_keybind/device.py` — HID I/O (depends on `hidapi`).
- `src/aula_keybind/commands.py` — CLI-flavored service layer (prints +
  exit codes). See the module docstring: a future refactor will split
  off a structured-result core for GUI embedding.
- `src/aula_keybind/cli.py` — thin argparse layer.
- `src/aula_keybind/capture/` — dev tools for reverse-engineering new
  slot offsets. Not used at runtime; see `docs/DISCOVERY.md`.
- `tests/` — 87 hardware-free tests.
- `tools/gen_factory_templates.py` — reproduces the packaged factory
  templates from a user's single-key captures.
- `docs/` — protocol / state / discovery / Linux runbooks.

## Adding support for a new key

Short version: capture, diff, derive offsets, add to `SLOT_OFFSETS`.
The long runbook is [`docs/DISCOVERY.md`](docs/DISCOVERY.md). The `aula-keybind bind discover <key> --capture <file>` helper does the math once you have a clean single-key remap capture.

## Commit / PR conventions

- Keep commits focused — one logical change per commit if reasonable.
- Include tests when you touch `protocol`, `state`, `slots`, `outputs`, or `commands`.
- Update `CHANGELOG.md` under `[Unreleased]` for user-visible changes.
- Docstrings and comments should explain *why*, not narrate *what*.
- Use ASCII in code / docs unless a particular symbol is meaningful.

## Reporting protocol discrepancies

If `aula-keybind` can't write to your keyboard, or a binding lands on the wrong key, the most useful thing is a USB capture of the OEM software performing the same operation. See `docs/DISCOVERY.md` for exact Wireshark / USBPcap / usbmon recipes. Attach the capture (or the extracted `*.setreport.bin`) to the issue.
