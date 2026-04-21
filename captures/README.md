# captures/

Scratch area for USB packet captures used when reverse-engineering new key slots. See [../docs/DISCOVERY.md](../docs/DISCOVERY.md) for the full runbook.

The `.gitignore` at the repo root excludes `*.pcapng`, `*.setreport.bin` and `*.setreport.hex` from this directory, so your raw captures won't be committed by accident. Move a capture into this folder to work on it:

```sh
# Extract HID SET_REPORT payloads from a pcapng recorded with Wireshark
# (USBPcap on Windows, usbmon on Linux):
python -m aula_keybind.capture.extract captures/your-capture.pcapng

# Diff two extracted blobs:
python -m aula_keybind.capture.diff captures/a.setreport.bin captures/b.setreport.bin

# Derive slot offsets for a single-key remap:
aula-keybind bind discover "fn+x" --capture captures/your-capture.setreport.bin
```

This directory is intentionally kept under version control (with this README only) so clones have the folder ready to go.
