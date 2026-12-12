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

"""Cairo-rendered keyboard canvas. Draws a BoundLayout as a picture of the
keyboard (or a plain grid of lights, for other devices) with each key lit in its
color, and dispatches paint events through a configurable Tool to the editor.
"""

from __future__ import annotations

import logging
import math

from enum import Enum
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import GObject  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402
from gi.repository import Pango  # NOQA: E402
from gi.repository import PangoCairo  # NOQA: E402

from .geometry import Geometry  # NOQA: E402
from .geometry import keyboard_geometry  # NOQA: E402
from .layout import BoundCell  # NOQA: E402
from .layout import BoundLayout  # NOQA: E402
from .layout import Cell  # NOQA: E402
from .tools import TOOLS  # NOQA: E402
from .tools import ToolContext  # NOQA: E402

logger = logging.getLogger(__name__)


class GtkSignal(Enum):
    DRAW = "draw"
    BUTTON_PRESS_EVENT = "button-press-event"
    BUTTON_RELEASE_EVENT = "button-release-event"
    MOTION_NOTIFY_EVENT = "motion-notify-event"
    LEAVE_NOTIFY_EVENT = "leave-notify-event"


CELL_PX = 36
GUTTER_PX = 4
STRIP_GAP_PX = 16
PADDING_PX = 16  # from the edge of the case to the keys
KEY_UNIT_PX = 46  # a letter key and the gap beside it, on keyboards
KEY_GAP_PX = 3

# Same materials as the mouse picture in mouse_buttons
_CASE = (0x34373B, 0x1D1F22)
_CASE_LINE = 0x0B0C0E
_CAP = (0x3C3F45, 0x26282C)
_CAP_UNLIT = (0x2B2D31, 0x222427)
_WELL = 0x0E0F11
_LEGEND_OFF = 0x8A8E95  # legend of a key with no color, or black


def _rgb(color: int) -> tuple[float, float, float]:
    return ((color >> 16) & 0xFF) / 255.0, ((color >> 8) & 0xFF) / 255.0, (color & 0xFF) / 255.0


def _mix(a: int, b: int, t: float) -> tuple[float, float, float]:
    return tuple(x + (y - x) * t for x, y in zip(_rgb(a), _rgb(b)))


def _legend_rgb(color: int) -> tuple[float, float, float]:
    """The key's color, lightened if it would be hard to read on a dark key."""
    if color <= 0:
        return _rgb(_LEGEND_OFF)
    lightness = _luminance(color)
    return _mix(color, 0xFFFFFF, max(0.0, (0.6 - lightness) / (1.0 - lightness)))


def _luminance(color: int) -> float:
    r = ((color >> 16) & 0xFF) / 255.0
    g = ((color >> 8) & 0xFF) / 255.0
    b = (color & 0xFF) / 255.0
    return 0.299 * r + 0.587 * g + 0.114 * b


class KeyboardCanvas(Gtk.DrawingArea):
    __gsignals__ = {
        # Emitted on stroke release. delta is dict[zone_id, color].
        "paint": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
    }

    def __init__(self) -> None:
        super().__init__()
        self._bound: BoundLayout | None = None
        self._geometry: Geometry | None = None
        self._rects: dict[int, tuple[float, float, float, float]] = {}  # zone_id -> where it's drawn
        self._size = (0, 0)
        self._hovered: int | None = None  # zone_id
        self._colors: dict[int, int] = {}  # zone_id -> packed RGB or -1 (unset)
        self._active_color: int = 0xFF0000
        self._gradient_colors_source: Callable[[], tuple[int, int]] | None = None
        self._zone_base_color: int | None = None
        self._tool_name: str = "single"
        self._press_cell: BoundCell | None = None
        self._motion_cell: BoundCell | None = None
        self._brush_path: list[int] = []
        self._dragging: bool = False
        self._legends = True
        self.set_can_focus(True)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.connect(GtkSignal.DRAW.value, self._on_draw)
        self.connect(GtkSignal.BUTTON_PRESS_EVENT.value, self._on_press)
        self.connect(GtkSignal.BUTTON_RELEASE_EVENT.value, self._on_release)
        self.connect(GtkSignal.MOTION_NOTIFY_EVENT.value, self._on_motion)
        self.connect(GtkSignal.LEAVE_NOTIFY_EVENT.value, self._on_leave)

    # ---- public API ----

    def set_layout(self, bound: BoundLayout) -> None:
        self._bound = bound
        self._geometry = keyboard_geometry(bound.matrix, bound.description)
        self._place_cells()
        self.queue_draw()

    @property
    def zones(self) -> list[int]:
        return [bc.cell.zone_id for bc in (*self._bound.matrix, *self._bound.strip)] if self._bound else []

    @property
    def picture_size(self) -> tuple[int, int]:
        return self._size

    def draw_picture(self, cr, legends: bool = True) -> None:
        """Draw the keyboard without any editing aids, on any cairo context."""
        self._legends = legends
        self._draw_case(cr)
        for bc in (*self._bound.matrix, *self._bound.strip):
            self._draw_cell(cr, bc)
        self._legends = True

    def set_colors(self, colors: dict[int, int]) -> None:
        self._colors = dict(colors)
        self.queue_draw()

    def update_colors(self, deltas: dict[int, int]) -> None:
        self._colors.update(deltas)
        self.queue_draw()

    def set_active_color(self, color: int) -> None:
        self._active_color = int(color)

    def set_gradient_colors_source(self, source: Callable[[], tuple[int, int]] | None) -> None:
        self._gradient_colors_source = source

    def set_zone_base_color(self, color: int | None) -> None:
        self._zone_base_color = None if color is None else int(color)
        self.queue_draw()

    def set_tool(self, name: str) -> None:
        if name in TOOLS:
            self._tool_name = name

    # ---- size / hit-test ----

    def _matrix_size(self) -> tuple[int, int]:
        if not self._bound:
            return 0, 0
        max_col = 0
        max_row = 0
        for bc in self._bound.matrix:
            c = bc.cell
            max_col = max(max_col, c.col + int(round(c.width)))
            max_row = max(max_row, c.row + int(round(c.height)))
        return max_row, max_col

    def _place_cells(self) -> None:
        """Work out where every cell is drawn, and the size that takes."""
        self._rects = {}
        if self._geometry is not None:
            for zone, rect in self._geometry.keys.items():
                self._rects[zone] = self._unit_rect(rect)
            w, h = self._geometry.width * KEY_UNIT_PX, self._geometry.height * KEY_UNIT_PX
        else:
            rows, cols = self._matrix_size()
            w = cols * CELL_PX + max(0, cols - 1) * GUTTER_PX
            h = rows * CELL_PX + max(0, rows - 1) * GUTTER_PX
            for bc in self._bound.matrix:
                self._rects[bc.cell.zone_id] = self._grid_rect(bc.cell)
        strip = self._bound.strip
        if strip:  # a flat row beneath the matrix
            y = PADDING_PX + h + (STRIP_GAP_PX if h else 0)
            for i, bc in enumerate(strip):
                self._rects[bc.cell.zone_id] = (PADDING_PX + i * (CELL_PX + GUTTER_PX), y, CELL_PX, CELL_PX)
            h = y - PADDING_PX + CELL_PX
            w = max(w, len(strip) * CELL_PX + (len(strip) - 1) * GUTTER_PX)
        self._size = (int(round(w)) + 2 * PADDING_PX, int(round(h)) + 2 * PADDING_PX)
        self.set_size_request(*self._size)

    @staticmethod
    def _unit_rect(rect) -> tuple[float, float, float, float]:
        x, y, w, h = (v * KEY_UNIT_PX for v in rect)
        return (PADDING_PX + x + KEY_GAP_PX / 2, PADDING_PX + y + KEY_GAP_PX / 2, w - KEY_GAP_PX, h - KEY_GAP_PX)

    @staticmethod
    def _grid_rect(c: Cell) -> tuple[float, float, float, float]:
        x = PADDING_PX + c.col * (CELL_PX + GUTTER_PX)
        y = PADDING_PX + c.row * (CELL_PX + GUTTER_PX)
        w = c.width * CELL_PX + max(0.0, c.width - 1.0) * GUTTER_PX
        h = c.height * CELL_PX + max(0.0, c.height - 1.0) * GUTTER_PX
        return (x, y, w, h)

    def _cell_rect(self, bc: BoundCell) -> tuple[float, float, float, float]:
        if bc.cell.x is not None and bc.cell.y is not None:  # a point between the keys, from _cell_at
            return (bc.cell.x, bc.cell.y, 0.0, 0.0)
        return self._rects.get(bc.cell.zone_id) or self._grid_rect(bc.cell)

    def _cell_at(self, x: float, y: float) -> BoundCell | None:
        if not self._bound:
            return None
        for bc in list(self._bound.matrix) + list(self._bound.strip):
            cx, cy, cw, ch = self._cell_rect(bc)
            if cx <= x < cx + cw and cy <= y < cy + ch:
                return bc
        # Phantom anchor for gaps in the matrix grid — gives rect/gradient
        # drags a valid endpoint where no real cell exists.
        if self._geometry is not None:
            w, h = self._geometry.width * KEY_UNIT_PX, self._geometry.height * KEY_UNIT_PX
            if 0 <= x - PADDING_PX < w and 0 <= y - PADDING_PX < h:
                return BoundCell(cell=Cell(zone_id=-1, row=0, col=0, x=x, y=y), bound=False)
            return None
        rows, cols = self._matrix_size()
        matrix_w = cols * CELL_PX + max(0, cols - 1) * GUTTER_PX
        matrix_h = rows * CELL_PX + max(0, rows - 1) * GUTTER_PX
        if PADDING_PX <= x < PADDING_PX + matrix_w and PADDING_PX <= y < PADDING_PX + matrix_h:
            col = int((x - PADDING_PX) // (CELL_PX + GUTTER_PX))
            row = int((y - PADDING_PX) // (CELL_PX + GUTTER_PX))
            if 0 <= col < cols and 0 <= row < rows:
                return BoundCell(cell=Cell(zone_id=-1, row=row, col=col), bound=False)
        return None

    # ---- draw ----

    def _on_draw(self, _widget, cr) -> bool:
        if not self._bound:
            return False
        self.draw_picture(cr)
        if self._dragging and self._press_cell and self._motion_cell:
            tool = TOOLS.get(self._tool_name)
            if tool is not None:
                if tool.overlay_shape == "rect":
                    self._draw_rect_overlay(cr, self._press_cell, self._motion_cell)
                elif tool.overlay_shape == "line":
                    self._draw_line_overlay(cr, self._press_cell, self._motion_cell)
        return False

    def _fill_gradient(self, cr, y, h, top, bottom) -> None:
        gradient = cairo.LinearGradient(0, y, 0, y + h)
        gradient.add_color_stop_rgb(0, *top)
        gradient.add_color_stop_rgb(1, *bottom)
        cr.set_source(gradient)
        cr.fill_preserve()

    def _draw_case(self, cr) -> None:
        w, h = self._size
        self._round_rect(cr, 1, 1, w - 2, h - 2, 12)
        self._fill_gradient(cr, 0, h, *map(_rgb, _CASE))
        cr.set_source_rgb(*_rgb(_CASE_LINE))
        cr.set_line_width(2.0)
        cr.stroke()
        if self._geometry is None:
            return
        parts = [(self._unit_rect(rect), True) for rect in self._geometry.round_parts]
        parts += [(self._unit_rect(rect), False) for rect in self._geometry.square_parts]
        for (x, y, pw, ph), is_round in parts:
            self._round_rect(cr, x, y, pw, ph, pw / 2 if is_round else 6)
            self._fill_gradient(cr, y, ph, *map(_rgb, _CAP_UNLIT))
            cr.set_source_rgb(*_rgb(_WELL))
            cr.set_line_width(1.5)
            cr.stroke()
            if not is_round:  # ridges of the volume roller
                cr.set_source_rgb(*_rgb(0x4A4E54))
                cr.set_line_width(1.5)
                for i in range(4):
                    ridge = round(y + ph * (0.32 + 0.12 * i)) + 0.5
                    cr.move_to(x + 12, ridge)
                    cr.line_to(x + pw - 12, ridge)
                cr.stroke()

    def _draw_cell(self, cr, bc: BoundCell) -> None:
        """A dark keycap with light of the key's color around it and in its legend."""
        x, y, w, h = self._cell_rect(bc)
        color = self._colors.get(bc.cell.zone_id, -1)
        color = -1 if color is None else color
        is_round = self._geometry is not None and bc.cell.zone_id in self._geometry.round_keys
        radius = w / 2 if is_round else 6.0
        lit = bc.bound and color > 0
        # the light around the cap
        if lit:
            for spread, alpha in ((3.0, 0.10), (2.0, 0.16), (1.0, 0.25)):
                cr.set_source_rgba(*_rgb(color), alpha)
                self._round_rect(cr, x - spread, y - spread, w + 2 * spread, h + 2 * spread, radius + spread)
                cr.fill()
        if bc.bound and color < 0:
            self._fill_checker(cr, x, y, w, h, radius)
        else:
            cr.set_source_rgb(*_rgb(color if lit else _WELL))
            self._round_rect(cr, x, y, w, h, radius)
            cr.fill()
        # the cap, a little higher up so that more light shows below it
        side, above, below = (3.0, 3.0, 3.0) if is_round else (3.0, 2.5, 5.0)
        cx, cy, cw, ch = x + side, y + above, w - 2 * side, h - above - below
        top, bottom = _CAP if bc.bound else _CAP_UNLIT
        tint = 0.20 if lit else 0.0
        self._round_rect(cr, cx, cy, cw, ch, cw / 2 if is_round else 4.5)
        self._fill_gradient(cr, cy, ch, _mix(top, max(color, 0), tint), _mix(bottom, max(color, 0), tint))
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.set_line_width(1.0)
        cr.stroke()
        # the legend
        if not self._legends:
            return
        cr.set_source_rgb(*(_legend_rgb(color) if bc.bound else _rgb(0x55595F)))
        label = bc.cell.label or str(bc.cell.zone_id)
        if not (is_round and self._draw_icon(cr, label, cx + cw / 2, cy + ch / 2)):
            self._draw_label(cr, label, cx, cy, cw, ch)
        if bc.bound and bc.cell.zone_id == self._hovered:
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.set_line_width(2.0)
            self._round_rect(cr, x, y, w, h, radius)
            cr.stroke()

    def _draw_label(self, cr, label: str, x: float, y: float, w: float, h: float) -> None:
        """Write `label` in the current color, centered, and as large as fits."""
        try:
            # Pango (not cairo's toy text API) so glyphs missing from the
            # default font, e.g. the arrow keys, fall back to another font.
            text = PangoCairo.create_layout(cr)
            font = Pango.FontDescription.from_string("Sans Bold")
            size = 13.0 if len(label) <= 2 else 10.5
            text.set_text(label, -1)
            while True:
                font.set_absolute_size(size * Pango.SCALE)
                text.set_font_description(font)
                _ink, logical = text.get_pixel_extents()
                if logical.width <= w - 4 or size <= 6.0:
                    break
                size -= 0.5
            cr.move_to(x + (w - logical.width) / 2 - logical.x, y + (h - logical.height) / 2 - logical.y)
            PangoCairo.show_layout(cr, text)
        except Exception as e:
            logger.debug("text rendering failed for %r: %s", label, e)

    def _draw_icon(self, cr, label: str, x: float, y: float) -> bool:
        """Draw the symbol of a media button around (x, y) in the current color.
        False if there is none for it."""

        def triangle(left: float, width: float) -> None:  # pointing right, or left if width < 0
            cr.move_to(x + left, y - 5)
            cr.line_to(x + left + width, y)
            cr.line_to(x + left, y + 5)
            cr.close_path()

        def bar(left: float) -> None:
            cr.rectangle(x + left, y - 5, 2, 10)

        cr.new_path()
        if label == "Prev":
            bar(-8)
            triangle(1, -7)
            triangle(8, -7)
        elif label == "Next":
            triangle(-8, 7)
            triangle(-1, 7)
            bar(6)
        elif label == "Play":
            triangle(-7, 7)
            bar(2)
            bar(6)
        elif label == "Mute":
            cr.move_to(x - 8, y - 2.5)
            for dx, dy in ((-5, -2.5), (-1, -6), (-1, 6), (-5, 2.5), (-8, 2.5)):
                cr.line_to(x + dx, y + dy)
            cr.close_path()
            cr.fill()
            cr.set_line_width(1.8)
            for dy in (-3, 3):
                cr.move_to(x + 2, y + dy)
                cr.line_to(x + 8, y - dy)
            cr.stroke()
            return True
        elif label == "Bright":
            cr.arc(x, y, 3.2, 0, 2 * math.pi)
            cr.fill()
            cr.set_line_width(1.8)
            for i in range(8):
                dx, dy = math.cos(i * math.pi / 4), math.sin(i * math.pi / 4)
                cr.move_to(x + 5.5 * dx, y + 5.5 * dy)
                cr.line_to(x + 8 * dx, y + 8 * dy)
            cr.stroke()
            return True
        else:
            return False
        cr.fill()
        return True

    def _fill_checker(self, cr, x, y, w, h, radius) -> None:
        # Diagonal hash for "no change" cells. The background is the zone
        # base color (what these cells actually display on the keyboard).
        # Stripes alternate darker / lighter than base in equal measure so
        # the cell's perceived average stays at the base color, instead of
        # being uniformly biased toward black or white as a single-overlay
        # stripe would.
        cr.save()
        self._round_rect(cr, x, y, w, h, radius)
        cr.clip()
        base = self._zone_base_color
        if base is not None and base >= 0:
            r = ((base >> 16) & 0xFF) / 255.0
            g = ((base >> 8) & 0xFF) / 255.0
            b = (base & 0xFF) / 255.0
            cr.set_source_rgba(r, g, b, 1.0)
            cr.rectangle(x, y, w, h)
            cr.fill()
            # Per-channel ±offset. When a channel is too close to 0 or 1 to
            # fit the full offset, halve the offset on the constrained side
            # (per spec: average drifts at the limits, but stays centered on
            # base elsewhere).
            offset = 0.22

            def _shift(v: float) -> tuple[float, float]:
                down_off = offset if (v - offset) >= 0.0 else offset / 2.0
                up_off = offset if (v + offset) <= 1.0 else offset / 2.0
                return max(0.0, v - down_off), min(1.0, v + up_off)

            rd, ru = _shift(r)
            gd, gu = _shift(g)
            bd, bu = _shift(b)
            # Interleave darker and lighter stripes (period = step per set,
            # other-color set offset by step/2). Equal coverage of the two
            # colors keeps the perceived average at base.
            cr.set_line_width(1.5)
            step = 6
            half = step // 2
            d_max = int(w + h)
            cr.set_source_rgba(rd, gd, bd, 1.0)
            d = -int(h)
            while d <= d_max:
                cr.move_to(x + d, y + h)
                cr.line_to(x + d + h, y)
                cr.stroke()
                d += step
            cr.set_source_rgba(ru, gu, bu, 1.0)
            d = -int(h) + half
            while d <= d_max:
                cr.move_to(x + d, y + h)
                cr.line_to(x + d + h, y)
                cr.stroke()
                d += step
        else:
            # No zone base color known — fall back to a neutral dark bg with
            # medium-gray stripes; "average = base" doesn't apply since there
            # is no expected color to preserve.
            cr.set_source_rgba(0.30, 0.30, 0.32, 1.0)
            cr.rectangle(x, y, w, h)
            cr.fill()
            cr.set_source_rgba(0.55, 0.55, 0.60, 1.0)
            cr.set_line_width(1.5)
            step = 5
            d_max = int(w + h)
            d = -int(h)
            while d <= d_max:
                cr.move_to(x + d, y + h)
                cr.line_to(x + d + h, y)
                cr.stroke()
                d += step
        cr.restore()

    def _round_rect(self, cr, x, y, w, h, r) -> None:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -1.5708, 0)
        cr.arc(x + w - r, y + h - r, r, 0, 1.5708)
        cr.arc(x + r, y + h - r, r, 1.5708, 3.1416)
        cr.arc(x + r, y + r, r, 3.1416, 4.7124)
        cr.close_path()

    @staticmethod
    def _stroke_overlay(cr) -> None:
        """Stroke the path in white dashes on black, to show up on any color."""
        cr.set_source_rgba(0, 0, 0, 0.85)
        cr.set_line_width(4.0)
        cr.stroke_preserve()
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(2.0)
        cr.set_dash([6.0, 4.0])
        cr.stroke()
        cr.set_dash([])

    def _draw_rect_overlay(self, cr, a: BoundCell, b: BoundCell) -> None:
        ax, ay, aw, ah = self._cell_rect(a)
        bx, by, bw, bh = self._cell_rect(b)
        x0 = min(ax, bx) - 2
        y0 = min(ay, by) - 2
        x1 = max(ax + aw, bx + bw) + 2
        y1 = max(ay + ah, by + bh) + 2
        cr.rectangle(x0, y0, x1 - x0, y1 - y0)
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.fill_preserve()
        self._stroke_overlay(cr)

    def _draw_line_overlay(self, cr, a: BoundCell, b: BoundCell) -> None:
        ax, ay, aw, ah = self._cell_rect(a)
        bx, by, bw, bh = self._cell_rect(b)
        ax_c, ay_c = ax + aw / 2, ay + ah / 2
        bx_c, by_c = bx + bw / 2, by + bh / 2
        cr.move_to(ax_c, ay_c)
        cr.line_to(bx_c, by_c)
        self._stroke_overlay(cr)
        # endpoint dots — solid so the anchors read clearly
        for cx, cy in ((ax_c, ay_c), (bx_c, by_c)):
            cr.arc(cx, cy, 4.0, 0, 6.283)
            cr.fill()

    # ---- input ----

    def _on_press(self, _w, event: Gdk.EventButton) -> bool:
        if event.button != 1:
            return False
        bc = self._cell_at(event.x, event.y)
        if bc is None:
            return False
        tool = TOOLS.get(self._tool_name)
        # Endpoint tools (rect/gradient) anchor on cell centers regardless of
        # bind state; brush/bucket need a real key to paint/flood.
        if not (tool and tool.overlay_shape) and not bc.bound:
            return False
        self._press_cell = bc
        self._motion_cell = bc
        self._dragging = True
        self._brush_path = [bc.cell.zone_id]
        if tool is not None and tool.is_brush:
            self.update_colors({bc.cell.zone_id: self._active_color})
        else:
            self.queue_draw()
        return True

    def _on_motion(self, _w, event: Gdk.EventMotion) -> bool:
        bc = self._cell_at(event.x, event.y)
        self._hover(bc.cell.zone_id if bc is not None and bc.bound else None)
        if not self._dragging or bc is None:
            return False
        tool = TOOLS.get(self._tool_name)
        if not (tool and tool.overlay_shape) and not bc.bound:
            return False
        if bc is self._motion_cell:
            return False
        self._motion_cell = bc
        if tool is not None and tool.is_brush:
            if bc.cell.zone_id not in self._brush_path:
                self._brush_path.append(bc.cell.zone_id)
                self.update_colors({bc.cell.zone_id: self._active_color})
        else:
            self.queue_draw()
        return True

    def _on_release(self, _w, event: Gdk.EventButton) -> bool:
        if event.button != 1 or not self._dragging:
            return False
        self._dragging = False
        if self._press_cell is None:
            return False
        if self._bound:
            bound_zones = {bc.cell.zone_id: bc for bc in list(self._bound.matrix) + list(self._bound.strip)}
            strip_zones = frozenset(bc.cell.zone_id for bc in self._bound.strip)
        else:
            bound_zones = {}
            strip_zones = frozenset()
        # Groups of keys are up to 0.7 of a key apart, which is too little to skip a key
        touch_gap = 0.7 * KEY_UNIT_PX + KEY_GAP_PX if self._geometry is not None else GUTTER_PX
        if self._tool_name == "gradient" and self._gradient_colors_source is not None:
            grad_active, grad_previous = self._gradient_colors_source()
            ctx = ToolContext(
                active_color=int(grad_active),
                last_color=int(grad_previous),
                cells_by_zone=bound_zones,
                strip_zones=strip_zones,
                current_colors=dict(self._colors),
                rect_of=self._cell_rect,
                touch_gap=touch_gap,
            )
        else:
            ctx = ToolContext(
                active_color=self._active_color,
                last_color=self._active_color,
                cells_by_zone=bound_zones,
                strip_zones=strip_zones,
                current_colors=dict(self._colors),
                rect_of=self._cell_rect,
                touch_gap=touch_gap,
            )
        tool = TOOLS.get(self._tool_name)
        delta: dict[int, int] = {}
        if tool is not None:
            delta = tool.compute(self._press_cell, self._motion_cell, list(self._brush_path), ctx)
        self._press_cell = None
        self._motion_cell = None
        self._brush_path = []
        self.queue_draw()
        if delta:
            self.update_colors(delta)
            self.emit("paint", delta)
        return True

    def _on_leave(self, _w, _event) -> bool:
        # don't cancel drags on leave; let the user re-enter
        self._hover(None)
        return False

    def _hover(self, zone: int | None) -> None:
        if zone != self._hovered:
            self._hovered = zone
            self.queue_draw()
