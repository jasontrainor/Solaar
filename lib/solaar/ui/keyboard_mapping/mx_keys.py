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

"""Original full-size MX Keys. Coordinates are in key pitches, including the gap.
Control IDs are from REPROG_CONTROLS_V4, not the LED zones used by the lighting editor.
"""

from __future__ import annotations

from dataclasses import dataclass

import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk  # NOQA: E402

# In physical order, from the B35B / 408A device reports in docs/devices.
FUNCTIONS = (199, 200, 224, 225, 110, 226, 227, 228, 229, 230, 231, 232)
EASY_SWITCH = (209, 210, 211)
KEYPAD = (10, 191, 234, 111)
LEFT, RIGHT = 236, 235
NAV_X, PAD_X = 15.25, 18.5
UNIT = 48
GAP = 4
SIZE = (1104, 338)


@dataclass(frozen=True)
class Key:
    label: str
    x: float
    row: int
    width: float = 1
    height: float = 1
    cid: int | None = None

    @property
    def rect(self):
        y = 0.87 if not self.row else self.row + 0.72
        height = self.height if self.row else 0.83
        return (
            (self.x + 0.25) * UNIT + GAP / 2,
            y * UNIT + GAP / 2,
            self.width * UNIT - GAP,
            height * UNIT - GAP,
        )


def desktop_legends() -> dict[int, str]:
    """The original MX Keys has no HID++ layout feature. Use the desktop's
    primary keymap for the printable keys (Linux keycodes plus GDK's offset)."""
    display = Gdk.Display.get_default()
    # Other GDK backends (e.g. Broadway) do not use evdev keycodes.
    if display is None or display.__gtype__.name not in ("GdkX11Display", "GdkWaylandDisplay"):
        return {}
    keymap = Gdk.Keymap.get_for_display(display)
    labels = {}
    for code in (*range(2, 14), *range(16, 28), *range(30, 42), *range(43, 54), 86):
        ok, keyval, *_rest = keymap.translate_keyboard_state(code + 8, Gdk.ModifierType(0), 0)
        char = Gdk.keyval_to_unicode(keyval) if ok else 0
        if char and chr(char).isprintable():
            label = chr(char)
            labels[code] = label.upper() if label.isascii() else label
    return labels


def layout(legends: dict[int, str]) -> tuple[Key, ...]:
    """Place every key, keeping unsupported keys as part of the picture."""
    keys = [Key("esc", 0, 0, 2)]
    keys.extend(Key(f"F{i}", i + 1, 0, cid=cid) for i, cid in enumerate(FUNCTIONS, 1))
    keys.append(Key("", 14, 0, cid=233))
    keys.extend(Key(str(i + 1), NAV_X + i, 0, cid=cid) for i, cid in enumerate(EASY_SWITCH))
    keys.extend(Key("", PAD_X + i, 0, cid=cid) for i, cid in enumerate(KEYPAD))

    # On Italian ISO, for example, the key next to Enter is ù and < is by Shift.
    iso = legends.get(43, "\\") != "\\"

    def row(y, x, labels, first=1, last=1):
        for i, label in enumerate(labels):
            width = first if i == 0 else last if i == len(labels) - 1 else 1
            keys.append(Key(label, x, y, width))
            x += width

    def letters(start, fallback):
        return [legends.get(start + i, char) for i, char in enumerate(fallback)]

    row(1, 0, [legends.get(41, "`"), *letters(2, "1234567890-="), "⌫"], last=2)
    row(2, 0, ["tab", *letters(16, "QWERTYUIOP[]")], first=1.5)
    row(3, 0, ["caps lock", *letters(30, "ASDFGHJKL;'")], first=1.75)
    if iso:
        keys.extend((Key(legends[43], 12.75, 3), Key("↵", 13.75, 2, 1.25, 2)))
    else:
        keys.extend((Key("\\", 13.5, 2, 1.5), Key("enter", 12.75, 3, 2.25)))
    extra = [legends.get(86, "<")] if iso else []
    row(4, 0, ["⇧", *extra, *letters(44, "ZXCVBNM,./"), "⇧"], first=1.25 if iso else 2.25, last=2.75)
    for x, label in zip((0, 1.5, 3, 4.5, 10.5, 12, 13.5), ("ctrl", "start", "alt", "", "alt gr", "fn", "ctrl")):
        keys.append(Key(label, x, 5, 1.5 if label else 6))

    row(1, NAV_X, ("ins", "home", "pg up"))
    row(2, NAV_X, ("del", "end", "pg dn"))
    keys.append(Key("↑", NAV_X + 1, 4))
    keys.extend(Key(label, NAV_X + i, 5, cid=cid) for i, (label, cid) in enumerate(zip("←↓→", (LEFT, None, RIGHT))))
    row(1, PAD_X, ("num", "/", "×", "−"))
    for y, digits in enumerate(("789", "456", "123"), 2):
        row(y, PAD_X, digits)
    keys.extend((Key("+", PAD_X + 3, 2, 1, 2), Key("enter", PAD_X + 3, 4, 1, 2)))
    row(5, PAD_X, ("0", "."), first=2)
    return tuple(keys)


def transform(width, height):
    """Common scale and origin for both drawing and hit-testing."""
    w, h = SIZE
    scale = min(width / w, height / h)
    return (width - w * scale) / 2, (height - h * scale) / 2, scale


def key_at(keys, width, height, x, y):
    dx, dy, scale = transform(width, height)
    if scale > 0:
        x, y = (x - dx) / scale, (y - dy) / scale
        for key in keys:
            left, top, w, h = key.rect
            if left <= x < left + w and top <= y < top + h:
                return key.cid
    return None
