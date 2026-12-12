## Copyright (C) 2012-2013  Daniel Pavel
## Copyright (C) 2014-2024  Solaar Contributors https://pwr-solaar.github.io/Solaar/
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

import logging

from enum import Enum
from enum import IntEnum

import gi

from gi.repository.GObject import TYPE_PYOBJECT
from logitech_receiver import hidpp10_constants
from logitech_receiver.common import LOGITECH_VENDOR_ID
from logitech_receiver.common import NamedInt

from solaar import NAME
from solaar.i18n import _
from solaar.i18n import ngettext

from . import action
from . import config_panel
from . import diversion_rules
from . import icons
from . import style
from .about import about
from .common import ui_async
from .device_list import DeviceList
from .device_picture import BatteryGauge
from .device_picture import DevicePicture
from .device_picture import DevicePictureButton

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import GLib  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402

logger = logging.getLogger(__name__)

_SMALL_BUTTON_ICON_SIZE = Gtk.IconSize.MENU
_NORMAL_BUTTON_ICON_SIZE = Gtk.IconSize.BUTTON
_INFO_ICON_SIZE = Gtk.IconSize.LARGE_TOOLBAR
try:
    gi.check_version("3.7.4")
    _CAN_SET_ROW_NONE = None
except (ValueError, AttributeError):
    _CAN_SET_ROW_NONE = ""


class Column(IntEnum):
    """Columns of tree model."""

    PATH = 0
    NUMBER = 1
    ACTIVE = 2
    NAME = 3
    ICON = 4
    STATUS_TEXT = 5
    STATUS_ICON = 6
    DEVICE = 7


_COLUMN_TYPES = (str, int, bool, str, str, str, str, TYPE_PYOBJECT)
_TREE_SEPATATOR = (None, 0, False, None, None, None, None, None)
assert len(_TREE_SEPATATOR) == len(_COLUMN_TYPES)
assert len(_COLUMN_TYPES) == len(Column)


class GtkSignal(Enum):
    CLICKED = "clicked"
    DELETE_EVENT = "delete-event"


def _new_button(label, icon_name=None, icon_size=_NORMAL_BUTTON_ICON_SIZE, tooltip=None, toggle=False, clicked=None):
    b = Gtk.ToggleButton() if toggle else Gtk.Button()
    c = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 5)
    if icon_name:
        c.pack_start(Gtk.Image.new_from_icon_name(icon_name, icon_size), True, True, 0)
    if label:
        c.pack_start(Gtk.Label(label=label), True, True, 0)
    b.add(c)
    if clicked is not None:
        b.connect(GtkSignal.CLICKED.value, clicked)
    if tooltip:
        b.set_tooltip_text(tooltip)
    if not label and icon_size < _NORMAL_BUTTON_ICON_SIZE:
        b.set_relief(Gtk.ReliefStyle.NONE)
        b.set_focus_on_click(False)
    return b


def _create_receiver_panel():
    p = Gtk.Box.new(Gtk.Orientation.VERTICAL, 12)
    p.set_valign(Gtk.Align.START)
    style.add(p, style.CARD)

    p._count = Gtk.Label(xalign=0.0)
    p._count.set_line_wrap(True)
    p._count.set_margin_top(16)
    p._count.set_margin_bottom(16)
    p._count.set_margin_start(16)
    p._count.set_margin_end(16)
    p.pack_start(p._count, False, False, 0)

    p._scanning = Gtk.Label(label=_("Scanning") + "...")
    p._spinner = Gtk.Spinner()

    bp = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 8)
    bp.set_margin_start(16)
    bp.pack_start(p._spinner, False, False, 0)
    bp.pack_start(p._scanning, False, False, 0)
    p.pack_end(bp, False, False, 0)

    return p


def _create_device_panel():
    p = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
    p._config = config_panel.create()
    p.pack_start(p._config, True, True, 0)
    return p


def _create_status_pills(p):
    """Battery, link and light level of a device: icon and value only, with the
    label kept for the tooltip and screen readers."""

    def _pill(label_text, icon):
        b = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 6)
        style.add(b, style.PILL)

        b._label = Gtk.Label(label=label_text)
        b._label.set_no_show_all(True)
        b.pack_start(b._label, False, False, 0)

        b._icon = icon
        b.pack_start(b._icon, False, False, 0)

        b._text = Gtk.Label()
        b.pack_start(b._text, False, False, 0)

        return b

    status = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 8)
    for name, label, icon in (
        ("_battery", _("Battery"), BatteryGauge()),
        ("_secure", _("Wireless Link"), Gtk.Image()),
        ("_lux", _("Lighting"), Gtk.Image()),
    ):
        pill = _pill(label, icon)
        setattr(p, name, pill)
        status.pack_start(pill, False, False, 0)
    return status


def _create_banner(p):
    """The top of the info panel: what is selected, how it's doing, and a picture of it."""
    banner = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 16)
    style.add(banner, style.BANNER)

    p._title = Gtk.Label(xalign=0.0)
    p._title.set_line_wrap(True)
    style.add(p._title, style.BANNER_TITLE)
    p._status = _create_status_pills(p._device)
    p._buttons = _create_buttons_box()

    text = Gtk.Box.new(Gtk.Orientation.VERTICAL, 12)
    text.set_border_width(18)
    text.pack_start(p._title, False, False, 0)
    text.pack_start(p._status, False, False, 0)
    text.pack_end(p._buttons, False, False, 0)
    banner.pack_start(text, False, False, 0)

    p._picture = DevicePicture(170, 170)
    p._picture_button = DevicePictureButton(p._picture, _open_device_editor)
    p._picture_button.set_border_width(12)
    banner.pack_start(p._picture_button, True, True, 0)
    return banner


def _open_device_editor():
    device = _find_selected_device()
    if device is not None:
        config_panel.open_editor(device)


def _update_picture(device):
    _info._picture.set_device(device)
    _info._picture_button.set_action(config_panel.editor_description(device) if device.kind is not None else None)


def _create_details_panel():
    p = Gtk.Box.new(Gtk.Orientation.VERTICAL, 0)
    style.add(p, style.CARD)

    p._text = Gtk.Label(xalign=0.0)
    p._text.set_margin_start(16)
    p._text.set_margin_end(16)
    p._text.set_margin_top(10)
    p._text.set_margin_bottom(10)
    p._text.set_selectable(True)
    p._text.set_line_wrap(True)
    p.pack_start(p._text, False, False, 0)

    return p


def _create_buttons_box():
    bb = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 8)

    bb._details = _new_button(
        _("Details"),
        tooltip=_("Show Technical Details"),
        toggle=True,
        clicked=_update_details,
    )

    def _pair_new_device(trigger):
        assert _find_selected_device_id() is not None
        receiver = _find_selected_device()
        assert receiver is not None
        assert bool(receiver)
        assert receiver.kind is None
        action.pair(_window, receiver)

    bb._pair = _new_button(_("Pair new device"), "list-add", clicked=_pair_new_device)
    bb.pack_start(bb._pair, False, False, 0)
    bb.pack_start(bb._details, False, False, 0)

    def _unpair_current_device(trigger):
        assert _find_selected_device_id() is not None
        device = _find_selected_device()
        assert device is not None
        assert device.kind is not None
        action.unpair(_window, device)

    bb._unpair = _new_button(_("Unpair"), clicked=_unpair_current_device)
    bb.pack_start(bb._unpair, False, False, 0)

    return bb


def _create_empty_panel():
    p = Gtk.Box.new(Gtk.Orientation.VERTICAL, 12)
    p.set_valign(Gtk.Align.CENTER)
    icon = Gtk.Image.new_from_icon_name(NAME.lower(), Gtk.IconSize.DIALOG)
    icon.set_pixel_size(96)
    p.pack_start(icon, False, False, 0)
    p.pack_start(style.add(Gtk.Label(label=_("Select a device")), "dim-label"), False, False, 0)
    return p


def _create_info_panel():
    p = Gtk.Box.new(Gtk.Orientation.VERTICAL, 12)

    p._receiver = _create_receiver_panel()
    p._device = _create_device_panel()
    p.pack_start(_create_banner(p), False, False, 0)
    p.pack_start(_details, False, False, 0)
    p.pack_start(p._receiver, False, False, 0)
    p.pack_start(p._device, True, True, 0)

    return p


def _create_window_layout():
    assert _tree is not None
    assert _details is not None
    assert _info is not None
    assert _empty is not None

    tree_scroll = Gtk.ScrolledWindow()
    tree_scroll.add(_tree)
    tree_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    _tree.set_margin_top(6)
    _tree.set_margin_bottom(6)
    tree_scroll.set_size_request(250, 0)  # enough for most names; the settings get the rest
    style.add(tree_scroll, style.SIDEBAR)

    _info.set_border_width(12)

    panel = Gtk.Box.new(Gtk.Orientation.HORIZONTAL, 0)
    panel.pack_start(tree_scroll, False, False, 0)
    panel.pack_start(_info, True, True, 0)
    panel.pack_start(_empty, True, True, 0)
    panel.show_all()

    _details.set_visible(False)
    _info.set_visible(False)
    return panel


def _create_header_bar():
    """Title bar holding the window-wide actions: Rule Editor, About and Quit."""
    header = Gtk.HeaderBar()
    header.set_title(NAME)
    header.set_show_close_button(True)

    menu = Gtk.Menu()
    for label, handler in (
        (_("About %s") % NAME, lambda *_a: about.show()),
        (_("Quit %s") % NAME, lambda *_a: destroy()),
    ):
        item = Gtk.MenuItem.new_with_label(label)
        item.connect("activate", handler)
        menu.append(item)
    menu.show_all()
    menu_button = Gtk.MenuButton()
    menu_button.set_popup(menu)
    menu_button.add(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
    menu_button.set_tooltip_text(_("Menu"))
    header.pack_end(menu_button)

    rules_button = _new_button(_("Rule Editor"), clicked=lambda *_trigger: diversion_rules.show_window(_model))
    rules_button.set_tooltip_text(_("Open the rule editor"))
    header.pack_end(rules_button)

    header.show_all()
    return header


def _create(delete_action):
    window = Gtk.Window()
    window.set_title(NAME)
    window.set_role("status-window")
    window.connect(GtkSignal.DELETE_EVENT.value, delete_action)
    window.set_titlebar(_create_header_bar())

    vbox = _create_window_layout()
    window.add(vbox)

    geometry = Gdk.Geometry()
    geometry.min_width = 720
    geometry.min_height = 420
    window.set_geometry_hints(vbox, geometry, Gdk.WindowHints.MIN_SIZE)
    window.set_default_size(920, 740)
    window.set_position(Gtk.WindowPosition.CENTER)

    style.add(window, style.WINDOW)

    return window


def _find_selected_device():
    item = _tree.get_selected_iter()
    return _model.get_value(item, Column.DEVICE) if item else None


def _find_selected_device_id():
    item = _tree.get_selected_iter()
    if item:
        return _model.get_value(item, Column.PATH), _model.get_value(item, Column.NUMBER)


def _device_selected(item):
    """Another row was selected in the device list, or None when the selected one was removed."""
    device = _model.get_value(item, Column.DEVICE) if item else None
    _update_info_panel(device or None, full=True)
    if device and str(device.kind).lower() == "keyboard":
        ui_async(_read_keyboard_layout, device)


def _read_keyboard_layout(device):
    """Which region a keyboard is for, so that its picture has the right keys."""
    if device.online and device.keyboard_layout is not None:
        GLib.idle_add(_setting_shown, device)


def _setting_shown(device):
    """A setting got a new value, which can change the colors the device has."""
    if _window is None:
        return
    _tree.refresh_device(device)
    if _find_selected_device() is device:
        _update_picture(device)


def _receiver_row(receiver_path, receiver=None):
    assert receiver_path
    r = _model.get_iter_first()
    while r:
        r = _model.iter_next(r)

    item = _model.get_iter_first()
    while item:
        # first row matching the path must be the receiver one
        if _model.get_value(item, Column.PATH) == receiver_path:
            return item
        item = _model.iter_next(item)

    if not item and receiver:
        icon_name = icons.device_icon_name(receiver.name)
        status_text = None
        status_icon = None
        row_data = (receiver_path, 0, True, receiver.name, icon_name, status_text, status_icon, receiver)
        assert len(row_data) == len(_TREE_SEPATATOR)
        logger.debug("new receiver row %s", row_data)
        item = _model.append(None, row_data)
        if _TREE_SEPATATOR:
            _model.append(None, _TREE_SEPATATOR)

    return item or None


def _device_row(receiver_path, device_number, device=None):
    assert device_number is not None
    if receiver_path is None:
        return None

    receiver_row = _receiver_row(receiver_path, None if device is None else device.receiver)
    if device_number == 0xFF or device_number == 0x0:  # direct-connected device, receiver row is device row
        if receiver_row:
            return receiver_row
        item = None
        new_child_index = 0
    else:
        item = _model.iter_children(receiver_row)
        new_child_index = 0
        while item:
            if _model.get_value(item, Column.PATH) != receiver_path:
                logger.warning(
                    "path for device row %s different from path for receiver %s",
                    _model.get_value(item, Column.PATH),
                    receiver_path,
                )
            item_number = _model.get_value(item, Column.NUMBER)
            if item_number == device_number:
                return item
            if item_number > device_number:
                item = None
                break
            new_child_index += 1
            item = _model.iter_next(item)

    if not item and device:
        icon_name = icons.device_icon_name(device.name, device.kind)
        status_text = None
        status_icon = None
        row_data = (
            receiver_path,
            device_number,
            bool(device.online),
            device.codename,
            icon_name,
            status_text,
            status_icon,
            device,
        )
        assert len(row_data) == len(_TREE_SEPATATOR)
        logger.debug("new device row %s at index %d", row_data, new_child_index)
        item = _model.insert(receiver_row, new_child_index, row_data)

    return item or None


def select(receiver_path, device_number=None):
    assert _window
    assert receiver_path is not None
    if device_number is None:
        item = _receiver_row(receiver_path)
    else:
        item = _device_row(receiver_path, device_number)
    if item:
        _tree.select_iter(item)
    else:
        logger.warning("select(%s, %s) failed to find an item", receiver_path, device_number)


def _hide(w, _ignore=None):
    assert w == _window
    # some window managers move the window to 0,0 after hide()
    # so try to remember the last position
    position = _window.get_position()
    _window.hide()
    _window.move(*position)
    return True


def popup(trigger=None, receiver_path=None, device_id=None):
    if receiver_path:
        select(receiver_path, device_id)
    _window.present()
    return True


def toggle(trigger=None):
    if _window.get_visible():
        _hide(_window)
    else:
        _window.present()


def _update_details(button):
    assert button
    visible = button.get_active()

    if visible:
        # _details._text.set_markup('<small>reading...</small>')

        def _details_items(device, read_all=False):
            # If read_all is False, only return stuff that is ~100% already
            # cached, and involves no HID++ calls.

            yield _("Path"), device.path
            if device.kind is None:
                yield _("USB ID"), f"{LOGITECH_VENDOR_ID:04x}:" + device.product_id

                if read_all:
                    yield _("Serial"), device.serial
                else:
                    yield _("Serial"), "..."

            else:
                # yield ('Codename', device.codename)
                yield _("Index"), device.number
                if device.wpid:
                    yield _("Wireless PID"), device.wpid
                if device.product_id:
                    yield _("Product ID"), f"{LOGITECH_VENDOR_ID:04x}:" + device.product_id
                hid_version = device.protocol
                cent_proto = getattr(device, "_centurion_protocol", None)
                if cent_proto:
                    yield _("Protocol"), f"Centurion {cent_proto[0]}.{cent_proto[1]}"
                elif hid_version:
                    yield _("Protocol"), f"HID++ {hid_version:1.1f}"
                else:
                    yield _("Protocol"), _("Unknown")
                if read_all and device.polling_rate:
                    yield _("Polling rate"), device.polling_rate

                if read_all or not device.online:
                    yield _("Serial"), device.serial
                else:
                    yield _("Serial"), "..."
                if read_all and device.unitId and device.unitId != device.serial:
                    yield _("Unit ID"), device.unitId

            if read_all:
                if device.firmware:
                    for fw in list(device.firmware):
                        yield "  " + _(str(fw.kind)), (fw.name + " " + fw.version).strip()
            elif device.kind is None or device.online:
                yield f"  {_('Firmware')}", "..."

            flag_bits = device.notification_flags
            if flag_bits is not None:
                flag_names = hidpp10_constants.flags_to_str(flag_bits, fallback=f"({_('none')})")
                yield _("Notifications"), flag_names

        def _set_details(text):
            _details._text.set_markup(text)

        def _make_text(items):
            text = "\n".join("%-13s: %s" % (name, value) for name, value in items)
            return f"<small><tt>{text}</tt></small>"

        def _displayable_items(items):
            for name, value in items:
                value = GLib.markup_escape_text(str(value).replace("\x00", "")).strip()
                if value:
                    yield name, value

        def _read_slow(device):
            items = _details_items(selected_device, True)
            items = _displayable_items(items)
            text = _make_text(items)
            if device == _details._current_device:
                GLib.idle_add(_set_details, text)

        selected_device = _find_selected_device()
        assert selected_device
        _details._current_device = selected_device

        read_all = not (selected_device.kind is None or selected_device.online)
        items = _details_items(selected_device, read_all)
        _set_details(_make_text(items))

        if read_all:
            _details._current_device = None
        else:
            ui_async(_read_slow, selected_device)

    _details.set_visible(visible)


def _update_receiver_panel(receiver, panel, buttons, full=False):
    assert receiver

    devices_count = len(receiver)

    paired_text = (
        _(_("No device paired."))
        if devices_count == 0
        else ngettext("%(count)s paired device.", "%(count)s paired devices.", devices_count) % {"count": devices_count}
    )

    if receiver.max_devices > 0:
        paired_text += (
            "\n\n<small>%s</small>"
            % ngettext(
                "Up to %(max_count)s device can be paired to this receiver.",
                "Up to %(max_count)s devices can be paired to this receiver.",
                receiver.max_devices,
            )
            % {"max_count": receiver.max_devices}
        )
    elif devices_count > 0:
        paired_text += f"\n\n<small>{_('Only one device can be paired to this receiver.')}</small>"
    pairings = receiver.remaining_pairings()
    if pairings is not None and pairings >= 0:
        paired_text += "\n<small>%s</small>" % (
            ngettext("This receiver has %d pairing remaining.", "This receiver has %d pairings remaining.", pairings)
            % pairings
        )

    panel._count.set_markup(paired_text)

    is_pairing = receiver.pairing.lock_open
    if is_pairing:
        panel._scanning.set_visible(True)
        if not panel._spinner.get_visible():
            panel._spinner.start()
        panel._spinner.set_visible(True)
    else:
        panel._scanning.set_visible(False)
        if panel._spinner.get_visible():
            panel._spinner.stop()
        panel._spinner.set_visible(False)

    panel.set_visible(True)

    # b._insecure.set_visible(False)
    buttons._unpair.set_visible(False)

    if (
        not is_pairing
        and (receiver.remaining_pairings() is None or receiver.remaining_pairings() != 0)
        and (receiver.re_pairs or devices_count < receiver.max_devices)
    ):
        buttons._pair.set_sensitive(True)
    else:
        buttons._pair.set_sensitive(False)

    buttons._pair.set_visible(True)


def _update_device_panel(device, panel, buttons, full=False):
    assert device
    is_online = bool(device.online)
    panel.set_sensitive(is_online)

    if device.battery_info is None or device.battery_info.level is None:
        device.read_battery()

    battery_level = device.battery_info.level if device.battery_info is not None else None
    battery_voltage = device.battery_info.voltage if device.battery_info is not None else None
    if battery_level is None and battery_voltage is None:
        panel._battery.set_visible(False)
    else:
        panel._battery.set_visible(True)
        battery_next_level = device.battery_info.next_level
        charging = device.battery_info.charging() if device.battery_info is not None else None
        panel._battery._icon.show_level(battery_level, charging)
        panel._battery._text.set_sensitive(is_online)

        if battery_voltage is not None:
            panel._battery._label.set_text(_("Battery Voltage"))
            text = f"{int(battery_voltage)}mV"
            tooltip_text = _("Voltage reported by battery")
        else:
            panel._battery._label.set_text(_("Battery Level"))
            text = ""
            tooltip_text = _("Approximate level reported by battery")
        if battery_voltage is not None and battery_level is not None:
            text += ", "
        if battery_level is not None:
            text += _(str(battery_level)) if isinstance(battery_level, NamedInt) else f"{int(battery_level)}%"
        if battery_next_level is not None and not charging:
            if isinstance(battery_next_level, NamedInt):
                text += "<small> (" + _("next reported ") + _(str(battery_next_level)) + ")</small>"
            else:
                text += "<small> (" + _("next reported ") + f"{int(battery_next_level)}%" + ")</small>"
            tooltip_text = tooltip_text + _(" and next level to be reported.")
        if is_online:
            if charging:
                text += f" <small>({_('charging')})</small>"
        else:
            text += f" <small>({_('last known')})</small>"

        panel._battery._text.set_markup(text)
        panel._battery.set_tooltip_text(tooltip_text)

    if device.link_encrypted is None:
        panel._secure.set_visible(False)
    elif is_online:
        panel._secure.set_visible(True)
        panel._secure._icon.set_visible(True)
        if device.link_encrypted is True:
            panel._secure._text.set_text(_("encrypted"))
            panel._secure._icon.set_from_icon_name("security-high", _INFO_ICON_SIZE)
            style.set_if(panel._secure, style.WARNING, False)
            panel._secure.set_tooltip_text(_("The wireless link between this device and its receiver is encrypted."))
        else:
            panel._secure._text.set_text(_("not encrypted"))
            panel._secure._icon.set_from_icon_name("security-low", _INFO_ICON_SIZE)
            style.set_if(panel._secure, style.WARNING, True)
            panel._secure.set_tooltip_text(
                _(
                    "The wireless link between this device and its receiver is not encrypted.\n"
                    "This is a security issue for pointing devices, and a major security issue for text-input devices."
                )
            )
    else:
        panel._secure.set_visible(True)
        panel._secure._icon.set_visible(False)
        style.set_if(panel._secure, style.WARNING, False)
        panel._secure._text.set_markup(f"<small>{_('offline')}</small>")
        panel._secure.set_tooltip_text("")

    if is_online:
        light_level = device.battery_info.light_level if device.battery_info is not None else None
        if light_level is None:
            panel._lux.set_visible(False)
        else:
            panel._lux._icon.set_from_icon_name(icons.lux(light_level), _INFO_ICON_SIZE)
            panel._lux._text.set_text(_("%(light_level)d lux") % {"light_level": light_level})
            panel._lux.set_visible(True)
    else:
        panel._lux.set_visible(False)

    buttons._pair.set_visible(False)
    buttons._unpair.set_sensitive(device.receiver.may_unpair if device.receiver else False)
    buttons._unpair.set_visible(True)

    panel.set_visible(True)

    if full:
        config_panel.update(device, is_online)


def _update_info_panel(device, full=False):
    if device is None:
        # no selected device, show the 'empty' panel
        _details.set_visible(False)
        _info.set_visible(False)
        _empty.set_visible(True)
        return

    # a receiver must be valid
    # a device must be paired
    assert device

    _info._title.set_text(device.name)
    _info._status.set_visible(device.kind is not None)

    if device.kind is None:
        _info._device.set_visible(False)
        _info._title.set_sensitive(True)
        _update_receiver_panel(device, _info._receiver, _info._buttons, full)
    else:
        _info._receiver.set_visible(False)
        is_online = bool(device.online)
        _info._title.set_sensitive(is_online)
        _update_device_panel(device, _info._device, _info._buttons, full)

    _update_picture(device)
    _empty.set_visible(False)
    _info.set_visible(True)

    if full:
        _update_details(_info._buttons._details)


# window layout:
#  +----------------------------------+
#  |  device   | name, status, picture|
#  |  list     |----------------------|
#  |           | (details)            |
#  |           |----------------------|
#  |           | receiver or settings |
#  +----------------------------------+
# with nothing selected, the right-hand side is the empty panel
# the details panel can be toggled on/off

_model = None
_tree = None
_details = None
_info = None
_empty = None
_window = None


def init(show_window, hide_on_close):
    Gtk.Window.set_default_icon_name(NAME.lower())

    global _model, _tree, _details, _info, _empty, _window
    style.install()
    _model = Gtk.TreeStore(*_COLUMN_TYPES)
    _tree = DeviceList(_model, Column, _device_selected)
    _details = _create_details_panel()
    _info = _create_info_panel()
    _empty = _create_empty_panel()
    _window = _create(_hide if hide_on_close else destroy)
    config_panel.on_setting_shown = _setting_shown
    if show_window:
        _window.present()


def destroy(_ignore1=None, _ignore2=None):
    global _model, _tree, _details, _info, _empty, _window
    w, _window = _window, None
    w.destroy()
    w = None
    config_panel.destroy()

    _empty = None
    _info = None
    _details = None
    _tree = None
    _model = None


def update(device, need_popup=False, refresh=False):
    if _window is None:
        return

    assert device is not None

    if need_popup:
        popup()

    selected_device_id = _find_selected_device_id()

    if device.kind is None:  # receiver
        # receiver
        is_alive = bool(device)
        item = _receiver_row(device.path, device if is_alive else None)

        if is_alive and item:
            was_pairing = bool(_model.get_value(item, Column.STATUS_ICON))
            is_pairing = (not device.isDevice) and bool(device.pairing.lock_open)
            _model.set_value(item, Column.STATUS_ICON, "network-wireless" if is_pairing else _CAN_SET_ROW_NONE)

            if selected_device_id == (device.path, 0):
                full_update = need_popup or was_pairing != is_pairing
                _update_info_panel(device, full=full_update)

        elif item:
            if _TREE_SEPATATOR:
                separator = _model.iter_next(item)
                if separator:
                    _model.remove(separator)
            _model.remove(item)

    else:
        path = device.receiver.path if device.receiver is not None else device.path
        assert device.number is not None and device.number >= 0, f"invalid device number{str(device.number)}"
        item = _device_row(path, device.number, device if bool(device) else None)

        if bool(device) and item:
            update_device(device, item, selected_device_id, need_popup, full=refresh)
        elif item:
            _model.remove(item)
            config_panel.clean(device)


def update_device(device, item, selected_device_id, need_popup, full=False):
    was_online = _model.get_value(item, Column.ACTIVE)
    is_online = bool(device.online)
    _model.set_value(item, Column.ACTIVE, is_online)

    battery_level = device.battery_info.level if device.battery_info is not None else None
    battery_voltage = device.battery_info.voltage if device.battery_info is not None else None
    if battery_level is None:
        _model.set_value(item, Column.STATUS_TEXT, _CAN_SET_ROW_NONE)
        _model.set_value(item, Column.STATUS_ICON, _CAN_SET_ROW_NONE)
    else:
        if battery_voltage is not None and False:  # Use levels instead of voltage here
            status_text = f"{int(battery_voltage)}mV"
        elif isinstance(battery_level, NamedInt):
            status_text = _(str(battery_level))
        else:
            status_text = f"{int(battery_level)}%"
        _model.set_value(item, Column.STATUS_TEXT, status_text)

        charging = device.battery_info.charging() if device.battery_info is not None else None
        icon_name = icons.battery(battery_level, charging)
        _model.set_value(item, Column.STATUS_ICON, icon_name)

    _model.set_value(item, Column.NAME, device.codename)

    if selected_device_id is None or need_popup:
        select(device.receiver.path if device.receiver else device.path, device.number)
    elif selected_device_id == (device.receiver.path if device.receiver else device.path, device.number):
        full_update = full or was_online != is_online
        _update_info_panel(device, full=full_update)


def find_device(serial):
    assert serial, "need serial number or unit ID to find a device"
    result = None

    def check(_store, _treepath, row):
        nonlocal result
        device = _model.get_value(row, Column.DEVICE)
        if device and device.kind and (device.unitId == serial or device.serial == serial):
            result = device
            return True

    _model.foreach(check)
    return result
