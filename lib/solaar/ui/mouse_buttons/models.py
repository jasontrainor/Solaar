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

"""Pictures of mice, and where each button is on them.

A MouseModel is a drawing made of vector paths plus a Spot for each button.
Paths use a small subset of SVG path syntax (absolute M, L, C, Q and Z), in the
model's own coordinates. No GTK in here, so it can be tested without a display.

Buttons are matched to spots by what they do from the factory, as read from the
mouse, because firmware slot numbers don't follow the G numbers printed on the
mouse (slot 10 is G8 on the G502 X). A mouse that doesn't say falls back to the
model's usual slot order.
"""

from __future__ import annotations

import re

from dataclasses import dataclass

import cairo

from logitech_receiver import hidpp20
from logitech_receiver import settings_templates as templates

from solaar.i18n import _

LEFT = "left"
RIGHT = "right"

_Fn = hidpp20.ButtonFunctions
LEFT_CLICK = templates._send_button(0x0001)
RIGHT_CLICK = templates._send_button(0x0002)
MIDDLE_CLICK = templates._send_button(0x0004)
BACK = templates._send_button(0x0008)
FORWARD = templates._send_button(0x0010)
TILT_LEFT = templates._function(_Fn.TILT_LEFT)
TILT_RIGHT = templates._function(_Fn.TILT_RIGHT)
DPI_UP = templates._function(_Fn.NEXT_DPI)
DPI_DOWN = templates._function(_Fn.PREVIOUS_DPI)
DPI_SHIFT = templates._function(_Fn.SHIFT_DPI)
PROFILE_CYCLE = templates._function(_Fn.CYCLE_PROFILE)

_NUMBERS = {"M": 2, "L": 2, "C": 6, "Q": 4, "Z": 0}


def trace(cr, path: str) -> None:
    """Add `path` to the cairo context's current path."""
    tokens = re.findall(r"[A-Z]|-?\d+(?:\.\d+)?", path)
    i = 0
    command = "M"
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        n = _NUMBERS[command]
        p = [float(t) for t in tokens[i : i + n]]
        i += n
        if command == "M":
            cr.move_to(*p)
        elif command == "L":
            cr.line_to(*p)
        elif command == "C":
            cr.curve_to(*p)
        elif command == "Q":  # cairo only has cubic curves
            x0, y0 = cr.get_current_point()
            cx, cy, x, y = p
            cr.curve_to(x0 + (cx - x0) * 2 / 3, y0 + (cy - y0) * 2 / 3, x + (cx - x) * 2 / 3, y + (cy - y) * 2 / 3, x, y)
        else:
            cr.close_path()


@dataclass(frozen=True)
class Spot:
    """A button on the picture."""

    name: str  # where it is, e.g. "Wheel tilt left"
    side: str  # which side of the picture its box goes on
    anchor: tuple[float, float]  # where the line points to
    area: str  # path of the button, for highlighting and clicking
    badge: str = ""  # what is printed on the mouse or used in its manual, e.g. "G8"


@dataclass(frozen=True)
class Shape:
    path: str
    top: int  # fill color at the top of the shape...
    bottom: int  # ...and at the bottom
    line: int | None = 0x0B0C0E  # outline color
    width: float = 3.0
    is_light: bool = False  # a light whose colors can be set


@dataclass(frozen=True)
class MouseModel:
    bounds: tuple[float, float, float, float]  # x, y, width and height of the mouse in the drawing
    shapes: tuple[Shape, ...]
    spots: dict[int, Spot]  # factory action -> spot
    usual_order: tuple[int, ...]  # factory actions of slots 1, 2, ...
    labels: tuple[tuple[str, float, float], ...] = ()  # text printed on the mouse

    def place(self, slots, factory: dict[int, int]) -> dict[int, Spot]:
        """The spot of each 1-based button slot. `factory` holds the mouse's factory
        actions by 0-based index. Slots with no known position are left out."""
        placed: dict[int, Spot] = {}
        for slot in slots:
            action = factory.get(slot - 1)
            if not factory and slot <= len(self.usual_order):
                action = self.usual_order[slot - 1]
            spot = self.spots.get(action)
            if spot is not None and spot not in placed.values():
                placed[slot] = spot
        return placed

    def spot_slot_at(self, placed: dict[int, Spot], x: float, y: float) -> int | None:
        """The slot whose button covers the point, smallest button first."""
        cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
        hits = []
        for slot, spot in placed.items():
            cr.new_path()
            trace(cr, spot.area)
            if cr.in_fill(x, y):
                x1, y1, x2, y2 = cr.fill_extents()
                hits.append(((x2 - x1) * (y2 - y1), slot))
        return min(hits)[1] if hits else None


# --- Logitech G502 X, G502 X LIGHTSPEED and G502 X PLUS, seen from above ---

_X_LEFT = "M 328 102 L 448 67 Q 455 66 455 74 L 458 576 L 270 636 Z"
_X_RIGHT = "M 566 50 Q 566 43 574 46 Q 642 75 690 120 C 724 240 752 365 752 486 L 582 537 Z"
_X_WHEEL = "M 487 234 Q 515 218 543 234 L 543 394 Q 515 406 487 394 Z"
_X_G9 = "M 500 526 Q 500 520 506 518 L 534 510 Q 540 509 540 515 L 540 558 Q 540 567 532 570 L 510 576 Q 500 578 500 568 Z"
_X_MODE = "M 499 448 Q 499 434 512 434 L 526 434 Q 539 434 539 448 L 539 494 Q 539 499 534 501 L 505 509 Q 499 511 499 505 Z"
_X_G8 = "M 324 106 C 296 108 286 118 280 140 L 236 302 L 300 290 Z"
_X_G7 = "M 298 303 L 240 320 L 211 440 Q 207 470 212 502 L 246 604 L 267 634 Z"
_X_G6 = "M 227 372 L 203 375 Q 196 376 194 384 L 181 432 L 199 480 L 211 474 L 211 440 Z"
_X_G5 = "M 212 502 L 192 512 L 218 618 L 258 634 L 246 604 Z"
_X_G4 = "M 258 648 L 230 658 L 266 806 L 312 818 C 288 766 270 706 258 648 Z"
_X_ARROW_LEFT = "M 441 297 L 428 309 L 441 321 Z"
_X_ARROW_RIGHT = "M 588 297 L 601 309 L 588 321 Z"
_X_WING = (
    "M 214 494 L 184 510 Q 175 515 173 528 L 148 752 Q 145 776 160 792 C 200 832 240 852 268 912 "
    "C 286 952 300 982 319 1012 L 420 1000 L 420 800 Z"
)
_X_BODY = (
    "M 326 103 L 452 66 L 562 43 Q 642 72 690 118 L 706 131 Q 722 148 727 180 C 744 290 768 380 772 490 "
    "C 774 600 792 690 788 766 C 782 860 758 960 734 996 Q 722 1010 708 1006 L 690 1040 "
    "C 640 1098 560 1122 505 1121 C 420 1119 358 1080 318 1010 C 306 988 322 900 312 818 "
    "L 252 648 L 246 604 L 212 502 Q 207 470 211 440 L 280 140 C 286 118 296 108 326 103 Z"
)
_X_PALM = (
    "M 264 640 L 752 490 C 752 600 715 740 690 830 Q 676 884 622 886 C 520 886 420 872 352 842 C 310 820 282 720 264 640 Z"
)
_X_SPINE = "M 458 70 Q 458 65 463 64 L 556 44 Q 564 42 564 50 L 582 584 Q 582 602 568 607 L 482 639 Q 462 645 461 625 Z"
_X_LIGHT = (
    "M 312 818 C 336 856 372 868 440 880 C 510 890 570 890 626 890 Q 680 886 696 832 C 716 750 742 650 750 560 "
    "C 742 680 718 770 696 862 Q 690 884 694 900 L 712 1004 L 691 1034 L 666 930 Q 660 912 640 912 "
    "C 540 914 440 904 372 884 C 330 870 316 846 312 818 Z"
)

G502_X = MouseModel(
    bounds=(144, 40, 648, 1084),
    shapes=(
        Shape(_X_WING, 0x3A3D42, 0x1B1D20),
        Shape(_X_G6, 0x7C8087, 0x55595F),
        Shape(_X_G5, 0x7C8087, 0x55595F),
        Shape(_X_G4, 0x7C8087, 0x55595F),
        Shape(_X_BODY, 0x34373B, 0x1D1F22),
        Shape(_X_PALM, 0x2C2F33, 0x222427, 0x111214, 2),
        Shape(_X_LIGHT, 0x8E7CC3, 0x5AA9E6, None, is_light=True),
        Shape(_X_LEFT, 0x494D53, 0x33363B),
        Shape(_X_RIGHT, 0x494D53, 0x33363B),
        Shape(_X_G8, 0x868A91, 0x6B6F76),
        Shape(_X_G7, 0x7C8087, 0x55595F),
        Shape(_X_SPINE, 0x3A3D42, 0x2A2C30),
        Shape("M 487 152 L 538 146 L 539 155 L 488 161 Z", 0x6FE08A, 0x6FE08A, None),  # battery light
        Shape(
            "M 476 238 Q 476 222 490 219 Q 515 213 540 219 Q 554 222 554 238 L 556 386 Q 556 398 544 400 "
            "L 488 400 Q 477 398 477 386 Z",
            0x0E0F11,
            0x0E0F11,
        ),  # fmt: skip
        Shape(_X_WHEEL, 0x3C4046, 0x2A2D31),
        Shape(
            "M 491 446 Q 491 424 512 424 L 526 424 Q 547 424 547 446 L 547 562 Q 547 572 538 576 "
            "L 510 585 Q 493 588 493 572 Z",
            0x0E0F11,
            0x0E0F11,
        ),  # fmt: skip
        Shape(_X_MODE, 0x5C6066, 0x4A4E54),
        Shape(_X_G9, 0x8A8E95, 0x74787F),
        Shape(_X_ARROW_LEFT, 0x9A9EA5, 0x9A9EA5, None),
        Shape(_X_ARROW_RIGHT, 0x9A9EA5, 0x9A9EA5, None),
    )
    + tuple(Shape(f"M 487 {y} L 543 {y - 10}", 0, 0, 0x6A6F76, 2.5) for y in range(250, 394, 12)),  # wheel grip
    spots={
        LEFT_CLICK: Spot(_("Left button"), LEFT, (372, 170), _X_LEFT, "G1"),
        DPI_UP: Spot(_("Edge, front"), LEFT, (290, 236), _X_G8, "G8"),
        TILT_LEFT: Spot(_("Wheel tilt left"), LEFT, (434, 309), "M 455 270 L 408 270 L 408 348 L 457 348 Z", "◀"),
        DPI_DOWN: Spot(_("Edge, rear"), LEFT, (258, 378), _X_G7, "G7"),
        DPI_SHIFT: Spot(_("Thumb, sniper"), LEFT, (198, 430), _X_G6, "G6"),
        FORWARD: Spot(_("Thumb, front"), LEFT, (216, 570), _X_G5, "G5"),
        BACK: Spot(_("Thumb, rear"), LEFT, (262, 732), _X_G4, "G4"),
        RIGHT_CLICK: Spot(_("Right button"), RIGHT, (650, 170), _X_RIGHT, "G2"),
        MIDDLE_CLICK: Spot(_("Wheel press"), RIGHT, (515, 256), _X_WHEEL, "G3"),
        TILT_RIGHT: Spot(_("Wheel tilt right"), RIGHT, (595, 309), "M 571 270 L 621 270 L 621 348 L 574 348 Z", "▶"),
        PROFILE_CYCLE: Spot(_("Behind the wheel"), RIGHT, (534, 521), _X_G9, "G9"),
    },
    usual_order=(
        LEFT_CLICK,
        RIGHT_CLICK,
        MIDDLE_CLICK,
        BACK,
        DPI_SHIFT,
        FORWARD,
        TILT_LEFT,
        TILT_RIGHT,
        PROFILE_CYCLE,
        DPI_UP,
        DPI_DOWN,
    ),
    labels=(("G8", 283, 268), ("G7", 271, 342), ("G9", 520, 546)),
)


# --- Any other mouse: only the buttons that are in the same place on nearly all of them ---

_A_BODY = (
    "M 450 60 C 620 60 700 150 712 330 C 720 450 734 560 734 720 C 734 960 620 1100 450 1100 "
    "C 280 1100 166 960 166 720 C 166 560 180 450 188 330 C 200 150 280 60 450 60 Z"
)
_A_LEFT = "M 438 62 C 290 66 206 150 194 330 L 186 480 Q 320 530 438 530 Z"
_A_RIGHT = "M 462 62 C 610 66 694 150 706 330 L 714 480 Q 580 530 462 530 Z"
_A_WHEEL = "M 420 210 Q 420 180 450 180 Q 480 180 480 210 L 480 350 Q 480 380 450 380 Q 420 380 420 350 Z"
_A_FORWARD = "M 182 500 L 152 512 L 144 634 L 172 640 Z"
_A_BACK = "M 170 654 L 142 648 L 142 780 L 170 790 Z"

GENERIC = MouseModel(
    bounds=(138, 56, 600, 1048),
    shapes=(
        Shape(_A_FORWARD, 0x7C8087, 0x55595F),
        Shape(_A_BACK, 0x7C8087, 0x55595F),
        Shape(_A_BODY, 0x3A3D42, 0x1D1F22),
        Shape(_A_LEFT, 0x494D53, 0x33363B),
        Shape(_A_RIGHT, 0x494D53, 0x33363B),
        Shape(_A_WHEEL, 0x6A6F76, 0x3C4046),
    ),
    spots={
        LEFT_CLICK: Spot(_("Left button"), LEFT, (300, 190), _A_LEFT),
        TILT_LEFT: Spot(_("Wheel tilt left"), LEFT, (404, 280), "M 418 240 L 370 240 L 370 320 L 418 320 Z"),
        FORWARD: Spot(_("Thumb, front"), LEFT, (164, 570), _A_FORWARD),
        BACK: Spot(_("Thumb, rear"), LEFT, (156, 720), _A_BACK),
        RIGHT_CLICK: Spot(_("Right button"), RIGHT, (600, 150), _A_RIGHT),
        MIDDLE_CLICK: Spot(_("Wheel press"), RIGHT, (450, 220), _A_WHEEL),
        TILT_RIGHT: Spot(_("Wheel tilt right"), RIGHT, (496, 290), "M 482 240 L 530 240 L 530 320 L 482 320 Z"),
    },
    usual_order=(LEFT_CLICK, RIGHT_CLICK, MIDDLE_CLICK, BACK, FORWARD),
)


def model_for(device) -> MouseModel:
    for name in (getattr(device, "name", None), getattr(device, "codename", None)):
        if name and "G502 X" in name.upper():
            return G502_X
    return GENERIC
