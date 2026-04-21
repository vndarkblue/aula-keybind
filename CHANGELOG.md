# Changelog

All notable changes to `aula-keybind` are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] — 2026-04-19

### Added
- Local **state file** at `~/.aula-keybind/state.json` that mirrors the keybind table the user has told the keyboard to flash. `bind set` now *accumulates* — binding a new key no longer wipes the others on the same layer.
- New subcommands:
  - `bind apply FILE` — merge a JSON config into the state and push.
  - `bind import FILE` — replace the state with a config (layers not mentioned are reset to factory defaults).
  - `bind export [--out FILE]` — dump the state as JSON.
  - `bind state` — human-readable view of the current bindings.
- `--state PATH` and `--no-state` flags on every write-ish command.
- Atomic state writes (temp file + `os.replace`).
- New module `aula_keybind.state` exposed via the package-level public API (`from aula_keybind import State, load_state, compose_layer_blob`).
- [`docs/STATE.md`](docs/STATE.md) describing the model and workflow.
- Public embedding API: key protocol/state/slot symbols re-exported from `aula_keybind.__init__`.
- `py.typed` marker so downstream type-checkers trust the annotations.

### Changed
- `bind set` no longer takes `--base`; the state file is now the seed. Use `--no-state` for the old "seed from factory template" behaviour.
- `bind reset` clears the corresponding entries from the state file on success; supports `--layer base|fn|both` (default `both`).
- Version is now single-sourced from package metadata via `importlib.metadata`.
- Bumped `__version__` -> `0.2.0`.

## 0.1.0 — 2026-04 (pre-public, never tagged)

Development milestone bundled into the initial public commit alongside v0.2.0. Kept here as historical context; there is no `v0.1.0` tag or release.

### Added
- Initial CLI: `scan`, `bind set`, `bind reset`, `bind read`, `bind write`, `bind list-keys`, `bind list-outputs`, `bind discover`, `install-udev`.
- HID Feature Report 0x06 `SET_REPORT` transport on interface #1 with collection-probe fallback (AULA firmware varies on which collection accepts writes).
- Two-blob protocol model (base layer + Fn layer, selected by byte 2 of the 520-byte blob).
- Packaged factory-default templates (`factory-base.bin`, `factory-fn.bin`) reconstructed from user captures. Slot table for 87-key TKL matrix; F1..F12 intentionally excluded per the OEM restriction.
- `capture/` subpackage with `extract`, `diff`, `infer_slots` tooling for reverse-engineering new slot offsets.
- Linux `install-udev` helper.
- CI matrix (Windows + Linux × Py 3.10/3.11/3.12) and release workflow (PyInstaller single-file binaries).

[Unreleased]: https://github.com/vndarkblue/aula-keybind/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/vndarkblue/aula-keybind/releases/tag/v0.2.0
