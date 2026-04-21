"""Byte-wise diff across multiple .setreport.bin captures.

Given a set of extracted payloads that each differ from the matching
factory-default template (base or fn) by exactly one key's remap, the
offsets that change tell you where that key's slot lives in the 520-byte
blob and what encoding the firmware uses.

Usage::

    python -m aula_keybind.capture.diff <file1.setreport.bin> <file2.bin> ...

Prints the set of differing offsets, both as a flat list and as grouped
consecutive runs for readability.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional, Tuple


def diff(files: List[Path]) -> int:
    blobs = [f.read_bytes() for f in files]
    sizes = {len(b) for b in blobs}
    if len(sizes) != 1:
        print(f"!! size mismatch: {[len(b) for b in blobs]}", file=sys.stderr)
    size = min(len(b) for b in blobs)

    diff_offsets = [i for i in range(size)
                    if len({b[i] for b in blobs}) > 1]

    print(f"Comparing {len(files)} file(s), {size} bytes each")
    print(f"  differing offsets: {len(diff_offsets)}")
    print()

    header = "offset    " + "  ".join(f"{f.stem:>20s}" for f in files)
    print(header)
    print("-" * len(header))
    for off in diff_offsets:
        row = "  ".join(f"{b[off]:02x}".rjust(20) for b in blobs)
        ctx = f"0x{off:04x}"
        print(f"{ctx:<10s}  {row}")

    print()
    print("=== grouped runs ===")
    runs: List[Tuple[int, int]] = []
    run_start: Optional[int] = None
    prev: Optional[int] = None
    for off in diff_offsets:
        if run_start is None:
            run_start, prev = off, off
        elif prev is not None and off == prev + 1:
            prev = off
        else:
            runs.append((run_start, prev if prev is not None else run_start))
            run_start, prev = off, off
    if run_start is not None and prev is not None:
        runs.append((run_start, prev))

    for start, end in runs:
        length = end - start + 1
        print(f"  0x{start:04x}..0x{end:04x} ({length} bytes)")
        for b, f in zip(blobs, files):
            slice_ = b[start:end + 1]
            print(f"    {f.stem:>28s}  {slice_.hex()}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="aula-keybind.capture.diff",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("files", nargs="+",
                    help="Paths to *.setreport.bin files")
    args = ap.parse_args(argv)
    files = [Path(f) for f in args.files]
    if len(files) < 2:
        print("Need at least two files to diff.", file=sys.stderr)
        return 1
    return diff(files)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
