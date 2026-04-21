"""Argparse-driven CLI for ``aula-keybind``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__


def _add_state_flags(p: argparse.ArgumentParser) -> None:
    """Attach the ``--state`` / ``--no-state`` flags used by write-ish ops."""
    p.add_argument(
        "--state", type=Path, default=None, metavar="FILE",
        help="Path to the state file (default: ~/.aula-keybind/state.json).")
    p.add_argument(
        "--no-state", action="store_true",
        help="Do NOT read from or write to the state file for this operation.")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aula-keybind",
        description=(
            "Remap Fn-layer and base-layer keys on AULA F87/F75 keyboards "
            "over USB HID. Remaps are persisted in keyboard flash and "
            "mirrored into a local state file so that subsequent edits "
            "preserve your other bindings."
        ),
    )
    parser.add_argument("--version", action="version",
                        version=f"aula-keybind {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    # ----- scan -----
    sub.add_parser(
        "scan",
        help="List AULA HID collections visible on the system.",
    )

    # ----- install-udev (Linux only) -----
    p_udev = sub.add_parser(
        "install-udev",
        help="(Linux, requires sudo) Install the udev rule that lets "
             "non-root users talk to the keyboard.",
    )
    p_udev.add_argument("--dry-run", action="store_true",
                        help="Print the rule without writing it.")

    # ----- bind ... -----
    p_bind = sub.add_parser(
        "bind",
        help="Remap keys (Fn-layer and base-layer).",
        description=(
            "Remap keys stored in the keyboard's flash via HID Feature "
            "Report 0x06. Every successful edit is mirrored into a local "
            "state file so later edits compose on top of existing bindings "
            "instead of wiping the layer."),
    )
    bind_sub = p_bind.add_subparsers(dest="bind_action", metavar="<action>")

    # bind set
    p_set = bind_sub.add_parser(
        "set",
        help="Remap one key to a new output (merges into state).",
    )
    p_set.add_argument("key",
                       help="Key spec, e.g. 'fn+.' or 'a'. See `bind list-keys`.")
    p_set.add_argument("output",
                       help="Output, e.g. 'f13', 'media_play', 'kb:0x68'. "
                            "See `bind list-outputs`.")
    p_set.add_argument("--dry-run", action="store_true",
                       help="Preview the change; do NOT write to hardware.")
    p_set.add_argument("--verbose", action="store_true",
                       help="Show every HID collection probed.")
    _add_state_flags(p_set)

    # bind reset
    p_reset = bind_sub.add_parser(
        "reset",
        help="Flash the factory-default blob(s) and clear state (wipes "
             "remaps).",
    )
    p_reset.add_argument("--layer", choices=("base", "fn", "both"),
                         default="both",
                         help="Which layer to reset (default: both).")
    p_reset.add_argument("--dry-run", action="store_true",
                         help="Preview; do NOT write to hardware.")
    p_reset.add_argument("--verbose", action="store_true",
                         help="Show every HID collection probed.")
    _add_state_flags(p_reset)

    # bind apply
    p_apply = bind_sub.add_parser(
        "apply",
        help="Apply (merge) multiple bindings from a JSON config.",
        description=(
            "Read a JSON file with a {base:{}, fn:{}} shape and merge its "
            "entries into the current state. Any bindings already in the "
            "state that the config doesn't mention are preserved. Use "
            "`bind import` if you want exact replacement."),
    )
    p_apply.add_argument("file", type=Path,
                         help="Path to a JSON config file.")
    p_apply.add_argument("--dry-run", action="store_true",
                         help="Preview; do NOT write to hardware.")
    p_apply.add_argument("--verbose", action="store_true",
                         help="Show every HID collection probed.")
    _add_state_flags(p_apply)

    # bind import
    p_imp = bind_sub.add_parser(
        "import",
        help="Replace local state entirely with a JSON config, then push.",
        description=(
            "Like `bind apply`, but REPLACES the local state: layers not "
            "mentioned in the config are reset to factory defaults."),
    )
    p_imp.add_argument("file", type=Path,
                       help="Path to a JSON config file.")
    p_imp.add_argument("--dry-run", action="store_true",
                       help="Preview; do NOT write to hardware.")
    p_imp.add_argument("--verbose", action="store_true",
                       help="Show every HID collection probed.")
    _add_state_flags(p_imp)

    # bind export
    p_exp = bind_sub.add_parser(
        "export",
        help="Print or save the current state as JSON.",
    )
    p_exp.add_argument("--out", type=Path, default=None,
                       help="Save JSON to this file instead of stdout.")
    p_exp.add_argument("--state", type=Path, default=None, metavar="FILE",
                       help="Path to the state file "
                            "(default: ~/.aula-keybind/state.json).")

    # bind state (show status)
    p_st = bind_sub.add_parser(
        "state",
        help="Show the current state file path and contents.",
    )
    p_st.add_argument("--state", type=Path, default=None, metavar="FILE",
                      help="Path to the state file "
                           "(default: ~/.aula-keybind/state.json).")

    # bind write
    p_wr = bind_sub.add_parser(
        "write",
        help="Flash a raw 520-byte blob verbatim (expert, bypasses state).",
    )
    p_wr.add_argument("file", type=Path,
                      help="Path to a 520-byte .bin file.")
    p_wr.add_argument("--verbose", action="store_true",
                      help="Show every HID collection probed.")

    # bind read
    p_rd = bind_sub.add_parser(
        "read",
        help="Read the live keybind blob (may be unavailable; firmware is "
             "often write-only on this report).",
    )
    p_rd.add_argument("--out", type=Path, default=None,
                      help="Save blob to this file.")
    p_rd.add_argument("--verbose", action="store_true",
                      help="Show every HID collection probed.")

    # bind list-keys / list-outputs
    bind_sub.add_parser(
        "list-keys",
        help="Show every key slot the CLI knows about.",
    )
    bind_sub.add_parser(
        "list-outputs",
        help="Show every output name the CLI accepts.",
    )

    # bind discover
    p_disc = bind_sub.add_parser(
        "discover",
        help="Derive slot offsets for an unknown key from a capture.",
        description=(
            "Takes an OEM-captured .setreport.bin that differs from the "
            "factory-default template in 1 or 2 bytes (one key remap) and "
            "prints the offsets so you can add them to SLOT_OFFSETS."),
    )
    p_disc.add_argument("key",
                        help="Key spec you captured, e.g. 'fn+a'.")
    p_disc.add_argument("--capture", type=Path, required=True,
                        help="Path to the extracted .setreport.bin.")
    p_disc.add_argument("--verbose", action="store_true")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1

    # Imports happen lazily so that `--help` / `--version` do NOT touch hidapi.
    if args.command == "scan":
        from . import commands
        return commands.op_scan()

    if args.command == "install-udev":
        from .udev import install_udev_rule
        return install_udev_rule(dry_run=args.dry_run)

    if args.command == "bind":
        action = getattr(args, "bind_action", None)
        if action is None:
            parser.parse_args(["bind", "--help"])
            return 1
        from . import commands
        if action == "set":
            return commands.op_set(
                args.key, args.output,
                state_path=args.state,
                use_state=not args.no_state,
                dry_run=args.dry_run,
                verbose=args.verbose,
            )
        if action == "reset":
            return commands.op_reset(
                args.layer,
                state_path=args.state,
                use_state=not args.no_state,
                dry_run=args.dry_run,
                verbose=args.verbose,
            )
        if action == "apply":
            return commands.op_apply(
                args.file,
                state_path=args.state,
                use_state=not args.no_state,
                dry_run=args.dry_run,
                verbose=args.verbose,
            )
        if action == "import":
            return commands.op_import(
                args.file,
                state_path=args.state,
                use_state=not args.no_state,
                dry_run=args.dry_run,
                verbose=args.verbose,
            )
        if action == "export":
            return commands.op_export(args.out, state_path=args.state)
        if action == "state":
            return commands.op_state(state_path=args.state)
        if action == "write":
            return commands.op_write(args.file, verbose=args.verbose)
        if action == "read":
            return commands.op_read(args.out, verbose=args.verbose)
        if action == "list-keys":
            return commands.op_list_keys()
        if action == "list-outputs":
            return commands.op_list_outputs()
        if action == "discover":
            return commands.op_discover(
                args.key, args.capture, verbose=args.verbose)

    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
