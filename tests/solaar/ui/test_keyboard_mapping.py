"""Physical key positions and end-to-end editing against a simulated MX Keys."""

from types import SimpleNamespace

import cairo
import pytest

from logitech_receiver import button_keys
from logitech_receiver import settings_templates as T
from logitech_receiver import special_keys
from solaar.ui import config_panel
from solaar.ui import device_picture
from solaar.ui.keyboard_mapping import mx_keys as mx
from solaar.ui.keyboard_mapping.app_shortcuts import registry
from solaar.ui.keyboard_mapping.control import KeyboardMappingControl
from solaar.ui.keyboard_mapping.picture import MXKeysPicture
from solaar.ui.keyboard_mapping.window import Shortcuts
from solaar.ui.keyboard_mapping.window import key_names
from solaar.ui.mouse_buttons.key_dialog import KeyDialog

Gtk = config_panel.Gtk
Gdk = config_panel.Gdk
CIDS = (199, 200, 224, 225, 110, 226, 227, 228, 229, 230, 231, 232, 233, 209, 210, 211, 10, 191, 234, 111, 236, 235)
ITALIAN = {13: "ì", 26: "è", 27: "+", 39: "ò", 40: "à", 41: "\\", 43: "ù", 86: "<"}


@pytest.mark.parametrize("legends", [{}, ITALIAN])
@pytest.mark.parametrize("size", [(1104, 338), (640, 450), (1600, 280)])
def test_keyboard_hits_only_the_reported_positions(legends, size):
    keys = mx.layout(legends)
    assert tuple(k.cid for k in keys if k.cid) == CIDS
    assert [k.label for k in keys if k.cid in CIDS[:12]] == [f"F{i}" for i in range(1, 13)]
    dx, dy, scale = mx.transform(*size)
    for key in keys:
        x, y, w, h = key.rect
        assert mx.key_at(keys, *size, dx + (x + w / 2) * scale, dy + (y + h / 2) * scale) == key.cid
        assert mx.key_at(keys, *size, dx + (x - 1) * scale, dy + (y + h / 2) * scale) is None
    assert mx.key_at(keys, *size, 0, 0) is None


def test_picture_uses_desktop_layout_and_exact_mx_model(monkeypatch):
    monkeypatch.setattr(mx, "desktop_legends", lambda: ITALIAN)
    device = SimpleNamespace(name="MX Keys Keyboard", product_id="B35B")
    picture = device_picture._keyboard_canvas(device)
    assert isinstance(picture, MXKeysPicture)
    assert set(ITALIAN.values()) <= {k.label for k in picture.keys}
    assert next(k for k in picture.keys if k.label == "↵").height == 2
    assert len(picture.keys) == len(mx.layout({})) + 1
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *picture.picture_size)
    picture.draw_picture(cairo.Context(surface), editable=CIDS, selected=233, changed={10}, hovered=199)
    picture.draw_picture(cairo.Context(surface), legends=False)


def test_control_id_lookup_restricts_map_to_device_capabilities_and_keeps_unknowns():
    choices = [special_keys.CONTROL[cid] for cid in (10, 209, 229, 80)]
    names = key_names(mx.layout({}), choices)
    assert list(names) == [229, 209, 10, 80]
    assert names[229].startswith("F9")
    assert names[209] == "Easy-Switch 1"


def test_shortcuts_use_the_same_desktop_labels_as_the_map():
    pytest.importorskip("evdev")
    shortcuts = Shortcuts(ITALIAN)
    choices = T.KeyboardMapping.choices_divert
    assert shortcuts.key_name(0x012F) == "Ctrl+è"
    assert shortcuts.actions(choices, 0x1012F)[0x1012F] == "Ctrl+è"
    assert shortcuts.actions(choices, 0)[0x10106].startswith("Copy")
    assert shortcuts.actions(choices, 0)[0x200CD] == button_keys.MEDIA[0xCD][0]
    assert 0x1012F not in shortcuts.actions(choices, 0)


def test_italian_backslash_and_ugrave_are_distinct_shortcuts():
    pytest.importorskip("evdev")
    shortcuts = Shortcuts(ITALIAN)
    for physical_key, letter in ((41, "\\"), (43, "ù")):
        code = 0x0B00 | button_keys.usage_from_evdev(physical_key)
        assert shortcuts.key_name(code) == f"Ctrl+Shift+Super+{letter}"
        assert button_keys.key_evdev_codes(code) == [29, 42, 125, physical_key]


@pytest.fixture
def editor(monkeypatch):
    if not Gtk.init_check()[0]:
        pytest.skip("GTK display required")
    pytest.importorskip("evdev")
    monkeypatch.setattr(mx, "desktop_legends", lambda: ITALIAN)
    monkeypatch.setattr(config_panel, "ui_async", lambda fn, *args: fn(*args))
    monkeypatch.setattr(config_panel.GLib, "idle_add", lambda fn, *args, **kwargs: fn(*args))
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: True)
    device = SimpleNamespace(
        name="MX Keys Keyboard",
        path="/fake",
        number=255,
        receiver=None,
        online=True,
        persister={"_NAME": "MX Keys"},
        cleanups=[],
        add_notification_handler=lambda *_: None,
        remove_notification_handler=lambda *_: None,
    )
    choices = {special_keys.CONTROL[cid]: T.KeyboardMapping.choices_divert for cid in CIDS}
    validator = T.KeyboardMapping.validator_class(choices, key_byte_count=2, mask=1)
    validator.gestures = validator.sliding = None
    rw = SimpleNamespace(write=lambda *_args: True)
    setting = T.KeyboardMapping(device, rw, validator)
    setting._value = dict.fromkeys(CIDS, 0)
    sbox = config_panel._create_sbox(setting, device)
    parent = Gtk.Window()
    parent.add(sbox)
    monkeypatch.setattr(config_panel, "_items", {(device.path, device.number, setting.name): sbox})
    try:
        assert isinstance(sbox._control, KeyboardMappingControl)
        assert not config_panel.editor_description(device)
        config_panel._update_setting_item(sbox, setting._value)
        assert config_panel.editor_description(device)
        config_panel.open_editor(device)
        yield sbox._control.window
    finally:
        parent.destroy()


def test_click_to_record_and_restore_a_shortcut(editor):
    area = editor.area
    dx, dy, scale = mx.transform(area.get_allocated_width(), area.get_allocated_height())
    x, y, w, h = next(k.rect for k in editor.picture.keys if k.cid == 191)
    click = SimpleNamespace(x=dx + scale * (x + w / 2), y=dy + scale * (y + h / 2), button=1, type=Gdk.EventType.BUTTON_PRESS)
    assert editor._press(area, click)
    assert editor.cid == 191 and not editor.control.changed
    click.type = Gdk.EventType.DOUBLE_BUTTON_PRESS
    assert editor._press(area, click)
    dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, KeyDialog) and w.get_transient_for() == editor)
    for code in (29, 26):  # left Ctrl and è
        dialog._on_key_press(dialog, SimpleNamespace(hardware_keycode=code + 8))
    assert dialog._shown.get_text() == "Ctrl+è"
    dialog.response(Gtk.ResponseType.OK)
    assert editor.control.changed == {191}
    assert editor.action.get_active_text() == "Ctrl+è"
    assert editor.control.setting._device.persister["divert-keys"][191] == 0x1012F
    editor.restore.clicked()
    assert not editor.control.changed and not editor.restore.get_sensitive()


def test_app_shortcut_follows_gnome_changes_and_keeps_link_when_unavailable(editor, monkeypatch):
    link = "gnome/discord_discord/discord-toggle-deafen"
    monkeypatch.setattr(registry, "labels", {link: "Discord · Silenzia/riattiva audio"})
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {link: 0x10B35})
    registry.emit("changed")
    editor.key.set_active_id("225")
    editor.action.set_active_id(link)
    persister = editor.control.setting._device.persister
    assert persister["divert-keys"][225] == link
    assert "Discord" in editor.action.get_active_text()
    assert "Ctrl+Shift+Super+\\" in editor.action.get_active_text()

    T.KeyboardMapping.app_shortcuts[link] = 0x1012F
    registry.emit("changed")
    assert "Ctrl+è" in editor.action.get_active_text()
    editor._record(None)
    dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, KeyDialog) and w.get_transient_for() == editor)
    dialog.response(Gtk.ResponseType.CANCEL)

    T.KeyboardMapping.app_shortcuts.clear()
    registry.emit("changed")
    assert "GNOME" in editor.message.get_text()
    assert editor.action.get_active_id() == link
    assert persister["divert-keys"][225] == link
    editor.restore.clicked()
    assert persister["divert-keys"][225] == 0
    assert not editor.control.changed


def test_switch_and_rule_protection_reset_and_offline(editor, monkeypatch):
    monkeypatch.setattr(editor, "_confirm", lambda *_args: False)
    editor.key.set_active_id("209")
    editor.action.set_active_id("4")
    assert not editor.control.changed
    editor.key.set_active_id("200")
    editor.action.set_active_id("1")
    editor.restore.clicked()
    assert editor.control.get_value()[200] == 1
    editor.key.set_active_id("10")
    editor.action.set_active_id(str(0x200CD))
    assert editor.control.changed == {10, 200}
    monkeypatch.setattr(editor, "_confirm", lambda *_args: True)
    editor.reset.clicked()
    assert editor.control.changed == {200}
    editor.control.setting._device.online = False
    editor.refresh()
    assert not editor.controls.get_sensitive()
    editor._assign(10, 4)
    assert editor.control.changed == {200}


def test_unsuccessful_writes_do_not_appear_assigned(editor, monkeypatch):
    setting = editor.control.setting
    setting._rw.write = lambda *_args: False
    editor.action.set_active_id("4")
    assert editor.action.get_active_id() == "0"
    assert editor.control.sbox._failed.get_visible()
    setting._rw.write = lambda *_args: True
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: None)
    editor.action.set_active_id(str(0x200CD))
    assert editor.action.get_active_id() == "0"
    assert "/dev/uinput" in editor.message.get_text()
    assert not editor.control.changed


def test_retry_applies_only_the_saved_keys_that_failed(editor, monkeypatch):
    setting = editor.control.setting
    setting._value[199] = 0x200CD
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: None)
    setting.apply()
    editor.refresh()
    assert editor.retry.get_visible()
    assert setting.unapplied == {199}
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: True)
    applied = []
    setting._rw.write = lambda device, cid, data: applied.append(cid) or True
    editor.retry.clicked()
    assert applied == [199]
    assert not editor.retry.get_visible()
    assert not setting.unapplied
    assert editor.action.get_active_id() == str(0x200CD)


def test_open_window_respects_locks_and_reuses_the_existing_window(editor):
    row = editor.control
    row.open_window()
    assert row.window is editor
    row.set_sensitive(False)
    assert not editor.controls.get_sensitive()
    assert not config_panel.editor_description(row.setting._device)
    editor._assign(199, 4)
    assert not row.changed
    row.set_sensitive(True)
    assert editor.controls.get_sensitive()
    editor.destroy()
    assert row.window is None
