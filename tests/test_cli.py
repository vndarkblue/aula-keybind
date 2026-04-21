"""End-to-end CLI smoke tests that do NOT touch hardware.

We call ``aula_keybind.cli.main`` directly rather than spawning a
subprocess — that way the test runs on any platform (including CI images
without ``hidapi.dll``) as long as we only exercise paths that don't
open a device.
"""

from __future__ import annotations

import json

import pytest

from aula_keybind.cli import main


def run(argv, capsys):
    rc = main(argv)
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.fixture()
def state_path(tmp_path):
    """Per-test state file so tests never touch the real ~/.aula-keybind/."""
    return tmp_path / "state.json"


def test_no_command_prints_help(capsys):
    rc, out, _ = run([], capsys)
    assert rc == 1
    assert "aula-keybind" in out


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    from aula_keybind import __version__
    assert __version__ in out


def test_bind_list_keys_contains_expected(capsys):
    rc, out, _ = run(["bind", "list-keys"], capsys)
    assert rc == 0
    assert "esc" in out
    assert "a" in out
    assert "space" in out
    assert "right" in out
    assert "0x00F0" in out and "0x00F3" in out


def test_bind_list_keys_excludes_f_row(capsys):
    rc, out, _ = run(["bind", "list-keys"], capsys)
    assert rc == 0
    lines = out.splitlines()
    leftmost = [ln.split()[0] if ln.split() else "" for ln in lines]
    for banned in (f"f{i}" for i in range(1, 13)):
        assert banned not in leftmost, f"{banned} should not appear as a key"


def test_bind_list_outputs(capsys):
    rc, out, _ = run(["bind", "list-outputs"], capsys)
    assert rc == 0
    for needle in ("f13", "media_play", "space"):
        assert needle in out


# ---------------------------------------------------------------------------
# bind set  (now uses state; --dry-run does NOT write state)
# ---------------------------------------------------------------------------

def test_bind_set_dry_run_base_layer(capsys, state_path):
    rc, out, _ = run(
        ["bind", "set", "a", "1", "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 0, f"unexpected rc; out={out}"
    assert "[dry-run]" in out
    assert "layer=base" in out
    assert "0x002C/0x002F" in out
    assert not state_path.exists(), "dry-run must not create a state file"


def test_bind_set_dry_run_fn_layer(capsys, state_path):
    rc, out, _ = run(
        ["bind", "set", "fn+.", "f13", "--state", str(state_path),
         "--dry-run"],
        capsys,
    )
    assert rc == 0, f"unexpected rc; out={out}"
    assert "[dry-run]" in out
    assert "layer=fn" in out
    assert "0x00F0/0x00F3" in out
    assert "(f13)" in out


def test_bind_set_rejects_unknown_output(capsys, state_path):
    rc, out, _ = run(
        ["bind", "set", "fn+.", "mega-special", "--state", str(state_path),
         "--dry-run"],
        capsys,
    )
    assert rc == 1
    assert "Unknown output" in out


def test_bind_set_rejects_unknown_key(capsys, state_path):
    rc, out, _ = run(
        ["bind", "set", "fn+zzz", "f13", "--state", str(state_path),
         "--dry-run"],
        capsys,
    )
    assert rc == 1
    assert "Unknown key" in out


def test_bind_set_rejects_f_row(capsys, state_path):
    rc, out, _ = run(
        ["bind", "set", "f12", "a", "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 1
    assert "Unknown key" in out


# ---------------------------------------------------------------------------
# bind state / export / import / apply (pure, no hardware)
# ---------------------------------------------------------------------------

def test_bind_state_missing_file(capsys, state_path):
    rc, out, _ = run(["bind", "state", "--state", str(state_path)], capsys)
    assert rc == 0
    assert str(state_path) in out
    assert "does not exist" in out


def test_bind_export_empty_state(capsys, state_path):
    rc, out, _ = run(["bind", "export", "--state", str(state_path)], capsys)
    assert rc == 0
    parsed = json.loads(out)
    assert parsed == {"version": 1, "base": {}, "fn": {}}


def test_bind_export_writes_to_file(tmp_path, capsys, state_path):
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps({"version": 1, "base": {"q": "a"}, "fn": {".": "f13"}}),
        encoding="utf-8",
    )
    out_file = tmp_path / "dump.json"
    rc, out, _ = run(
        ["bind", "export", "--state", str(state_path),
         "--out", str(out_file)],
        capsys,
    )
    assert rc == 0
    parsed = json.loads(out_file.read_text(encoding="utf-8"))
    assert parsed == {"version": 1, "base": {"q": "a"}, "fn": {".": "f13"}}
    assert "binding(s)" in out


def test_bind_apply_dry_run_keeps_state_unchanged(tmp_path, capsys, state_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({
        "base": {"q": "a"},
        "fn": {".": "f13", "'": "f14"},
    }), encoding="utf-8")
    rc, out, _ = run(
        ["bind", "apply", str(cfg), "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 0, f"rc={rc} out={out}"
    assert "[dry-run]" in out
    assert "base layer: 1 binding" in out
    assert "fn layer: 2 binding" in out
    assert not state_path.exists()


def test_bind_apply_rejects_unknown_key(tmp_path, capsys, state_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"base": {"zzz": "a"}}), encoding="utf-8")
    rc, out, _ = run(
        ["bind", "apply", str(cfg), "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 1
    assert "Unknown key" in out


def test_bind_apply_rejects_unknown_output(tmp_path, capsys, state_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"base": {"q": "definitely-not-a-key"}}),
                   encoding="utf-8")
    rc, out, _ = run(
        ["bind", "apply", str(cfg), "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 1
    assert "Unknown output" in out


def test_bind_apply_rejects_non_json(tmp_path, capsys, state_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text("not valid json", encoding="utf-8")
    rc, out, _ = run(
        ["bind", "apply", str(cfg), "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 1
    assert "not valid JSON" in out


def test_bind_import_dry_run_shows_all_layers(tmp_path, capsys, state_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"fn": {".": "f13"}}), encoding="utf-8")
    rc, out, _ = run(
        ["bind", "import", str(cfg), "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 0
    assert "Importing" in out
    assert "base layer: 0 binding" in out
    assert "fn layer: 1 binding" in out


def test_bind_reset_dry_run_both_layers(capsys, state_path):
    rc, out, _ = run(
        ["bind", "reset", "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 0
    assert "Would send 520 B to the base layer" in out
    assert "Would send 520 B to the fn layer" in out


def test_bind_reset_dry_run_single_layer(capsys, state_path):
    rc, out, _ = run(
        ["bind", "reset", "--layer", "fn",
         "--state", str(state_path), "--dry-run"],
        capsys,
    )
    assert rc == 0
    assert "Would send 520 B to the fn layer" in out
    assert "base layer" not in out


# ---------------------------------------------------------------------------
# bind discover
# ---------------------------------------------------------------------------

def test_bind_discover_single_byte_diff(tmp_path, capsys, fn_dot_to_f13_blob):
    capture = tmp_path / "fn-dot-to-f13.setreport.bin"
    capture.write_bytes(fn_dot_to_f13_blob)
    rc, out, _ = run(
        ["bind", "discover", "fn+.", "--capture", str(capture)],
        capsys,
    )
    assert rc == 0, f"unexpected failure: {out}"
    assert "layer fn" in out
    assert "0x00F0" in out
    assert "0x00F3" in out
    assert "0x68" in out


def test_bind_discover_two_byte_diff(tmp_path, capsys, factory_fn_blob):
    from aula_keybind.protocol import patch_slot
    blob = patch_slot(factory_fn_blob, (0xF0, 0xF3), 0x02, 0xCD)
    capture = tmp_path / "fn-dot-to-media.setreport.bin"
    capture.write_bytes(blob)
    rc, out, _ = run(
        ["bind", "discover", "fn+.", "--capture", str(capture)],
        capsys,
    )
    assert rc == 0, f"unexpected failure: {out}"
    assert "0x00F0" in out
    assert "0x00F3" in out


def test_bind_discover_rejects_identical_capture(
        tmp_path, capsys, factory_base_blob):
    capture = tmp_path / "identical.setreport.bin"
    capture.write_bytes(factory_base_blob)
    rc, out, _ = run(
        ["bind", "discover", "esc", "--capture", str(capture)],
        capsys,
    )
    assert rc == 1
    assert "identical" in out.lower()


def test_install_udev_dry_run(capsys):
    rc, out, _ = run(["install-udev", "--dry-run"], capsys)
    assert rc == 0
    assert "258a" in out
    assert "010c" in out
    assert "010d" in out
    assert "plugdev" in out
