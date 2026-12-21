# <img src="docs/img/solaar.svg" width="48" alt=""/> Solaar (personal fork)

[![License: GPL v2+](https://img.shields.io/badge/License-GPL%20v2+-blue.svg)](LICENSE.txt)

Solaar is a Linux manager for Logitech keyboards, mice and other devices, whether they connect through a
Unifying, Bolt, Lightspeed or Nano receiver, a USB cable or Bluetooth. It pairs devices, changes their settings,
and runs rules when you press their special keys and buttons.

This is a personal fork of [pwr-Solaar/Solaar](https://github.com/pwr-Solaar/Solaar). It adds button mapping,
per-key lighting and on-screen DPI for Logitech gaming devices, and a redesigned interface. It is built around a
**G502 X PLUS** mouse and a **G915 X LIGHTSPEED TKL** keyboard. Other devices get the same features where they
support them, but have had less testing.

<p align="center">
<img src="docs/screenshots/fork/main-window-mouse.png" width="49%" alt="Main window showing a G502 X PLUS mouse and its settings"/>
<img src="docs/screenshots/fork/main-window-keyboard.png" width="49%" alt="Main window showing a G915 X LIGHTSPEED TKL keyboard in its current colors"/>
</p>

**Contents:** [What this fork adds](#what-this-fork-adds) · [Install](#install) ·
[Button mapping](#button-mapping) · [MX Keys mapping](#mx-keys-mapping) · [On-screen DPI](#on-screen-dpi) · [Lighting](#lighting) ·
[Main window](#main-window) · [Fixes](#fixes) · [Development](#development) ·
[Documentation](#documentation)

## What this fork adds

| Feature | What it does |
|---|---|
| [Button mapping](#button-mapping) | Choose what each mouse button does on a picture of the mouse, including keys and shortcuts |
| [MX Keys mapping](#mx-keys-mapping) | Click a highlighted key on the keyboard to assign a shortcut or media control |
| [On-screen DPI](#on-screen-dpi) | Shows the new DPI on screen when you change it with the mouse |
| [Per-key lighting editor](#per-key-lighting-editor) | Paint colors on a picture of the keyboard, and save them as themes |
| [Idle lighting](#idle-lighting-and-led-control) | Dim the lights or turn them off when the device isn't in use |
| [Main window](#main-window) | Device pictures, battery levels and settings grouped into cards |

## Install

Packages from Linux distributions, PyPI and the Solaar PPA contain the original Solaar, without these features.
To get this fork, install it from source. On Debian or Ubuntu, with `git`, `make` and `pipx` installed:

```sh
git clone https://github.com/jasontrainor/Solaar.git
cd Solaar
make install_apt      # system libraries
make install_udev     # lets Solaar reach your devices without root
make install_pipx     # Solaar itself
```

- On newer releases that no longer have `libgirepository1.0-dev`, use `make install_apt_python3.13` instead of
  `make install_apt`.
- On Fedora, use `make install_dnf`.
- Reconnect the receiver or device after installing the udev rule.

To try it without installing Solaar itself, run `bin/solaar` from the checkout. The system libraries and udev rule
are still needed. The [installation guide](docs/installation.md) has the full requirements.

## Button mapping

<p align="center">
<img src="docs/screenshots/fork/button-mapping.png" width="75%" alt="Button mapping window, with a line from each mouse button to its action"/>
</p>

*Map buttons…* on the mouse's page opens a picture of the mouse, with a line from each button to a box where you
choose what it does. You can also click a button on the picture.

- **Actions** include other mouse buttons, DPI up, down and cycle, DPI Shift (while held), sideways scrolling and
  media keys.
- **Keys and shortcuts**: choose *Key or shortcut…* and press a key or a combination such as Ctrl+Shift+T. If the
  desktop reacts to it instead (Alt+Tab, Super), pick it from the list. The key is held for as long as the button is.
  Key names are those of a US layout.
- Changes apply straight away. A solid dot marks a changed button, and *Reset all to default* undoes them all.
- One button always has to stay as Left Click.

The G502 X family has its own picture, labelled with the G numbers on the mouse. Other mice get a general picture,
and buttons whose place isn't known are listed without a line.

### Two ways to map

The *Onboard Profiles* setting decides which one is active. The other is greyed out.

| | Button Mapping (`host-buttons`) | Onboard Button Mapping (`onboard-buttons`) |
|---|---|---|
| Onboard Profiles | Disabled | Set to a profile |
| Where it is kept | Solaar's settings, applied each time the mouse connects | The active profile, in the mouse |
| Without Solaar running | Only buttons mapped to other mouse buttons work, until the mouse loses power | Everything works |
| Also offers | | Profile switching, G-Shift |

- With Button Mapping, DPI, report rate and lighting come from Solaar too, so nothing in a profile can override them.
- **Default** does what the button does in an onboard profile. On the G502 X PLUS, the DPI buttons step through the
  DPI levels of the profile Solaar last used, the sniper button holds its shift DPI, and tilting the wheel scrolls
  sideways.
- A DPI set with the DPI buttons is saved. DPI Shift is temporary.
- Onboard Button Mapping keeps mappings made elsewhere, such as key combinations from G HUB.
- Button Mapping needs access to `/dev/uinput` to send keys. The udev rule above gives it that.

<details>
<summary>From the command line</summary>

```sh
# Without onboard profiles
solaar config "G502 X PLUS" onboard_profiles Disabled
solaar config "G502 X PLUS" host-buttons 4 Forward
solaar config "G502 X PLUS" host-buttons 4 Ctrl+Shift+T

# In the active onboard profile
solaar config "G502 X PLUS" onboard-buttons 4 Back
```

</details>

## MX Keys mapping

Select the original full-size **MX Keys** (Bluetooth B35B or Unifying 408A). Click its picture or open
*Buttons and Keys → Map keys…*. The map uses the desktop's primary keyboard layout for the printable keys.

<p align="center">
<img src="docs/screenshots/fork/key-mapping.png" width="90%" alt="MX Keys with Italian legends and F4 linked to Discord’s Toggle Deafen action in GNOME"/>
</p>

- Click a highlighted key and choose an action, or double-click it to record a shortcut. Hover to see the current action.
  An orange dot marks a changed key. Changes apply immediately.
- On GNOME, *Assigned action* also lists compatible global shortcuts registered by apps. For example, select **F4**
  and choose **Discord · Toggle Deafen**. Solaar follows the first supported shortcut for that action as GNOME's
  settings or primary keymap change. If the shortcut is removed or unsupported, the link stays saved and the key
  remains inactive until a usable shortcut returns. Keep the target app running.
- The keyboard exposes 22 controls, including the special actions on F1–F12, volume up, Easy-Switch, the four
  keys above the number pad and the left and right arrows. If F1–F12 are primary, hold Fn to use the special actions.
  Assigning an Easy-Switch key replaces its computer-switching action on this host.
- *Restore default* returns the selected key to its usual function. *Reset mappings…* restores all shortcuts and
  disabled keys while keeping keys set to *Divert to rules*. Use that option to handle a key in the Rule Editor.
- Direct assignments appear in *Key Mapping* and are saved under `divert-keys` in `config.yaml`. They do not create
  entries in *Custom Rules*. *Key or shortcut…* saves a fixed combination of physical keys. On an Italian layout,
  `backslash` is the key to the left of 1, while `ù` is next to Enter.
- Solaar saves assignments per device. Keep it running to use them. Shortcuts and media controls require write access
  to `/dev/uinput`.

## On-screen DPI

<p align="center">
<img src="docs/screenshots/fork/dpi-overlay.png" width="300" alt="On-screen DPI cards: 1600 DPI with a dot for each level, and DPI Shift at 400"/>
</p>

When the DPI buttons change the DPI, the new value pops up on screen, with a dot for each DPI level. Holding DPI Shift
(the sniper button) shows its DPI until you let go, then the DPI it goes back to. With an onboard profile, the mouse
may not report DPI Shift. Solaar needs to be running.

The settings are on the mouse's page, under *Pointer and Scrolling*. Changing one shows a preview.

| Setting | Choices |
|---|---|
| On-screen DPI (`dpi-osd`) | Off, DPI changes, **DPI changes and DPI Shift** |
| On-screen style (`dpi-osd-style`) | **Solaar overlay**, Desktop OSD (KDE Plasma's own popup), Notification |
| On-screen position (`dpi-osd-position`) | Any corner or edge, or the center (**Bottom**) |
| On-screen time (`dpi-osd-duration`) | 0.5 to 5 seconds (**1.5**) |
| On-screen size (`dpi-osd-size`) | Small, **Medium**, Large |

Defaults are in bold. Position, time and size only apply to the Solaar overlay. It appears on the primary screen, stays
above other windows and lets clicks through. Under Wayland it needs XWayland.

<details>
<summary>From the command line</summary>

```sh
solaar config "G502 X PLUS" dpi-osd-position "Top Right"
solaar config "G502 X PLUS" dpi-osd-style "Desktop OSD"
```

</details>

## Lighting

### Per-key lighting editor

<p align="center">
<img src="docs/screenshots/fork/lighting-editor.png" width="85%" alt="Per-key lighting editor showing a G915 X LIGHTSPEED TKL with colored keys"/>
</p>

*Open editor…* next to *Per-key Lighting* opens a picture of the keyboard, with keys in their real sizes and places
(ANSI and ISO) and lit in their colors.

- Paint with the Brush, Rect, Fill and gradient tools, with undo and redo.
- Keys with no color of their own have a striped edge.
- The G915 X TKL includes its top bar: logo, brightness button, media keys and volume roller.

### Color themes

The editor's *Themes* menu saves the colors as a named theme, and applies, imports, exports and deletes themes. They are
JSON files in `~/.config/solaar/themes/`, and can also be managed from the command line:

```sh
solaar theme list
solaar theme save <device> <name>
solaar theme apply <device> <name>
solaar theme delete <name>
solaar theme import <file>
solaar theme export <name> <file>
```

Rules can switch themes too, for example when you press a key. Pick *Apply theme* under Action in the Rule Editor, or
add it to `~/.config/solaar/rules.yaml`:

```yaml
- Rule:
  - Key: [Play/Pause, pressed]
  - ApplyTheme: [G915 X LS TKL, Windows]   # or `ApplyTheme: Windows` for the device that triggered the rule
```

### Idle lighting and LED Control

- *When not in use* offers Always on, Dim when idle, Dim then off, and Off when idle. It sets *Idle after*, *When idle*
  and *Lights off after* together, and each can still be changed on its own.
- LED Control no longer turns off the onboard profile and its button mapping. While a profile is active, the device may
  show the profile's lighting instead of Solaar's.

## Main window

- Each device has a banner with its picture, battery and connection. Mice and keyboards are shown in their current colors
  where Solaar controls them. Click the picture to map the buttons or keys, or change the colors.
- The device list shows each device's picture and battery level, and whether it is offline.
- Settings are grouped into cards that fold away, and Solaar remembers which are folded for each device.
- Settings can be changed straight away. The menu at the end of each row can lock a setting, or have Solaar ignore it.
- The Rule Editor and pairing window match, and everything follows the desktop's light or dark theme.

## Fixes

- Reading a per-key color with `solaar config <device> per-key-lighting <KEY>` no longer wipes every saved color.
  Settings already damaged this way no longer break the editor or LED Control.
- Per-key zone 69 is now named PAUSE (Pause/Break) and zone 155 PLAY/PAUSE (the media key). They were PASTE and PAUSE.

> [!NOTE]
> **Coming from the original Solaar?** Rules and commands that use the old PASTE and PAUSE key names, or the *Disabled*
> choice of the idle timeouts (now *Never*), need updating.

## Development

```sh
make dev_venv    # a local .venv that reuses the system GTK bindings, with the test and lint tools
make dev_test    # pytest
make dev_lint    # ruff
```

To have a pipx-installed Solaar run straight from the checkout, make it editable, then restart Solaar after changing
the code:

```sh
~/.local/share/pipx/venvs/solaar/bin/python -m pip install --no-deps --editable .
```

## Documentation

These guides come from the original project. They cover everything this fork hasn't changed, so their screenshots show
the original interface.

- [Usage](docs/usage.md)
- [Device capabilities](docs/capabilities.md) and [supported devices](docs/devices.md)
- [Rules](docs/rules.md)
- [Installation](docs/installation.md) and [uninstallation](docs/uninstallation.md)
- [Known issues](docs/issues.md)

## Credits and license

Solaar is the work of [its authors and contributors](https://github.com/pwr-Solaar/Solaar/graphs/contributors), and this fork builds on it. If you don't need the
features above, use the [original project](https://github.com/pwr-Solaar/Solaar), which has packages for many
distributions. Please don't report problems with this fork there.

Solaar is free software under the [GNU General Public License, version 2 or later](LICENSE.txt).
