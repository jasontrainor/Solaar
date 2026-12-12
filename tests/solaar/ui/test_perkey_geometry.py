import itertools

import pytest

from solaar.ui.perkey.binding import bind
from solaar.ui.perkey.geometry import keyboard_geometry
from solaar.ui.perkey.layout import BoundCell
from solaar.ui.perkey.layout import Cell
from solaar.ui.perkey.layouts import _FAMILY_LAYOUTS
from solaar.ui.perkey.layouts import keyboard_ansi
from solaar.ui.perkey.layouts import keyboard_g915x_tkl
from solaar.ui.perkey.layouts import keyboard_iso_qwerty
from solaar.ui.perkey.layouts import mouse_g502x
from solaar.ui.perkey.tools import TOOLS
from solaar.ui.perkey.tools import ToolContext

G915X = keyboard_g915x_tkl.with_top_bar(keyboard_ansi.LAYOUT_TKL)
ALL = [layout for pair in _FAMILY_LAYOUTS.values() for layout in pair] + [G915X]


def _geometry(layout):
    bound = bind(layout, [c.zone_id for c in layout.cells], str)
    return bound, keyboard_geometry(bound.matrix, bound.description)


@pytest.mark.parametrize("layout", ALL, ids=lambda layout: layout.description)
def test_every_key_has_a_place_of_its_own(layout):
    bound, geometry = _geometry(layout)
    assert set(geometry.keys) == {bc.cell.zone_id for bc in bound.matrix}
    for (ax, ay, aw, ah), (bx, by, bw, bh) in itertools.combinations(geometry.keys.values(), 2):
        overlap_x = min(ax + aw, bx + bw) - max(ax, bx)
        overlap_y = min(ay + ah, by + bh) - max(ay, by)
        assert overlap_x <= 1e-6 or overlap_y <= 1e-6
    for x, y, w, h in geometry.keys.values():
        assert 0 <= x and x + w <= geometry.width + 1e-6
        assert 0 <= y and y + h <= geometry.height + 1e-6


@pytest.mark.parametrize("layout", ALL, ids=lambda layout: layout.description)
def test_rows_of_the_main_block_end_together(layout):
    _bound, geometry = _geometry(layout)
    for zone in (39, 37, 109, 108):  # Backspace, Enter, right Shift, right Ctrl
        x, _y, w, _h = geometry.keys[zone]
        assert x + w == pytest.approx(15.0)


def test_iso_enter_is_two_rows_tall_and_left_shift_short():
    _bound, iso = _geometry(keyboard_iso_qwerty.LAYOUT_TKL)
    _bound, ansi = _geometry(keyboard_ansi.LAYOUT_TKL)
    assert iso.keys[37][3] == 2.0 and ansi.keys[37][3] == 1.0
    assert iso.keys[105][2] == 1.25 and ansi.keys[105][2] == 2.25


def test_other_devices_have_no_keyboard_geometry():
    assert _geometry(mouse_g502x.LAYOUT)[1] is None


def _context(colors=None):
    bound, geometry = _geometry(G915X)
    cells = {bc.cell.zone_id: bc for bc in bound.matrix}

    def rect_of(bc):
        return geometry.keys[bc.cell.zone_id] if bc.cell.x is None else (bc.cell.x, bc.cell.y, 0, 0)

    ctx = ToolContext(1, 1, cells, current_colors=colors or {}, rect_of=rect_of, touch_gap=0.7)
    return ctx, {bc.cell.label: bc for bc in bound.matrix}


def test_rect_paints_the_keys_in_the_drawn_rectangle():
    ctx, key = _context()
    zones = TOOLS["rect"].compute(key["E"], key["F"], (), ctx)
    labels = {ctx.cells_by_zone[z].cell.label for z in zones}
    assert labels == {"E", "R", "D", "F"}


def test_rect_can_start_between_keys():
    ctx, key = _context()
    gap = BoundCell(Cell(zone_id=-1, row=0, col=0, x=15.2, y=1.2), bound=False)
    zones = TOOLS["rect"].compute(gap, key["PgDn"], (), ctx)
    labels = {ctx.cells_by_zone[z].cell.label for z in zones}
    assert labels == {"PrtSc", "ScrLk", "Pause", "Ins", "Home", "PgUp", "Del", "End", "PgDn"}


def test_fill_crosses_the_gaps_between_blocks_but_not_other_colors():
    ctx, key = _context()
    assert len(TOOLS["bucket"].compute(key["A"], None, (), ctx)) == len(ctx.cells_by_zone)
    wasd = {key[k].cell.zone_id: 5 for k in "WASD"}
    ctx, key = _context(wasd)
    assert set(TOOLS["bucket"].compute(key["S"], None, (), ctx)) == set(wasd)
