from types import SimpleNamespace

import pytest

from solaar.ui import device_picture

Gtk = pytest.importorskip("gi.repository.Gtk")


class _Persister(dict):
    def __init__(self, ignored=(), **values):
        super().__init__(**values)
        self.ignored = ignored

    def get_sensitivity(self, name):
        return "ignore" if name in self.ignored else True


class _Device(SimpleNamespace):
    """Fails if its settings would be read from the hardware, which must not happen in the UI thread."""

    @property
    def settings(self):
        assert self._feature_settings_checked, "asked the device for its settings"
        return self._settings

    @property
    def keyboard_layout(self):
        raise AssertionError("asked the device for its layout")


def _device(kind="keyboard", settings=(), ready=True, online=True, ignored=(), name="G915 X LS TKL"):
    return _Device(
        name=name,
        codename=name,
        kind=kind,
        online=online,
        persister=_Persister(ignored),
        _settings=[SimpleNamespace(**s) for s in settings],
        _feature_settings_checked=ready,
    )


def _effect(ident, color):
    return {"name": "rgb_zone_1", "_value": SimpleNamespace(ID=ident, color=color)}


CONTROL = {"name": "rgb_control", "_value": True}
KEYS = {"name": "per-key-lighting", "_value": {1: 0xFF0000, 2: -1}, "choices": [1, 2]}


def test_colors_fall_back_to_the_zone_color():
    device = _device(settings=[CONTROL, _effect(1, 0x00FF00), KEYS])
    assert device_picture.light_colors(device) == ({1: 0xFF0000, 2: 0x00FF00}, 0x00FF00)


@pytest.mark.parametrize(
    "device",
    [
        _device(settings=[CONTROL, KEYS], online=False),
        _device(settings=[CONTROL, KEYS], ready=False),
        _device(settings=[KEYS]),
        _device(settings=[{"name": "rgb_control", "_value": False}, KEYS]),
        _device(settings=[CONTROL, _effect(3, 0x00FF00), KEYS]),  # an animation
        SimpleNamespace(name="Receiver", kind=None),
    ],
    ids=["offline", "not set up", "no control", "control off", "animated", "receiver"],
)
def test_no_colors_when_solaar_does_not_know_them(device):
    assert device_picture.light_colors(device) == ({}, 0)


def test_ignored_key_colors_are_not_shown():
    device = _device(settings=[CONTROL, _effect(1, 0x0000FF), KEYS], ignored=["per-key-lighting"])
    assert device_picture.light_colors(device) == ({}, 0x0000FF)


@pytest.fixture
def devices():
    if not Gtk.init_check()[0]:
        pytest.skip("no display for GTK")
    from solaar.ui import window
    from solaar.ui.device_list import DeviceList

    model = Gtk.TreeStore(*window._COLUMN_TYPES)
    selected = []
    c = window.Column

    def on_select(item):
        selected.append(model.get_value(item, c.NAME) if item else None)

    return model, DeviceList(model, c, on_select), selected


def _receiver(model, path):
    item = model.append(None, (path, 0, True, f"Receiver {path}", None, None, None, SimpleNamespace(name="R", kind=None)))
    model.append(None, (None, 0, False, None, None, None, None, None))  # as window does
    return item


def _add(model, parent, number, name, device, index=0):
    return model.insert(parent, index, (model.get_value(parent, 0), number, True, name, None, "50%", None, device))


def _names(devices):
    return [row._name.get_text() for row in devices.get_children()]


def test_rows_follow_the_model(devices):
    model, view, _selected = devices
    a = _receiver(model, "a")
    b = _receiver(model, "b")
    _add(model, a, 2, "second", _device(ready=False))
    first = _add(model, a, 1, "first", _device("mouse", ready=False))
    _add(model, b, 1, "other", _device("headset", ready=False))
    assert _names(view) == ["Receiver a", "first", "second", "Receiver b", "other"]
    model.set_value(first, 3, "renamed")
    assert _names(view)[1] == "renamed"
    model.set_value(first, 2, False)
    assert view.get_children()[1]._status.get_text() == "Offline · 50%"


def test_selection_survives_changes_but_not_removal(devices):
    model, view, selected = devices
    a = _receiver(model, "a")
    mouse = _add(model, a, 2, "mouse", _device("mouse", ready=False))
    view.select_iter(mouse)
    assert selected == ["mouse"]
    other = _add(model, a, 1, "keyboard", _device(ready=False))  # above the selected one
    assert selected == ["mouse"]
    assert model.get_value(view.get_selected_iter(), 3) == "mouse"
    model.remove(other)
    assert selected == ["mouse"]
    model.remove(mouse)
    assert selected == ["mouse", None]
    assert view.get_selected_iter() is None
