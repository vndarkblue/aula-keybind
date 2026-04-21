"""Unit tests for ``aula_keybind.state``."""

from __future__ import annotations

import json

import pytest

from aula_keybind import state as state_mod
from aula_keybind.protocol import (
    LAYER_BASE,
    LAYER_FN,
    LAYER_OFFSET,
    PAYLOAD_SIZE,
    blob_layer,
)
from aula_keybind.state import (
    STATE_VERSION,
    State,
    StateError,
    compose_layer_blob,
    load_state,
    merge_into,
    parse_state,
    save_state,
)


def test_empty_state_roundtrip(tmp_path):
    p = tmp_path / "state.json"
    st = State()
    assert st.is_empty()
    assert load_state(p).is_empty()

    save_state(st, p)
    assert p.exists()
    loaded = load_state(p)
    assert loaded.is_empty()
    assert json.loads(p.read_text(encoding="utf-8")) == {
        "version": STATE_VERSION, "base": {}, "fn": {}
    }


def test_upsert_and_save_load(tmp_path):
    p = tmp_path / "state.json"
    st = State()
    st.upsert("base", "q", "a")
    st.upsert("fn", ".", "f13")
    st.upsert("fn", "'", "f14")
    save_state(st, p)

    loaded = load_state(p)
    assert loaded.base == {"q": "a"}
    assert loaded.fn == {".": "f13", "'": "f14"}


def test_upsert_rejects_unknown_key():
    st = State()
    with pytest.raises(StateError):
        st.upsert("base", "not-a-key", "a")


def test_upsert_rejects_unknown_output():
    st = State()
    with pytest.raises(StateError):
        st.upsert("base", "q", "not-a-real-output")


def test_upsert_accepts_raw_override():
    st = State()
    st.upsert("fn", ".", "kb:0x68")  # F13 raw
    assert st.fn["."] == "kb:0x68"


def test_parse_state_strips_fn_prefix():
    """Users can write 'fn+.' inside the 'fn' block for ergonomics."""
    st = parse_state({
        "version": 1,
        "fn": {"fn+.": "f13"},
    })
    assert st.fn == {".": "f13"}


def test_parse_state_rejects_future_version():
    with pytest.raises(StateError):
        parse_state({"version": 999})


def test_parse_state_rejects_non_dict_layer():
    with pytest.raises(StateError):
        parse_state({"base": ["q", "a"]})


def test_parse_state_rejects_non_string_value():
    with pytest.raises(StateError):
        parse_state({"base": {"q": 0x04}})


def test_load_state_rejects_malformed_json(tmp_path):
    p = tmp_path / "state.json"
    p.write_text("{not json}", encoding="utf-8")
    with pytest.raises(StateError):
        load_state(p)


def test_save_state_atomic(tmp_path):
    """save_state must not leave a half-written file if interrupted."""
    p = tmp_path / "state.json"
    st = State(base={"q": "a"})
    save_state(st, p)
    # The .tmp sibling should be gone after a successful write.
    assert not (p.with_suffix(p.suffix + ".tmp")).exists()


# ---------------------------------------------------------------------------
# Blob composition.
# ---------------------------------------------------------------------------

def test_compose_empty_state_equals_factory(factory_base_blob, factory_fn_blob):
    st = State()
    assert compose_layer_blob(st, "base") == factory_base_blob
    assert compose_layer_blob(st, "fn") == factory_fn_blob


def test_compose_base_sets_layer_byte(factory_base_blob):
    st = State(base={"q": "a"})
    blob = compose_layer_blob(st, "base")
    assert blob_layer(blob) == LAYER_BASE
    assert len(blob) == PAYLOAD_SIZE


def test_compose_fn_sets_layer_byte(factory_fn_blob):
    st = State(fn={".": "f13"})
    blob = compose_layer_blob(st, "fn")
    assert blob[LAYER_OFFSET] == LAYER_FN


def test_compose_applies_multiple_entries_same_layer(factory_fn_blob):
    from aula_keybind.slots import SLOT_OFFSETS

    st = State(fn={".": "f13", "'": "f14"})
    blob = compose_layer_blob(st, "fn")

    dot_po, dot_uo = SLOT_OFFSETS["."]
    quote_po, quote_uo = SLOT_OFFSETS["'"]

    assert blob[dot_po] == 0x00 and blob[dot_uo] == 0x68   # f13
    assert blob[quote_po] == 0x00 and blob[quote_uo] == 0x69  # f14


def test_compose_preserves_header_and_trailer(factory_fn_blob):
    st = State(fn={".": "f13"})
    blob = compose_layer_blob(st, "fn")
    # 2 is the layer selector; everything else in the header must be stable.
    assert blob[:2] == factory_fn_blob[:2]
    assert blob[3:6] == factory_fn_blob[3:6]
    # Trailer.
    assert blob[-2:] == factory_fn_blob[-2:]


def test_compose_unknown_key_raises():
    st = State()
    # Bypass validation by poking directly into the dict, simulating an
    # on-disk state whose keys drifted out of sync with the current CLI.
    st.fn["bogus"] = "f13"
    with pytest.raises(StateError):
        compose_layer_blob(st, "fn")


# ---------------------------------------------------------------------------
# Merge helpers.
# ---------------------------------------------------------------------------

def test_merge_into_overwrites_conflicts():
    a = State(base={"q": "a", "tab": "f24"})
    b = State(base={"q": "1"})
    merge_into(a, b)
    assert a.base == {"q": "1", "tab": "f24"}


def test_merge_into_preserves_untouched_layers():
    a = State(base={"q": "a"}, fn={".": "f13"})
    b = State(fn={"'": "f14"})
    merge_into(a, b)
    assert a.base == {"q": "a"}
    assert a.fn == {".": "f13", "'": "f14"}


def test_affected_layers_detects_touched_only():
    assert state_mod.affected_layers(State()) == ()
    assert state_mod.affected_layers(State(base={"q": "a"})) == ("base",)
    assert state_mod.affected_layers(State(fn={".": "f13"})) == ("fn",)
    assert state_mod.affected_layers(
        State(base={"q": "a"}, fn={".": "f13"})) == ("base", "fn")


# ---------------------------------------------------------------------------
# Two edits in a row must preserve the first (the core v0.2 bug fix).
# ---------------------------------------------------------------------------

def test_sequential_edits_preserve_each_other(factory_fn_blob):
    from aula_keybind.slots import SLOT_OFFSETS

    st = State()
    st.upsert("fn", ".", "f13")
    first = compose_layer_blob(st, "fn")

    st.upsert("fn", "'", "f14")
    second = compose_layer_blob(st, "fn")

    dot_po, dot_uo = SLOT_OFFSETS["."]
    quote_po, quote_uo = SLOT_OFFSETS["'"]

    # First edit: only . is rebound.
    assert first[dot_uo] == 0x68
    assert first[quote_uo] == factory_fn_blob[quote_uo]

    # Second edit: BOTH slots must be rebound, the first edit didn't vanish.
    assert second[dot_uo] == 0x68    # f13
    assert second[quote_uo] == 0x69  # f14
