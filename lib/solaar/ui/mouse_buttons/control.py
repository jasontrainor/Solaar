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

"""The button mapping row in the main window: a summary and a button that opens
the mapping window, plus the adapter between that window and the setting.
"""

from __future__ import annotations

from enum import Enum

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402
from logitech_receiver import settings_templates as templates  # NOQA: E402

from solaar.i18n import _  # NOQA: E402
from solaar.i18n import ngettext  # NOQA: E402

from . import models  # NOQA: E402
from . import window as window_mod  # NOQA: E402


class GtkSignal(Enum):
    CLICKED = "clicked"


class ButtonSource:
    """What the mapping window shows and changes, from a host-buttons or
    onboard-buttons setting. Buttons are identified by their 1-based slot."""

    def __init__(self, sbox, factory: dict[int, int]) -> None:
        self._sbox = sbox  # the row's setting object is replaced when the mouse reconnects
        self.factory = factory
        self.allowed = True

    @property
    def _setting(self):
        return self._sbox.setting

    @property
    def _host(self) -> bool:
        return self._setting.name == templates.HostButtons.name

    @property
    def device(self):
        return self._setting._device

    @property
    def title(self) -> str:
        return f"{self._setting.label} — {self.device.name}"

    @property
    def usable(self) -> bool:
        return self.allowed and bool(self.device.online) and self._setting._value is not None

    @property
    def unusable_reason(self) -> str:
        if not self.device.online:
            return _("The mouse is off or asleep. Move it to wake it up.")
        if not self.allowed:
            return _("This mapping is not in use. Check Onboard Profiles, and that the setting is not locked.")
        return _("The button mapping has not been read yet.")

    @property
    def hint(self) -> str:
        if self._host:
            return _("Key, DPI and scroll actions need Solaar running.")
        return _("Saved in the mouse's onboard profile, so it works without Solaar.")

    @property
    def slots(self) -> list[int]:
        return [int(k) for k in self._setting.choices]

    @property
    def values(self) -> dict[int, int]:
        return {int(k): int(v) for k, v in (self._setting._value or {}).items() if v is not None}

    def label(self, slot: int) -> str:
        return next((str(k) for k in self._setting.choices if int(k) == slot), "")

    def choices(self, slot: int) -> list[tuple[int, str]]:
        choices = self._setting.choices[slot]
        listed = [(int(c), self._choice_name(slot, c)) for c in choices]
        current = self.values.get(slot)
        if current is not None and current not in [value for value, _name in listed]:
            listed.insert(0, (current, str(choices[current])))  # a key combination, which aren't listed
        return listed

    def key_code(self, slot: int) -> int | None:
        """The key combination the button sends now, if it sends one."""
        value = self.values.get(slot)
        return None if value is None else self._setting.choices[slot].key_code(value)

    def key_value(self, code: int | None, media: int | None) -> int:
        """The action for a key combination, or for a media key."""
        kind = templates.HostButtonChoices if self._host else templates.OnboardButtonChoices
        return kind.MEDIA_BASE | media if media else kind.KEY_BASE | code

    def _choice_name(self, slot: int, choice) -> str:
        if self._host and int(choice) == templates.HOST_BUTTON_DEFAULT and slot - 1 in self.factory:
            return _("Default (%s)") % self._host_default_name(self.factory[slot - 1])
        return str(choice)

    @staticmethod
    def _host_default_name(action: int) -> str:
        if action in templates._HOST_DEFAULT_FOR_FACTORY or action >> 16 == models.LEFT_CLICK >> 16:
            return templates.onboard_button_action_name(action)
        return _("does nothing")  # e.g. switching profiles, with profiles disabled

    def default(self, slot: int) -> int | None:
        return templates.HOST_BUTTON_DEFAULT if self._host else self.factory.get(slot - 1)

    def is_changed(self, slot: int) -> bool:
        default, value = self.default(slot), self.values.get(slot)
        return default is not None and value is not None and value != default

    def _left_clicks(self, slot: int, value: int) -> bool:
        if not self._host:
            return value == models.LEFT_CLICK
        if value == templates.HOST_BUTTON_DEFAULT:
            return self.factory.get(slot - 1) == models.LEFT_CLICK if self.factory else slot == 1
        return value == 1

    def problem_with(self, changes: dict[int, int]) -> str | None:
        """Why these changes can't be made, or None if they can."""
        if not self.usable:
            return self.unusable_reason
        after = {**self.values, **changes}
        if not any(self._left_clicks(slot, value) for slot, value in after.items()):
            return _("One button has to stay as Left Click. Give another button Left Click first.")
        return None

    def write(self, changes: dict[int, int]) -> None:
        from solaar.ui.config_panel import _write_async  # config_panel loads this module

        # add Left Click before taking it away, so the mouse always has one
        for slot in sorted(changes, key=lambda s: not self._left_clicks(s, changes[s])):
            _write_async(self._setting, changes[slot], self._sbox, key=slot)


class MouseButtonsControl(Gtk.Box):
    """Ducktypes the `Control` methods used by config_panel."""

    def __init__(self, sbox) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.sbox = sbox
        self._source: ButtonSource | None = None
        self._refresh_id = 0
        self._summary = Gtk.Label(xalign=0.0)
        self.pack_start(self._summary, True, True, 0)
        button = Gtk.Button(label=_("Map buttons…"))
        button.set_tooltip_text(_("Choose what each button does on a picture of the mouse"))
        button.connect(GtkSignal.CLICKED.value, self._on_open)
        self.pack_end(button, False, False, 0)

    @property
    def source(self) -> ButtonSource:
        if self._source is None:
            setting = self.sbox.setting
            self._source = ButtonSource(self.sbox, getattr(setting._validator, "factory", None) or {})
        return self._source

    def set_sensitive(self, sensitive: bool) -> None:
        super().set_sensitive(bool(sensitive))
        self._queue_refresh()

    def set_value(self, value) -> None:
        self._queue_refresh()

    def get_value(self):
        return self.sbox.setting._value

    def layout(self, sbox, label, change, spinner, failed):
        sbox.pack_start(label, False, False, 0)
        sbox.pack_end(change, False, False, 0)
        sbox.pack_end(self, False, False, 0)
        sbox.pack_end(spinner, False, False, 0)
        sbox.pack_end(failed, False, False, 0)
        return self

    def _queue_refresh(self) -> None:
        # The row is made insensitive and back around every write. Waiting for
        # the writes to settle keeps the window from flickering.
        if self._refresh_id:
            GLib.source_remove(self._refresh_id)
        self._refresh_id = GLib.timeout_add(150, self._refresh)

    def _refresh(self) -> bool:
        self._refresh_id = 0
        source = self.source
        source.allowed = self.get_sensitive()
        changed = sum(1 for slot in source.slots if source.is_changed(slot))
        if not source.values:
            self._summary.set_text("")
        elif changed:
            self._summary.set_text(ngettext("%d button changed", "%d buttons changed", changed) % changed)
        else:
            self._summary.set_text(_("All default"))
        window_mod.refresh_window(self._key())
        return False

    def _key(self):
        device = self.sbox.setting._device
        name = self.sbox.setting.name
        return (getattr(device, "unitId", None) or getattr(device, "serial", None) or id(self), name)

    def _on_open(self, _btn) -> None:
        self.open_window()

    def open_window(self) -> None:
        self.source.allowed = self.get_sensitive()
        window_mod.open_window(self._key(), self.source)
