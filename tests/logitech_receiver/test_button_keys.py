import pytest

from logitech_receiver import button_keys as bk
from logitech_receiver import settings_templates as T

from .test_host_buttons import _Device
from .test_host_buttons import _setting
from .test_host_buttons import _spy
from .test_host_buttons import _table_writes

ecodes = pytest.importorskip("evdev").ecodes

# the kernel's own table for a few keys, see hid_keyboard in drivers/hid/hid-input.c
KERNEL = {0x04: 30, 0x1D: 44, 0x1E: 2, 0x27: 11, 0x28: 28, 0x29: 1, 0x2C: 57, 0x31: 43, 0x32: 43, 0x3A: 59, 0x45: 88}
KERNEL.update({0x46: 99, 0x4C: 111, 0x4F: 106, 0x57: 78, 0x59: 79, 0x62: 82, 0x64: 86, 0x65: 127, 0x68: 183, 0x73: 194})


def test_keys_send_the_same_codes_as_a_keyboard():
    for usage, code in KERNEL.items():
        assert bk.key_evdev_codes(usage) == [code], hex(usage)
    assert bk.key_evdev_codes(0x0317) == [ecodes.KEY_LEFTCTRL, ecodes.KEY_LEFTSHIFT, ecodes.KEY_T]
    assert all(bk.media_evdev_codes(usage) for usage in bk.MEDIA)


def test_pressed_keys_are_recognised():
    assert bk.usage_from_evdev(ecodes.KEY_T) == 0x17
    assert bk.usage_from_evdev(ecodes.KEY_BACKSLASH) == 0x31
    assert bk.modifier_from_evdev(ecodes.KEY_RIGHTALT) == 0x40
    assert bk.modifier_from_evdev(ecodes.KEY_T) == 0
    assert bk.media_from_evdev(ecodes.KEY_VOLUMEUP) == 0xE9
    assert bk.usage_from_evdev(ecodes.KEY_VOLUMEUP) is None


def test_every_key_name_is_different_and_can_be_typed():
    names = [bk.key_name(k) for k in bk.KEYS]
    assert len(set(names)) == len(names)
    for k in bk.KEYS:
        assert bk.parse_key(bk.key_name(0x0300 | k)) == 0x0300 | k


@pytest.mark.parametrize(
    "text, code",
    [("ctrl+shift+t", 0x0317), ("F5", 0x3E), ("Alt + Tab", 0x042B), ("Super", 0x0800), ("t+ctrl", None), ("Nope", None)],
)
def test_parse(text, code):
    assert bk.parse_key(text) == code


@pytest.mark.parametrize("value, ok", [(0x10317, True), (0x10000, False), (0x100FE, False), (0x30004, False), (5, True)])
def test_host_choices_accept_only_real_keys(value, ok):
    choices = T._HOST_BUTTON_CHOICES
    before = len(choices)
    assert (value in choices) is ok
    assert (choices[value] is not None) is ok
    assert len(choices) == before


@pytest.fixture
def keys(monkeypatch):
    sent = []
    monkeypatch.setattr(T.diversion, "simulate_key", lambda code, event: sent.append((code - 8, event)))
    monkeypatch.setattr(T.diversion, "setup_uinput", lambda: None)
    yield sent


def _mapped(mapping):
    device = _Device()
    setting = _setting(device)
    setting.write(mapping)
    return device, setting, device.handlers["host-buttons"]


def _stop(setting):
    setting._release_keys()
    if setting._key_timer is not None:
        T.diversion.GLib.source_remove(setting._key_timer)


def test_a_combination_is_held_as_long_as_the_button(keys):
    device, setting, handler = _mapped({4: 0x10106})
    assert _table_writes(device)[-1][3] == 0  # the button's own click is silenced
    handler(device, _spy(1 << 3))
    assert keys == [(ecodes.KEY_LEFTCTRL, 1), (ecodes.KEY_C, 1)]
    handler(device, _spy(0))
    assert keys[2:] == [(ecodes.KEY_C, 0), (ecodes.KEY_LEFTCTRL, 0)]
    _stop(setting)


def test_a_modifier_shared_by_two_held_buttons_stays_down(keys):
    device, setting, handler = _mapped({4: 0x10106, 6: 0x10100})
    handler(device, _spy(1 << 3 | 1 << 5))
    handler(device, _spy(1 << 5))
    assert (ecodes.KEY_LEFTCTRL, 0) not in keys
    handler(device, _spy(0))
    assert keys[-1] == (ecodes.KEY_LEFTCTRL, 0)
    _stop(setting)


def test_keys_are_let_go_when_the_mouse_goes_away_or_is_remapped(keys):
    device, setting, handler = _mapped({4: 0x20000 | 0xCD, 6: 0x1003E})
    handler(device, _spy(1 << 3))
    device.online = False
    assert setting._check_keys_held() is False
    assert keys[-1] == (ecodes.KEY_PLAYPAUSE, 0)
    device.online = True
    handler(device, _spy(1 << 5))
    setting.write({})
    assert keys[-1] == (ecodes.KEY_F5, 0)
    _stop(setting)


def test_command_line_accepts_key_names():
    from solaar.cli.config import select_choice

    assert select_choice("ctrl+c", T._HOST_BUTTON_CHOICES, None, None) == 0x10106
    assert select_choice("Back", T._HOST_BUTTON_CHOICES, None, None) == 4
    with pytest.raises(Exception, match="possible values"):
        select_choice("nonsense", T._HOST_BUTTON_CHOICES, T.HostButtons, None)
