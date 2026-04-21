# State file and batch binding

This document describes how `aula-keybind` keeps your remaps consistent
across multiple edits, and how to use `bind apply` / `bind import` /
`bind export` for batch workflows.

## Why a state file?

The AULA F87/F75 firmware exposes its keybind table as HID **Feature
Report 0x06**. Empirically (see [PROTOCOL.md](PROTOCOL.md)) the report
is **write-only**: every collection we've probed either stalls
`GET_REPORT` or returns a firmware dump that cannot be safely flashed
back. The OEM software only writes; it never reads live config.

That means a naive CLI can't "change one key without touching the
others" — any `SET_REPORT` sends 520 bytes, and if we seed those 520
bytes from a factory-default template, every other binding on that
layer is wiped.

`aula-keybind` solves this by keeping a **local mirror** of the
firmware's intended state as JSON at:

```
~/.aula-keybind/state.json
```

Every successful `bind set` / `bind apply` / `bind import` updates the
mirror. Every subsequent edit reads the mirror and composes a fresh
520-byte blob that includes every previous binding, not just the new
one. `bind reset` clears the mirror for the affected layer.

In practice this matches how the OEM GUI works: it keeps an in-memory
copy of the config and re-flashes the whole blob on every Apply.

## File layout

The state file is a plain JSON document:

```json
{
  "version": 1,
  "base": {
    "q": "a"
  },
  "fn": {
    ".": "f13",
    "'": "f14",
    "pgdn": "media_next"
  }
}
```

- `version` — `1` for now; future incompatible changes will bump this.
- `base` — remaps on the base layer. Keys are **canonical base-key
  names** (same as `bind list-keys`), values are the user-typed output
  (same as `bind list-outputs`, or a raw override like `kb:0x68`).
- `fn` — remaps on the Fn layer. Keys are again the base key names —
  the `fn+` prefix is implied by the outer `"fn"` block. For
  ergonomics, the parser also accepts `"fn+."` inside the `"fn"` block
  and strips the prefix for you on load.

Keys and outputs are validated at load time. Unknown names cause a hard
error, not a silent skip, so stale configs are caught early.

The same file format is what `bind apply` / `bind import` read, and
what `bind export` writes — export output is always importable.

## Command reference

### `bind set KEY OUTPUT`

Rebinds a single key, merging the change into the state file.

```sh
aula-keybind bind set "fn+." f13
aula-keybind bind set "fn+'" f14   # fn+. -> f13 is preserved
```

### `bind apply FILE` (merge)

Reads a JSON config file, merges its entries into the current state,
and pushes at most one blob per layer touched. Bindings already in the
state but not mentioned in the file are preserved.

```sh
aula-keybind bind apply my-bindings.json
```

### `bind import FILE` (exact replace)

Replaces the local state entirely with the file, then pushes both
layers. Layers not mentioned in the file are reset to factory defaults
on the keyboard and in the state file.

```sh
aula-keybind bind import my-bindings.json
```

Use this to restore a full snapshot or move configs between machines.

### `bind export [--out FILE]`

Prints the current state as JSON to stdout, or writes it to `FILE`.
Exports are always importable.

```sh
aula-keybind bind export --out backup-$(date +%F).json
```

### `bind state`

Human-readable summary of the state file (counts per layer, every
binding). Does not touch the keyboard.

### `bind reset [--layer base|fn|both]`

Flashes the factory-default blob(s) and clears the corresponding
entries in the state file. Defaults to both layers.

## Flags common to write-ish commands

Every command that mutates the state file accepts:

- `--state PATH` — use a different state file instead of the default.
  Useful for per-keyboard or per-profile setups.
- `--no-state` — bypass the state file entirely. The command behaves
  like v0.1 did: it seeds from the packaged factory template and the
  write therefore wipes every other binding on that layer. Reserved
  for expert use / debugging.
- `--dry-run` — print what would be sent, but do not write to the
  keyboard or update the state file.
- `--verbose` — show every HID collection probed during write.

## Caveats

- **Do not mix with the OEM software.** If you run the OEM app between
  `aula-keybind` invocations it will flash its own blob and your state
  file will no longer reflect reality. Pick one tool per session.
- **Multiple keyboards.** The state file is not device-scoped yet. If
  you have two AULA keyboards with different intended configs, use
  `--state` to point each invocation at its own file.
- **Factory templates are the floor.** The state file only stores the
  *deltas* from factory defaults. "Reverting" a key means deleting its
  entry from the state, not adding an explicit "default" marker.
- **Atomic writes.** State updates are written via a temp file +
  `os.replace`, so a crash mid-write can at worst leave a `.tmp` file
  behind; the real `state.json` is never partially written.
