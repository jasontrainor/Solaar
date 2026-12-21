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

"""Settings row and writes for the MX Keys map."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # NOQA: E402

from solaar.i18n import _  # NOQA: E402
from solaar.i18n import ngettext  # NOQA: E402

from .. import config_panel  # NOQA: E402
from .window import MappingWindow  # NOQA: E402


class KeyboardMappingControl(Gtk.Box, config_panel.Control):
    def __init__(self, sbox):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.init(sbox, None)
        self.window = None
        self.summary = Gtk.Label()
        self.add(self.summary)
        button = Gtk.Button(label=_("Map keys…"))
        button.connect("clicked", lambda _button: self.open_window())
        self.add(button)
        self.connect("notify::sensitive", self._refresh)
        sbox._failed.connect("notify::visible", self._refresh)
        self.connect("destroy", self._close)

    @property
    def setting(self):
        # The panel replaces the setting when a device reconnects.
        return self.sbox.setting

    @property
    def usable(self):
        return self.get_sensitive() and self.setting._device.online and self.setting._value is not None

    @property
    def changed(self):
        return {int(cid) for cid in self.setting.choices if self.get_value().get(cid, 0)}

    def get_value(self):
        return self.setting._value or {}

    def set_value(self, value):
        self._refresh()

    def _refresh(self, *_args):
        count = len(self.changed)
        self.summary.set_text(ngettext("%d key changed", "%d keys changed", count) % count if count else _("All default"))
        if self.window:
            self.window.refresh()

    def write(self, value, cid=None):
        if self.usable:
            config_panel._write_async(self.setting, value, self.sbox, sensitive=None, key=cid)

    def open_window(self):
        if self.window is None:
            self.window = MappingWindow(self)
            self.window.connect("destroy", self._closed)
        self.window.refresh()
        self.window.present()

    def _closed(self, _window):
        self.window = None

    def _close(self, _control):
        if self.window:
            self.window.destroy()
