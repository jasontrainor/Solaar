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

"""Select a physical key on the MX Keys and edit its special action."""

from __future__ import annotations

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402
from gi.repository import Pango  # NOQA: E402
from logitech_receiver import button_keys  # NOQA: E402
from logitech_receiver.settings_templates import KeyboardMapping  # NOQA: E402

from solaar.i18n import _  # NOQA: E402
from solaar.i18n import ngettext  # NOQA: E402

from .. import style  # NOQA: E402
from ..mouse_buttons.key_dialog import KeyDialog  # NOQA: E402
from . import mx_keys as mx  # NOQA: E402
from .app_shortcuts import registry  # NOQA: E402
from .picture import MXKeysPicture  # NOQA: E402


def key_names(keys, choices):
    """Match by HID++ control ID, never by enumeration order or translated text."""
    names = {int(key): _(str(key)) for key in choices}
    result = {}
    for key in keys:
        cid = key.cid
        if cid not in names:
            continue
        name = names.pop(cid)
        if cid in mx.FUNCTIONS:
            name = f"{key.label}   ·   {name}"
        if cid in mx.EASY_SWITCH:
            name = _("Easy-Switch %s") % key.label
        result[cid] = name
    # Keep any additional firmware controls available through the key selector.
    result.update(names)
    return result


class Shortcuts:
    """Keep the key picker, preset shortcuts and keycaps on the same layout."""

    def __init__(self, legends):
        self.labels = {
            usage: legends.get(button_keys.key_evdev_codes(usage)[0], button_keys.key_name(usage))
            for usage in button_keys.KEYS
        }
        by_letter = {label: usage for usage, label in self.labels.items()}
        self.presets = {}
        for label, letter in (
            (_("Copy"), "C"),
            (_("Paste"), "V"),
            (_("Cut"), "X"),
            (_("Undo"), "Z"),
            (_("Select all"), "A"),
            (_("Find"), "F"),
        ):
            if letter in by_letter:
                code = 0x0100 | by_letter[letter]  # left Ctrl
                self.presets[code] = f"{label}   ·   {self.key_name(code)}"

    def key_name(self, code):
        key = self.labels.get(code & 0xFF)
        if not key:
            return button_keys.key_name(code)
        modifiers = button_keys.key_name(code & 0xFF00)
        return f"{modifiers}+{key}" if modifiers else key

    def actions(self, choices, current):
        actions = {0: _("Default")}
        for token, binding in KeyboardMapping.app_shortcuts.items():
            actions[token] = f"{registry.labels[token]}   ·   {self.key_name(choices.key_code(binding))}"
        actions.update({choices.KEY_BASE | code: label for code, label in self.presets.items()})
        actions.update({int(action): str(action) for action in choices if action >= choices.MEDIA_BASE})
        actions[4] = _("Disabled")
        actions[1] = _("Divert to rules")
        if isinstance(current, str) and current not in actions:
            actions[current] = registry.labels.get(current, current) + "   ·   " + _("Unavailable")
        elif current not in actions:
            code = choices.key_code(current)
            actions[current] = self.key_name(code) if code else _("Unknown action")
        return actions

    def app_hint(self, choices, current):
        if isinstance(current, str):
            if current not in KeyboardMapping.app_shortcuts:
                return _("This key is inactive. Check the app’s global shortcut in GNOME or choose another action.")
            return _("This key follows the app’s global shortcut in GNOME. Keep Solaar and the app running.")
        code = choices.key_code(current)
        if code:
            for token, binding in KeyboardMapping.app_shortcuts.items():
                # An app may display the US name for the same physical key.
                name = self.key_name(choices.key_code(binding))
                if current == binding or button_keys.key_name(code) == name:
                    return _("GNOME uses %(keys)s for %(action)s. Select that action to follow shortcut changes.") % {
                        "keys": name,
                        "action": registry.labels[token],
                    }
        return None


class MappingWindow(Gtk.Window):
    def __init__(self, control):
        super().__init__(transient_for=control.get_toplevel(), destroy_with_parent=True)
        self.control = control
        self.picture = MXKeysPicture()
        self.shortcuts = Shortcuts(self.picture.legends)
        self.names = {}
        self.hover = None
        self._syncing = False
        style.add(self, style.WINDOW)
        self.set_default_size(1100, 540)
        header = Gtk.HeaderBar(title=_("Key Mapping"), subtitle=control.setting._device.name, show_close_button=True)
        self.set_titlebar(header)
        self.reset = Gtk.Button(label=_("Reset mappings…"))
        self.reset.connect("clicked", self._reset)
        header.pack_start(self.reset)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, border_width=18)
        self.add(content)
        banner = style.add(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), style.BANNER)
        content.pack_start(banner, True, True, 0)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, border_width=20)
        banner.pack_start(inner, True, True, 0)
        heading = Gtk.Box(spacing=8)
        heading.add(Gtk.Label(label=_("Select a highlighted key to change its action.")))
        self.count = Gtk.Label()
        heading.pack_end(self.count, False, False, 0)
        inner.pack_start(heading, False, False, 0)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(640, 205)
        self.area.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.area.connect("draw", self._draw)
        self.area.connect("button-press-event", self._press)
        self.area.connect("motion-notify-event", self._motion)
        self.area.connect("leave-notify-event", lambda *_args: self._set_hover(None))
        inner.pack_start(self.area, True, True, 0)

        self.controls = Gtk.Grid(column_spacing=12, row_spacing=6)
        content.pack_start(self.controls, False, False, 0)
        self.key = Gtk.ComboBoxText(hexpand=True)
        self.action = Gtk.ComboBoxText(hexpand=True)
        self.action.get_cells()[0].set_properties(ellipsize=Pango.EllipsizeMode.END, max_width_chars=52)
        for column, (combo, title) in enumerate(((self.key, _("_Key")), (self.action, _("_Assigned action")))):
            label = Gtk.Label(label=title, use_underline=True, xalign=0)
            label.set_mnemonic_widget(combo)
            combo.get_accessible().set_name(title.replace("_", ""))
            self.controls.attach(label, column, 0, 1, 1)
            self.controls.attach(combo, column, 1, 1, 1)
        self.key.connect("changed", self._selected)
        self.action.connect("changed", self._picked)
        record = style.add(Gtk.Button(label=_("Key or shortcut…")), "suggested-action")
        record.connect("clicked", self._record)
        self.controls.attach(record, 2, 1, 1, 1)
        self.restore = Gtk.Button(label=_("Restore default"))
        self.restore.connect("clicked", lambda _btn: self._assign(self.cid, 0))
        self.controls.attach(self.restore, 3, 1, 1, 1)
        status = Gtk.Box(spacing=8)
        self.message = Gtk.Label(xalign=0, wrap=True, max_width_chars=90)
        status.pack_start(self.message, True, True, 0)
        self.retry = Gtk.Button(label=_("Retry"), no_show_all=True)
        self.retry.connect("clicked", self._retry)
        status.pack_end(self.retry, False, False, 0)
        content.pack_start(status, False, False, 0)
        self.connect("key-press-event", self._key_press)
        handler = registry.connect("changed", self._shortcuts_changed)
        self.connect("destroy", lambda _window: registry.disconnect(handler))
        self.refresh()
        self.show_all()

    def _shortcuts_changed(self, _registry):
        self.picture = MXKeysPicture()
        self.shortcuts = Shortcuts(self.picture.legends)
        self.refresh()

    @property
    def cid(self):
        return int(self.key.get_active_id() or 0)

    def refresh(self):
        setting = self.control.setting
        names = key_names(self.picture.keys, setting.choices)
        self._syncing = True
        if names != self.names:
            previous = self.cid
            self.names = names
            self.key.remove_all()
            for cid, name in names.items():
                self.key.append(str(cid), name)
            if previous not in names:
                previous = next((k for k in names if k in self.control.changed), next(iter(names)))
            self.key.set_active_id(str(previous))
        changed = self.control.changed
        self.controls.set_sensitive(self.control.usable)
        self.retry.set_visible(bool(setting.unapplied))
        self.retry.set_sensitive(self.control.usable)
        self.reset.set_sensitive(self.control.usable and any(self.control.get_value()[k] != 1 for k in changed))
        count = len(changed)
        if count:
            self.count.set_markup(
                '<span foreground="#ffbd55">●</span>  ' + ngettext("%d key changed", "%d keys changed", count) % count
            )
        else:
            self.count.set_text(_("All default"))
        current = self.control.get_value().get(self.cid, 0)
        self.restore.set_sensitive(bool(current))
        self.action.remove_all()
        for value, name in self.shortcuts.actions(setting.choices[self.cid], current).items():
            self.action.append(str(value), name)
        self.action.set_active_id(str(current))
        self.action.set_tooltip_text(self.action.get_active_text())
        self.message.set_text(self._hint(current))
        self._syncing = False
        if self.hover is not None:
            self._set_hover(self.hover if self.hover in self.names else None, refresh=True)
        self.area.queue_draw()

    def _hint(self, current):
        setting = self.control.setting
        if not setting._device.online:
            return _("The keyboard is asleep or disconnected. Press a key to wake it up.")
        if setting.uinput_failed:
            return _("Solaar could not send shortcuts. Check access to /dev/uinput and try again.")
        if setting.unapplied:
            return _("Some saved key mappings are inactive. Check the keyboard connection and try again.")
        if self.control.sbox._failed.get_visible():
            return _("Could not apply the key mapping. Check the keyboard connection and try again.")
        if not self.control.usable:
            return _("Applying changes…") if self.control.sbox._spinner.props.active else _("Key mapping is unavailable.")
        if current == 1:
            return _("The Rule Editor handles this key. Choosing another action will bypass those rules.")
        hint = self.shortcuts.app_hint(setting.choices[self.cid], current)
        if hint:
            return hint
        if self.cid in mx.EASY_SWITCH:
            return _("Changing this key replaces its Easy-Switch function on this computer.")
        if self.cid in mx.FUNCTIONS:
            return _("This changes the special action on the key. Hold Fn if F1–F12 are your primary keys.")
        return _("Changes apply immediately. Keep Solaar running to use your shortcuts.")

    def _selected(self, _combo):
        if not self._syncing:
            self.refresh()

    def _picked(self, combo):
        value = combo.get_active_id()
        if not self._syncing and value is not None:
            self._assign(self.cid, int(value) if value.isdecimal() else value)

    def _record(self, _button):
        cid = self.cid
        choices = self.control.setting.choices[cid]

        def chosen(code, media):
            self._assign(cid, choices.MEDIA_BASE | media if media else choices.KEY_BASE | code)

        current = self.control.get_value().get(cid, 0)
        code = choices.key_code(KeyboardMapping.app_shortcuts.get(current, 0) if isinstance(current, str) else current)
        KeyDialog(self, _("Shortcut for %s") % self.names[cid], code, chosen, key_name=self.shortcuts.key_name)

    def _retry(self, _button):
        saved = self.control.get_value()
        self.control.write({cid: saved[cid] for cid in self.control.setting.unapplied.copy() if cid in saved})

    def _confirm(self, title, detail, action):
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, destroy_with_parent=True, message_type=Gtk.MessageType.QUESTION, text=title
        )
        dialog.format_secondary_text(detail)
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(action, Gtk.ResponseType.OK)
        confirmed = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        return confirmed

    def _assign(self, cid, value):
        current = self.control.get_value().get(cid, 0)
        if self.control.usable and cid in self.names and current != value:
            warning = None
            if current == 1:
                warning = _("This key will stop triggering its rules. The rules themselves will be kept.")
            elif cid in mx.EASY_SWITCH and value:
                warning = _("You won't be able to switch computers with this key until you restore its default action.")
            if not warning or self._confirm(_("Change %s?") % self.names[cid], warning, _("Change")):
                self.control.write(value, cid)
                return
        self.refresh()

    def _reset(self, _button):
        defaults = {cid: 0 for cid in self.control.changed if self.control.get_value()[cid] != 1}
        if defaults and self._confirm(
            _("Restore the default key actions?"),
            _("Shortcuts and disabled keys will be reset. Keys diverted to rules will stay as they are."),
            _("Reset mappings"),
        ):
            self.control.write(defaults)

    def _key_press(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _draw(self, area, cr):
        x, y, scale = mx.transform(area.get_allocated_width(), area.get_allocated_height())
        cr.translate(x, y)
        cr.scale(scale, scale)
        self.picture.draw_picture(cr, editable=self.names, changed=self.control.changed, selected=self.cid, hovered=self.hover)

    def _at(self, event):
        cid = mx.key_at(self.picture.keys, self.area.get_allocated_width(), self.area.get_allocated_height(), event.x, event.y)
        return cid if cid in self.names and self.control.usable else None

    def _press(self, _area, event):
        cid = self._at(event)
        if cid and event.button == 1:
            self.key.set_active_id(str(cid))
            if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                self._record(None)
            return True
        return False

    def _motion(self, _area, event):
        self._set_hover(self._at(event))

    def _set_hover(self, cid, refresh=False):
        if cid != self.hover or refresh:
            self.hover = cid
            cursor = Gdk.Cursor.new_from_name(self.get_display(), "pointer") if cid else None
            self.area.get_window().set_cursor(cursor)
            tip = None
            if cid:
                value = self.control.get_value().get(cid, 0)
                action = self.shortcuts.actions(self.control.setting.choices[cid], value)[value]
                tip = f"{self.names[cid]}\n{action}"
            self.area.set_tooltip_text(tip)
            self.area.queue_draw()
