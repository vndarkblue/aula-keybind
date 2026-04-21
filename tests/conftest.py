"""Shared pytest fixtures — all hardware-free."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


@pytest.fixture(scope="session")
def factory_base_blob() -> bytes:
    from aula_keybind.templates import factory_blob
    return factory_blob("base")


@pytest.fixture(scope="session")
def factory_fn_blob() -> bytes:
    from aula_keybind.templates import factory_blob
    return factory_blob("fn")


@pytest.fixture(scope="session")
def fn_dot_to_f13_blob(factory_fn_blob) -> bytes:
    """Deterministic test vector: factory Fn-layer with ``.`` rebound to F13.

    F13 is HID Keyboard usage id 0x68 on AULA page 0x00. ``.`` is LED 58,
    so its slot page is at 0x08 + 4*58 = 0xF0 and usage is at 0xF3.
    """
    from aula_keybind.protocol import patch_slot
    return patch_slot(factory_fn_blob, (0xF0, 0xF3), 0x00, 0x68)
