"""Linux udev rule template + ``install-udev`` helper.

Without a udev rule, only ``root`` can open an AULA keyboard's hidraw
device, which makes ``aula-keybind bind set`` require sudo. Installing
the rule below grants access to anyone in the ``plugdev`` group (and
additionally marks the device uaccess-able so it works on modern
systemd systems too).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

UDEV_RULE_PATH = Path("/etc/udev/rules.d/99-aula-keybind.rules")

# MODE="0660", GROUP="plugdev" covers old Debian/Ubuntu; TAG+="uaccess"
# covers systemd's logind-based access on Arch/Fedora/recent Ubuntu.
UDEV_RULE_BODY = """\
# aula-keybind — allow non-root access to AULA F87/F75 keyboards over hidraw.
# Covers both the wired (PID 0x010C) and 2.4GHz dongle (0x010D) variants.

KERNEL=="hidraw*", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010c", MODE="0660", GROUP="plugdev", TAG+="uaccess"
KERNEL=="hidraw*", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010d", MODE="0660", GROUP="plugdev", TAG+="uaccess"

# Some kernels bind as the usb device; keep a usb-matching rule too.
SUBSYSTEM=="usb", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010c", MODE="0660", GROUP="plugdev", TAG+="uaccess"
SUBSYSTEM=="usb", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010d", MODE="0660", GROUP="plugdev", TAG+="uaccess"
"""


def _is_root() -> bool:
    try:
        return os.geteuid() == 0
    except AttributeError:  # Windows
        return False


def install_udev_rule(*, dry_run: bool = False) -> int:
    """Write the udev rule and reload rules. Requires root on Linux."""
    if dry_run:
        # Hard-coded POSIX path: on Windows the Path str would slash the
        # wrong way and this message is still advice for a Linux box.
        print("[dry-run] Would write /etc/udev/rules.d/99-aula-keybind.rules:")
        print()
        print(UDEV_RULE_BODY)
        return 0
    if sys.platform != "linux":
        print("install-udev only writes on Linux. Use --dry-run to preview "
              "the rule on this platform.")
        return 1
    if not _is_root():
        print("install-udev needs root. Re-run with sudo.")
        return 1
    UDEV_RULE_PATH.parent.mkdir(parents=True, exist_ok=True)
    UDEV_RULE_PATH.write_text(UDEV_RULE_BODY, encoding="utf-8")
    print(f"Wrote {UDEV_RULE_PATH}")
    for cmd in (["udevadm", "control", "--reload-rules"],
                ["udevadm", "trigger", "--subsystem-match=usb",
                 "--attr-match=idVendor=258a"]):
        if shutil.which(cmd[0]) is None:
            print(f"  (skipped {' '.join(cmd)} — binary not found)")
            continue
        try:
            subprocess.run(cmd, check=True)
        except subprocess.CalledProcessError as e:
            print(f"  warning: {' '.join(cmd)} failed: {e}")
    print()
    print("Done. Unplug and re-plug the keyboard, then re-run "
          "`aula-keybind bind set ...`.")
    return 0
