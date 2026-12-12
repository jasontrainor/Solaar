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

"""The button mapping window: a picture of the mouse, with a line from each button
to a box where its action is chosen.

The window works on a ButtonSource (see control.py), not on a Solaar setting.
"""

from __future__ import annotations

from enum import Enum
from typing import Hashable

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import GLib  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402

from solaar.i18n import _  # NOQA: E402

from .. import style  # NOQA: E402
from . import models  # NOQA: E402
from .key_dialog import KeyDialog  # NOQA: E402


class GtkSignal(Enum):
    BUTTON_PRESS_EVENT = "button-press-event"
    CHANGED = "changed"
    CLICKED = "clicked"
    DELETE_EVENT = "delete-event"
    DRAW = "draw"
    ENTER_NOTIFY_EVENT = "enter-notify-event"
    KEY_PRESS_EVENT = "key-press-event"
    LEAVE_NOTIFY_EVENT = "leave-notify-event"
    MOTION_NOTIFY_EVENT = "motion-notify-event"
    SCROLL_EVENT = "scroll-event"


PICTURE_WIDTH = 440  # the least room the picture gets, including the lines
PICTURE_HEIGHT = 540
PICTURE_MARGIN = 45  # each side, where the lines bend towards their boxes
BOX_WIDTH = 210
PICK_KEY = "key"  # id of the choice that opens the key dialog


def _rgb(color: int) -> tuple[float, float, float]:
    return ((color >> 16) & 0xFF) / 255, ((color >> 8) & 0xFF) / 255, (color & 0xFF) / 255


def draw_mouse(cr, model: models.MouseModel, light: list[int] | None = None, plain: bool = False) -> None:
    """Draw the mouse in the model's own coordinates. `light` holds the colors of its
    light from left to right, if they are known. `plain` leaves out the lettering."""
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    for shape in model.shapes:
        cr.new_path()
        models.trace(cr, shape.path)
        x1, y1, x2, y2 = cr.path_extents()
        if shape.is_light and light:
            fill = cairo.LinearGradient(x1, 0, x2, 0)
            for i, color in enumerate(light):
                fill.add_color_stop_rgb(i / max(1, len(light) - 1), *_rgb(color))
            cr.set_source(fill)
            cr.fill_preserve()
        elif "Z" in shape.path:
            fill = cairo.LinearGradient(0, y1, 0, y2)
            fill.add_color_stop_rgb(0, *_rgb(shape.top))
            fill.add_color_stop_rgb(1, *_rgb(shape.bottom))
            cr.set_source(fill)
            cr.fill_preserve()
        if shape.line is not None:
            cr.set_source_rgb(*_rgb(shape.line))
            cr.set_line_width(shape.width)
            cr.stroke()
    cr.new_path()
    if plain:
        return
    cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(19)
    cr.set_source_rgb(0.08, 0.08, 0.09)
    for text, x, y in model.labels:
        extents = cr.text_extents(text)
        cr.move_to(x - extents.width / 2 - extents.x_bearing, y - extents.height / 2 - extents.y_bearing)
        cr.show_text(text)


class _ButtonBox(Gtk.EventBox):
    """One button: its name and the choice of what it does."""

    def __init__(self, view, slot: int, spot: models.Spot | None) -> None:
        super().__init__()
        self.slot = slot
        self.spot = spot
        self._view = view
        self._syncing = False
        self._values: list[int] = []

        title = Gtk.Label(xalign=0.0)
        if spot is None:
            title.set_text(view.source.label(slot))
        elif spot.badge:
            title.set_markup(f"<b>{GLib.markup_escape_text(spot.badge)}</b>  {GLib.markup_escape_text(spot.name)}")
        else:
            title.set_text(spot.name)
        self.combo = Gtk.ComboBoxText()
        self.combo.connect(GtkSignal.CHANGED.value, self._on_changed)
        # Scrolling past a box must not change a button by accident
        self.combo.connect(GtkSignal.SCROLL_EVENT.value, lambda *_a: True)
        self.combo.get_accessible().set_name(title.get_text())

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        inner.pack_start(title, False, False, 0)
        inner.pack_start(self.combo, False, False, 0)
        self.add(inner)
        self.set_size_request(BOX_WIDTH, -1)
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect(GtkSignal.ENTER_NOTIFY_EVENT.value, lambda *_a: view.hover(slot))
        self.connect(GtkSignal.LEAVE_NOTIFY_EVENT.value, self._on_leave)

    def _on_leave(self, _w, event) -> None:
        if event.detail != Gdk.NotifyType.INFERIOR:  # still inside, over the combo box
            self._view.hover(None)

    def show_value(self, value: int | None) -> None:
        """Show `value` without it counting as a choice made by the user."""
        self._syncing = True
        choices = self._view.source.choices(self.slot)
        values = [v for v, _name in choices]
        if values != self._values:
            self.combo.remove_all()
            self.combo.append(PICK_KEY, _("Key or shortcut…"))
            for v, name in choices:
                self.combo.append(str(v), name)
            self._values = values
        if value is None:
            self.combo.set_active(-1)
        else:
            self.combo.set_active_id(str(value))
        self._syncing = False

    def _on_changed(self, combo) -> None:
        chosen = combo.get_active_id()
        if self._syncing or chosen is None:
            return
        if chosen == PICK_KEY:
            GLib.idle_add(self._view.pick_key, self.slot)  # once the list has closed
        else:
            self._view.choose(self.slot, int(chosen))


class MouseButtonsView(Gtk.Box):
    def __init__(self, source) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.source = source
        self._hovered: int | None = None
        self.model = models.model_for(source.device)
        self.placed = self.model.place(source.slots, source.factory)

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.boxes: dict[int, _ButtonBox] = {}
        # top to bottom in the order of the buttons on the mouse, so no lines cross
        for slot in sorted(self.placed, key=lambda s: self.placed[s].anchor[1]):
            spot = self.placed[slot]
            self._add_box(left if spot.side == models.LEFT else right, slot, spot)
        unplaced = [s for s in source.slots if s not in self.placed]
        for slot in unplaced:
            self._add_box(right, slot, None)

        self._picture = Gtk.Box()
        self._picture.set_size_request(PICTURE_WIDTH, PICTURE_HEIGHT)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        row.pack_start(left, False, False, 0)
        row.pack_start(self._picture, True, True, 0)
        row.pack_start(right, False, False, 0)
        # The lines run from the boxes into the picture, so one area draws both
        self._area = Gtk.EventBox()
        self._area.set_app_paintable(True)
        self._area.add_events(
            Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self._area.add(row)
        self._area.connect(GtkSignal.DRAW.value, self._on_draw)
        self._area.connect(GtkSignal.MOTION_NOTIFY_EVENT.value, self._on_motion)
        self._area.connect(GtkSignal.BUTTON_PRESS_EVENT.value, self._on_press)
        self.pack_start(self._area, True, True, 0)

        self._message = Gtk.Label(xalign=0.0)
        self._message.set_line_wrap(True)
        self._message.set_max_width_chars(60)
        self._reset = Gtk.Button(label=_("Reset all to default"))
        self._reset.connect(GtkSignal.CLICKED.value, self._on_reset)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.pack_start(self._message, True, True, 0)
        footer.pack_end(self._reset, False, False, 0)
        self.pack_start(footer, False, False, 0)
        self.refresh()

    def _add_box(self, column, slot, spot) -> None:
        box = _ButtonBox(self, slot, spot)
        self.boxes[slot] = box
        column.pack_start(box, True, False, 0)

    # ---- state ----

    def refresh(self) -> None:
        """Show the mouse's current mapping."""
        values = self.source.values
        for slot, box in self.boxes.items():
            box.show_value(values.get(slot))
            box.combo.set_sensitive(self.source.usable)
        changed = any(self.source.is_changed(slot) for slot in self.boxes)
        self._reset.set_sensitive(self.source.usable and changed)
        self._message.set_text(self.source.hint if self.source.usable else self.source.unusable_reason)
        self._area.queue_draw()

    def choose(self, slot: int, value: int) -> None:
        if value == self.source.values.get(slot):
            return
        problem = self.source.problem_with({slot: value})
        if problem:
            self.refresh()
            self._message.set_text(problem)
            return
        self.source.write({slot: value})

    def pick_key(self, slot: int) -> bool:
        self.refresh()  # back to the current action, in case this is cancelled
        spot = self.placed.get(slot)
        name = " ".join(filter(None, (spot.badge, spot.name))) if spot else self.source.label(slot)

        def chosen(code, media):
            self.choose(slot, self.source.key_value(code, media))

        KeyDialog(self.get_toplevel(), _("Key for %s") % name, self.source.key_code(slot), chosen)
        return False

    def _on_reset(self, _btn) -> None:
        defaults = {slot: self.source.default(slot) for slot in self.boxes if self.source.is_changed(slot)}
        problem = self.source.problem_with(defaults)
        if problem:
            self._message.set_text(problem)
            return
        self.source.write(defaults)

    def hover(self, slot: int | None) -> None:
        if slot != self._hovered:
            self._hovered = slot
            self._area.queue_draw()

    # ---- the picture ----

    def _transform(self) -> tuple[float, float, float]:
        """Offset and scale from the model's coordinates to the drawing area's."""
        a = self._picture.get_allocation()
        origin = self._picture.translate_coordinates(self._area, 0, 0) or (0, 0)
        left, top, width, height = self.model.bounds
        scale = min((a.width - 2 * PICTURE_MARGIN) / width, a.height / height)
        x = origin[0] + (a.width - width * scale) / 2 - left * scale
        y = origin[1] + (a.height - height * scale) / 2 - top * scale
        return x, y, scale

    def _slot_at(self, event) -> int | None:
        if event.window != self._area.get_window():  # over one of the boxes
            return None
        x, y, scale = self._transform()
        return self.model.spot_slot_at(self.placed, (event.x - x) / scale, (event.y - y) / scale)

    def _on_motion(self, _w, event) -> bool:
        if event.window == self._area.get_window():
            slot = self._slot_at(event)
            self.hover(slot)
            cursor = Gdk.Cursor.new_from_name(self.get_display(), "pointer") if slot is not None else None
            event.window.set_cursor(cursor)
        return False

    def _on_press(self, _w, event) -> bool:
        slot = self._slot_at(event) if event.button == 1 else None
        if slot is None or not self.source.usable:
            return False
        self.boxes[slot].combo.grab_focus()
        self.boxes[slot].combo.popup()
        return True

    def _on_draw(self, area, cr) -> bool:
        x, y, scale = self._transform()
        style = area.get_style_context()
        fg = style.get_color(Gtk.StateFlags.NORMAL)
        found, accent = style.lookup_color("theme_selected_bg_color")
        if not found:
            accent = Gdk.RGBA(0.2, 0.52, 0.89, 1.0)

        cr.save()
        cr.translate(x, y)
        cr.scale(scale, scale)
        draw_mouse(cr, self.model)
        if self._hovered in self.placed:
            cr.new_path()
            models.trace(cr, self.placed[self._hovered].area)
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.65)
            cr.fill()
        cr.restore()

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        picture_x = self._picture.translate_coordinates(area, 0, 0)[0]
        picture_width = self._picture.get_allocated_width()
        # the highlighted line last, so it's on top
        for slot in sorted(self.placed, key=lambda s: s == self._hovered):
            spot, box = self.placed[slot], self.boxes[slot]
            ax, ay = x + spot.anchor[0] * scale, y + spot.anchor[1] * scale
            by = box.combo.translate_coordinates(area, 0, 0)[1] + box.combo.get_allocated_height() / 2
            if spot.side == models.LEFT:
                bx, bend = picture_x + 6, picture_x + PICTURE_MARGIN
            else:
                bx, bend = picture_x + picture_width - 6, picture_x + picture_width - PICTURE_MARGIN
            highlighted = slot == self._hovered
            points = ((bx, by), (bend, ay), (ax, ay))
            # a dark edge keeps the line readable on both the mouse and the window
            for width, color in (
                (4.5 if highlighted else 3.2, (0.0, 0.0, 0.0, 0.35)),
                (2.4 if highlighted else 1.3, None),
            ):
                if color is None:
                    color = (accent.red, accent.green, accent.blue, 1.0)
                elif fg.red + fg.green + fg.blue < 1.5:
                    color = (1.0, 1.0, 1.0, 0.35)
                cr.set_source_rgba(*color)
                cr.set_line_width(width)
                cr.move_to(*points[0])
                for p in points[1:]:
                    cr.line_to(*p)
                cr.stroke()
            # a filled dot marks a button that has been changed
            cr.arc(ax, ay, 5 if highlighted else 4, 0, 6.2832)
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 1.0)
            if not self.source.is_changed(slot):
                cr.fill_preserve()
                cr.set_source_rgb(1, 1, 1)
                cr.new_path()
                cr.arc(ax, ay, 2.2, 0, 6.2832)
            cr.fill()
        return False


_windows: dict[Hashable, "MouseButtonsWindow"] = {}


class MouseButtonsWindow:
    """One window per mouse and setting."""

    def __init__(self, key: Hashable, source) -> None:
        self._key = key
        self.view = MouseButtonsView(source)
        self._window = style.add(Gtk.Window(), style.WINDOW)
        style.install()
        self._window.set_title(source.title)
        self._window.set_border_width(14)
        self._window.add(self.view)
        self._window.connect(GtkSignal.DELETE_EVENT.value, self._on_delete)
        self._window.connect(GtkSignal.KEY_PRESS_EVENT.value, self._on_key_press)
        self._window.show_all()

    def present(self) -> None:
        self._window.present()

    def close(self) -> None:
        _windows.pop(self._key, None)
        self._window.destroy()

    def _on_delete(self, *_args) -> bool:
        self.close()
        return True

    def _on_key_press(self, _w, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False


def open_window(key: Hashable, source) -> MouseButtonsWindow:
    window = _windows.get(key)
    if window is not None and window.view.source is not source:
        window.close()
        window = None
    if window is None:
        window = _windows[key] = MouseButtonsWindow(key, source)
    window.present()
    return window


def refresh_window(key: Hashable) -> None:
    window = _windows.get(key)
    if window is not None:
        window.view.refresh()
