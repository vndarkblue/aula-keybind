"""Extract SET_REPORT Feature Report 0x06 payloads from pcapng files.

Usage::

    python -m aula_keybind.capture.extract <pcap_or_dir> [<pcap_or_dir> ...]

Requires ``tshark`` (Wireshark's CLI) on ``PATH`` or at
``TSHARK=<path-to-tshark.exe>``.

For each input pcap we write:

    <stem>.setreport.bin   — raw 520-byte payload(s)
    <stem>.setreport.hex   — 16-wide hex dump

and print a one-line summary.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

_DEFAULT_TSHARK_WIN = [
    r"C:\Program Files\Wireshark\tshark.exe",
    r"C:\Program Files (x86)\Wireshark\tshark.exe",
]


def find_tshark() -> str:
    env = os.environ.get("TSHARK")
    if env and Path(env).exists():
        return env
    from shutil import which
    w = which("tshark")
    if w:
        return w
    for cand in _DEFAULT_TSHARK_WIN:
        if Path(cand).exists():
            return cand
    print("tshark not found. Install Wireshark or set the TSHARK env var.",
          file=sys.stderr)
    sys.exit(2)


def _collect_files(paths: List[str]) -> List[Path]:
    out: List[Path] = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            out.extend(sorted(path.glob("*.pcapng")))
            out.extend(sorted(path.glob("*.pcap")))
        elif path.suffix.lower() in (".pcapng", ".pcap"):
            out.append(path)
    return out


def extract_payloads(tshark: str, pcap: Path) -> List[bytes]:
    """Return every SET_REPORT Feature-Report payload in ``pcap``.

    Filters on ``bmRequestType == 0x21`` (host -> device, class, recipient=
    interface) with a non-empty ``usb.data_fragment`` — that is the stream
    of SET_REPORT payloads. We do NOT filter on ``wValue`` because some
    tshark builds leave it blank on fragmented captures.
    """
    cmd = [
        tshark, "-r", str(pcap),
        "-Y", "usb.bmRequestType == 0x21 and usb.data_fragment",
        "-T", "fields",
        "-e", "usb.setup.wValue",
        "-e", "usb.setup.wLength",
        "-e", "usb.data_fragment",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    payloads: List[bytes] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        hex_str = parts[-1] if parts else ""
        if not hex_str:
            continue
        try:
            raw = bytes.fromhex(hex_str)
        except ValueError:
            continue
        payloads.append(raw)
    return payloads


def hex_dump(data: bytes, width: int = 16) -> str:
    out = []
    for off in range(0, len(data), width):
        chunk = data[off:off + width]
        hexs = " ".join(f"{b:02x}" for b in chunk)
        ascii_ = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        out.append(f"{off:04x}  {hexs:<{width*3}}  {ascii_}")
    return "\n".join(out)


def process(pcap: Path, tshark: str) -> Optional[Path]:
    payloads = extract_payloads(tshark, pcap)
    if not payloads:
        print(f"{pcap.name}: no SET_REPORT payloads")
        return None
    first_bin: Optional[Path] = None
    for i, raw in enumerate(payloads):
        suffix = "" if len(payloads) == 1 else f".{i}"
        bin_path = pcap.with_suffix(f"{suffix}.setreport.bin")
        hex_path = pcap.with_suffix(f"{suffix}.setreport.hex")
        bin_path.write_bytes(raw)
        hex_path.write_text(hex_dump(raw) + "\n", encoding="utf-8")
        if first_bin is None:
            first_bin = bin_path
        trailer = raw[-2:].hex() if len(raw) >= 2 else ""
        print(f"{pcap.name:>32s}  payload#{i}  {len(raw):4d} B  "
              f"head={raw[:8].hex()}  tail={trailer}  -> {bin_path.name}")
    return first_bin


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="aula-keybind.capture.extract",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("paths", nargs="+",
                    help="Pcap file(s) or directory")
    args = ap.parse_args(argv)
    tshark = find_tshark()

    files = _collect_files(args.paths)
    if not files:
        print("No pcap/pcapng files found.", file=sys.stderr)
        return 1
    for f in files:
        process(f, tshark)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
