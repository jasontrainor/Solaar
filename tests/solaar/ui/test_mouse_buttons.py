from types import SimpleNamespace

import pytest

from logitech_receiver import common
from logitech_receiver import settings_templates as T
from solaar.ui.mouse_buttons import control
from solaar.ui.mouse_buttons import models

FACTORY = dict(enumerate(models.G502_X.usual_order))  # what a G502 X PLUS reports


def _setting(cls=T.HostButtons, value=None, factory=FACTORY, name="G502 X PLUS", online=True):
    if cls is T.HostButtons:
        choices = T._HOST_BUTTON_CHOICES
        value = value or {slot: T.HOST_BUTTON_DEFAULT for slot in range(1, 12)}
    else:
        choices = T.OnboardButtonChoices()
        for v in T._onboard_button_choices():
            choices[v] = T.onboard_button_action_name(v)
        value = value or {i + 1: action for i, action in FACTORY.items()}
    return SimpleNamespace(
        name=cls.name,
        label=cls.label,
        choices={common.NamedInt(slot, f"Button {slot}"): choices for slot in range(1, 12)},
        _value=value,
        _device=SimpleNamespace(name=name, online=online, unitId="X"),
        _validator=SimpleNamespace(factory=factory),
    )


def _source(**kwargs):
    setting = _setting(**kwargs)
    return control.ButtonSource(SimpleNamespace(setting=setting), setting._validator.factory)


def test_g502_buttons_are_matched_to_the_names_printed_on_the_mouse():
    placed = models.G502_X.place(range(1, 12), FACTORY)
    badges = {slot: spot.badge for slot, spot in placed.items()}
    assert badges == {1: "G1", 2: "G2", 3: "G3", 4: "G4", 5: "G6", 6: "G5", 7: "◀", 8: "▶", 9: "G9", 10: "G8", 11: "G7"}


def test_slot_order_is_used_when_the_mouse_gives_no_factory_actions():
    assert models.G502_X.place(range(1, 12), {}) == models.G502_X.place(range(1, 12), FACTORY)


def test_other_mice_get_only_the_buttons_whose_place_is_known():
    assert models.model_for(SimpleNamespace(name="G305")) is models.GENERIC
    assert sorted(models.GENERIC.place(range(1, 12), FACTORY)) == [1, 2, 3, 4, 6, 7, 8]


@pytest.mark.parametrize("model", [models.G502_X, models.GENERIC])
def test_each_line_ends_on_its_own_button(model):
    placed = dict(enumerate(model.spots.values()))
    for slot, spot in placed.items():
        assert model.spot_slot_at(placed, *spot.anchor) == slot, spot.name
    assert model.spot_slot_at(placed, 5, 5) is None


def test_default_says_what_it_does():
    source = _source()
    names = {slot: dict(source.choices(slot))[T.HOST_BUTTON_DEFAULT] for slot in source.slots}
    assert names[10] == "Default (DPI Up)"
    assert names[4] == "Default (Back)"
    assert names[9] == "Default (does nothing)"  # switches profiles, and profiles are off


def test_changed_buttons():
    source = _source(value={1: 0, 4: T.HOST_BUTTON_DPI_UP})
    assert not source.is_changed(1)
    assert source.is_changed(4)
    onboard = _source(cls=T.OnboardButtons)
    assert not any(onboard.is_changed(slot) for slot in onboard.slots)


@pytest.mark.parametrize("cls, back, left", [(T.HostButtons, 4, 1), (T.OnboardButtons, models.BACK, models.LEFT_CLICK)])
def test_the_last_left_click_cannot_be_taken_away(cls, back, left):
    source = _source(cls=cls)
    assert source.problem_with({1: back})
    assert source.problem_with({1: back, 6: left}) is None
    assert source.problem_with({4: back}) is None


def test_a_sleeping_or_unused_mapping_cannot_be_changed():
    assert _source(online=False).problem_with({4: 5})
    source = _source()
    source.allowed = False
    assert source.problem_with({4: 5})


def test_reset_restores_left_click_first(monkeypatch):
    from solaar.ui import config_panel

    writes = []
    monkeypatch.setattr(config_panel, "_write_async", lambda s, v, sb, key=None: writes.append((key, v)))
    _source(value={1: 4, 2: 1, 3: 5}).write({2: 0, 3: 0, 1: 0})
    assert writes[0] == (1, 0)
    assert sorted(writes) == [(1, 0), (2, 0), (3, 0)]


@pytest.mark.parametrize("cls, value", [(T.HostButtons, 0x10317), (T.OnboardButtons, 0x80020317)])
def test_a_key_combination_is_offered_and_named_once_chosen(cls, value):
    source = _source(cls=cls)
    assert source.key_value(0x0317, None) == value
    assert source.key_code(4) is None
    source._setting._value[4] = value
    assert source.key_code(4) == 0x0317
    assert (value, "Ctrl+Shift+T") in source.choices(4)
    assert value not in dict(source.choices(5))
    assert source.is_changed(4)


@pytest.mark.parametrize("cls", [T.HostButtons, T.OnboardButtons])
def test_media_keys_are_listed(cls):
    source = _source(cls=cls)
    assert dict(source.choices(4))[source.key_value(None, 0xCD)] == "Play/Pause"
