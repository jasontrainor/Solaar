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

"""Use the device's mapping or lighting editor drawing for its picture, in the
device's own colors where Solaar controls them. Other devices get their icon.
"""

from __future__ import annotations

import dataclasses
import logging
import math

from enum import Enum

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402
from logitech_receiver import rgb_power  # NOQA: E402
from logitech_receiver.settings_templates import is_mx_keys  # NOQA: E402

from . import icons  # NOQA: E402
from .keyboard_mapping.picture import MXKeysPicture  # NOQA: E402
from .mouse_buttons import models  # NOQA: E402
from .mouse_buttons.models import Shape  # NOQA: E402
from .mouse_buttons.window import draw_mouse  # NOQA: E402
from .perkey import binding  # NOQA: E402
from .perkey.canvas import KeyboardCanvas  # NOQA: E402
from .perkey.layouts import layout_for  # NOQA: E402

logger = logging.getLogger(__name__)

PER_KEY = "per-key-lighting"
_PER_KEY_FEATURE = 0x8081
_STATIC = 0x01  # ID of the lighting effect that shows one color
_NUMPAD_ZONES = [80, 95]
_SMALL_KEYBOARDS = ("TKL", "MINI", "K380", "60", "65")  # in names of keyboards without a numpad


# A small USB receiver, plug up
_RECEIVER = models.MouseModel(
    bounds=(0, 0, 200, 260),
    shapes=(
        Shape("M 42 8 L 158 8 L 158 120 L 42 120 Z", 0xB9BDC4, 0x8A8E95),
        Shape("M 62 34 L 88 34 L 88 60 L 62 60 Z", 0x3A3D42, 0x2A2C30, None),
        Shape("M 112 34 L 138 34 L 138 60 L 112 60 Z", 0x3A3D42, 0x2A2C30, None),
        Shape(
            "M 14 130 Q 14 112 32 112 L 168 112 Q 186 112 186 130 L 186 222 Q 186 250 158 250 L 42 250 " "Q 14 250 14 222 Z",
            0x494D53,
            0x2A2D31,
        ),  # fmt: skip
        Shape("M 78 180 L 122 180 L 122 188 L 78 188 Z", 0x6FE08A, 0x6FE08A, None),
    ),
    spots={},
    usual_order=(),
)


class GtkSignal(Enum):
    DRAW = "draw"


def _settings(device) -> list:
    """The device's settings if they have been set up, which happens when it connects.
    device.settings would do that here and now, asking the device about each of them,
    and drawing must never wait for a device."""
    if not getattr(device, "_feature_settings_checked", False):
        return []
    return list(getattr(device, "_settings", None) or [])


def _setting(device, name: str):
    return next((s for s in _settings(device) if s.name == name), None)


def _value(device, setting):
    if setting._value is not None:
        return setting._value
    persister = getattr(device, "persister", None)
    return persister.get(setting.name) if persister else None


def _online(device) -> bool:
    return bool(getattr(device, "online", True))  # receivers have no such state


def light_colors(device) -> tuple[dict[int, int], int]:
    """What Solaar has the device showing: a color for each light (zone), and the
    color of any others. Black where Solaar isn't in control, as it can't know."""
    if device.kind is None or not _online(device):
        return {}, 0
    control = _setting(device, "rgb_control")
    if control is None or _value(device, control) not in (True, 3):
        return {}, 0
    persister = getattr(device, "persister", None)

    def in_use(setting) -> bool:
        return persister is None or persister.get_sensitivity(setting.name) != "ignore"

    for s in _settings(device):
        if s.name.startswith("rgb_zone_") and in_use(s):
            effect = _value(device, s)
            if effect is not None and int(getattr(effect, "ID", 0) or 0) != _STATIC:
                return {}, 0  # an animation, which hides the colors of the keys
    base = max(0, rgb_power.effective_zone_base_color(device))
    per_key = _setting(device, PER_KEY)
    colors = _value(device, per_key) if per_key is not None and in_use(per_key) else None
    if not isinstance(colors, dict):
        return {}, base
    return {int(zone): int(color) if int(color) >= 0 else base for zone, color in colors.items()}, base


def mouse_light(colors: dict[int, int], base: int) -> list[int] | None:
    """Colors of the light strip of a G502 X PLUS, from left to right."""
    if not colors and not base:
        return None
    return [colors.get(zone, base) for zone in (3, 4, 8, 7, 6, 5, 2, 1)]


def _keyboard_canvas(device) -> KeyboardCanvas | MXKeysPicture | None:
    if is_mx_keys(device):
        return MXKeysPicture()
    per_key = _setting(device, PER_KEY)
    names = [str(n) for n in (device.name, getattr(device, "codename", None)) if n]
    if per_key is not None:
        zones = [int(k) for k in per_key.choices]
    else:  # no telling which keys it has, other than from the name
        small = any(part in name.upper().split() for name in names for part in _SMALL_KEYBOARDS)
        zones = [] if small else _NUMPAD_ZONES
    hint = {
        "kind": "keyboard",
        "name": device.name,
        "codename": getattr(device, "codename", None),
        "keyboard_layout": getattr(device, "_keyboard_layout", None),  # only if already known
        "zones": zones,
    }
    layout = layout_for(_PER_KEY_FEATURE, hint)
    if layout is None:
        return None
    if per_key is None:
        zones = [cell.zone_id for cell in layout.cells]
    canvas = KeyboardCanvas()
    # without the row of lights that have no known place
    canvas.set_layout(dataclasses.replace(binding.bind(layout, zones, str), strip=()))
    return canvas


class DevicePicture(Gtk.DrawingArea):
    """Scales to the room it's given. `small` leaves out what would be too small to see."""

    def __init__(self, width: int, height: int, small: bool = False) -> None:
        super().__init__()
        self._device = None
        self._small = small
        self._keyboard: KeyboardCanvas | MXKeysPicture | None = None
        self._drawn_for = None
        self._room = (width, height)
        self.set_size_request(width, height)
        self.connect(GtkSignal.DRAW.value, self._on_draw)

    def set_device(self, device) -> None:
        self._device = device
        # the settings, and so which keys there are, are only known once it has been online
        drawn_for = None
        if device is not None:
            drawn_for = (id(device), _setting(device, PER_KEY) is not None, getattr(device, "_keyboard_layout", None))
        if drawn_for != self._drawn_for:
            self._drawn_for = drawn_for
            self._keyboard = None
            if device is not None and str(device.kind).lower() == "keyboard":
                try:
                    self._keyboard = _keyboard_canvas(device)
                except Exception as e:
                    logger.warning("no picture for %s: %r", device, e)
        self.queue_draw()

    def _model(self) -> models.MouseModel | None:
        """The drawing to use, for anything but a keyboard."""
        if self._device.kind is None:
            return _RECEIVER
        return models.model_for(self._device) if str(self._device.kind).lower() == "mouse" else None

    def _on_draw(self, _w, cr) -> bool:
        device = self._device
        if device is None:
            return False
        width, height = self.get_allocated_width(), self.get_allocated_height()
        model = self._model()
        if model is not None:
            left, top, w, h = model.bounds
        elif self._keyboard is not None:
            left, top = 0, 0
            w, h = self._keyboard.picture_size
        else:
            self._draw_icon(cr, width, height)
            return False
        scale = min(width / w, height / h)
        cr.translate((width - w * scale) / 2, (height - h * scale) / 2)
        cr.scale(scale, scale)
        cr.translate(-left, -top)
        faded = not _online(device)
        if faded:
            cr.push_group()
        colors, base = light_colors(device)
        if model is not None:
            draw_mouse(cr, model, light=mouse_light(colors, base), plain=self._small)
        elif isinstance(self._keyboard, MXKeysPicture):
            self._keyboard.draw_picture(cr, legends=not self._small)
        else:
            # every key needs a color here, as "no color" is only for the editor
            self._keyboard.set_colors({z: colors.get(z, base) for z in self._keyboard.zones})
            self._keyboard.draw_picture(cr, legends=not self._small)
        if faded:
            cr.pop_group_to_source()
            cr.paint_with_alpha(0.45)
        return False

    def _draw_icon(self, cr, width: int, height: int) -> None:
        name = icons.device_icon_name(self._device.name, self._device.kind)
        if name is None:
            return
        size = min(width, height, 128)
        if not self._small:  # icons are drawn for the desktop's theme, which may not suit the dark banner
            size *= 0.75
            cr.set_source_rgb(0.80, 0.82, 0.85)
            cr.arc(width / 2, height / 2, size * 0.66, 0, 2 * math.pi)
            cr.fill()
        size = int(size)
        scale = self.get_scale_factor()
        theme = Gtk.IconTheme.get_default()
        surface = theme.load_surface(name, size, scale, self.get_window(), Gtk.IconLookupFlags.FORCE_SIZE)
        Gtk.render_icon_surface(self.get_style_context(), cr, surface, (width - size) / 2, (height - size) / 2)


class BatteryGauge(Gtk.DrawingArea):
    """A battery filled to its level. Drawn here, as the icons of a light desktop
    theme would be lost on the dark banner."""

    def __init__(self) -> None:
        super().__init__()
        self._level: int | None = None
        self._charging = False
        self.set_size_request(26, 14)
        self.set_valign(Gtk.Align.CENTER)
        self.connect(GtkSignal.DRAW.value, self._on_draw)

    def show_level(self, level, charging) -> None:
        self._level = None if level is None else max(0, min(100, int(level)))
        self._charging = bool(charging)
        self.queue_draw()

    def _on_draw(self, _w, cr) -> bool:
        cr.set_source_rgb(0.91, 0.92, 0.93)
        cr.set_line_width(1.5)
        cr.rectangle(0.75, 0.75, 21.5, 12.5)
        cr.stroke()
        cr.rectangle(23.5, 4, 2, 6)
        cr.fill()
        if self._level is not None:
            if self._charging:
                cr.set_source_rgb(0.44, 0.88, 0.54)
            elif self._level <= 15:
                cr.set_source_rgb(0.95, 0.36, 0.30)
            cr.rectangle(3, 3, 17 * self._level / 100, 8)
            cr.fill()
        if self._charging:  # a lightning bolt
            cr.move_to(13, 1.5)
            for x, y in ((8, 7.6), (11, 7.6), (10, 12.5), (15, 6.4), (12, 6.4)):
                cr.line_to(x, y)
            cr.close_path()
            cr.set_source_rgb(0.09, 0.09, 0.11)
            cr.set_line_width(2)
            cr.stroke_preserve()
            cr.set_source_rgb(1, 1, 1)
            cr.fill()
        return False


class DevicePictureButton(Gtk.EventBox):
    """A device picture that can be clicked when there is something to open."""

    def __init__(self, picture: DevicePicture, on_click) -> None:
        super().__init__()
        self._can_click = False
        self.set_visible_window(False)
        self.add(picture)
        self.connect("button-release-event", lambda _w, e: self._can_click and e.button == 1 and bool(on_click()))
        self.connect("enter-notify-event", self._on_enter)
        self.connect("leave-notify-event", lambda *_a: self._set_cursor(None))

    def set_action(self, tooltip: str | None) -> None:
        """What a click does, or None if it does nothing."""
        self._can_click = tooltip is not None
        self.set_tooltip_text(tooltip)

    def _on_enter(self, *_args) -> None:
        self._set_cursor("pointer" if self._can_click else None)

    def _set_cursor(self, name: str | None) -> None:
        window = self.get_window()
        if window is not None:
            window.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), name) if name else None)
