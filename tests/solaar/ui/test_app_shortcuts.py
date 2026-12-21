"""GNOME application shortcuts using an isolated, in-memory settings backend."""

from types import SimpleNamespace

import pytest

from gi.repository import Gio
from gi.repository import GLib
from logitech_receiver.settings_templates import KeyboardMapping
from solaar.ui.keyboard_mapping import app_shortcuts as apps
from solaar.ui.keyboard_mapping.window import Shortcuts

pytest.importorskip("evdev")
Gdk = apps.Gdk
APP = "discord_discord"
NAME = "discord-toggle-deafen"
TOKEN = f"gnome/{APP}/{NAME}"
ACCEL = "<Shift><Control><Super>backslash"


class Keymap:
    def __init__(self):
        self.backslash = 41

    def get_entries_for_keyval(self, keyval):
        def entry(evdev, group=0, level=0):
            return SimpleNamespace(keycode=evdev + 8, group=group, level=level)

        matches = {
            Gdk.KEY_backslash: [entry(43, group=1), entry(13, level=2), entry(self.backslash)],
            Gdk.KEY_ugrave: [entry(43)],
            Gdk.KEY_plus: [entry(13, level=1)],
            Gdk.KEY_t: [entry(20)],
        }.get(keyval)
        return bool(matches), matches


def test_resolve_uses_the_primary_layout_and_ignores_unsupported_shortcuts():
    keymap = Keymap()
    assert apps.resolve(ACCEL, keymap) == 0x10B35
    assert apps.resolve(ACCEL.replace("backslash", "ugrave"), keymap) == 0x10B31
    assert apps.resolve("<Alt><Control>t", keymap) == 0x10517
    for invalid in ("", None, "<Hyper>t", "<Release>t", "plus", "f", "unknown", "<Ctrl>"):
        assert apps.resolve(invalid, keymap) is None


def test_registry_follows_edits_removal_and_layout_changes(monkeypatch):
    source = Gio.SettingsSchemaSource.get_default()
    root = source and source.lookup(apps._SCHEMA, True)
    schema = source and source.lookup(apps._SCHEMA + ".application", True)
    if not root or not schema:
        pytest.skip("GNOME global shortcut schemas are unavailable")
    backend = Gio.memory_settings_backend_new()
    settings = Gio.Settings.new_full(root, backend, None)
    child = Gio.Settings.new_full(schema, backend, f"/org/gnome/settings-daemon/global-shortcuts/{APP}/")
    registry = apps.ShortcutRegistry()
    registry._schema = schema
    registry._keymap = Keymap()
    registry._watch(settings, "changed::applications", registry._applications_changed)
    monkeypatch.setattr(KeyboardMapping, "app_shortcuts", {})

    def bind(*accelerators):
        data = {"shortcuts": GLib.Variant("as", accelerators), "description": GLib.Variant("s", "Toggle deafen")}
        child.set_value("shortcuts", GLib.Variant("a(sa{sv})", [(NAME, data)]))

    registry._applications_changed(settings)
    bind("unknown", ACCEL)
    assert not KeyboardMapping.app_shortcuts
    settings.set_strv("applications", [APP])
    assert registry.labels[TOKEN] == "Discord · Toggle deafen"
    assert KeyboardMapping.app_shortcuts == {TOKEN: 0x10B35}
    registry._keymap.backslash = 43
    registry._refresh()
    assert KeyboardMapping.app_shortcuts == {TOKEN: 0x10B31}
    bind("<Control>t")
    assert KeyboardMapping.app_shortcuts == {TOKEN: 0x10117}
    bind()
    assert not KeyboardMapping.app_shortcuts
    settings.set_strv("applications", [])
    bind(ACCEL)
    assert not registry.labels and not KeyboardMapping.app_shortcuts
    settings.set_strv("applications", [APP])
    assert KeyboardMapping.app_shortcuts == {TOKEN: 0x10B31}
    registry.stop()
    bind("<Control>t")
    assert not registry.labels and not KeyboardMapping.app_shortcuts


def test_manual_us_position_suggests_the_actual_italian_shortcut(monkeypatch):
    monkeypatch.setattr(KeyboardMapping, "app_shortcuts", {TOKEN: 0x10B35})
    monkeypatch.setattr(apps.registry, "labels", {TOKEN: "Discord · Toggle deafen"})
    shortcuts = Shortcuts({41: "\\", 43: "ù"})
    choices = KeyboardMapping.choices_divert
    assert shortcuts.key_name(0x0B31) == "Ctrl+Shift+Super+ù"
    hint = shortcuts.app_hint(choices, 0x10B31)
    assert "Ctrl+Shift+Super+\\" in hint and "Discord" in hint
    assert not shortcuts.app_hint(choices, 0x10117)
