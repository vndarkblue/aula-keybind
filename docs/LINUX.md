# Linux setup

`aula-keybind` talks to the keyboard through `hidraw`. Two things on a
fresh Linux install can block you:

1. **Missing HIDAPI shared library.**
2. **Lack of permission to open the keyboard's hidraw node as a
   non-root user.**

This doc walks you through fixing both.

## 1. Install HIDAPI

Debian / Ubuntu:

```
sudo apt install libhidapi-hidraw0 libhidapi-libusb0
```

Arch:

```
sudo pacman -S hidapi
```

Fedora:

```
sudo dnf install hidapi
```

If the binary complains about `libhidapi-*.so` at startup, you're missing
one of these packages.

## 2. Install the udev rule

The keyboard's USB ID is `258a:010c` (wired) or `258a:010d` (2.4 GHz
dongle). Without a udev rule, only root can open the hidraw node.

The CLI ships the rule and can install it for you:

```
sudo aula-keybind install-udev
```

That drops `/etc/udev/rules.d/99-aula-keybind.rules` and reloads. After
install, unplug and re-plug the keyboard once.

If you prefer to install by hand (or audit the rule first):

```
sudo aula-keybind install-udev --dry-run
```

…prints the rule body. Copy/paste it into a file of the same name and
then:

```
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=258a
```

## 3. Verify

```
aula-keybind scan
```

Should list several AULA HID collections. If it prints `No AULA HID
collections found`, either the keyboard isn't plugged in, udev hasn't
picked up the rule yet (re-plug), or HIDAPI can't find the device
because your user isn't in `plugdev`:

```
sudo usermod -aG plugdev $USER
# log out and back in
```

## 4. Use it

The same commands as on Windows work:

```
aula-keybind bind set "fn+." f13
aula-keybind bind list-keys
aula-keybind bind list-outputs
```

See the top-level [README](../README.md) for the full command reference.
