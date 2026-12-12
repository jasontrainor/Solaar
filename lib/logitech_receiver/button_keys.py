## Copyright (C) 2026  Solaar Contributors https://pwr-solaar.github.io/Solaar/
##
## This program is free software; you can redistribute it and/or modify
## it under the terms of the GNU General Public License as published by
## the Free Software Foundation; either version 2 of the License, or
## (at your option) any later version.
##
## This program is distributed in the hope that it will be useful,
## but WITHOUT ANY WARRANTY; without even the implied warranty of
## MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
## GNU General Public License for more details.
##
## You should have received a copy of the GNU General Public License along
## with this program; if not, write to the Free Software Foundation, Inc.,
## 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

"""Keys and key combinations as mouse button actions.

A combination is a 16-bit code, as in onboard profiles: the HID modifier byte
(bit 0 = left Ctrl ... bit 7 = right Super), then the HID usage of the key, which
is 0 for modifiers alone. Like a keyboard, it names the key's position, and
names here are those of a US layout. Media keys are HID consumer usages.
"""

from __future__ import annotations

from solaar.i18n import _

from . import special_keys
from .common import NamedInt
from .common import NamedInts

try:
    from evdev import ecodes

    _EVDEV: dict = ecodes.ecodes
except ImportError:  # not on Linux
    _EVDEV = {}

# bit -> (name, evdev name)
MODIFIERS = {
    0x01: ("Ctrl", "KEY_LEFTCTRL"),
    0x02: ("Shift", "KEY_LEFTSHIFT"),
    0x04: ("Alt", "KEY_LEFTALT"),
    0x08: ("Super", "KEY_LEFTMETA"),
    0x10: (_("Right Ctrl"), "KEY_RIGHTCTRL"),
    0x20: (_("Right Shift"), "KEY_RIGHTSHIFT"),
    0x40: (_("Right Alt"), "KEY_RIGHTALT"),
    0x80: (_("Right Super"), "KEY_RIGHTMETA"),
}

# HID consumer usage -> (name, evdev name)
MEDIA = {
    0xCD: (_("Play/Pause"), "KEY_PLAYPAUSE"),
    0xB5: (_("Next Track"), "KEY_NEXTSONG"),
    0xB6: (_("Previous Track"), "KEY_PREVIOUSSONG"),
    0xE9: (_("Volume Up"), "KEY_VOLUMEUP"),
    0xEA: (_("Volume Down"), "KEY_VOLUMEDOWN"),
    0xE2: (_("Mute"), "KEY_MUTE"),
}

_NAMES = {
    0x28: "Enter",
    0x29: "Esc",
    0x2A: "Backspace",
    0x2B: "Tab",
    0x2C: "Space",
    0x2D: "-",
    0x2E: "=",
    0x2F: "[",
    0x30: "]",
    0x31: "\\",
    0x32: "#",
    0x33: ";",
    0x34: "'",
    0x35: "`",
    0x36: ",",
    0x37: ".",
    0x38: "/",
    0x39: "Caps Lock",
    0x46: "Print Screen",
    0x47: "Scroll Lock",
    0x48: "Pause",
    0x49: "Insert",
    0x4A: "Home",
    0x4B: "Page Up",
    0x4C: "Delete",
    0x4D: "End",
    0x4E: "Page Down",
    0x4F: "Right Arrow",
    0x50: "Left Arrow",
    0x51: "Down Arrow",
    0x52: "Up Arrow",
    0x53: "Num Lock",
    0x54: "Numpad /",
    0x55: "Numpad *",
    0x56: "Numpad -",
    0x57: "Numpad Plus",  # not "+", which joins the keys of a combination
    0x58: "Numpad Enter",
    0x63: "Numpad .",
    0x64: "102nd Key",
    0x65: "Menu",
    0x67: "Numpad =",
    **{usage: f"Numpad {(usage - 0x58) % 10}" for usage in range(0x59, 0x63)},
}
_EVDEV_NAMES = {0x32: "KEY_BACKSLASH", 0xE3: "KEY_LEFTMETA"}  # where they differ from USB_HID_KEYCODES
_VOLUME_USAGES = range(0x7F, 0x82)  # these are media keys here


def _evdev_code(usage: int) -> int | None:
    name = special_keys.USB_HID_KEYCODES[usage]
    if not usage or name is None:
        return None
    return _EVDEV.get(_EVDEV_NAMES.get(usage, "KEY_" + str(name).replace(" ", "_")))


# Keys that can be chosen, by HID usage: what a keyboard can send, apart from modifiers
KEYS = [int(k) for k in special_keys.USB_HID_KEYCODES if 0 < int(k) < 0xE0 and k not in _VOLUME_USAGES and _evdev_code(int(k))]


def key_name(code: int) -> str:
    """e.g. "Ctrl+Shift+T", or "" for code 0"""
    modifiers, usage = code >> 8, code & 0xFF
    names = [name for bit, (name, _e) in MODIFIERS.items() if modifiers & bit]
    if usage:
        names.append(_NAMES.get(usage) or str(special_keys.USB_HID_KEYCODES[usage] or f"Key {usage:02X}"))
    return "+".join(names)


def parse_key(text: str) -> int | None:
    """The code for a combination typed as text, e.g. "ctrl+shift+t" """
    modifiers = {name.casefold(): bit for bit, (name, _e) in MODIFIERS.items()}
    keys = {str(special_keys.USB_HID_KEYCODES[k]).casefold(): k for k in KEYS}
    keys.update({_NAMES[k].casefold(): k for k in KEYS if k in _NAMES})
    code = 0
    for part in text.casefold().split("+"):
        part = part.strip()
        if code & 0xFF:
            return None  # the key has to come last
        if part in modifiers:
            code |= modifiers[part] << 8
        elif part in keys:
            code |= keys[part]
        else:
            return None
    return code


def key_evdev_codes(code: int) -> list[int]:
    """Linux key codes to press, in order."""
    codes = [_EVDEV.get(evdev_name) for bit, (_n, evdev_name) in MODIFIERS.items() if (code >> 8) & bit]
    if code & 0xFF:
        codes.append(_evdev_code(code & 0xFF))
    return [c for c in codes if c]


def media_evdev_codes(usage: int) -> list[int]:
    code = _EVDEV.get(MEDIA[usage][1]) if usage in MEDIA else None
    return [code] if code else []


def modifier_from_evdev(evdev_code: int) -> int:
    """The modifier bit of a Linux key code, 0 if it isn't a modifier"""
    return next((bit for bit, (_n, name) in MODIFIERS.items() if _EVDEV.get(name) == evdev_code), 0)


def usage_from_evdev(evdev_code: int) -> int | None:
    return next((usage for usage in KEYS if _evdev_code(usage) == evdev_code), None)


def media_from_evdev(evdev_code: int) -> int | None:
    return next((usage for usage, (_n, name) in MEDIA.items() if _EVDEV.get(name) == evdev_code), None)


class ButtonChoices(NamedInts):
    """Button actions: the ones listed, plus any key combination. There are too many
    combinations to list, so they're accepted and named as they come up."""

    # Added to a key or media code to make a button action. Set by subclasses.
    KEY_BASE: int
    MEDIA_BASE: int

    @classmethod
    def key_code(cls, value) -> int | None:
        """The combination that `value` stands for, or None if it isn't one."""
        value = int(value)
        code = value & 0xFFFF
        if value - code != cls.KEY_BASE or not code or (code & 0xFF and code & 0xFF not in KEYS):
            return None
        return code

    def parse(self, text: str) -> NamedInt | None:
        code = parse_key(text)
        return self[self.KEY_BASE | code] if code else None

    def __contains__(self, value) -> bool:
        if super().__contains__(value):
            return True
        return isinstance(value, int) and self.key_code(value) is not None

    def __getitem__(self, index):
        found = super().__getitem__(index)
        if found is None and isinstance(index, int) and self.key_code(index) is not None:
            return NamedInt(int(index), key_name(self.key_code(index)))
        return found
