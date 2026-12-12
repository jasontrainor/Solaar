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

"""The list of receivers and devices at the side of the main window.

Shows a TreeStore (see window.Column): receivers at the top level with their
devices below them, or devices at the top level if they're connected directly.
"""

from __future__ import annotations

from enum import Enum
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # NOQA: E402
from gi.repository import Pango  # NOQA: E402

from solaar.i18n import _  # NOQA: E402

from . import style  # NOQA: E402
from .device_picture import DevicePicture  # NOQA: E402


class GtkSignal(Enum):
    ROW_CHANGED = "row-changed"
    ROW_DELETED = "row-deleted"
    ROW_INSERTED = "row-inserted"
    ROW_SELECTED = "row-selected"


_ICON_SIZE = Gtk.IconSize.MENU


class _Row(Gtk.ListBoxRow):
    def __init__(self, key: tuple, device) -> None:
        super().__init__()
        self.key = key  # path and number
        self.is_receiver = device is None or device.kind is None
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._picture = None
        if self.is_receiver:
            self.set_margin_top(6)
        else:
            self._picture = DevicePicture(52, 38, small=True)
            box.pack_start(self._picture, False, False, 0)
        self._name = Gtk.Label(xalign=0.0)
        self._name.set_ellipsize(Pango.EllipsizeMode.END)
        self._status = Gtk.Label(xalign=0.0)
        self._status_icon = Gtk.Image()
        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        status.pack_start(self._status_icon, False, False, 0)
        status.pack_start(self._status, False, False, 0)
        style.add(self._status, "dim-label")
        if self.is_receiver:
            style.add(self._name, "dim-label")
            box.pack_start(self._name, True, True, 0)
            box.pack_end(status, False, False, 0)
        else:
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text.set_valign(Gtk.Align.CENTER)
            text.pack_start(self._name, False, False, 0)
            text.pack_start(status, False, False, 0)
            box.pack_start(text, True, True, 0)
        self.add(box)
        self.show_all()

    def show_values(self, name, online, status_text, status_icon, device) -> None:
        self._name.set_text(name or "")
        self._name.set_tooltip_text(name)
        if not self.is_receiver:
            if not online:  # the battery level, if there is one, is the last known
                status_text = _("Offline") + (f" · {status_text}" if status_text else "")
            self._picture.set_device(device)
            style.set_if(self._name, "dim-label", not online)
        self._status.set_text(status_text or "")
        self._status_icon.set_visible(bool(status_icon))
        if status_icon:
            self._status_icon.set_from_icon_name(status_icon, _ICON_SIZE)


class DeviceList(Gtk.ListBox):
    """Calls on_select(iter) when another row is selected, with None for no row."""

    def __init__(self, model: Gtk.TreeStore, columns, on_select: Callable) -> None:
        super().__init__()
        self._model = model
        self._columns = columns
        self._on_select = on_select
        self._rebuilding = False
        self.set_selection_mode(Gtk.SelectionMode.SINGLE)
        style.add(self, style.DEVICES)
        self.connect(GtkSignal.ROW_SELECTED.value, self._on_row_selected)
        model.connect(GtkSignal.ROW_INSERTED.value, lambda *_a: self._rebuild())
        model.connect(GtkSignal.ROW_DELETED.value, lambda *_a: self._rebuild())
        model.connect(GtkSignal.ROW_CHANGED.value, self._on_row_changed)

    def _iters(self):
        """Every row of the model in the order shown, without separators."""

        def walk(item):
            while item:
                if self._model.get_value(item, self._columns.PATH) is not None:
                    yield item
                yield from walk(self._model.iter_children(item))
                item = self._model.iter_next(item)

        return walk(self._model.get_iter_first())

    def _key(self, item) -> tuple:
        return self._model.get_value(item, self._columns.PATH), self._model.get_value(item, self._columns.NUMBER)

    def _row(self, key: tuple) -> _Row | None:
        return next((row for row in self.get_children() if row.key == key), None)

    def _rebuild(self) -> None:
        """Match the rows to the model, keeping the ones that are still right."""
        c = self._columns
        rows = {row.key: row for row in self.get_children()}
        self._rebuilding = True  # rows get selected and unselected along the way
        selected = self.get_selected_row()
        items = list(self._iters())
        wanted = []
        for item in items:
            key, device = self._key(item), self._model.get_value(item, c.DEVICE)
            row = rows.get(key)
            if row is None or row.is_receiver != (device is None or device.kind is None):
                row = _Row(key, device)
            wanted.append(row)
        for row in rows.values():
            if row not in wanted:
                self.remove(row)
        for i, (item, row) in enumerate(zip(items, wanted)):
            if row.get_index() != i:
                if row.get_parent() is not None:
                    self.remove(row)
                self.insert(row, i)
            self._show(item, row)
        if selected in wanted:
            self.select_row(selected)
        self._rebuilding = False
        if selected is not None and selected not in wanted:
            self.unselect_all()
            self._on_select(None)

    def _show(self, item, row: _Row) -> None:
        c = self._columns
        row.show_values(*(self._model.get_value(item, i) for i in (c.NAME, c.ACTIVE, c.STATUS_TEXT, c.STATUS_ICON, c.DEVICE)))

    def _on_row_changed(self, _model, _path, item) -> None:
        row = self._row(self._key(item))
        if row is not None:
            self._show(item, row)

    def _on_row_selected(self, _list, _row) -> None:
        if not self._rebuilding:
            self._on_select(self.get_selected_iter())

    def get_selected_iter(self):
        row = self.get_selected_row()
        return next((item for item in self._iters() if self._key(item) == row.key), None) if row else None

    def select_iter(self, item) -> None:
        self.select_row(self._row(self._key(item)))

    def refresh_device(self, device) -> None:
        """Redraw a device's picture, e.g. after its colors changed."""
        for item in self._iters():
            if self._model.get_value(item, self._columns.DEVICE) is device:
                self._on_row_changed(None, None, item)
