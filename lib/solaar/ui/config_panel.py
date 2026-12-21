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
from threading import Timer

import gi

from logitech_receiver import dpi_osd
from logitech_receiver import hidpp20
from logitech_receiver import settings
from logitech_receiver import settings_templates

from solaar.i18n import _
from solaar.i18n import ngettext

from . import style
from .common import ui_async

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import GLib  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402

logger = logging.getLogger(__name__)


class GtkSignal(Enum):
    ACTIVATE = "activate"
    CHANGED = "changed"
    CLICKED = "clicked"
    MATCH_SELECTED = "match_selected"
    NOTIFY_ACTIVE = "notify::active"
    TOGGLED = "toggled"
    VALUE_CHANGED = "value-changed"
    COLOR_SET = "color-set"


def _read_async(setting, force_read, sbox, device_is_online, sensitive):
    def _do_read(s, force, sb, online, sensitive):
        try:
            v = s.read(not force)
        except Exception as e:
            v = None
            logger.warning("%s: error reading so use None (%s): %s", s.name, s._device, repr(e))
        null_okay = not getattr(getattr(s, "_validator", None), "readable", True)
        GLib.idle_add(_update_setting_item, sb, v, online, sensitive, null_okay, priority=99)

    ui_async(_do_read, setting, force_read, sbox, device_is_online, sensitive)


def _write_async(setting, value, sbox, sensitive=True, key=None):
    def _do_write(_s, v, sb, key):
        try:
            if key is None:
                v = setting.write(v)
            else:
                v = setting.write_key_value(key, v)
                if v is not None:
                    v = {key: v}
        except Exception:
            v = None
        if sb:
            GLib.idle_add(_update_setting_item, sb, v, True, sensitive, priority=99)
        if v is not None and setting.name.startswith(dpi_osd.SETTING):
            from solaar.ui import dpi_osd as dpi_osd_ui

            GLib.idle_add(dpi_osd_ui.preview, setting._device)  # show what the new choice looks like

    if sbox:
        sbox._control.set_sensitive(False)
        sbox._failed.set_visible(False)
        sbox._spinner.set_visible(True)
        sbox._spinner.start()
    ui_async(_do_write, setting, value, sbox, key)


class ComboBoxText(Gtk.ComboBoxText):
    def get_value(self):
        return int(self.get_active_id())

    def set_value(self, value):
        return self.set_active_id(str(int(value)))


class Scale(Gtk.Scale):
    def get_value(self):
        return int(super().get_value())


class Control:
    def __init__(self, **kwargs):
        self.sbox = None
        self.delegate = None

    def init(self, sbox, delegate):
        self.sbox = sbox
        self.delegate = delegate if delegate else self

    def changed(self, *args):
        if self.get_sensitive():
            self.delegate.update()

    def update(self):
        _write_async(self.sbox.setting, self.get_value(), self.sbox)

    def layout(self, sbox, label, change, spinner, failed):
        sbox.pack_start(label, False, False, 0)
        sbox.pack_end(change, False, False, 0)
        fill = sbox.setting.kind == settings.Kind.RANGE or sbox.setting.kind == settings.Kind.HETERO
        sbox.pack_end(self, fill, fill, 0)
        sbox.pack_end(spinner, False, False, 0)
        sbox.pack_end(failed, False, False, 0)
        return self


class ToggleControl(Gtk.Switch, Control):
    def __init__(self, sbox, delegate=None):
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.init(sbox, delegate)
        self.connect(GtkSignal.NOTIFY_ACTIVE.value, self.changed)

    def set_value(self, value):
        if value is not None:
            self.set_state(value)

    def get_value(self):
        return self.get_state()


class SliderControl(Gtk.Scale, Control):
    def __init__(self, sbox, delegate=None):
        super().__init__(halign=Gtk.Align.FILL)
        self.init(sbox, delegate)
        self.timer = None
        self.set_range(*self.sbox.setting.range)
        self.set_round_digits(0)
        self.set_digits(0)
        self.set_increments(1, 5)
        # Halving tick marks are an intensity-slider feature only.
        if self.sbox.setting.name == "brightness_control":
            validator = getattr(self.sbox.setting, "_validator", None)
            steps = getattr(validator, "steps", 0) if validator is not None else 0
            if steps:
                for mark in settings_templates.halving_marks(validator.max_value, steps):
                    self.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        self.connect(GtkSignal.VALUE_CHANGED.value, self.changed)

    def set_value(self, value):
        if isinstance(value, dict):
            value = next(iter(value.values()))
        return super().set_value(value)

    def get_value(self):
        return int(super().get_value())

    def changed(self, *args):
        if self.get_sensitive():
            if self.timer:
                self.timer.cancel()
            self.timer = Timer(0.5, lambda: GLib.idle_add(self.do_change))
            self.timer.start()

    def do_change(self):
        self.timer.cancel()
        self.update()


def _create_choice_control(sbox, delegate=None, choices=None):
    if 50 > len(choices if choices else sbox.setting.choices):
        return ChoiceControlLittle(sbox, choices=choices, delegate=delegate)
    else:
        return ChoiceControlBig(sbox, choices=choices, delegate=delegate)


# GTK boxes have property lists, but the keys must be strings
class ChoiceControlLittle(Gtk.ComboBoxText, Control):
    def __init__(self, sbox, delegate=None, choices=None):
        super().__init__(halign=Gtk.Align.FILL)
        self.init(sbox, delegate)
        self.choices = choices if choices is not None else sbox.setting.choices
        for entry in self.choices:
            self.append(str(int(entry)), str(entry))
        self.connect(GtkSignal.CHANGED.value, self.changed)

    def get_value(self):
        return int(self.get_active_id()) if self.get_active_id() is not None else None

    def set_value(self, value):
        if value is not None:
            self.set_active_id(str(int(value)))

    def get_choice(self):
        id = self.get_value()
        return next((x for x in self.choices if x == id), None)

    def set_choices(self, choices):
        self.remove_all()
        for choice in choices:
            self.append(str(int(choice)), _(str(choice)))


class ChoiceControlBig(Gtk.Entry, Control):
    def __init__(self, sbox, delegate=None, choices=None):
        super().__init__(halign=Gtk.Align.FILL)
        self.init(sbox, delegate)
        self.choices = choices if choices is not None else sbox.setting.choices
        self.value = None
        self.set_width_chars(max([len(str(x)) for x in self.choices]) + 5)
        liststore = Gtk.ListStore(int, str)
        for v in self.choices:
            liststore.append((int(v), str(v)))
        completion = Gtk.EntryCompletion()
        completion.set_model(liststore)

        def norm(s):
            return s.replace("_", "").replace(" ", "").lower()

        completion.set_match_func(lambda completion, key, it: norm(key) in norm(completion.get_model()[it][1]))
        completion.set_text_column(1)
        self.set_completion(completion)
        self.connect(GtkSignal.CHANGED.value, self.changed)
        self.connect(GtkSignal.ACTIVATE.value, self.activate)
        completion.connect(GtkSignal.MATCH_SELECTED.value, self.select)

    def get_value(self):
        choice = self.get_choice()
        return int(choice) if choice is not None else None

    def set_value(self, value):
        if value is not None:
            self.set_text(str(next((x for x in self.choices if x == value), None)))

    def get_choice(self):
        key = self.get_text()
        return next((x for x in self.choices if x == key), None)

    def set_choices(self, choices):
        self.choices = choices

    def changed(self, *args):
        self.value = self.get_choice()
        icon = "dialog-warning" if self.value is None else "dialog-question" if self.get_sensitive() else ""
        self.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, icon)
        tooltip = _("Incomplete") if self.value is None else _("Complete - ENTER to change")
        self.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, tooltip)

    def activate(self, *_args):
        if self.value is not None and self.get_sensitive():
            self.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "")
            self.delegate.update()

    def select(self, _completion, model, iter):
        self.set_value(model.get(iter, 0)[0])
        if self.value and self.get_sensitive():
            self.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "")
            self.delegate.update()


class MapChoiceControl(Gtk.HBox, Control):
    def __init__(self, sbox, delegate=None):
        super().__init__(homogeneous=False, spacing=6)
        self.init(sbox, delegate)
        self.keyBox = Gtk.ComboBoxText()
        for entry in sbox.setting.choices:
            self.keyBox.append(str(int(entry)), _(str(entry)))
        self.keyBox.set_active(0)
        key_choice = int(self.keyBox.get_active_id())
        self.value_choices = self.sbox.setting.choices[key_choice]
        self.valueBox = _create_choice_control(sbox.setting, choices=self.value_choices, delegate=self)
        self.pack_start(self.keyBox, False, False, 0)
        self.pack_end(self.valueBox, False, False, 0)
        self.keyBox.connect(GtkSignal.CHANGED.value, self.map_value_notify_key)

    def get_value(self):
        key_choice = int(self.keyBox.get_active_id())
        if key_choice is not None and self.valueBox.get_value() is not None:
            return self.valueBox.get_value()

    def set_value(self, value):
        if value is None:
            return
        self.valueBox.set_sensitive(self.get_sensitive())
        key = int(self.keyBox.get_active_id())
        if value.get(key) is not None:
            self.valueBox.set_value(value.get(key))
        self.valueBox.set_sensitive(True)

    def map_populate_value_box(self, key_choice):
        choices = self.sbox.setting.choices[key_choice]
        if choices != self.value_choices:
            self.value_choices = choices
            self.valueBox.set_choices(choices)
        current = self.sbox.setting._value.get(key_choice) if self.sbox.setting._value else None
        if current is not None:
            self.valueBox.set_value(current)

    def map_value_notify_key(self, *_args):
        key_choice = int(self.keyBox.get_active_id())
        if self.keyBox.get_sensitive():
            self.map_populate_value_box(key_choice)

    def update(self):
        key_choice = int(self.keyBox.get_active_id())
        value = self.get_value()
        if value is not None and self.valueBox.get_sensitive() and self.sbox.setting._value.get(key_choice) != value:
            self.sbox.setting._value[int(key_choice)] = value
            _write_async(self.sbox.setting, value, self.sbox, key=int(key_choice))


class MultipleControl(Gtk.ListBox, Control):
    def __init__(self, sbox, change, button_label="...", delegate=None):
        super().__init__()
        self.init(sbox, delegate)
        self.set_selection_mode(Gtk.SelectionMode.NONE)
        self.set_no_show_all(True)
        self._showing = True
        self.setup(sbox.setting)  # set up the data and boxes for the sub-controls
        btn = Gtk.Button(label=button_label)
        btn.connect(GtkSignal.CLICKED.value, self.toggle_display)
        self._button = btn
        hbox = Gtk.HBox(homogeneous=False, spacing=6)
        hbox.pack_end(change, False, False, 0)
        hbox.pack_end(btn, False, False, 0)
        self._header = hbox
        vbox = Gtk.VBox(homogeneous=False, spacing=6)
        vbox.pack_start(hbox, True, True, 0)
        vbox.pack_end(self, True, True, 0)
        self.vbox = vbox
        self.toggle_display()
        _disable_listbox_highlight_bg(self)

    def layout(self, sbox, label, change, spinner, failed):
        self._header.pack_start(label, False, False, 0)
        self._header.pack_end(spinner, False, False, 0)
        self._header.pack_end(failed, False, False, 0)
        sbox.pack_start(self.vbox, True, True, 0)
        sbox._button = self._button
        return True

    def toggle_display(self, *_args):
        self._showing = not self._showing
        if not self._showing:
            for c in self.get_children():
                c.hide()
            self.hide()
        else:
            self.show()
            for c in self.get_children():
                c.show_all()


class MultipleToggleControl(MultipleControl):
    def setup(self, setting):
        self._label_control_pairs = []
        for k in setting._validator.get_options():
            h = Gtk.HBox(homogeneous=False, spacing=0)
            lbl_text = str(k)
            lbl_tooltip = None
            if hasattr(setting, "_labels"):
                l1, l2 = setting._labels.get(k, (None, None))
                lbl_text = l1 if l1 else lbl_text
                lbl_tooltip = l2 if l2 else lbl_tooltip
            lbl = Gtk.Label(label=lbl_text)
            h.set_tooltip_text(lbl_tooltip or " ")
            control = Gtk.Switch()
            control._setting_key = int(k)
            control.connect(GtkSignal.NOTIFY_ACTIVE.value, self.toggle_notify)
            h.pack_start(lbl, False, False, 0)
            h.pack_end(control, False, False, 0)
            lbl.set_margin_start(30)
            self.add(h)
            self._label_control_pairs.append((lbl, control))

    def toggle_notify(self, switch, _active):
        if switch.get_sensitive():
            key = switch._setting_key
            new_state = switch.get_state()
            if self.sbox.setting._value[key] != new_state:
                self.sbox.setting._value[key] = new_state
                _write_async(self.sbox.setting, new_state, self.sbox, key=int(key))

    def set_value(self, value):
        if value is None:
            return
        active = 0
        total = len(self._label_control_pairs)
        to_join = []
        for lbl, elem in self._label_control_pairs:
            v = value.get(elem._setting_key, None)
            if v is not None:
                elem.set_state(v)
            if elem.get_state():
                active += 1
            to_join.append(f"{lbl.get_text()}: {str(elem.get_state())}")
        b = ", ".join(to_join)
        self._button.set_label(f"{active} / {total}")
        self._button.set_tooltip_text(b)


class MultipleRangeControl(MultipleControl):
    def setup(self, setting):
        self._items = []
        for item in setting._validator.items:
            lbl_text = str(item)
            lbl_tooltip = None
            if hasattr(setting, "_labels"):
                l1, l2 = setting._labels.get(int(item), (None, None))
                lbl_text = l1 if l1 else lbl_text
                lbl_tooltip = l2 if l2 else lbl_tooltip
            item_lbl = Gtk.Label(label=lbl_text)
            self.add(item_lbl)
            self.set_tooltip_text(lbl_tooltip or " ")
            item_lb = Gtk.ListBox()
            item_lb.set_selection_mode(Gtk.SelectionMode.NONE)
            item_lb._sub_items = []
            for sub_item in setting._validator.sub_items[item]:
                h = Gtk.HBox(homogeneous=False, spacing=20)
                lbl_text = str(sub_item)
                lbl_tooltip = None
                if hasattr(setting, "_labels_sub"):
                    l1, l2 = setting._labels_sub.get(str(sub_item), (None, None))
                    lbl_text = l1 if l1 else lbl_text
                    lbl_tooltip = l2 if l2 else lbl_tooltip
                sub_item_lbl = Gtk.Label(label=lbl_text)
                h.set_tooltip_text(lbl_tooltip or " ")
                h.pack_start(sub_item_lbl, False, False, 0)
                sub_item_lbl.set_margin_start(30)
                if sub_item.widget == "Scale":
                    control = Gtk.Scale.new_with_range(
                        Gtk.Orientation.HORIZONTAL,
                        sub_item.minimum,
                        sub_item.maximum,
                        1,
                    )
                    control.set_round_digits(0)
                    control.set_digits(0)
                    h.pack_end(control, True, True, 0)
                elif sub_item.widget == "SpinButton":
                    control = Gtk.SpinButton.new_with_range(sub_item.minimum, sub_item.maximum, 1)
                    control.set_digits(0)
                    h.pack_end(control, False, False, 0)
                else:
                    raise NotImplementedError
                control.connect(GtkSignal.VALUE_CHANGED.value, self.changed, item, sub_item)
                item_lb.add(h)
                h._setting_sub_item = sub_item
                h._label, h._control = sub_item_lbl, control
                item_lb._sub_items.append(h)
            item_lb._setting_item = item
            _disable_listbox_highlight_bg(item_lb)
            self.add(item_lb)
            self._items.append(item_lb)

    def changed(self, control, item, sub_item):
        if control.get_sensitive():
            if hasattr(control, "_timer"):
                control._timer.cancel()
            control._timer = Timer(0.5, lambda: GLib.idle_add(self._write, control, item, sub_item))
            control._timer.start()

    def _write(self, control, item, sub_item):
        control._timer.cancel()
        delattr(control, "_timer")
        new_state = int(control.get_value())
        if self.sbox.setting._value[int(item)][str(sub_item)] != new_state:
            self.sbox.setting._value[int(item)][str(sub_item)] = new_state
            _write_async(self.sbox.setting, self.sbox.setting._value[int(item)], self.sbox, key=int(item))

    def set_value(self, value):
        if value is None:
            return
        b = ""
        n = 0
        for ch in self._items:
            item = ch._setting_item
            v = value.get(int(item), None)
            if v is not None:
                b += f"{str(item)}: ("
                to_join = []
                for c in ch._sub_items:
                    sub_item = c._setting_sub_item
                    try:
                        sub_item_value = v[str(sub_item)]
                    except KeyError:
                        sub_item_value = c._control.get_value()
                    c._control.set_value(sub_item_value)
                    n += 1
                    to_join.append(f"{str(sub_item)}={sub_item_value}")
                b += ", ".join(to_join) + ") "
        lbl_text = ngettext("%d value", "%d values", n) % n
        self._button.set_label(lbl_text)
        self._button.set_tooltip_text(b)


class PackedRangeControl(MultipleRangeControl):
    def setup(self, setting):
        self._items = []
        validator = setting._validator
        for item in range(validator.count):
            h = Gtk.HBox(homogeneous=False, spacing=0)
            lbl = Gtk.Label(label=str(validator.keys[item]))
            control = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, validator.min_value, validator.max_value, 1)
            control.set_round_digits(0)
            control.set_digits(0)
            control.connect(GtkSignal.VALUE_CHANGED.value, self.changed, validator.keys[item])
            h.pack_start(lbl, False, False, 0)
            h.pack_end(control, True, True, 0)
            h._setting_item = validator.keys[item]
            h.control = control
            lbl.set_margin_start(30)
            self.add(h)
            self._items.append(h)

    def changed(self, control, item):
        if control.get_sensitive():
            if hasattr(control, "_timer"):
                control._timer.cancel()
            control._timer = Timer(0.5, lambda: GLib.idle_add(self._write, control, item))
            control._timer.start()

    def _write(self, control, item):
        control._timer.cancel()
        delattr(control, "_timer")
        new_state = int(control.get_value())
        if self.sbox.setting._value[int(item)] != new_state:
            self.sbox.setting._value[int(item)] = new_state
            _write_async(self.sbox.setting, self.sbox.setting._value[int(item)], self.sbox, key=int(item))

    def set_value(self, value):
        if value is None:
            return
        b = ""
        n = len(self._items)
        for h in self._items:
            item = h._setting_item
            v = value.get(int(item), None)
            if v is not None:
                h.control.set_value(v)
            else:
                v = self.sbox.setting._value[int(item)]
            b += f"{str(item)}: ({str(v)}) "
        lbl_text = ngettext("%d value", "%d values", n) % n
        self._button.set_label(lbl_text)
        self._button.set_tooltip_text(b)


class GraphicEQControl(MultipleControl):
    def setup(self, setting):
        self._items = []
        validator = setting._validator
        row = Gtk.ListBoxRow()
        hbox = Gtk.HBox(homogeneous=True, spacing=8)
        for item in range(validator.count):
            vbox = Gtk.VBox(homogeneous=False, spacing=2)
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, validator.min_value, validator.max_value, 1)
            scale.set_inverted(True)
            scale.set_round_digits(0)
            scale.set_digits(0)
            scale.set_draw_value(True)
            scale.connect("format-value", lambda s, v: f"{int(v)} dB")
            scale.set_has_origin(True)
            scale.set_size_request(-1, 150)
            scale.add_mark(0, Gtk.PositionType.LEFT, "0")
            scale.connect(GtkSignal.VALUE_CHANGED.value, self._changed, validator.keys[item])
            lbl = Gtk.Label(label=str(validator.keys[item]))
            lbl.set_line_wrap(True)
            lbl.set_justify(Gtk.Justification.CENTER)
            vbox.pack_start(scale, True, True, 0)
            vbox.pack_end(lbl, False, False, 0)
            vbox._setting_item = validator.keys[item]
            vbox.control = scale
            hbox.pack_start(vbox, True, True, 0)
            self._items.append(vbox)
        row.add(hbox)
        self.add(row)

    def _changed(self, control, item):
        if control.get_sensitive():
            if hasattr(control, "_timer"):
                control._timer.cancel()
            control._timer = Timer(0.5, lambda: GLib.idle_add(self._write, control, item))
            control._timer.start()

    def _write(self, control, item):
        control._timer.cancel()
        delattr(control, "_timer")
        new_state = int(control.get_value())
        value = self.sbox.setting._value
        if not isinstance(value, dict):
            return
        if value.get(int(item)) != new_state:
            value[int(item)] = new_state
            _write_async(self.sbox.setting, value[int(item)], self.sbox, key=int(item))

    def set_value(self, value):
        if value is None:
            return
        b = ""
        n = len(self._items)
        stored = self.sbox.setting._value if isinstance(self.sbox.setting._value, dict) else {}
        for vbox in self._items:
            item = vbox._setting_item
            v = value.get(int(item))
            if v is not None:
                vbox.control.set_value(v)
            else:
                v = stored.get(int(item), 0)
            b += f"{str(item)}: ({str(v)}) "
        lbl_text = ngettext("%d value", "%d values", n) % n
        self._button.set_label(lbl_text)
        self._button.set_tooltip_text(b)


# control with an ID key that determines what else to show
class _HeteroToggleSwitch(Gtk.Switch):
    """Gtk.Switch with int-valued get/set_value for HeteroKeyControl.

    Maps switch True/False to the field's wire on/off integer values so the
    surrounding control machinery (changed handler, get_value, set_value) can
    stay int-based like every other field kind.
    """

    def __init__(self, on_value: int = 1, off_value: int = 2, **kwargs):
        super().__init__(**kwargs)
        self._on = int(on_value)
        self._off = int(off_value)

    def get_value(self) -> int:
        return self._on if self.get_state() else self._off

    def set_value(self, value) -> None:
        self.set_state(int(value) == self._on)


class HeteroKeyControl(Gtk.HBox, Control):
    def __init__(self, sbox, delegate=None):
        super().__init__(homogeneous=False, spacing=6)
        self.init(sbox, delegate)
        self._items = {}
        for item in sbox.setting.possible_fields:
            if item["label"]:
                item_lblbox = Gtk.Label(label=item["label"])
                self.pack_start(item_lblbox, False, False, 0)
                item_lblbox.set_visible(False)
            else:
                item_lblbox = None

            item_box = ComboBoxText()
            if item["kind"] == settings.Kind.CHOICE:
                for entry in item["choices"]:
                    item_box.append(str(int(entry)), str(entry))
                item_box.set_active(0)
                item_box.connect(GtkSignal.CHANGED.value, self.changed)
                self.pack_start(item_box, False, False, 0)
            elif item["kind"] == settings.Kind.TOGGLE:
                # Right-align like standard TOGGLE settings — pack_end so the
                # switch hugs the right edge while other fields stay left.
                item_box = _HeteroToggleSwitch(
                    on_value=item.get("on_value", 1),
                    off_value=item.get("off_value", 2),
                    halign=Gtk.Align.CENTER,
                    valign=Gtk.Align.CENTER,
                )
                item_box.connect(GtkSignal.NOTIFY_ACTIVE.value, self.changed)
                self.pack_end(item_box, False, False, 0)
            elif item["kind"] == settings.Kind.COLOR:
                item_box = Gtk.ColorButton()
                item_box.connect(GtkSignal.COLOR_SET.value, self.changed)
                self.pack_start(item_box, False, False, 0)
            elif item["kind"] == settings.Kind.RANGE:
                item_box = Scale()
                item_box.set_range(item["min"], item["max"])
                item_box.set_round_digits(0)
                item_box.set_digits(0)
                item_box.set_increments(1, 5)
                # Halving tick marks are an intensity-slider feature only.
                if item.get("halving") and str(item.get("name")) == str(hidpp20.LEDParam.intensity):
                    steps = getattr(sbox.setting._device, "_brightness_steps", 0) or settings_templates.auto_step_count(
                        item["max"]
                    )
                    for mark in settings_templates.halving_marks(item["max"], steps):
                        item_box.add_mark(mark, Gtk.PositionType.BOTTOM, None)
                if item.get("display_seconds", False):
                    item_box.connect("format-value", lambda _s, v: f"{int(v) / 1000:.2f}s")
                item_box.connect(GtkSignal.VALUE_CHANGED.value, self.changed)
                self.pack_start(item_box, True, True, 0)
            item_box.set_visible(False)
            self._items[str(item["name"])] = (item_lblbox, item_box)

    def get_value(self):
        result = {}
        for k, (_lblbox, box) in self._items.items():
            if isinstance(box, Gtk.ColorButton):
                rgba = box.get_rgba()
                r = int(rgba.red * 255)
                g = int(rgba.green * 255)
                b = int(rgba.blue * 255)
                result[str(k)] = (r << 16) | (g << 8) | b
            else:
                result[str(k)] = box.get_value()
        data_class = getattr(self.sbox.setting._validator, "data_class", hidpp20.LEDEffectSetting)
        result = data_class(**result)
        return result

    def set_value(self, value):
        self.set_sensitive(False)
        id_ = value.ID if value is not None else 0
        self._apply_id_ranges(id_)
        if value is not None:
            for k, v in value.__dict__.items():
                if k in self._items:
                    (lblbox, box) = self._items[k]
                    if isinstance(box, Gtk.ColorButton):
                        rgba = Gdk.RGBA()
                        color_string = f"#{v:06X}"  # e.g. "#FF0000"
                        rgba.parse(color_string)
                        box.set_rgba(rgba)
                    else:
                        box.set_value(v)
        self.setup_visibles(id_)

    def setup_visibles(self, id_):
        fields = self.sbox.setting.fields_map[id_][1] if id_ in self.sbox.setting.fields_map else {}
        for name, (lblbox, box) in self._items.items():
            visible = name in fields or name == "ID"
            if lblbox:
                lblbox.set_visible(visible)
            box.set_visible(visible)

    def changed(self, control, *_args):
        # *_args swallows the extra GParamSpec passed by Gtk.Switch's
        # "notify::active" signal — other field signals pass just (widget,).
        if self.get_sensitive() and control.get_sensitive():
            if "ID" in self._items and control == self._items["ID"][1]:
                new_id = int(self._items["ID"][1].get_value())
                self.setup_visibles(new_id)
                self._apply_id_ranges(new_id)
                self._apply_id_defaults(new_id)
            if hasattr(control, "_timer"):
                control._timer.cancel()
            control._timer = Timer(0.3, lambda: GLib.idle_add(self._write, control))
            control._timer.start()

    def _apply_id_ranges(self, id_):
        """Reset every RANGE widget to its field's global min/max, then apply
        per-effect overrides from fields_map[id_][3]. Reset-first ensures
        switching from an override (e.g. Ripple 2-200) to an effect without
        one restores the global range instead of inheriting the narrow one."""
        fields_map = getattr(self.sbox.setting, "fields_map", None)
        entry = fields_map.get(id_) if fields_map else None
        ranges = entry[3] if entry and len(entry) > 3 else {}
        for field in self.sbox.setting.possible_fields:
            if field.get("kind") != settings.Kind.RANGE:
                continue
            name = str(field["name"])
            if name not in self._items:
                continue
            _, box = self._items[name]
            lo, hi = ranges.get(field["name"], (field.get("min", 0), field.get("max", 0)))
            box.set_range(lo, hi)

    def _apply_id_defaults(self, id_):
        """Apply fields_map[id_][2] defaults to RANGE widgets sitting at min."""
        fields_map = getattr(self.sbox.setting, "fields_map", None)
        if not fields_map or id_ not in fields_map:
            return
        entry = fields_map[id_]
        if len(entry) < 3:
            return
        defaults = entry[2]
        ranges = entry[3] if len(entry) > 3 else {}
        field_by_name = {str(f["name"]): f for f in self.sbox.setting.possible_fields}
        for param_name, default_value in defaults.items():
            name = str(param_name)
            if name not in self._items:
                continue
            field = field_by_name.get(name)
            if field is None or field.get("kind") != settings.Kind.RANGE:
                continue
            _, box = self._items[name]
            effective_min = ranges[param_name][0] if param_name in ranges else field.get("min", 0)
            if box.get_value() == effective_min:
                box.set_value(default_value)

    def _write(self, control):
        control._timer.cancel()
        delattr(control, "_timer")
        new_state = self.get_value()
        if self.sbox.setting._value != new_state:
            _write_async(self.sbox.setting, new_state, self.sbox)


# Each setting row ends in a small menu button that picks how Solaar treats it:
# editable (the normal case, shown as a faint "more" icon), locked against
# accidental changes, or ignored (Solaar neither shows nor applies its value).
_ALLOWABLES = (True, False, settings.SENSITIVITY_IGNORE)
_allowables_icons = {
    True: "view-more-symbolic",
    False: "changes-prevent-symbolic",
    settings.SENSITIVITY_IGNORE: "action-unavailable-symbolic",
}
_allowables_tooltips = {
    True: _("Editable. Click for options."),
    False: _("Locked: changes are blocked. Click to change."),
    settings.SENSITIVITY_IGNORE: _("Ignored: Solaar leaves this setting alone. Click to change."),
}
_allowables_menu_labels = {
    True: (_("Editable"), _("Change this setting here")),
    False: (_("Locked"), _("Keep the saved value; block accidental changes")),
    settings.SENSITIVITY_IGNORE: (_("Ignored"), _("Don't apply the saved value when the device connects")),
}


def _create_change_menu(sbox):
    """The menu button at the end of a setting row, with its icon and popover."""
    icon = Gtk.Image()
    button = Gtk.MenuButton()
    button.set_relief(Gtk.ReliefStyle.NONE)
    button.set_focus_on_click(False)
    button.add(icon)
    box = Gtk.VBox(homogeneous=False, spacing=2)
    box.set_border_width(6)
    radios = {}
    group = None
    for allowed in _ALLOWABLES:
        title, detail = _allowables_menu_labels[allowed]
        radio = Gtk.RadioButton.new_from_widget(group)
        group = group or radio
        label = Gtk.Label(xalign=0)
        label.set_markup(f"{GLib.markup_escape_text(title)}\n<small>{GLib.markup_escape_text(detail)}</small>")
        radio.add(label)
        radio.connect("toggled", _change_menu_toggled, sbox, allowed)
        box.pack_start(radio, False, False, 0)
        radios[allowed] = radio
    box.show_all()
    popover = Gtk.Popover()
    popover.add(box)
    button.set_popover(popover)
    icon._radios = radios
    icon._button = button
    return button, icon


def _change_menu_toggled(radio, sbox, allowed):
    icon = sbox._change_icon
    if not radio.get_active() or getattr(icon, "_syncing", False) or getattr(icon, "_allowed", None) == allowed:
        return
    icon._button.get_popover().popdown()
    _set_allowable(sbox, allowed)


# Settings whose operation depends on LED Control being set to Solaar.
# Zone settings (rgb_zone_*) are matched by prefix because their name carries
# the zone index (rgb_zone_1, rgb_zone_2, ...).
_SW_CONTROL_DEPENDENT_NAMES = ("rgb_idle_timeout", "rgb_idle_effect", "rgb_sleep_timeout")
_SW_CONTROL_DEPENDENT_PREFIXES = ("rgb_zone_",)
# headset_led_control = whether Solaar holds the live-coloring claim (off lets
# another app drive the LEDs). The 0x0620 per-zone painting and the 0x0621
# onboard effect are both live LED control, so both need the claim; per-zone
# additionally needs the onboard effect on Static (the per-key analog of
# needs-rgb_control + zone-Static). The 0x0622 signature effects are stored
# settings (startup/shutdown colors) and stay ungated.
_HEADSET_LED_DEPENDENT_NAMES = ("headset_per_zone_lighting", "headset-onboard-effect")


# "When not in use" quick picks: one choice sets Idle after, When idle and
# Lights off after together.  None leaves the idle effect as it is.
_IDLE_PRESET_SETTINGS = ("rgb_idle_timeout", "rgb_idle_effect", "rgb_sleep_timeout")
_IDLE_DIM = (0x80, 50)  # Dim to 50%
_IDLE_PRESETS = (
    ("on", _("Always on"), {"rgb_idle_timeout": 0, "rgb_idle_effect": None, "rgb_sleep_timeout": 0}),
    ("dim", _("Dim when idle"), {"rgb_idle_timeout": 60, "rgb_idle_effect": _IDLE_DIM, "rgb_sleep_timeout": 0}),
    ("dim-off", _("Dim, then off"), {"rgb_idle_timeout": 60, "rgb_idle_effect": _IDLE_DIM, "rgb_sleep_timeout": 600}),
    ("off", _("Off when idle"), {"rgb_idle_timeout": 0, "rgb_idle_effect": None, "rgb_sleep_timeout": 300}),
)
_IDLE_CUSTOM = "custom"


def _idle_value(device, name):
    """Current value of an idle setting: int seconds for the timeouts, or
    (effect ID, intensity) for the idle effect.  None when unknown."""
    value = None
    for s in getattr(device, "settings", []) or []:
        if s.name == name:
            value = s._value
            break
    if value is None and getattr(device, "persister", None) is not None:
        value = device.persister.get(name)
    if value is None:
        return None
    if name == "rgb_idle_effect":
        ident = getattr(value, "ID", None)
        if ident is None:
            return None
        return (int(ident), int(getattr(value, "intensity", 0) or 0) if int(ident) == 0x80 else None)
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _matching_idle_preset(device):
    """The preset describing what the current values do, whatever the times:
    e.g. no idle effect and lights off after 10 minutes is "Off when idle"."""
    idle = _idle_value(device, "rgb_idle_timeout")
    effect = _idle_value(device, "rgb_idle_effect")
    sleep = _idle_value(device, "rgb_sleep_timeout")
    if idle is None or sleep is None:
        return _IDLE_CUSTOM
    no_effect = idle == 0 or (effect is not None and effect[0] == 0x00)
    dims = idle > 0 and effect is not None and effect[0] == 0x80
    if no_effect:
        return "off" if sleep > 0 else "on"
    if dims:
        return "dim-off" if sleep > 0 else "dim"
    return _IDLE_CUSTOM


def _create_idle_presets_row(device):
    row = style.add(Gtk.HBox(homogeneous=False, spacing=6), style.ROW)
    row.set_tooltip_text(_("Set Idle after, When idle and Lights off after in one go."))
    row.pack_start(Gtk.Label(label=_("When not in use")), False, False, 0)
    combo = Gtk.ComboBoxText(halign=Gtk.Align.FILL)
    for key, label, _values in _IDLE_PRESETS:
        combo.append(key, label)
    combo.append(_IDLE_CUSTOM, _("Custom"))
    row.pack_end(Gtk.Box(), False, False, 14)  # line up with the menu buttons of the rows below
    row.pack_end(combo, False, False, 0)
    row._combo = combo
    row._syncing = False
    combo.connect(GtkSignal.CHANGED.value, _idle_preset_chosen, row, device)
    row.show_all()
    return row


def _idle_preset_chosen(combo, row, device):
    if row._syncing:
        return
    key = combo.get_active_id()
    values = next((v for k, _label, v in _IDLE_PRESETS if k == key), None)
    if values is None:
        return
    device_id = (device.receiver.path if device.receiver else device.path, device.number)
    # write the timeouts before the effect, so the effect row isn't gated off
    for name in ("rgb_sleep_timeout", "rgb_idle_timeout", "rgb_idle_effect"):
        want = values.get(name)
        setting = next((s for s in device.settings if s.name == name), None)
        if want is None or setting is None:
            continue
        if name == "rgb_idle_effect":
            value = hidpp20.LEDEffectSetting(ID=want[0], intensity=want[1])
        else:
            value = next((c for c in setting.choices if int(c) == want), want)
        _write_async(setting, value, _items.get((device_id[0], device_id[1], name)))


def _refresh_idle_presets(device):
    device_id = (device.receiver.path if device.receiver else device.path, device.number)
    row = _items.get((device_id[0], device_id[1], "_idle_presets"))
    if row is None:
        return
    row._syncing = True
    row._combo.set_active_id(_matching_idle_preset(device))
    row._syncing = False
    row._combo.set_sensitive(not _sw_control_blocked(device))


_PROFILE_DEPENDENT_NAMES = ("host-buttons", "onboard-buttons")
# rows that only matter when the on-screen DPI is on, and some only for Solaar's overlay
_DPI_OSD_DEPENDENT_NAMES = (dpi_osd.STYLE, dpi_osd.POSITION, dpi_osd.DURATION, dpi_osd.SIZE)


def _onboard_profile_in_use(device):
    """True when Onboard Profiles is set to a profile, False when Disabled (host mode)."""
    value = None
    for s in getattr(device, "settings", []) or []:
        if s.name == "onboard_profiles":
            value = s._value
            break
    if value is None and getattr(device, "persister", None) is not None:
        value = device.persister.get("onboard_profiles")
    try:
        return bool(value) and int(value) != 0
    except (TypeError, ValueError):
        return False


def _sw_control_blocked(device):
    """True when LED Control is not Solaar. Reads from setting._value first,
    then the persister, so the gate is right at panel load before live reads
    have populated. Accepts either the current bool (BooleanValidator) or the
    legacy int 3/0 (older ChoicesValidator persister entries)."""
    persister = getattr(device, "persister", None)
    if persister is None:
        return False
    value = None
    for s in getattr(device, "settings", []) or []:
        if s.name == "rgb_control":
            value = s._value
            break
    if value is None:
        value = persister.get("rgb_control")
    if value is None:
        return False
    # Solaar = bool True or legacy int 3; everything else (False, 0, …) blocks.
    return value not in (True, 3)


def _headset_led_blocked(device):
    """True when the headset's LED Control is off (Device/firmware mode).
    Reads setting._value first, then the persister; accepts the current bool
    or a legacy int 0/1 from the old ChoicesValidator persister entries."""
    persister = getattr(device, "persister", None)
    if persister is None:
        return False
    value = None
    for s in getattr(device, "settings", []) or []:
        if s.name == "headset_led_control":
            value = s._value
            break
    if value is None:
        value = persister.get("headset_led_control")
    if value is None:
        return False
    return value not in (True, 1)


def _cluster_effect_blocks_perzone(device):
    """True when the headset's 0x0621 onboard effect is not Fixed — a
    non-Fixed cluster animation masks the per-zone buffer. Mirrors
    `_zone_effect_blocks_perkey`. False when the device has no
    onboard-effect setting (nothing to mask against)."""
    persister = getattr(device, "persister", None)
    value = None
    for s in getattr(device, "settings", []) or []:
        if s.name == "headset-onboard-effect":
            value = s._value if s._value is not None else (persister.get(s.name) if persister else None)
            break
    else:
        return False
    if value is None:
        return False
    return int(getattr(value, "ID", 0)) != 0


def _zone_effect_blocks_perkey(device):
    """True when any zone effect's saved ID is not Static (0x01) — zone
    animations mask the per-key buffer regardless of SW control state."""
    persister = getattr(device, "persister", None)
    if persister is None:
        return False
    for s in getattr(device, "settings", []) or []:
        if not s.name.startswith("rgb_zone_"):
            continue
        v = s._value if s._value is not None else persister.get(s.name)
        if v is None:
            continue
        if int(getattr(v, "ID", 0) or 0) != 0x01:
            return True
    return False


def _set_row_sensitive(device, name, can_function):
    """Apply sensitivity to a single setting's control row. Combines the
    user's lock-icon opt-in (persister sensitivity) with the can-function
    gate so neither alone can override the other."""
    device_id = (device.receiver.path if device.receiver else device.path, device.number)
    sbox = _items.get((device_id[0], device_id[1], name))
    if sbox is None or not hasattr(sbox, "_control"):
        return
    persister = getattr(device, "persister", None)
    user_allowed = persister.get_sensitivity(name) if persister else True
    sbox._control.set_sensitive(user_allowed is True and can_function)


def _gate_blocks(device, name):
    """Single source of truth for "is this setting's row gated off?". Used by
    `_apply_rgb_gates` to grey rows and by `_update_setting_item` so async-read
    completions can't undo the grey-out when their callbacks land later."""
    if name in _DPI_OSD_DEPENDENT_NAMES:
        if dpi_osd.saved(device, dpi_osd.SETTING) == dpi_osd.OFF:
            return True
        # position, time and size are for Solaar's overlay only
        return name != dpi_osd.STYLE and dpi_osd.saved(device, dpi_osd.STYLE) != dpi_osd.STYLE_OVERLAY
    if name in _PROFILE_DEPENDENT_NAMES:
        # host-buttons works in host mode, onboard-buttons edits the profile in use
        return _onboard_profile_in_use(device) == (name == "host-buttons")
    if name == "rgb_idle_effect":
        return _sw_control_blocked(device) or _idle_value(device, "rgb_idle_timeout") == 0
    if name in _SW_CONTROL_DEPENDENT_NAMES or any(name.startswith(p) for p in _SW_CONTROL_DEPENDENT_PREFIXES):
        return _sw_control_blocked(device)
    if name == "per-key-lighting":
        return _sw_control_blocked(device) or _zone_effect_blocks_perkey(device)
    if name in _HEADSET_LED_DEPENDENT_NAMES:
        if _headset_led_blocked(device):
            return True
        # Per-zone painting additionally needs the onboard effect on Static.
        return name == "headset_per_zone_lighting" and _cluster_effect_blocks_perzone(device)
    return False


def _apply_rgb_gates(device):
    """Grey out RGB settings whose prerequisites aren't met. Visual-only:
    leaves persister _sensitive flags (user lock-icon opt-ins) intact.

    - rgb_zone_* and rgb_idle_*/rgb_sleep_timeout need LED Control = Solaar
      (rgb_control == 3).
    - per-key-lighting needs LED Control = Solaar AND every zone effect on
      Static (0x01), because non-Static zone animations mask per-key writes.
    """
    for s in getattr(device, "settings", []) or []:
        name = s.name
        if (
            name in _SW_CONTROL_DEPENDENT_NAMES
            or any(name.startswith(p) for p in _SW_CONTROL_DEPENDENT_PREFIXES)
            or name == "per-key-lighting"
            or name in _HEADSET_LED_DEPENDENT_NAMES
            or name in _PROFILE_DEPENDENT_NAMES
            or name in _DPI_OSD_DEPENDENT_NAMES
        ):
            _set_row_sensitive(device, name, not _gate_blocks(device, name))
    _refresh_idle_presets(device)


def _set_allowable(sbox, new_allowed):
    icon = sbox._change_icon
    allowed = getattr(icon, "_allowed", True)
    sbox._control.set_sensitive(new_allowed is True and not _gate_blocks(sbox.setting._device, sbox.setting.name))
    _change_icon(new_allowed, icon)
    if sbox.setting._device.persister:  # remember the new setting sensitivity
        sbox.setting._device.persister.set_sensitivity(sbox.setting.name, new_allowed)
    if allowed == settings.SENSITIVITY_IGNORE:  # update setting if it was being ignored
        setting = next((s for s in sbox.setting._device.settings if s.name == sbox.setting.name), None)
        if setting:
            persisted = sbox.setting._device.persister.get(setting.name) if sbox.setting._device.persister else None
            if setting.persist and persisted is not None:
                _write_async(setting, persisted, sbox)
            else:
                _read_async(setting, True, sbox, bool(sbox.setting._device.online), sbox._control.get_sensitive())
    elif new_allowed == settings.SENSITIVITY_IGNORE and sbox.setting.name == "per-key-lighting":
        # User just opted out of per-key lighting. The firmware effect engine
        # is currently in its OOR "direct mode" slot showing the per-key buffer
        # (entered when the prep sequence wrote effectIdx=numEffects via
        # SetEffectByIndex on 0x8071). Writing a regular in-range effectIdx
        # with persist=1 displaces that slot and the saved zone effect becomes
        # the visible layer again. See LOGITECH_HIDPP2_PROTOCOL.md
        # "Per-key prep sequence" and 0x8071 SetEffectByIndex persist=1
        # requirement.
        device = sbox.setting._device
        for s in device.settings:
            if s.name.startswith("rgb_zone_") and s._value is not None:
                _write_async(s, s._value, None)
                break  # one zone-effect write is enough to flip the engine
    if sbox.setting.name.startswith("rgb_zone_"):
        # Toggling zone-effect sensitivity changes the effective base color
        # for per-key unset cells (zone color ↔ black). When per-key is
        # opted-in, repaint it so the unset cells pick up the new base.
        from logitech_receiver import rgb_power

        device = sbox.setting._device
        perkey, has_paint = rgb_power.perkey_has_paint(device)
        if has_paint:
            _write_async(perkey, perkey._value, None)
    # The lock icon on rgb_control, any zone, per-key, or headset_led_control
    # can change whether a dependent row is functional — re-evaluate the gate.
    name = sbox.setting.name
    if name in ("rgb_control", "per-key-lighting", "headset_led_control", "headset-onboard-effect") or name.startswith(
        "rgb_zone_"
    ):
        _apply_rgb_gates(sbox.setting._device)
    return True


def _change_icon(allowed, icon):
    if allowed in _allowables_icons:
        icon._allowed = allowed
        icon.set_from_icon_name(_allowables_icons[allowed], Gtk.IconSize.SMALL_TOOLBAR)
        # the normal, editable state stays in the background
        icon.set_opacity(0.45 if allowed is True else 1.0)
        button = getattr(icon, "_button", None)
        if button is not None:
            button.set_tooltip_text(_allowables_tooltips[allowed])
            label = getattr(button, "_row_label", None)
            if label is not None:
                label.set_sensitive(allowed != settings.SENSITIVITY_IGNORE)
        radios = getattr(icon, "_radios", None)
        if radios:
            icon._syncing = True
            radios[allowed].set_active(True)
            icon._syncing = False


def _create_sbox(s, _device):
    if not s.display:
        return
    sbox = style.add(Gtk.HBox(homogeneous=False, spacing=6), style.ROW)
    sbox.setting = s
    sbox.kind = s.kind
    if s.description:
        sbox.set_tooltip_text(s.description)
    lbl = Gtk.Label(label=s.label)
    label = Gtk.EventBox()
    label.add(lbl)
    spinner = Gtk.Spinner()
    spinner.set_tooltip_text(_("Working") + "...")
    sbox._spinner = spinner
    failed = Gtk.Image.new_from_icon_name("dialog-warning", Gtk.IconSize.SMALL_TOOLBAR)
    failed.set_tooltip_text(_("Read/write operation failed."))
    sbox._failed = failed
    change, change_icon = _create_change_menu(sbox)
    change._row_label = lbl
    sbox._change_icon = change_icon
    _change_icon(True, change_icon)

    editor_path = getattr(s, "editor_class", None)
    if editor_path:
        try:
            mod_name, _sep, cls_name = editor_path.partition(":")
            import importlib

            mod = importlib.import_module(mod_name)
            cls = getattr(mod, cls_name)
            control = cls(sbox)
        except Exception as e:
            logger.warning("setting %s editor_class %r failed (%s); falling back to default", s.name, editor_path, repr(e))
            control = None
    else:
        control = None

    if control is not None:
        pass
    elif s.kind == settings.Kind.TOGGLE:
        control = ToggleControl(sbox)
    elif s.kind == settings.Kind.RANGE:
        control = SliderControl(sbox)
    elif s.kind == settings.Kind.CHOICE:
        control = _create_choice_control(sbox)
    elif s.kind == settings.Kind.MAP_CHOICE:
        control = MapChoiceControl(sbox)
    elif s.kind == settings.Kind.MULTIPLE_TOGGLE:
        control = MultipleToggleControl(sbox, change)
    elif s.kind == settings.Kind.MULTIPLE_RANGE:
        control = MultipleRangeControl(sbox, change)
    elif s.kind == settings.Kind.PACKED_RANGE:
        control = PackedRangeControl(sbox, change)
    elif s.kind == settings.Kind.GRAPHIC_EQ:
        control = GraphicEQControl(sbox, change)
    elif s.kind == settings.Kind.HETERO:
        control = HeteroKeyControl(sbox, change)
    else:
        logger.warning("setting %s display not implemented", s.label)
        return None

    control.set_sensitive(False)  # the first read will enable it
    control.layout(sbox, label, change, spinner, failed)
    sbox._control = control
    sbox.show_all()
    spinner.start()  # the first read will stop it
    failed.set_visible(False)
    return sbox


def _update_setting_item(sbox, value, is_online=True, sensitive=True, null_okay=False):
    sbox._spinner.stop()
    sensitive = sbox._change_icon._allowed if sensitive is None else sensitive
    name = sbox.setting.name
    can_function = not _gate_blocks(sbox.setting._device, name)
    if value is None and not null_okay:
        sbox._control.set_sensitive(sensitive is True and can_function)
        _change_icon(sensitive, sbox._change_icon)
        sbox._failed.set_visible(is_online)
        return
    sbox._failed.set_visible(False)
    sbox._control.set_sensitive(False)
    try:  # a call was producing a TypeError so guard against that
        sbox._control.set_value(value)
    except TypeError as e:
        logger.warning("%s: error setting control value (%s): %s", sbox.setting.name, sbox.setting._device, repr(e))
    sbox._control.set_sensitive(sensitive is True and can_function)
    _change_icon(sensitive, sbox._change_icon)
    # rgb_control / rgb_zone_* gate per-key; headset_led_control and the
    # headset-onboard-effect gate the per-zone row — re-evaluate on a change.
    if name in (
        "rgb_control",
        "rgb_idle_timeout",
        "onboard_profiles",
        "headset_led_control",
        "headset-onboard-effect",
        dpi_osd.SETTING,
        dpi_osd.STYLE,
    ) or name.startswith("rgb_zone_"):
        _apply_rgb_gates(sbox.setting._device)
    if name in _IDLE_PRESET_SETTINGS:
        _refresh_idle_presets(sbox.setting._device)
    if on_setting_shown is not None:
        on_setting_shown(sbox.setting._device)


def _disable_listbox_highlight_bg(lb):
    colour = Gdk.RGBA()
    colour.parse("rgba(0,0,0,0)")
    for child in lb.get_children():
        child.override_background_color(Gtk.StateFlags.PRELIGHT, colour)


# Settings are shown in collapsible groups, in this order.
GROUP_POINTER = "pointer"
GROUP_BUTTONS = "buttons"
GROUP_LIGHTING = "lighting"
GROUP_AUDIO = "audio"
GROUP_DEVICE = "device"
GROUP_OTHER = "other"
_GROUP_ORDER = (GROUP_POINTER, GROUP_BUTTONS, GROUP_LIGHTING, GROUP_AUDIO, GROUP_DEVICE, GROUP_OTHER)
_GROUP_LABELS = {
    GROUP_POINTER: _("Pointer and Scrolling"),
    GROUP_BUTTONS: _("Buttons and Keys"),
    GROUP_LIGHTING: _("Lighting"),
    GROUP_AUDIO: _("Audio"),
    GROUP_DEVICE: _("Device"),
    GROUP_OTHER: _("Other"),
}
# (group, exact names, name prefixes); the first match wins.
_GROUP_RULES = (
    (
        GROUP_LIGHTING,
        {
            "per-key-lighting",
            "brightness_control",
            "m-key-leds",
            "mr-key-led",
            "headset_led_control",
            "headset_per_zone_lighting",
            "headset-onboard-effect",
        },
        ("backlight", "led_", "rgb_", "headset-signature-"),
    ),
    (
        GROUP_DEVICE,
        {
            "onboard_profiles",
            "change-host",
            "hand-detection",
            "adc_power_management",
            "headset-auto-sleep",
            "headset-eco-mode",
            "multiplatform",
        },
        (),
    ),
    (GROUP_AUDIO, {"sidetone", "equalizer"}, ("headset-", "logivoice-")),
    (
        GROUP_POINTER,
        {
            "pointer_speed",
            "speed-change",
            "hi-res-scroll",
            "lowres-scroll-mode",
            "smooth-scroll",
            "side-scroll",
            "smart-shift",
            "crown-smooth",
        },
        ("dpi", "hires-", "thumb-scroll-", "scroll-ratchet", "report_rate"),
    ),
    (
        GROUP_BUTTONS,
        {
            "fn-swap",
            "reprogrammable-keys",
            "persistent-remappable-keys",
            "disable-keyboard-keys",
            "onboard-buttons",
            "host-buttons",
            "force-sensing",
            "analog-button-tuning",
        },
        ("divert-", "gesture2-", "haptic-"),
    ),
)
_KEY_COLLAPSED = "_collapsed"  # per-device list of collapsed groups, kept in the config file


def setting_group(name):
    """The group a setting with this name is shown in."""
    for group, names, prefixes in _GROUP_RULES:
        if name in names or name.startswith(prefixes):
            return group
    return GROUP_OTHER


class _SettingsGroup(Gtk.VBox):
    """A heading that shows or hides the settings under it.

    Built from a button and a revealer rather than a Gtk.Expander: some themes
    style every arrow inside an expander, which turns the combo box arrows of
    the settings in it sideways.
    """

    def __init__(self, device, group, expanded):
        super().__init__(homogeneous=False, spacing=0)
        self._device = device
        self._group = group
        self._arrow = Gtk.Image()
        title = Gtk.Label(xalign=0)
        title.set_markup("<b>" + GLib.markup_escape_text(_GROUP_LABELS[group]) + "</b>")
        hbox = Gtk.HBox(homogeneous=False, spacing=6)
        hbox.pack_start(self._arrow, False, False, 0)
        hbox.pack_start(title, True, True, 0)
        header = style.add(Gtk.Button(), style.CARD_HEADER)
        header.set_relief(Gtk.ReliefStyle.NONE)
        header.set_focus_on_click(False)
        header.add(hbox)
        header.connect(GtkSignal.CLICKED.value, self._toggle)
        self._revealer = Gtk.Revealer()
        self._revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        self._inner = Gtk.VBox(homogeneous=False, spacing=0)
        self._revealer.add(self._inner)
        style.add(self, style.CARD)
        self.pack_start(header, False, False, 0)
        self.pack_start(self._revealer, False, False, 0)
        self.show_all()
        self._set_expanded(expanded)

    def _set_expanded(self, expanded):
        self._revealer.set_reveal_child(expanded)
        self._arrow.set_from_icon_name("pan-down-symbolic" if expanded else "pan-end-symbolic", Gtk.IconSize.MENU)

    def _toggle(self, *_args):
        expanded = not self._revealer.get_reveal_child()
        self._set_expanded(expanded)
        persister = getattr(self._device, "persister", None)
        if persister is not None:
            collapsed = [g for g in persister.get(_KEY_COLLAPSED, []) if g != self._group]
            if not expanded:
                collapsed.append(self._group)
            persister[_KEY_COLLAPSED] = sorted(collapsed, key=_GROUP_ORDER.index)


def _create_group(device, group):
    persister = getattr(device, "persister", None)
    collapsed = persister.get(_KEY_COLLAPSED, []) if persister else []
    return _SettingsGroup(device, group, group not in collapsed)


def _group_for(device, device_id, group):
    """The expander for this device and group, created in group order if missing."""
    key = (device_id[0], device_id[1], group)
    expander = _groups.get(key)
    if expander is None:
        expander = _create_group(device, group)
        _groups[key] = expander
        _box.pack_start(expander, False, False, 0)
        # keep this device's groups in the standard order
        for g in _GROUP_ORDER:
            e = _groups.get((device_id[0], device_id[1], g))
            if e is not None:
                _box.reorder_child(e, -1)
    return expander


# config panel
_box = None
_items = {}
_groups = {}
on_setting_shown = None  # called with the device after one of its settings shows a new value

# Settings that have a window of their own, opened from the device's picture:
# the first of these that can be used
_EDITORS = (
    ("host-buttons", _("Click to map the buttons")),
    ("onboard-buttons", _("Click to map the buttons")),
    ("per-key-lighting", _("Click to change the colors")),
    ("divert-keys", _("Click to map the keys")),
)


def _editor(device):
    device_id = (device.receiver.path if device.receiver else device.path, device.number)
    for name, description in _EDITORS:
        sbox = _items.get((device_id[0], device_id[1], name))
        if sbox is not None and sbox._control.get_sensitive() and hasattr(sbox._control, "open_window"):
            return sbox._control, description
    return None, None


def editor_description(device):
    """What clicking the device's picture does, or None if it does nothing."""
    return _editor(device)[1]


def open_editor(device):
    control, _description = _editor(device)
    if control is not None:
        control.open_window()


def create():
    global _box
    assert _box is None
    _box = Gtk.VBox(homogeneous=False, spacing=12)
    _box._last_device = None

    config_scroll = Gtk.ScrolledWindow()
    config_scroll.add(_box)
    config_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    # An overlay scrollbar is drawn on top of the right-hand column of
    # controls, hiding the buttons there.  Give it its own space instead.
    config_scroll.set_overlay_scrolling(False)
    style.add(config_scroll, style.SETTINGS)
    config_scroll.set_shadow_type(Gtk.ShadowType.NONE)  # was IN
    config_scroll.set_size_request(0, 200)

    return config_scroll


def update(device, is_online=None):
    assert _box is not None
    assert device
    device_id = (device.receiver.path if device.receiver else device.path, device.number)
    if is_online is None:
        is_online = bool(device.online)

    # if the device changed since last update, clear the box first
    if device_id != _box._last_device:
        _box.set_visible(False)
        _box._last_device = device_id

    # hide controls belonging to other devices
    for k, sbox in _items.items():
        sbox = _items[k]
        sbox.set_visible(k[0:2] == device_id)

    for s in device.settings:
        k = (device_id[0], device_id[1], s.name)
        if k in _items:
            sbox = _items[k]
            sbox.setting = s  # use setting from current version of device
        else:
            sbox = _create_sbox(s, device)
            if sbox is None:
                continue
            _items[k] = sbox
            group_box = _group_for(device, device_id, setting_group(s.name))._inner
            if s.name == "rgb_idle_timeout":
                presets = _create_idle_presets_row(device)
                _items[(device_id[0], device_id[1], "_idle_presets")] = presets
                group_box.pack_start(presets, False, False, 0)
            group_box.pack_start(sbox, False, False, 0)
        sensitive = device.persister.get_sensitivity(s.name) if device.persister else True
        _read_async(s, False, sbox, is_online, sensitive)

    # show only this device's groups that have something in them
    for k, expander in _groups.items():
        expander.set_visible(k[0:2] == device_id and bool(expander._inner.get_children()))

    _apply_rgb_gates(device)
    _box.set_visible(True)


def clean(device):
    """Remove the controls for a given device serial.
    Needed after the device has been unpaired.
    """
    assert _box is not None
    device_id = (device.receiver.path if device.receiver else device.path, device.number)
    for k in list(_items.keys()):
        if k[0:2] == device_id:
            sbox = _items.pop(k)
            parent = sbox.get_parent()
            if parent is not None:
                parent.remove(sbox)
    for k in list(_groups.keys()):
        if k[0:2] == device_id:
            _box.remove(_groups.pop(k))


def destroy():
    global _box
    _box = None
    _items.clear()
    _groups.clear()


def change_setting(device, setting, values):
    """External interface to change a setting and have the GUI show the change"""
    assert device == setting._device
    GLib.idle_add(_change_setting, device, setting, values, priority=99)


def _change_setting(device, setting, values):
    device_path = device.receiver.path if device.receiver else device.path
    if (device_path, device.number, setting.name) in _items:
        sbox = _items[(device_path, device.number, setting.name)]
    else:
        sbox = None
    _write_async(setting, values[-1], sbox, None, key=values[0] if len(values) > 1 else None)


def record_setting(device, setting, values):
    """External interface to have the GUI show a change to a setting. Doesn't write to the device"""
    GLib.idle_add(_record_setting, device, setting, values, priority=99)


def _record_setting(device, setting_class, values):
    logger.debug("on %s changing setting %s to %s", device, setting_class.name, values)
    setting = next((s for s in device.settings if s.name == setting_class.name), None)
    if setting is None:
        logger.debug(
            "No setting for %s found on %s when trying to record a change made elsewhere",
            setting_class.name,
            device,
        )
    if setting:
        assert device == setting._device
        if len(values) > 1:
            setting.update_key_value(values[0], values[-1])
            value = {values[0]: values[-1]}
        else:
            setting.update(values[-1])
            value = values[-1]
        device_path = device.receiver.path if device.receiver else device.path
        if (device_path, device.number, setting.name) in _items:
            sbox = _items[(device_path, device.number, setting.name)]
            if sbox:
                _update_setting_item(sbox, value, sensitive=None)
