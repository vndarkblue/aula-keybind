"""HID device discovery and SEND/GET wrappers for Feature Report 0x06.

On AULA F87/F75 firmware the keybind blob lives on HID interface #1, but
that interface exposes several top-level collections (System Control,
Consumer, a couple of vendor pages) and only ONE of them has Report ID
0x06 declared in its descriptor. Windows' HID stack rejects
``SET_REPORT`` on any other collection, returning -1.

Rather than hard-coding which collection (it varies across firmware
revisions), we probe them all at runtime:

    1. Enumerate every AULA HID collection.
    2. On each one, try ``GET_REPORT(0x06)``.
    3. Rank candidates for SEND, best-first:
          a. GET returned a real keybind buffer  -> definitely this one.
          b. Interface-1 collection whose GET failed -> write-only path.
          c. Interface-1 collection whose GET returned an AULA-shaped blob
             that is NOT a keybind table — on many F87/F75 firmwares the
             real keybind collection does exactly that (GET returns flash
             /status, SET applies keybinds).
    4. Try ``SET_REPORT`` on each candidate in turn until one succeeds.

The collections we exclude outright are those that fail to even open
and those not belonging to AULA at all. We DO NOT blacklist ``Col06``
style "firmware dump" collections by default, because on the tested
F87 that is exactly the collection the OEM app writes to.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from .protocol import (
    CONFIG_INTERFACE,
    FEATURE_REPORT_ID,
    PAYLOAD_SIZE,
    WIRED_PID,
    WIRED_VID,
    WIRELESS_PID,
    WIRELESS_VID,
    is_readable_nonkeybind,
    looks_like_keybind,
)

# Callable used for verbose console output. The CLI installs ``print``;
# library users can pass any sink (or ``lambda _: None`` to silence).
LogFn = Callable[[str], None]


def _noop(_: str) -> None:
    return None


class DeviceError(RuntimeError):
    """Raised when we cannot talk to the keyboard at all."""


@dataclass
class ProbeResult:
    info: Dict
    data: Optional[bytes]     # ``None`` if GET_REPORT failed.
    error: Optional[str]      # Stringified error from GET_REPORT, if any.


# ---------------------------------------------------------------------------
# Thin wrapper that abstracts over cython-hidapi (``hid.device`` /
# ``hid.Device``) differences. Matches the shape of the validated reference
# implementation in Aula-F87-Controller.
# ---------------------------------------------------------------------------

class _Dev:
    def __init__(self, raw, info: Dict):
        self.raw = raw
        self.info = info

    def send_feature(self, blob: bytes) -> None:
        if not blob or blob[0] != FEATURE_REPORT_ID:
            raise ValueError(
                f"blob must start with report id 0x{FEATURE_REPORT_ID:02X}"
            )
        if hasattr(self.raw, "send_feature_report"):
            n = self.raw.send_feature_report(list(blob))
        elif hasattr(self.raw, "send_feature"):
            n = self.raw.send_feature(blob)
        else:
            raise RuntimeError("hid backend does not support feature reports")
        if isinstance(n, int) and n < len(blob):
            raise RuntimeError(f"Short feature write: {n}/{len(blob)} bytes")

    def get_feature(self, length: int = PAYLOAD_SIZE) -> bytes:
        if hasattr(self.raw, "get_feature_report"):
            data = bytes(self.raw.get_feature_report(
                FEATURE_REPORT_ID, length))
        elif hasattr(self.raw, "get_feature"):
            data = bytes(self.raw.get_feature(FEATURE_REPORT_ID, length))
        else:
            raise RuntimeError("hid backend does not support feature reports")
        return data

    def close(self) -> None:
        try:
            self.raw.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Enumeration / open.
# ---------------------------------------------------------------------------

def enumerate_candidates() -> List[Dict]:
    """Return every AULA HID collection, with interface-1 ones first."""
    import hid  # deferred: lets tests import this module without hidapi.

    iface1: List[Dict] = []
    other: List[Dict] = []
    for vid, pid in [(WIRED_VID, WIRED_PID), (WIRELESS_VID, WIRELESS_PID)]:
        for d in hid.enumerate(vid, pid):
            if d.get("interface_number") == CONFIG_INTERFACE:
                iface1.append(d)
            else:
                other.append(d)
    return iface1 + other


def _open_path(info: Dict) -> Optional[_Dev]:
    import hid
    try:
        if hasattr(hid, "device"):
            raw = hid.device()
            raw.open_path(info["path"])
        else:
            raw = hid.Device(path=info["path"])
        return _Dev(raw, info)
    except Exception:
        return None


def scan() -> List[Dict]:
    """Return the enumerated AULA collection ``info`` dicts, for UI listing."""
    return enumerate_candidates()


# ---------------------------------------------------------------------------
# Probe + send-try-all.
# ---------------------------------------------------------------------------

def _tag(info: Dict) -> str:
    return (f"iface={info.get('interface_number')} "
            f"page=0x{info.get('usage_page', 0):04x} "
            f"usage=0x{info.get('usage', 0):04x}")


def probe_all(*, log: LogFn = _noop) -> List[Tuple[_Dev, ProbeResult]]:
    """Open every AULA collection and attempt ``GET_REPORT(0x06)``.

    Returns pairs of ``(device, probe)``. Caller owns closing the devices.
    """
    out: List[Tuple[_Dev, ProbeResult]] = []
    for info in enumerate_candidates():
        dev = _open_path(info)
        if dev is None:
            continue
        data: Optional[bytes] = None
        err: Optional[str] = None
        try:
            data = dev.get_feature(PAYLOAD_SIZE)
        except Exception as e:
            err = str(e)
        if data is None:
            log(f"  probe err   {_tag(info)}  {err or 'read error'}")
        else:
            kind = "MATCH" if looks_like_keybind(data) else "other"
            log(f"  probe {kind:<5} {_tag(info)} "
                f" len={len(data):<4d} head={data[:8].hex()} "
                f"tail={data[-2:].hex()}")
        out.append((dev, ProbeResult(info=info, data=data, error=err)))
    return out


def _rank_candidates(probes: List[Tuple[_Dev, ProbeResult]]
                     ) -> List[Tuple[_Dev, ProbeResult]]:
    """Best-first order for SEND attempts. Closes every device we reject."""
    keybind: List[Tuple[_Dev, ProbeResult]] = []
    write_only_iface1: List[Tuple[_Dev, ProbeResult]] = []
    other_iface1: List[Tuple[_Dev, ProbeResult]] = []
    readable_nonkeybind: List[Tuple[_Dev, ProbeResult]] = []
    leftover: List[_Dev] = []

    for dev, probe in probes:
        on_iface1 = probe.info.get("interface_number") == CONFIG_INTERFACE
        if probe.data is not None and looks_like_keybind(probe.data):
            keybind.append((dev, probe))
        elif probe.data is not None and is_readable_nonkeybind(probe.data):
            readable_nonkeybind.append((dev, probe))
        elif on_iface1 and probe.data is None:
            write_only_iface1.append((dev, probe))
        elif on_iface1:
            other_iface1.append((dev, probe))
        else:
            leftover.append(dev)

    for d in leftover:
        d.close()
    return (keybind + write_only_iface1 + other_iface1 + readable_nonkeybind)


def send_feature_try_all(blob: bytes, *, log: LogFn = _noop) -> Optional[Dict]:
    """Try ``SET_REPORT(0x06, blob)`` on every candidate.

    Returns the ``info`` dict of the collection that accepted the write, or
    ``None`` if every candidate rejected it. Closes every device before
    returning.
    """
    probes = probe_all(log=log)
    ranked = _rank_candidates(probes)

    accepted: Optional[Dict] = None
    last_err: Optional[Exception] = None
    for dev, probe in ranked:
        tag = _tag(probe.info)
        if probe.data is not None and is_readable_nonkeybind(probe.data):
            log(f"  WARN: trying collection that returned non-keybind "
                f"data on GET ({tag}). This is the OEM's path on most "
                f"AULA firmwares but could be a debug surface on yours.")
        try:
            dev.send_feature(blob)
            log(f"  send  OK    {tag}")
            accepted = probe.info
            dev.close()
            break
        except Exception as e:
            last_err = e
            log(f"  send  FAIL  {tag}  {e}")
        dev.close()

    if accepted is None and last_err is not None:
        log(f"  last error: {last_err}")
    return accepted


def open_read_device(*, log: LogFn = _noop) -> Optional[_Dev]:
    """Return a device whose GET returned a real keybind blob, if any.

    Closes every other probed device. Returns ``None`` if no collection
    answered GET with a keybind-shaped buffer (common on F87/F75 firmware
    — the keybind collection is write-only).
    """
    probes = probe_all(log=log)
    chosen: Optional[_Dev] = None
    for dev, probe in probes:
        if chosen is None and probe.data is not None and looks_like_keybind(
                probe.data):
            chosen = dev
        else:
            dev.close()
    return chosen


def try_read_blob(*, log: LogFn = _noop) -> Optional[bytes]:
    """Convenience: open a read device, fetch the blob, close, return.

    Returns ``None`` if no readable keybind collection exists — callers
    should fall back to a template.
    """
    dev = open_read_device(log=log)
    if dev is None:
        return None
    try:
        return dev.get_feature(PAYLOAD_SIZE)
    except Exception as e:
        log(f"  live read failed: {e}")
        return None
    finally:
        dev.close()
