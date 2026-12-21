"""The MX Keys map uses real HID++ key objects, with a fake keyboard and uinput."""

import struct

from types import SimpleNamespace

import pytest

from logitech_receiver import hidpp20
from logitech_receiver import notifications
from logitech_receiver import settings_templates as T
from logitech_receiver.base import HIDPPNotification
from logitech_receiver.device import Device
from logitech_receiver.hidpp20_constants import SupportedFeature as F

ecodes = pytest.importorskip("evdev").ecodes
COPY = T.HostButtonChoices.KEY_BASE | 0x0106
PASTE = T.HostButtonChoices.KEY_BASE | 0x0119
PLAY = T.HostButtonChoices.MEDIA_BASE | 0xCD
APP = "gnome/discord_discord/discord-toggle-deafen"


class _Features(dict):
    def get_feature(self, index):
        return F.REPROG_CONTROLS_V4 if index == 8 else F.BATTERY_STATUS


class _Keyboard:
    add_notification_handler = Device.add_notification_handler
    remove_notification_handler = Device.remove_notification_handler
    handle_notification = Device.handle_notification
    online = present = True
    product_id = "B35B"
    protocol = 4.5
    timeout = False

    def __init__(self):
        self.features = _Features({F.REPROG_CONTROLS_V4: 8})
        self._notification_handlers = {}
        self.cleanups = []
        self.persister = {"_NAME": "MX Keys Keyboard"}
        self.writes = []
        self.keys = hidpp20.KeysArrayV4(self, 5)

    def feature_request(self, feature, fn, *params):
        assert feature == F.REPROG_CONTROLS_V4
        if fn == 0x10:
            cid, flags = [(199, 0x3A), (200, 0x3A), (10, 0x34), (111, 0x04), (110, 0xA0)][params[0]]
            return struct.pack("!HHBBBBB", cid, cid, flags, 0, 0, 0, 0)
        if fn == 0x20:
            return bytes(params) + bytes(3)
        assert fn == 0x30
        cid, flags, remap = struct.unpack("!HBH", bytes(params))
        assert not remap and flags in (2, 3)  # temporary diversion only
        self.writes.append((cid, flags == 3))
        return None if self.timeout else bytes(params)

    def report(self, *cids):
        data = struct.pack("!4H", *(cids + (0,) * (4 - len(cids))))
        notification = HIDPPNotification(0x11, 0xFF, 8, 0, data)
        assert notifications.process_device_notification(self, notification)


@pytest.fixture
def keyboard(monkeypatch):
    device = _Keyboard()
    device.sent = []
    device.rules = []

    def rule_event(dev, n, feature):
        device.rules.append([cid for cid in struct.unpack("!4H", n.data) if cid])

    monkeypatch.setattr(T.diversion, "process_notification", rule_event)
    monkeypatch.setattr(T.diversion, "simulate_key", lambda code, event: device.sent.append((code - 8, event)))
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: True)
    monkeypatch.setattr(T.diversion.GLib, "timeout_add", lambda *args: 123)
    return device


def test_model_identification_never_queries_the_device():
    assert T.is_mx_keys(SimpleNamespace(wpid="408A"))
    assert T.is_mx_keys(SimpleNamespace(product_id=0xB35B))
    assert T.is_mx_keys(SimpleNamespace(_codename="MX Keys"))
    assert T.is_mx_keys(SimpleNamespace(name="MX Keys Keyboard"))
    assert not T.is_mx_keys(SimpleNamespace(name="MX Keys S Keyboard"))
    assert not T.is_mx_keys(SimpleNamespace(name="MX Keys Mini Keyboard"))

    class Unknown:
        name, codename = Device.name, Device.codename  # would query hardware

    assert not T.is_mx_keys(Unknown())


def test_keyboard_choices_and_existing_diversions(keyboard):
    keyboard.persister["divert-keys"] = {199: 0, 200: 0, 10: 1}
    setting = T.DivertKeys.build(keyboard)
    assert setting.editor_class == "solaar.ui.keyboard_mapping.control:KeyboardMappingControl"
    assert set(setting.choices) == {199, 200, 10}  # no virtual or non-divertable controls
    choices = setting.choices[199]
    assert choices.parse("Ctrl+C") == COPY
    assert PLAY in choices
    assert 4 in choices and 3 not in choices
    assert setting.write_key_value("199", COPY) == COPY
    assert keyboard.writes == [(199, True)]
    assert keyboard.persister["divert-keys"] == setting.read(False) == {199: COPY, 200: 0, 10: 1}
    assert setting.read_key(199, cached=False) == COPY
    assert setting.write_key_value(199, 0) == 0
    assert keyboard.writes[-1] == (199, False)
    assert not keyboard._notification_handlers
    assert not keyboard.cleanups


def test_other_keyboards_keep_the_original_control(keyboard):
    keyboard.product_id = "ABCD"
    setting = T.DivertKeys.build(keyboard)
    assert setting.editor_class is None
    assert list(setting.choices[199]) == [0, 1]


def test_shortcuts_consume_only_the_mapped_keys(keyboard):
    setting = T.DivertKeys.build(keyboard)
    setting.write({199: COPY, 200: 4, 10: 1})
    keyboard.report(199)
    keyboard.report(199, 200)
    keyboard.report(199, 200, 10)
    keyboard.report(200, 10)
    keyboard.report(200)
    keyboard.report()
    assert keyboard.sent == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_C, 1), (ecodes.KEY_C, 0), (ecodes.KEY_LEFTCTRL, 0)]
    assert keyboard.rules == [[10], []]


def test_resetting_only_mapped_keys_leaves_the_rule_control_alone(keyboard):
    setting = T.DivertKeys.build(keyboard)
    setting.write({199: COPY, 200: 4, 10: 1})
    keyboard.report(199)
    assert setting.write({199: 0, 200: 0}) == {199: 0, 200: 0}
    assert keyboard.sent[-2:] == [(ecodes.KEY_C, 0), (ecodes.KEY_LEFTCTRL, 0)]
    assert keyboard.persister["divert-keys"] == {199: 0, 200: 0, 10: 1}
    assert keyboard.writes[-2:] == [(199, False), (200, False)]
    assert not keyboard._notification_handlers
    keyboard.report(10)
    assert keyboard.rules == [[10]]


def test_no_stuck_modifiers_on_overlap_remapping_or_disconnect(keyboard):
    setting = T.DivertKeys.build(keyboard)
    setting.write({199: COPY, 200: PASTE, 10: PLAY})
    keyboard.report(199, 200)
    keyboard.report(200)
    assert keyboard.sent == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_C, 1), (ecodes.KEY_V, 1), (ecodes.KEY_C, 0)]
    setting.write_key_value(200, 0)
    assert keyboard.sent[-2:] == [(ecodes.KEY_V, 0), (ecodes.KEY_LEFTCTRL, 0)]
    keyboard.report(10)
    keyboard.online = False
    assert not setting._check_keys_held()
    assert keyboard.sent[-2:] == [(ecodes.KEY_PLAYPAUSE, 1), (ecodes.KEY_PLAYPAUSE, 0)]


def test_reconnect_and_cleanup_preserve_user_rules_and_saved_assignments(keyboard):
    keyboard.persister["divert-keys"] = {199: PLAY, 200: 4, 10: 1}
    setting = T.DivertKeys.build(keyboard)
    setting.apply()
    setting.apply()
    assert len(keyboard.cleanups) == 1
    keyboard.report(199)
    keyboard.cleanups[0](keyboard)
    assert keyboard.sent == [(ecodes.KEY_PLAYPAUSE, 1), (ecodes.KEY_PLAYPAUSE, 0)]
    assert keyboard.writes[-2:] == [(199, False), (200, False)]
    assert keyboard.persister["divert-keys"] == {199: PLAY, 200: 4, 10: 1}


def test_missing_uinput_does_not_disable_a_key_or_destroy_saved_shortcuts(keyboard, monkeypatch):
    keyboard.persister["divert-keys"] = {199: PLAY, 200: 0, 10: 1}
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: None)
    setting = T.DivertKeys.build(keyboard)
    setting.apply()
    assert setting.uinput_failed
    assert keyboard.writes == [(199, False), (200, False), (10, True)]
    assert setting.write_key_value(200, COPY) is None
    assert setting.unapplied == {199}  # only saved assignments can be retried
    assert keyboard.persister["divert-keys"] == {199: PLAY, 200: 0, 10: 1}
    assert len(keyboard.writes) == 3
    assert not keyboard._notification_handlers


def test_missing_input_retry_keeps_track_of_each_saved_key(keyboard, monkeypatch):
    keyboard.persister["divert-keys"] = {199: COPY, 200: PASTE, 10: 1}
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: None)
    setting = T.DivertKeys.build(keyboard)
    setting.apply()
    assert setting.unapplied == {199, 200}
    assert setting.write_key_value(10, 4) == 4  # an unrelated change still works
    assert setting.uinput_failed and setting.unapplied == {199, 200}
    assert setting.write_key_value(200, 0) == 0
    assert setting.uinput_failed and setting.unapplied == {199}
    assert setting.write({199: COPY}) is None
    assert setting.uinput_failed and setting.unapplied == {199}
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: True)
    retry = {cid: setting.read_key(cid) for cid in setting.unapplied}
    keyboard.writes.clear()
    assert setting.write(retry) == retry
    assert keyboard.writes == [(199, True)]
    assert not setting.uinput_failed and not setting.unapplied
    assert setting.read() == {199: COPY, 200: 0, 10: 4}
    keyboard.report(199)
    assert keyboard.sent == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_C, 1)]


def test_hid_errors_do_not_block_later_controls_or_destroy_saved_values(keyboard, monkeypatch):
    saved = {199: PLAY, 200: 4, 10: 1}
    keyboard.persister["divert-keys"] = saved
    setting = T.DivertKeys.build(keyboard)
    write = setting._rw.write

    def partial_failure(device, cid, data):
        if cid == 199:
            raise T.exceptions.FeatureCallError(msg="HID++ error")
        if cid == 200:
            return False
        return write(device, cid, data)

    monkeypatch.setattr(setting._rw, "write", partial_failure)
    setting.apply()
    assert keyboard.writes == [(10, True)]
    assert not setting.uinput_failed and setting.unapplied == {199, 200}
    assert setting.write_key_value(199, COPY) is None
    assert keyboard.persister["divert-keys"] == setting.read() == saved
    assert setting.unapplied == {199, 200}
    monkeypatch.setattr(setting._rw, "write", write)
    assert setting.write_key_value(200, 0) == 0
    assert setting.unapplied == {199}
    assert setting.write({199: PLAY}) == {199: PLAY}
    assert not setting.unapplied


def test_unknown_saved_cids_are_preserved_without_diversion_or_retry(keyboard, monkeypatch):
    keyboard.persister["divert-keys"] = {199: 0, 200: 1, 111: COPY}
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: pytest.fail("No valid shortcuts need uinput"))
    setting = T.DivertKeys.build(keyboard)
    setting.apply()
    assert keyboard.writes == [(199, False), (200, True)]
    assert setting.write_key_value("invalid", COPY) is None
    assert setting.write_key_value(111, PASTE) is None
    assert not setting.uinput_failed and not setting.unapplied
    assert setting.write_key_value(10, 4) == 4
    assert keyboard.persister["divert-keys"] == {199: 0, 200: 1, 111: COPY, 10: 4}


def test_invalid_or_failed_writes_do_not_claim_success(keyboard):
    setting = T.DivertKeys.build(keyboard)
    assert setting.read() == {199: 0, 200: 0, 10: 0}
    assert setting.write_key_value(111, COPY) is None
    assert setting.write_key_value(199, 0x10000) is None
    assert keyboard.writes == []
    keyboard.timeout = True
    assert setting.write_key_value(199, PLAY) is None
    assert keyboard.persister["divert-keys"][199] == setting.read()[199] == 0
    assert not setting.unapplied
    assert hidpp20.MappingFlag.DIVERTED not in keyboard.keys[0].mapping_flags
    assert not keyboard._notification_handlers


def test_app_binding_tracks_changes_only_between_presses(keyboard, monkeypatch):
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {APP: COPY})
    setting = T.DivertKeys.build(keyboard)
    assert setting.write_key_value(199, APP) == APP
    assert keyboard.persister["divert-keys"][199] == APP
    assert APP in setting.val_to_string(setting.read())
    assert setting.choices[199].key_code(APP) is None
    assert setting.choices[199].key_code(COPY) == 0x0106
    keyboard.report(199)
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {APP: PASTE})
    keyboard.report(199)
    keyboard.report()
    assert keyboard.sent == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_C, 1), (ecodes.KEY_C, 0), (ecodes.KEY_LEFTCTRL, 0)]
    keyboard.sent.clear()
    keyboard.report(199)
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {})
    keyboard.report()
    assert keyboard.sent == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_V, 1), (ecodes.KEY_V, 0), (ecodes.KEY_LEFTCTRL, 0)]
    keyboard.sent.clear()
    keyboard.report(199)  # unavailable, and no stale Paste
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {APP: COPY})
    keyboard.report(199)
    keyboard.report()
    assert not keyboard.sent and not keyboard.rules
    keyboard.report(199)
    assert keyboard.sent == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_C, 1)]
    keyboard.cleanups[0](keyboard)
    assert keyboard.sent[-2:] == [(ecodes.KEY_C, 0), (ecodes.KEY_LEFTCTRL, 0)]
    assert keyboard.writes == [(199, True), (199, False)]


def test_missing_saved_app_can_restore_and_retry_but_not_be_newly_assigned(keyboard, monkeypatch):
    saved = {199: APP, 200: 0, 10: 1}
    keyboard.persister["divert-keys"] = saved
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {})
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: False)
    setting = T.DivertKeys.build(keyboard)
    setting.apply()
    assert keyboard.writes == [(199, False), (200, False), (10, True)]
    assert setting.uinput_failed and setting.unapplied == {199}
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: True)
    assert setting.write({199: APP}) == {199: APP}
    assert not setting.uinput_failed and not setting.unapplied
    assert setting.write_key_value(200, APP) is None
    assert keyboard.persister["divert-keys"] == saved
    keyboard.writes.clear()
    setting.apply()
    assert keyboard.writes == [(199, True), (200, False), (10, True)]
    keyboard.report(199, 10)
    keyboard.report()
    assert not keyboard.sent and keyboard.rules == [[10], []]
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {APP: 0x10B35})
    keyboard.report(199)
    assert keyboard.sent == [
        (ecodes.KEY_LEFTCTRL, 1),
        (ecodes.KEY_LEFTSHIFT, 1),
        (ecodes.KEY_LEFTMETA, 1),
        (ecodes.KEY_GRAVE, 1),
    ]
    assert setting.write_key_value(199, 0) == 0
    assert keyboard.sent[-1] == (ecodes.KEY_LEFTCTRL, 0)
    assert not keyboard._notification_handlers


def test_app_assignments_require_valid_ids_and_key_combinations(keyboard, monkeypatch):
    malformed = ("gnome", "gnome/foo", "gnome//bar", "gnome/foo/", "other/foo/bar", "Ctrl+C")
    nested = "gnome/org.example.App/key/with/slashes"
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", dict.fromkeys(malformed, COPY))
    setting = T.DivertKeys.build(keyboard)
    for action in malformed:
        assert setting.write_key_value(199, action) is None
    for invalid in (PLAY, 4, 0x10000, 0x100FE, "Ctrl+C"):
        monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {APP: invalid})
        assert setting.write_key_value(199, APP) is None
    assert keyboard.writes == []
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {nested: COPY})
    assert setting.write({199: nested, 200: PLAY, 10: 1})
    assert keyboard.persister["divert-keys"] == {199: nested, 200: PLAY, 10: 1}
    monkeypatch.setattr(T.KeyboardMapping, "app_shortcuts", {nested: PLAY})
    keyboard.report(199)
    keyboard.report()
    assert not keyboard.sent
