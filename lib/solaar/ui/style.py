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

"""The look shared by Solaar's windows.

Colors come from the desktop's theme, so it works in light and dark ones. The
exception is the banner with the device's picture: it's always dark, like the
pictures themselves. Everything is limited to windows with the "solaar" class.
"""

from __future__ import annotations

import logging

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk  # NOQA: E402
from gi.repository import GLib  # NOQA: E402
from gi.repository import Gtk  # NOQA: E402

logger = logging.getLogger(__name__)

WINDOW = "solaar"
BANNER = "solaar-banner"
BANNER_TITLE = "solaar-banner-title"
CARD = "solaar-card"
CARD_HEADER = "solaar-card-header"
DEVICES = "solaar-devices"
PILL = "solaar-pill"
ROW = "solaar-row"
SETTINGS = "solaar-settings"
SIDEBAR = "solaar-sidebar"
TREE = "solaar-tree"
WARNING = "solaar-warning"

_CSS = """
.solaar .solaar-sidebar {
  background-color: alpha(@theme_fg_color, 0.04);
  border-right: 1px solid alpha(@theme_fg_color, 0.12);
}
.solaar .solaar-devices, .solaar .solaar-devices row { background-color: transparent; }
.solaar .solaar-devices row {
  border: 1px solid transparent;
  border-radius: 10px;
  margin: 1px 8px;
  padding: 6px 8px;
  color: @theme_fg_color;
}
.solaar .solaar-devices row:hover { background-color: alpha(@theme_fg_color, 0.07); }
.solaar .solaar-devices row:selected {
  background-color: alpha(@theme_selected_bg_color, 0.22);
  border-color: @theme_selected_bg_color;
}

.solaar .solaar-banner {
  background-image: linear-gradient(to bottom, #2b2e32, #17181b);
  border: 1px solid #0b0c0e;
  border-radius: 12px;
  color: #e8eaed;
}
.solaar .solaar-banner label { color: #e8eaed; }
.solaar .solaar-banner label:disabled { color: #8a8e95; }
.solaar .solaar-banner .solaar-banner-title { font-size: 1.6em; font-weight: bold; }
.solaar .solaar-banner .solaar-pill {
  background-color: rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 3px 12px;
}
.solaar .solaar-banner .solaar-pill.solaar-warning { background-color: rgba(230, 120, 30, 0.45); }
.solaar .solaar-banner button {
  background-image: none;
  background-color: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 8px;
  box-shadow: none;
  color: #e8eaed;
  padding: 4px 12px;
}
.solaar .solaar-banner button:hover { background-color: rgba(255, 255, 255, 0.16); }
.solaar .solaar-banner button:focus { border-color: @theme_selected_bg_color; }
.solaar .solaar-banner button:checked { background-color: alpha(@theme_selected_bg_color, 0.5); }
.solaar .solaar-banner button:disabled { background-color: rgba(255, 255, 255, 0.03); }

.solaar .solaar-card {
  background-color: alpha(@theme_fg_color, 0.045);
  border: 1px solid alpha(@theme_fg_color, 0.12);
  border-radius: 12px;
}
.solaar .solaar-card .solaar-card-header {
  background-image: none;
  background-color: transparent;
  border: 1px solid transparent;
  border-radius: 11px;
  box-shadow: none;
  padding: 9px 12px;
}
.solaar .solaar-card .solaar-card-header:hover { background-color: alpha(@theme_fg_color, 0.05); }
.solaar .solaar-card .solaar-card-header:focus { border-color: alpha(@theme_selected_bg_color, 0.7); }
.solaar .solaar-card .solaar-tree { background-color: transparent; }
.solaar .solaar-card .solaar-tree:selected { background-color: @theme_selected_bg_color; }

.solaar .solaar-settings > scrollbar { margin-left: 8px; }
.solaar .solaar-row {
  border-top: 1px solid alpha(@theme_fg_color, 0.08);
  min-height: 34px;
  padding: 6px 8px 6px 16px;
}
"""

_installed = False


def install() -> None:
    """Make the styles available to every window. Safe to call more than once."""
    global _installed
    screen = Gdk.Screen.get_default()
    if _installed or screen is None:
        return
    provider = Gtk.CssProvider()
    try:
        provider.load_from_data(_CSS.encode())
    except GLib.Error as e:  # plain, but it works
        logger.warning("could not load the styles: %s", e)
        return
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _installed = True


def add(widget: Gtk.Widget, *names: str) -> Gtk.Widget:
    """Give `widget` these styles, and return it."""
    for name in names:
        widget.get_style_context().add_class(name)
    return widget


def set_if(widget: Gtk.Widget, name: str, wanted: bool) -> None:
    context = widget.get_style_context()
    context.add_class(name) if wanted else context.remove_class(name)
