"""Entry point: ``python -m aula_keybind`` and the ``aula-keybind`` script."""

from __future__ import annotations

import sys

from .cli import main as cli_main


def main() -> int:
    try:
        return cli_main()
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    sys.exit(main())
