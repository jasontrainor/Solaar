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

"""A small window to choose a key or combination for a mapping, by pressing it
or, for those the desktop keeps to itself (Alt+Tab, Super...), from a list.
"""

from __future__ import annotations

from enum import Enum
from typing import Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402
from logitech_receiver import button_keys  # NOQA: E402

from solaar.i18n import _  # NOQA: E402


class GtkSignal(Enum):
    CHANGED = "changed"
    KEY_PRESS_EVENT = "key-press-event"
    KEY_RELEASE_EVENT = "key-release-event"
    RESPONSE = "response"
    TOGGLED = "toggled"


_X11_KEYCODE_OFFSET = 8  # GDK key codes are Linux ones plus this, on Wayland too
_LEFT_MODIFIERS = (0x01, 0x02, 0x04, 0x08)


class KeyDialog(Gtk.Dialog):
    """Calls on_chosen(code, media) with a key combination (media None), or with a
    media key's HID consumer usage (code None)."""

    def __init__(
        self,
        parent,
        title: str,
        code: int | None,
        on_chosen: Callable[[int | None, int | None], None],
        *,
        key_name: Callable[[int], str] = button_keys.key_name,
    ) -> None:
        super().__init__(title=title, transient_for=parent, modal=True, destroy_with_parent=True)
        self._on_chosen = on_chosen
        self._key_name = key_name
        self._code = code or 0
        self._media: int | None = None
        self._down = 0  # modifiers being held
        self._syncing = False
        self.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        self._assign = self.add_button(_("Assign"), Gtk.ResponseType.OK)
        self._assign.get_style_context().add_class("suggested-action")

        box = self.get_content_area()
        box.set_border_width(16)
        box.set_spacing(12)
        self._shown = Gtk.Label()
        self._shown.set_size_request(360, 56)
        box.pack_start(self._shown, False, False, 0)
        hint = Gtk.Label(
            label=_("Press the key or combination you want, or choose it here if the desktop reacts to it instead:")
        )
        hint.set_line_wrap(True)
        hint.set_max_width_chars(48)
        box.pack_start(hint, False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.set_halign(Gtk.Align.CENTER)
        self._toggles: dict[int, Gtk.ToggleButton] = {}
        for bit in _LEFT_MODIFIERS:
            toggle = self._toggles[bit] = Gtk.ToggleButton(label=button_keys.MODIFIERS[bit][0])
            toggle.connect(GtkSignal.TOGGLED.value, self._on_picked)
            row.pack_start(toggle, False, False, 0)
        self._key = Gtk.ComboBoxText()
        self._key.append("0", _("No other key"))
        for usage in button_keys.KEYS:
            self._key.append(str(usage), self._key_name(usage))
        self._key.set_wrap_width(6)  # a grid, as there are about a hundred
        self._key.connect(GtkSignal.CHANGED.value, self._on_picked)
        row.pack_start(self._key, False, False, 0)
        box.pack_start(row, False, False, 0)

        self.connect(GtkSignal.KEY_PRESS_EVENT.value, self._on_key_press)
        self.connect(GtkSignal.KEY_RELEASE_EVENT.value, self._on_key_release)
        self.connect(GtkSignal.RESPONSE.value, self._on_response)
        self._show()
        self.show_all()

    def _show(self) -> None:
        name = button_keys.MEDIA[self._media][0] if self._media else self._key_name(self._code)
        self._shown.set_markup(
            f"<span size='x-large' weight='bold'>{GLib.markup_escape_text(name or _('Press a key…'))}</span>"
        )
        self._assign.set_sensitive(bool(name))
        self._syncing = True
        for bit, toggle in self._toggles.items():
            toggle.set_active(bool((self._code >> 8) & bit))
        self._key.set_active_id(str(self._code & 0xFF))
        self._syncing = False

    def _on_key_press(self, _w, event) -> bool:
        evdev_code = event.hardware_keycode - _X11_KEYCODE_OFFSET
        modifier = button_keys.modifier_from_evdev(evdev_code)
        usage = button_keys.usage_from_evdev(evdev_code)
        media = button_keys.media_from_evdev(evdev_code)
        if modifier:
            self._down |= modifier
            self._code, self._media = self._down << 8, None
        elif usage:
            self._code, self._media = self._down << 8 | usage, None
        elif media:
            self._code, self._media = 0, media
        else:
            return True
        self._show()
        return True  # even Enter, Tab and Esc, which can be assigned too

    def _on_key_release(self, _w, event) -> bool:
        self._down &= ~button_keys.modifier_from_evdev(event.hardware_keycode - _X11_KEYCODE_OFFSET)
        return True

    def _on_picked(self, _w) -> None:
        if self._syncing:
            return
        modifiers = sum(bit for bit, toggle in self._toggles.items() if toggle.get_active())
        modifiers |= (self._code >> 8) & 0xF0  # right-hand ones have no toggle, so can only be pressed
        self._code, self._media = modifiers << 8 | int(self._key.get_active_id() or 0), None
        self._show()

    def _on_response(self, _w, response) -> None:
        code, media = self._code or None, self._media
        self.destroy()
        if response == Gtk.ResponseType.OK and (code or media):
            self._on_chosen(code, media)
