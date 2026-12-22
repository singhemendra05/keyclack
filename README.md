# KeyClack ⌨️

**Mechanical gaming-keyboard sounds for any laptop keyboard on Windows.**

Every key you press plays a **real recording of a real mechanical keyboard**, press and release, in about 20 ms through WASAPI low-latency audio. It's fully manual: **you** switch it on and off.

**[▶ Watch the demo (29 s, sound on)](https://raw.githubusercontent.com/singhemendra05/keyclack/media/media/KeyClack_reel.mp4)**

## Features

- **6 real switch packs**, studio recordings by [Mechvibes](https://mechvibes.com):
  | Pack | Sound |
  |---|---|
  | **Cherry MX Blue** (default) | The classic clicky gaming switch, ABS keycaps |
  | **MX Blue PBT** | Clicky, with thicker PBT keycaps for a fuller click |
  | **Cherry MX Red** | Smooth linear, the fast gaming switch |
  | **Cherry MX Brown** | Tactile bump, quieter |
  | **Cherry MX Black** | Heavy linear, deeper clack |
  | **Topre** | Deep, muted thock of a premium board |
- **Every key is its own recording**: 103 keys per pack, each with its own press **and** release sound. Space, Enter, Backspace and Shift sound like the real big keys.
- **Stereo position** follows where the key sits on the keyboard.
- **No machine-gun effect**: holding a key plays the sound once, not on every auto-repeat.
- **Headphones-only mode** (on by default): sounds play only through headphones, earbuds or a headset, wired or Bluetooth. On laptop speakers, TV or HDMI it stays silent, so people around you don't hear it. KeyClack reads the device type from Windows once a second and follows the device instantly when you connect or disconnect.
- **Big ON/OFF switch** in the app, an **ON/OFF item in the tray menu**, and an optional **Ctrl+Alt+K** hotkey.
- **Key sound loudness slider**, and a preview when you pick a switch type.
- **Keep key sound level** (on by default): changing the Windows volume doesn't change the key sounds. KeyClack reads the Windows volume of the current device every 150 ms and cancels out any change with its own gain, plus a soft limiter so boosted clicks never crackle. Windows applies its volume to every sound, so this is compensation, not a bypass: it can make up to 12 dB for a lowered Windows volume, and Windows mute still silences everything. The loudness you hear when you move the slider is the one that's kept, remembered per device.
- **RGB glow bar** (optional): a rainbow ripple along the bottom of the screen, starting where the pressed key sits. Clicks pass straight through it.
- **Live WPM meter** in the app, plus an optional draggable mini badge.
- **Custom packs**: drop any Mechvibes sound pack (a folder with `config.json`) or your own recorded `.wav` files into `packs/` (see `packs/README.txt`).

## Manual by design

- Nothing starts with Windows. Nothing switches on or off by itself.
- Opening the app switches sounds **ON**. Switch them **OFF** with the switch, the tray icon or Ctrl+Alt+K.
- Closing the window hides it to the tray. **Quit** closes it completely.

## Privacy

- KeyClack **never records, logs or saves** what you type, and never goes online.
- It needs a keyboard hook to know *when* a key is pressed. The hook only looks at the key code to choose a sound (Space or a letter?) and where it sits (left or right), then lets the key through untouched.
- When sounds are **OFF**, the hook is **removed completely** and the audio device is closed.
- The Ctrl+Alt+K hotkey uses Windows `RegisterHotKey`, which tells the app about that one combination only.
- The speed meter keeps only timestamps from the last 8 seconds (no key codes), in memory.
- Keys sent by other programs (injected input) are ignored. Only real key presses make sounds.
- Settings (pack, volume, extras) are saved in `%APPDATA%\KeyClack\settings.json`.

## Good to know

- **Bluetooth adds delay.** Bluetooth audio usually lags 100–250 ms behind the computer, and no app can remove that. Wired headphones feel instant (about 20 ms). If your earbuds have a "game mode" or low-latency mode, turn it on.

## Install and run

1. Install [Python 3.10+](https://www.python.org/downloads/) (tick **Add to PATH**).
2. Double-click **`Start KeyClack.bat`**. The first run sets up a private Python environment in `%LOCALAPPDATA%\keyboard-sounds-venv` automatically.

Or from a terminal:

```bash
pip install -r requirements.txt
pythonw KeyClack.pyw
```

## Project layout

```
KeyClack.pyw          launcher (no console window)
Start KeyClack.bat    double-click to run
Setup.bat             creates the Python environment
keyclack/
  app.py              window, tray icon, settings, ON/OFF logic
  sounds.py           loads the real recordings (per key) + custom packs
  soundpacks/         the 6 bundled Mechvibes packs + their CC BY 4.0 license
  audio.py            low-latency WASAPI mixer (stereo, many sounds at once)
  audiodev.py         reads the current output device type (headphones or speakers)
  winkeys.py          keyboard hook (only while ON) + Ctrl+Alt+K hotkey
  keys.py             key classes, key positions, repeat filter, WPM meter
  overlay.py          RGB glow bar + mini WPM badge
packs/                your own sound packs
tests/                unit tests
```

## Tests

```bash
python -m unittest discover -s tests -v
```

## Tech

Python · NumPy (mixing) · soundfile (Ogg decoding) · sounddevice / PortAudio (WASAPI) · Windows MMDevice API via comtypes · Win32 low-level keyboard hook via ctypes · Tkinter · pystray

## Credits

**Keyboard sounds from Mechvibes (https://mechvibes.com)**, recorded by Hai Nguyen and licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The packs are included unmodified from [hainguyents13/mechvibes](https://github.com/hainguyents13/mechvibes) (`soundpacks/keyboard/`). KeyClack cuts each key's sound out of the recording at play time. See `keyclack/soundpacks/LICENSE-sounds.txt`.

Built with [Claude Code](https://claude.com/claude-code).
