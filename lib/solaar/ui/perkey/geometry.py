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

"""Where the keys of a keyboard layout really are.

Layouts place keys on a plain grid, which says which keys are there and in what
order. This works out the size and position of each key on the actual keyboard,
in key units (1 = a letter key), from that order. Pure data, no GTK.
"""

from __future__ import annotations

from dataclasses import dataclass

from .layout import BoundCell

Rect = tuple  # x, y, width, height

_MAIN_WIDTH = 15.0
_NAV_X = 15.35
_NUMPAD_X = 18.7
_FN_GAP = 0.26  # between the F-row and the number row
_MEDIA_SIZE = 0.74  # round buttons above the F-row
_MEDIA_ROW = 1.12  # height of that row

# x of each F-row key by grid column: Esc, then F1-F12 in groups of four
_FN_X = {
    0: 0.0,
    **{col: col - 2 + gap for cols, gap in ((range(2, 6), 1.67), (range(6, 10), 2.34), (range(10, 14), 3.0)) for col in cols},
}

# width of the keys beside Space, outermost first
_BOTTOM_STANDARD = (1.25, 1.25, 1.25)
_BOTTOM_G915X = (1.5, 1.25, 1.25)


@dataclass(frozen=True)
class Geometry:
    keys: dict  # zone id -> Rect
    round_keys: frozenset  # zone ids drawn as round buttons
    width: float
    height: float
    # Parts of the keyboard that have no light to set, drawn for orientation
    round_parts: tuple = ()
    square_parts: tuple = ()


def _main_row(cells: list[BoundCell], row: int, bottom: tuple) -> dict[int, Rect]:
    """Keys of one row of the main block, `row` 1 (numbers) to 5 (Space)."""
    cells = sorted(cells, key=lambda bc: bc.cell.col)
    columns = {bc.cell.col for bc in cells}
    if row == 5:
        n = len(bottom)
        space = _MAIN_WIDTH - sum(bottom) - sum(bottom) - 1.25  # there's one more key on the right
        widths = [*bottom, space, 1.25, *reversed(bottom)]
        if len(cells) != 2 * n + 2:
            widths = None
    else:
        first = {1: 1.0, 2: 1.5, 3: 1.75, 4: 1.25 if 1 in columns else 2.25}[row]  # ISO has a key by a short left Shift
        widths = [first] + [1.0] * (len(cells) - 1)
        if 13 in columns:  # Backspace, \, Enter and right Shift reach the edge
            widths[-1] = _MAIN_WIDTH - sum(widths[:-1])
    if widths is None:
        return {bc.cell.zone_id: (bc.cell.col * _MAIN_WIDTH / 14, row, bc.cell.width, 1.0) for bc in cells}
    rects, x = {}, 0.0
    for bc, width in zip(cells, widths):
        rects[bc.cell.zone_id] = (x, float(row), width, 1.0)
        x += width
    return rects


def keyboard_geometry(matrix: tuple[BoundCell, ...], description: str = "") -> Geometry | None:
    """Positions for the matrix cells of a keyboard, or None if it isn't one."""
    by_group: dict[str, list[BoundCell]] = {}
    for bc in matrix:
        by_group.setdefault(bc.cell.group, []).append(bc)
    if not {"fn_row", "main", "extras"} <= set(by_group) or set(by_group) - {"fn_row", "main", "extras", "numpad", "media"}:
        return None
    fn_row = by_group["fn_row"][0].cell.row  # 1 when there is a media row above it
    media = by_group.get("media", [])
    g915x = description.startswith("G915 X")
    top = _MEDIA_ROW if media else 0.0

    def y_of(row: int) -> float:
        return top if row == 0 else top + row + _FN_GAP

    keys: dict[int, Rect] = {}
    for bc in by_group["fn_row"]:
        keys[bc.cell.zone_id] = (_FN_X[bc.cell.col], y_of(0), 1.0, 1.0)
    for row in range(1, 6):
        cells = [bc for bc in by_group["main"] if bc.cell.row - fn_row == row]
        if cells:
            rects = _main_row(cells, row, _BOTTOM_G915X if g915x else _BOTTOM_STANDARD)
            keys.update({zone: (x, y_of(row), w, h) for zone, (x, _y, w, h) in rects.items()})
    # ISO Enter reaches up into the row above, where ANSI has \
    main = {(bc.cell.row - fn_row, bc.cell.col): bc.cell.zone_id for bc in by_group["main"]}
    enter = main.get((3, 13))
    if enter is not None and (2, 13) not in main:
        x, y, w, _h = keys[enter]
        keys[enter] = (x, y - 1, w, 2.0)
    for group, first_col, left in (("extras", 14, _NAV_X), ("numpad", 17, _NUMPAD_X)):
        for bc in by_group.get(group, []):
            c = bc.cell
            keys[c.zone_id] = (left + c.col - first_col, y_of(c.row - fn_row), c.width, c.height)

    def button(col: int) -> Rect:  # centered above the key in that column
        return (_FN_X[col] + (1 - _MEDIA_SIZE) / 2, 0.06, _MEDIA_SIZE, _MEDIA_SIZE)

    for bc in media:
        keys[bc.cell.zone_id] = button(bc.cell.col)
    width = (_NUMPAD_X + 4) if "numpad" in by_group else (_NAV_X + 3)
    return Geometry(
        keys=keys,
        round_keys=frozenset(bc.cell.zone_id for bc in media),
        width=width,
        height=y_of(5) + 1,
        # Lightspeed, Bluetooth and Game Mode buttons; the volume roller
        round_parts=tuple(button(col) for col in (2, 3, 4)) if g915x else (),
        square_parts=((_NAV_X + 0.1, 0.0, 2.8, 0.82),) if g915x else (),
    )
