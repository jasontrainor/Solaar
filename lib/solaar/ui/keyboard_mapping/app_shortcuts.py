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


"""Resolve GNOME application shortcuts on the GTK thread, even with the map closed."""

from __future__ import annotations

import os

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import Gio  # NOQA: E402
from gi.repository import GObject  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402
from logitech_receiver import button_keys  # NOQA: E402
from logitech_receiver.settings_templates import HostButtonChoices  # NOQA: E402
from logitech_receiver.settings_templates import KeyboardMapping  # NOQA: E402

_SCHEMA = "org.gnome.settings-daemon.global-shortcuts"
_MODIFIERS = {
    Gdk.ModifierType.CONTROL_MASK: 0x01,
    Gdk.ModifierType.SHIFT_MASK: 0x02,
    Gdk.ModifierType.MOD1_MASK: 0x04,
    Gdk.ModifierType.SUPER_MASK: 0x08,
    Gdk.ModifierType.MOD4_MASK: 0x08,
}


def resolve(accelerator, keymap):
    """Match the keysym in the same primary layout as the drawing, before applying explicit modifiers."""
    if not isinstance(accelerator, str) or not accelerator:
        return None
    keyval, mask = Gtk.accelerator_parse(accelerator)
    if not keyval or int(mask) & ~sum(_MODIFIERS):
        return None
    modifiers = 0
    for flag, bit in _MODIFIERS.items():
        if mask & flag:
            modifiers |= bit
    found, entries = keymap.get_entries_for_keyval(keyval)
    if found:
        for entry in entries:
            if entry.group == 0 and entry.level == 0:
                usage = button_keys.usage_from_evdev(entry.keycode - 8)
                if usage:
                    return HostButtonChoices.KEY_BASE | (modifiers << 8) | usage
    return None


def app_name(app_id):
    # GNOME uses the desktop ID or the sandbox's application ID.
    if app_id in ("discord", "discord_discord", "com.discordapp.Discord"):
        return "Discord"
    try:
        return Gio.DesktopAppInfo.new(f"{app_id}.desktop").get_display_name()
    except (AttributeError, TypeError):  # missing desktop entry or GioUnix bindings
        return app_id


class ShortcutRegistry(GObject.GObject):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_LAST, None, ())}

    def __init__(self):
        super().__init__()
        self.labels = {}
        self._subscriptions = []
        self._apps = {}

    def start(self):
        display = Gdk.Display.get_default()
        if not display or display.__gtype__.name not in ("GdkX11Display", "GdkWaylandDisplay"):
            return
        # Wayland initially exposes a fallback US keymap until the compositor replies.
        if display.__gtype__.name == "GdkWaylandDisplay":
            display.sync()
        self._keymap = Gdk.Keymap.get_for_display(display)
        self._watch(self._keymap, "keys-changed", self._refresh)
        if "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").split(":"):
            return
        source = Gio.SettingsSchemaSource.get_default()
        root = source and source.lookup(_SCHEMA, True)
        self._schema = source and source.lookup(_SCHEMA + ".application", True)
        if not root or not self._schema:
            return
        if not root.has_key("applications") or root.get_key("applications").get_value_type().dup_string() != "as":
            return
        if (
            not self._schema.has_key("shortcuts")
            or self._schema.get_key("shortcuts").get_value_type().dup_string() != "a(sa{sv})"
        ):
            return
        settings = Gio.Settings.new_full(root, None, None)
        self._watch(settings, "changed::applications", self._applications_changed)
        self._applications_changed(settings)

    def _watch(self, obj, signal, callback):
        self._subscriptions.append((obj, obj.connect(signal, callback)))

    def _applications_changed(self, settings, *_args):
        active = {app for app in settings.get_strv("applications") if app and "/" not in app}
        for app in self._apps.keys() - active:
            child, handler = self._apps.pop(app)
            child.disconnect(handler)
        for app in active - self._apps.keys():
            path = f"/org/gnome/settings-daemon/global-shortcuts/{app}/"
            child = Gio.Settings.new_full(self._schema, settings.props.backend, path)
            self._apps[app] = child, child.connect("changed::shortcuts", self._refresh)
        self._refresh()

    def _refresh(self, *_args):
        labels, actions = {}, {}
        for app, (settings, _handler) in sorted(self._apps.items()):
            title = app_name(app)
            for name, metadata in settings.get_value("shortcuts").unpack():
                bindings = metadata.get("shortcuts")
                if not name or not isinstance(bindings, list):
                    continue
                token = f"gnome/{app}/{name}"
                description = metadata.get("description") or name
                labels[token] = f"{title} · {description}"
                for binding in bindings:
                    action = resolve(binding, self._keymap)
                    if action is not None:
                        actions[token] = action
                        break
        self.labels = labels
        # The receiver thread only reads the complete snapshot on each new key press.
        KeyboardMapping.app_shortcuts = actions
        self.emit("changed")

    def stop(self):
        for obj, handler in [*self._subscriptions, *self._apps.values()]:
            obj.disconnect(handler)
        self._apps.clear()
        self._subscriptions.clear()
        self.labels = {}
        KeyboardMapping.app_shortcuts = {}


registry = ShortcutRegistry()
