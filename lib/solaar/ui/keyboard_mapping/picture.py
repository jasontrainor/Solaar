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

"""Scalable graphite MX Keys drawing shared by the device list, banner and key editor."""

from __future__ import annotations

import math

import cairo

from ..mouse_buttons.models import trace
from . import mx_keys as mx

# Keycap glyphs in a 24 x 20 box. Draw the icons, since the user's font might
# not include the media, backlight, Easy-Switch or application symbols.
_SPEAKER = "M 2 7 L 6 7 11 3 11 17 6 13 2 13 Z "
_BACKLIGHT = "M 3 13 L 21 13 21 17 3 17 Z M 12 9 L 12 4 M 6 10 L 4 7 M 18 10 L 20 7 "
_ICONS = {
    224: "M 3 3 L 15 3 15 7 M 6 13 L 3 13 3 3 M 8 8 L 21 8 21 17 8 17 Z",
    225: "M 4 2 L 10 2 10 8 4 8 Z M 14 2 L 20 2 20 8 14 8 Z M 4 12 L 10 12 10 18 4 18 Z M 14 12 L 20 12 20 18 14 18 Z",
    110: "M 2 3 L 22 3 22 16 2 16 Z M 2 7 L 22 7 M 9 19 L 15 19",
    226: _BACKLIGHT,
    227: _BACKLIGHT + "M 8 6 L 7 3 M 16 6 L 17 3",
    228: "M 4 3 L 4 17 M 19 3 L 7 10 19 17 Z",
    229: "M 3 3 L 3 17 13 10 Z M 16 3 L 16 17 M 21 3 L 21 17",
    230: "M 20 3 L 20 17 M 5 3 L 17 10 5 17 Z",
    231: _SPEAKER + "M 15 7 L 21 13 M 21 7 L 15 13",
    232: _SPEAKER + "M 15 6 Q 19 10 15 14",
    233: _SPEAKER + "M 15 6 Q 19 10 15 14 M 19 3 Q 26 10 19 17",
    10: "M 5 1 L 19 1 19 19 5 19 Z M 5 7 L 19 7 M 5 13 L 19 13 M 10 7 L 10 19 M 14 7 L 14 19",
    191: "M 2 6 L 8 6 10 3 15 3 17 6 22 6 22 17 2 17 Z",
    234: "M 4 2 L 20 2 20 18 4 18 Z M 8 6 L 16 6 M 8 10 L 16 10 M 8 14 L 13 14",
    111: "M 5 8 L 19 8 19 18 5 18 Z M 8 8 L 8 5 C 8 0 16 0 16 5 L 16 8 M 12 12 L 12 14",
}


def _rgb(c):
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


def _rect(cr, x, y, w, h, radius):
    cr.new_sub_path()
    left, right = x + radius, x + w - radius
    top, bottom = y + radius, y + h - radius
    for i, (cx, cy) in enumerate(((right, bottom), (left, bottom), (left, top), (right, top))):
        cr.arc(cx, cy, radius, i * math.pi / 2, (i + 1) * math.pi / 2)
    cr.close_path()


def _keycap(cr, x, y, w, h, radius, iso_enter):
    if not iso_enter:
        _rect(cr, x, y, w, h, radius)
        return
    # ISO Enter extends a quarter unit into the row above the home row.
    left = x - mx.UNIT / 4
    cr.new_sub_path()
    cr.arc(x + w - radius, y + h - radius, radius, 0, math.pi / 2)
    cr.arc(x + radius, y + h - radius, radius, math.pi / 2, math.pi)
    inner = mx.UNIT / 4 - radius
    cr.arc_negative(left + radius, y + h - mx.UNIT + inner, inner, 0, -math.pi / 2)
    cr.arc(left + radius, y + h - mx.UNIT - radius, radius, math.pi / 2, math.pi)
    cr.arc(left + radius, y + radius, radius, math.pi, 1.5 * math.pi)
    cr.arc(x + w - radius, y + radius, radius, 1.5 * math.pi, math.tau)
    cr.close_path()


def _surface(cr, y, h, top, bottom, edge, thickness=1):
    gradient = cairo.LinearGradient(0, y, 0, y + h)
    gradient.add_color_stop_rgb(0, *_rgb(top))
    gradient.add_color_stop_rgb(1, *_rgb(bottom))
    cr.set_source(gradient)
    cr.fill_preserve()
    cr.set_source_rgb(*_rgb(edge))
    cr.set_line_width(thickness)
    cr.stroke()


def _text(cr, label, x, y, size):
    cr.set_font_size(size)
    ext = cr.text_extents(label)
    cr.move_to(x - ext.width / 2 - ext.x_bearing, y - ext.height / 2 - ext.y_bearing)
    cr.show_text(label)
    cr.new_path()


def _icon(cr, key, x, y):
    cr.save()
    if key.cid in mx.FUNCTIONS:
        _text(cr, key.label, x, y + 9, 10)
        cr.translate(x, y - 6)
        cr.scale(0.8, 0.8)
    else:
        cr.translate(x, y)
    cr.translate(-12, -10)
    cr.set_line_width(1.9)
    if key.cid in mx.EASY_SWITCH:
        _rect(cr, 2, 1, 20, 16, 2)
        cr.move_to(8, 20)
        cr.line_to(16, 20)
        cr.stroke()
        _text(cr, key.label, 12, 9, 12)
    elif key.cid in (199, 200):
        if key.cid == 199:
            cr.translate(3, 2.5)
            cr.scale(0.75, 0.75)
        cr.arc(12, 10, 4.5, 0, math.tau)
        for i in range(8):
            c, s = math.cos(i * math.pi / 4), math.sin(i * math.pi / 4)
            cr.move_to(12 + c * 7.5, 10 + s * 7.5)
            cr.line_to(12 + c * 10, 10 + s * 10)
    else:
        trace(cr, _ICONS[key.cid])
        if key.cid == 191:
            cr.new_sub_path()
            cr.arc(12, 11, 3.5, 0, math.tau)
    cr.stroke()
    cr.restore()


class MXKeysPicture:
    picture_size = mx.SIZE

    def __init__(self):
        self.legends = mx.desktop_legends()
        self.keys = mx.layout(self.legends)

    def draw_picture(self, cr, legends=True, *, editable=(), changed=(), selected=None, hovered=None):
        w, h = self.picture_size
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        _rect(cr, 27, 1, w - 54, 42, 8)
        _surface(cr, 1, 42, 0x4F5256, 0x272A2D, 0x16171A, 2)
        _rect(cr, 1, 24, w - 2, h - 25, 30)
        _surface(cr, 24, h, 0x74777C, 0x494C51, 0x111216, 2)
        _rect(cr, 2.5, 25.5, w - 5, h - 28, 29)
        cr.set_source_rgba(1, 1, 1, 0.24)
        cr.set_line_width(1.3)
        cr.stroke()
        if legends:
            cr.set_source_rgb(*_rgb(0xD6D8DA))
            _text(cr, "logi", w / 2, 13, 17)
        cr.arc(w - 52, 13, 3, 0, math.tau)
        cr.set_source_rgb(*_rgb(0x181A1D))
        cr.fill()

        for key in self.keys:
            x, y, kw, kh = key.rect
            cx, cy = x + kw / 2, y + kh / 2
            active = key.cid in editable
            picked = active and key.cid == selected
            _keycap(cr, x - 1, y - 0.5, kw + 2, kh + 2, 8, key.label == "↵")
            cr.set_source_rgb(*_rgb(0x16181C))
            cr.fill()
            _keycap(cr, x, y, kw, kh, 7, key.label == "↵")
            if picked:
                _surface(cr, y, kh, 0x8EF6ED, 0x45D7CE, 0xCEFFFB, 2)
            elif active:
                top = 0x39817F if key.cid == hovered else 0x36565D
                _surface(cr, y, kh, top, 0x203940, 0x6CE1D8, 1.65)
            else:
                _surface(cr, y, kh, 0x484B50, 0x303338, 0x62656A)
                if key.width == key.height == 1 and key.row:
                    cr.arc(cx, cy, 19, 0, math.tau)
                    _surface(cr, cy - 19, 38, 0x303338, 0x45484D, 0x393C40, 0.6)
            if not legends:
                continue
            cr.set_source_rgb(*_rgb(0x132A30 if picked else 0xF2FFFF if active else 0xD0D3D7))
            if key.cid is not None and not key.row:
                _icon(cr, key, cx, cy)
            elif key.label:
                size = 21 if key.label in "⇧↵⌫↑↓←→" else 16 if len(key.label) == 1 else 12
                _text(cr, key.label, cx, cy, size)
            if key.cid in changed:
                cr.arc(x + kw - 5, y + 5, 4, 0, math.tau)
                cr.set_source_rgb(*_rgb(0xFFBD55))
                cr.fill_preserve()
                cr.set_source_rgb(*_rgb(0x3B2E18))
                cr.set_line_width(1)
                cr.stroke()
