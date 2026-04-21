"""Entry script for PyInstaller builds.

PyInstaller freezes the given script as a top-level module — it does
NOT set ``__package__`` — which breaks the relative import inside
``src/aula_keybind/__main__.py`` (``from .cli import ...``). This tiny
wrapper uses an absolute import, so PyInstaller can freeze the full
``aula_keybind`` package cleanly.

The ``aula_keybind`` package must be importable at freeze time, i.e.
the project must be ``pip install``ed before running PyInstaller. The
release workflow in ``.github/workflows/release.yml`` takes care of
that.

Do NOT use this file for anything other than PyInstaller; regular
``python -m aula_keybind`` still uses ``aula_keybind/__main__.py``.
"""

from __future__ import annotations

import sys

from aula_keybind.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
