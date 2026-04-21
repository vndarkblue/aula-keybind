"""Tools for reverse-engineering AULA keybind slot offsets from USB captures.

These modules are only needed when extending ``slots.SLOT_OFFSETS`` for a
new key that hasn't been mapped yet. They are NOT imported by the default
CLI path and do not touch the keyboard.
"""
