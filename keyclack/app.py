"""KeyClack: mechanical keyboard sounds for any keyboard.

Everything is manual: nothing starts with Windows and nothing switches
itself on or off. Opening the app switches sounds ON; you switch them
OFF/ON with the big switch, the tray icon or (if enabled) Ctrl+Alt+K.
While OFF the keyboard hook is removed and the audio device is closed.
"""
from __future__ import annotations

import ctypes
import json
import os
import queue
import random
import sys
import tkinter as tk
from tkinter import messagebox

from . import keys, sounds
from .audio import Mixer
from .overlay import GlowBar, MiniMeter
from .winkeys import HOTKEY_TEXT, KeyListener

APP_NAME = "KeyClack"
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS_DIR = os.path.join(APP_DIR, "packs")
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", APP_DIR), APP_NAME)
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")

ACCENTS = {name: info[2] for name, info in sounds.BUILTIN_PACKS.items()}
CUSTOM_ACCENT = "#ffc93c"
BG, PANEL, PANEL_HI, TEXT, MUTED, OFF_GRAY = "#0d0f14", "#161a22", "#1f2430", "#f1f3f7", "#8a93a6", "#3a4150"
WARN = "#ffb347"

DEFAULTS = {"pack": "Cherry MX Blue", "volume": 70, "hotkey": True, "glow": False, "mini_meter": False,
            "headphones_only": True, "keep_level": True, "level_ref_db": {}}
MAX_BOOST_DB = 12.0          # how far KeyClack can make up for a lowered Windows volume


# ---------------------------------------------------------------- settings
def load_settings():
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        s.update({k: data[k] for k in DEFAULTS if k in data})
    except (OSError, ValueError):
        pass
    refs = s.get("level_ref_db")
    s["level_ref_db"] = {k: float(v) for k, v in refs.items()} if isinstance(refs, dict) else {}
    return s


def save_settings(s):
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        pass


# ---------------------------------------------------------------- engine
class Engine:
    """Turns key events into sounds. on_key runs on the listener thread."""

    def __init__(self, events: queue.SimpleQueue):
        self.mixer = Mixer()
        self.events = events
        self.repeat = keys.RepeatFilter()
        self.sounds = None
        self.rate = None
        self.pack = None
        self.allowed = True        # False = stay silent (headphones-only while on speakers)
        self._cache = {}

    def load_pack(self, name, rate):
        key = (name, rate)
        if key not in self._cache:
            if name in sounds.BUILTIN_PACKS:
                self._cache[key] = sounds.build_builtin(name, rate)
            else:
                self._cache[key] = sounds.load_pack_folder(os.path.join(PACKS_DIR, name), rate)
        self.sounds, self.rate, self.pack = self._cache[key], rate, name

    def trigger(self, vk, down, gain_scale=1.0):
        snd = self.sounds
        if snd is None or not self.allowed:
            return
        x = keys.key_x(vk)
        own = snd["by_vk"].get(vk)                # this exact key's own recording
        clip = own[0 if down else 1] if own else None
        if clip is None and not (own and not down):
            clip = random.choice(snd[(keys.key_class(vk), "press" if down else "release")])
        if clip is None:                           # key recorded without a release sound
            return
        gain = random.uniform(0.92, 1.0) * gain_scale
        self.mixer.play(clip, gain=gain, pan=(x - 0.5) * 0.6)

    def on_key(self, vk, down):
        if down:
            if not self.repeat.press(vk):
                return
            self.trigger(vk, True)
            self.events.put(("key", keys.key_x(vk), keys.is_typing_key(vk)))
        else:
            self.repeat.release(vk)
            self.trigger(vk, False)


# ---------------------------------------------------------------- tray
def make_icon_image(on, accent):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = accent if on else OFF_GRAY
    d.rounded_rectangle((4, 8, 60, 60), 12, fill=_shade(base, 0.55))
    d.rounded_rectangle((10, 4, 54, 46), 10, fill=base)
    from PIL import ImageFont
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/seguibl.ttf", 28)
    except OSError:
        font = ImageFont.load_default()
    d.text((32, 25), "K", fill="white", font=font, anchor="mm")
    return img


def _shade(hex_color, f):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


# ---------------------------------------------------------------- UI
class App:
    def __init__(self):
        self.settings = load_settings()
        self.events = queue.SimpleQueue()     # key events from the listener thread
        self.commands = queue.SimpleQueue()   # actions from tray / hotkey threads
        self.engine = Engine(self.events)
        self.engine.mixer.set_volume(self.settings["volume"])
        self.meter = keys.SpeedMeter()
        self.on = False
        self.tray = None
        self.tray_notified = False
        self._preview_token = 0
        self.device = None                    # current Windows playback device
        self.device_error = None
        try:
            from .audiodev import DeviceWatcher
            self.watcher = DeviceWatcher()
        except Exception as e:                # detection unavailable
            self.watcher = None
            self.device_error = str(e)

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self._set_window_icon()

        self.glow = GlowBar(self.root)
        self.mini = MiniMeter(self.root, self.accent())
        self.listener = KeyListener(
            on_key=self.engine.on_key,
            on_hotkey=lambda: self.commands.put(("toggle",)),
            on_hotkey_result=lambda ok: self.commands.put(("hotkey_result", ok)))

        self.build_ui()
        self.center_window()
        self.load_current_pack()
        self.start_tray()
        if self.settings["hotkey"]:
            self.listener.set_hotkey(True)
        self.check_device(first=True)
        self.set_on(True)                     # opening the app = sounds ON
        self.root.after(15, self.poll)
        self.root.after(250, self.tick_meter)
        self.root.after(1000, self.device_loop)
        self.level_text = ""
        self.root.after(150, self.level_loop)

    # ---------------------------------------------------------- helpers
    def accent(self):
        return ACCENTS.get(self.settings["pack"], CUSTOM_ACCENT)

    def _px(self, n):
        """Scale a 96-DPI pixel size to the screen's DPI."""
        return int(n * self.root.winfo_fpixels("1i") / 96)

    def center_window(self):
        from .overlay import work_area
        self.root.update_idletasks()
        left, top, right, bottom = work_area()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x = left + (right - left - w) // 2
        y = max(top, top + (bottom - top - h) // 2 - 20)
        self.root.geometry(f"+{x}+{y}")

    def all_packs(self):
        return list(sounds.BUILTIN_PACKS) + sounds.list_custom_packs(PACKS_DIR)

    def _set_window_icon(self):
        try:
            from PIL import ImageTk
            self._icon_img = ImageTk.PhotoImage(make_icon_image(True, self.accent()))
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def load_current_pack(self):
        name = self.settings["pack"]
        default = DEFAULTS["pack"]
        if name not in self.all_packs():
            name = self.settings["pack"] = default
        rate = self.engine.mixer.samplerate if self.engine.mixer.stream else Mixer.device_samplerate()
        try:
            self.engine.load_pack(name, rate)
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Could not load pack '{name}':\n{e}\n\nSwitching to {default}.")
            self.settings["pack"] = default
            self.engine.load_pack(default, rate)

    # ---------------------------------------------------------- layout
    def build_ui(self):
        r = self.root
        pad = dict(padx=22)

        top = tk.Frame(r, bg=BG)
        top.pack(fill="x", pady=(12, 0), **pad)
        tk.Label(top, text=APP_NAME.upper(), fg=TEXT, bg=BG, font=("Segoe UI Black", 22)).pack(anchor="w")
        self.subtitle = tk.Label(top, text="Mechanical keyboard sounds for any keyboard",
                                 fg=MUTED, bg=BG, font=("Segoe UI", 10))
        self.subtitle.pack(anchor="w")

        # big ON/OFF switch
        sw = tk.Frame(r, bg=PANEL)
        sw.pack(fill="x", pady=(10, 6), **pad)
        self.switch = tk.Canvas(sw, width=150, height=66, bg=PANEL, highlightthickness=0, cursor="hand2")
        self.switch.pack(side="left", padx=16, pady=10)
        self.switch.bind("<Button-1>", lambda e: self.set_on(not self.on))
        st = tk.Frame(sw, bg=PANEL)
        st.pack(side="left", fill="both", expand=True)
        self.state_label = tk.Label(st, text="", fg=TEXT, bg=PANEL, font=("Segoe UI Black", 20))
        self.state_label.pack(anchor="w", pady=(8, 0))
        self.state_hint = tk.Label(st, text="", fg=MUTED, bg=PANEL, font=("Segoe UI", 9), justify="left")
        self.state_hint.pack(anchor="w")

        # switch packs
        tk.Label(r, text="SWITCH TYPE", fg=MUTED, bg=BG, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(4, 2), **pad)
        self.pack_frame = tk.Frame(r, bg=BG)
        self.pack_frame.pack(fill="x", **pad)
        self.build_pack_cards()

        # volume
        vf = tk.Frame(r, bg=BG)
        vf.pack(fill="x", pady=(10, 0), **pad)
        tk.Label(vf, text="KEY SOUND LOUDNESS", fg=MUTED, bg=BG, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.vol_label = tk.Label(vf, text="", fg=TEXT, bg=BG, font=("Segoe UI", 9, "bold"))
        self.vol_label.pack(side="right")
        self.volume = tk.Scale(r, from_=0, to=100, orient="horizontal", showvalue=False,
                               bg=self.accent(), activebackground=TEXT, troughcolor=PANEL_HI, highlightthickness=0, bd=0,
                               sliderrelief="flat", sliderlength=26, width=14,
                               command=self.on_volume)
        self.volume.set(self.settings["volume"])
        self.volume.pack(fill="x", **pad)

        # extras
        tk.Label(r, text="OPTIONS", fg=MUTED, bg=BG, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(10, 2), **pad)
        ex = tk.Frame(r, bg=BG)
        ex.pack(fill="x", **pad)
        self.var_phones = tk.BooleanVar(value=self.settings["headphones_only"])
        self._check(ex, "Only play through headphones / earbuds (silent on speakers)",
                    self.var_phones, self.on_phones_toggle)
        self.device_label = tk.Label(ex, text="", fg=MUTED, bg=BG, font=("Segoe UI", 8), anchor="w")
        self.device_label.pack(fill="x", padx=(24, 0), pady=(0, 2))
        self.var_keep = tk.BooleanVar(value=self.settings["keep_level"])
        self._check(ex, "Keep key sound level when Windows volume changes", self.var_keep, self.on_keep_toggle)
        self.level_label = tk.Label(ex, text="", fg=MUTED, bg=BG, font=("Segoe UI", 8), anchor="w")
        self.level_label.pack(fill="x", padx=(24, 0), pady=(0, 2))
        self.var_hotkey = tk.BooleanVar(value=self.settings["hotkey"])
        self.var_glow = tk.BooleanVar(value=self.settings["glow"])
        self.var_mini = tk.BooleanVar(value=self.settings["mini_meter"])
        self.hotkey_cb = self._check(ex, f"Hotkey {HOTKEY_TEXT} switches sounds ON/OFF", self.var_hotkey, self.on_hotkey_toggle)
        self._check(ex, "RGB glow bar at the bottom of the screen", self.var_glow, self.on_glow_toggle)
        self._check(ex, "Mini WPM meter (drag it anywhere)", self.var_mini, self.on_mini_toggle)

        # speed meter
        sp = tk.Frame(r, bg=PANEL)
        sp.pack(fill="x", pady=(10, 0), **pad)
        self.wpm_label = tk.Label(sp, text="0", fg=TEXT, bg=PANEL, font=("Segoe UI Black", 24), width=3, anchor="e")
        self.wpm_label.pack(side="left", padx=(14, 4), pady=2)
        wcol = tk.Frame(sp, bg=PANEL)
        wcol.pack(side="left")
        self.wpm_unit = tk.Label(wcol, text="WPM", fg=self.accent(), bg=PANEL, font=("Segoe UI", 11, "bold"))
        self.wpm_unit.pack(anchor="w")
        self.peak_label = tk.Label(wcol, text="peak 0", fg=MUTED, bg=PANEL, font=("Segoe UI", 9))
        self.peak_label.pack(anchor="w")
        tk.Label(sp, text="live typing speed", fg=MUTED, bg=PANEL, font=("Segoe UI", 9)).pack(side="right", padx=14)

        # footer
        ft = tk.Frame(r, bg=BG)
        ft.pack(fill="x", pady=(10, 12), **pad)
        tk.Label(ft, text="Keys are never recorded or saved. Works offline.", fg=MUTED, bg=BG,
                 font=("Segoe UI", 8)).pack(anchor="w")
        tk.Label(ft, text="Real switch recordings by Mechvibes (mechvibes.com), CC BY 4.0", fg=MUTED, bg=BG,
                 font=("Segoe UI", 8)).pack(anchor="w")
        self.audio_label = tk.Label(ft, text="", fg=MUTED, bg=BG, font=("Segoe UI", 8))
        self.audio_label.pack(anchor="w")
        btns = tk.Frame(ft, bg=BG)
        btns.pack(fill="x", pady=(8, 0))
        self._button(btns, "Quit", self.quit).pack(side="right")
        self._button(btns, "Hide to tray", self.hide_to_tray).pack(side="right", padx=8)
        self._button(btns, "Open packs folder", self.open_packs_folder).pack(side="left")

    def _check(self, parent, text, var, command):
        cb = tk.Checkbutton(parent, text=text, variable=var, command=command, fg=TEXT, bg=BG,
                            selectcolor=PANEL_HI, activebackground=BG, activeforeground=TEXT,
                            font=("Segoe UI", 10), anchor="w", bd=0, highlightthickness=0)
        cb.pack(fill="x", anchor="w")
        return cb

    def _button(self, parent, text, command):
        return tk.Button(parent, text=text, command=command, fg=TEXT, bg=PANEL_HI, activebackground=OFF_GRAY,
                         activeforeground=TEXT, relief="flat", font=("Segoe UI", 9, "bold"), padx=12, pady=4,
                         cursor="hand2", bd=0)

    def build_pack_cards(self):
        for w in self.pack_frame.winfo_children():
            w.destroy()
        self.cards = {}
        for i, name in enumerate(self.all_packs()):
            info = sounds.BUILTIN_PACKS.get(name)
            desc = info[1] if info else "Your own pack (packs folder)."
            card = tk.Frame(self.pack_frame, bg=PANEL, cursor="hand2", highlightthickness=2,
                            highlightbackground=PANEL)
            card.grid(row=i // 2, column=i % 2, padx=(0, 8) if i % 2 == 0 else 0, pady=4, sticky="nsew")
            head = tk.Frame(card, bg=PANEL)
            head.pack(fill="x", padx=8, pady=(5, 0))
            dot = tk.Label(head, text="●", fg=ACCENTS.get(name, CUSTOM_ACCENT), bg=PANEL, font=("Segoe UI", 11))
            dot.pack(side="left")
            title = tk.Label(head, text=name, fg=TEXT, bg=PANEL, font=("Segoe UI", 11, "bold"))
            title.pack(side="left", padx=(4, 0))
            sub = tk.Label(card, text=desc, fg=MUTED, bg=PANEL, font=("Segoe UI", 8), wraplength=self._px(185),
                           justify="left", anchor="w")
            sub.pack(fill="x", padx=10, pady=(0, 6))
            for w in (card, head, dot, title, sub):
                w.bind("<Button-1>", lambda e, n=name: self.select_pack(n))
            self.cards[name] = card
        self.pack_frame.columnconfigure(0, weight=1, uniform="card")
        self.pack_frame.columnconfigure(1, weight=1, uniform="card")
        self.refresh_cards()

    def refresh_cards(self):
        for name, card in self.cards.items():
            sel = name == self.settings["pack"]
            card.configure(highlightbackground=ACCENTS.get(name, CUSTOM_ACCENT) if sel else PANEL,
                           highlightcolor=ACCENTS.get(name, CUSTOM_ACCENT) if sel else PANEL)

    def draw_switch(self):
        c = self.switch
        c.delete("all")
        color = self.accent() if self.on else OFF_GRAY
        w, h, r = 150, 66, 33
        c.create_oval(0, 0, h, h, fill=color, outline="")
        c.create_oval(w - h, 0, w, h, fill=color, outline="")
        c.create_rectangle(r, 0, w - r, h, fill=color, outline="")
        knob_x = w - h + 6 if self.on else 6
        c.create_oval(knob_x, 6, knob_x + h - 12, h - 6, fill="white", outline="")
        c.create_text(42 if self.on else 108, h // 2, text="ON" if self.on else "OFF",
                      fill="white", font=("Segoe UI Black", 13))

    def refresh_state(self):
        self.draw_switch()
        hk = f"\nor press {HOTKEY_TEXT}" if self.settings["hotkey"] else ""
        if not self.on:
            self.state_label.configure(text="Sounds off", fg=TEXT)
            self.state_hint.configure(text=f"Not listening to the keyboard.\nClick the switch{hk}.")
        elif not self.engine.allowed:
            self.state_label.configure(text="Waiting for headphones", fg=WARN)
            self.state_hint.configure(text="Speakers stay silent. Connect your\nheadphones or earbuds to hear it.")
        else:
            self.state_label.configure(text=self.settings["pack"], fg=self.accent())
            self.state_hint.configure(text=f"Type anywhere to hear it.\nClick the switch{hk}.")
        self.device_label.configure(text=self.device_text(),
                                    fg=WARN if self.settings["headphones_only"] and not self.engine.allowed else MUTED)
        self.audio_label.configure(text=f"Audio: {self.engine.mixer.info}")
        self.vol_label.configure(text=f"{self.settings['volume']}%")
        self.wpm_unit.configure(fg=self.accent())
        self.volume.configure(bg=self.accent())
        self.mini.accent = self.accent()
        self.refresh_cards()
        self.update_tray()

    # ---------------------------------------------------------- output device
    def device_text(self):
        d = self.device
        if d is None:
            if self.watcher is None:
                return "Can't detect the audio device on this PC."
            return "No playback device found."
        icon = "🎧" if d.is_private else "🔊"
        if self.settings["headphones_only"]:
            verdict = "sounds play" if d.is_private else "muted, not headphones"
        else:
            verdict = "sounds play"
        return f"{icon} {d.name} · {d.kind} · {verdict}"

    def update_gate(self):
        if not self.settings["headphones_only"]:
            allowed = True
        else:
            allowed = self.device is not None and self.device.is_private
        if allowed != self.engine.allowed:
            self.engine.allowed = allowed
            if not allowed:
                self.engine.mixer.clear()     # cut anything still ringing
            return True
        return False

    def check_device(self, first=False):
        dev = None
        if self.watcher:
            try:
                dev = self.watcher.current()
            except Exception:
                dev = None
        old_id = self.device.id if self.device else None
        new_id = dev.id if dev else None
        self.device = dev
        changed = old_id != new_id
        gate_changed = self.update_gate()
        mixer = self.engine.mixer
        if not first and (changed and mixer.stream is not None or self.on and mixer.stream is None):
            # Windows switched output (e.g. earbuds connected): follow it.
            try:
                mixer.restart()
                if self.engine.rate != mixer.samplerate:
                    self.load_current_pack()
            except Exception:
                mixer.info = "no audio output, retrying..."
            changed = True
        if first or changed or gate_changed:
            self.refresh_state()

    def device_loop(self):
        self.check_device()
        self.root.after(1000, self.device_loop)

    # ---------------------------------------------------------- keep key level
    def lock_level(self):
        """Remember the Windows volume right now as the reference for the
        current device: the loudness you hear now is the one that's kept."""
        info = self.device.windows_volume() if self.device else None
        if info is not None:
            self.settings["level_ref_db"][self.device.id] = round(info[0], 2)
            save_settings(self.settings)

    def level_loop(self):
        boost, text, warn = 1.0, "", False
        d = self.device
        info = d.windows_volume() if d else None
        if info is not None:
            db, pct, muted = info
            if muted:
                text, warn = f"Windows volume is muted, so nothing can play", True
            elif self.settings["keep_level"]:
                refs = self.settings["level_ref_db"]
                if d.id not in refs:
                    self.lock_level()
                need = refs.get(d.id, db) - db                     # dB to make up (+) or remove (-)
                applied = min(need, MAX_BOOST_DB)
                boost = 10 ** (applied / 20)
                if need > MAX_BOOST_DB + 0.5:
                    text, warn = f"Windows volume {pct}%: too low to fully make up, clicks a bit quieter", True
                elif abs(applied) < 0.5:
                    text = f"Windows volume {pct}%: key level locked here"
                else:
                    text = f"Windows volume {pct}%: key level kept ({applied:+.0f} dB)"
            else:
                text = f"Windows volume {pct}%: key sounds follow it"
        self.engine.mixer.boost = boost
        if text != self.level_text:
            self.level_text = text
            self.level_label.configure(text=text, fg=WARN if warn else MUTED)
        self.root.after(150, self.level_loop)

    def on_keep_toggle(self):
        self.settings["keep_level"] = self.var_keep.get()
        if self.settings["keep_level"]:
            self.lock_level()
        save_settings(self.settings)

    def on_phones_toggle(self):
        self.settings["headphones_only"] = self.var_phones.get()
        save_settings(self.settings)
        self.update_gate()
        self.refresh_state()

    # ---------------------------------------------------------- actions
    def set_on(self, on):
        if on == self.on:
            self.refresh_state()
            return
        self._preview_token += 1                    # cancel any preview shutdown
        if on:
            try:
                self.engine.mixer.start()
            except Exception as e:
                messagebox.showerror(APP_NAME, str(e))
                self.refresh_state()
                return
            if self.engine.rate != self.engine.mixer.samplerate:
                self.load_current_pack()
            self.engine.repeat.reset()
            self.listener.set_listening(True)
            if self.settings["glow"]:
                self.glow.show()
            if self.settings["mini_meter"]:
                self.mini.show()
        else:
            self.listener.set_listening(False)
            self.engine.mixer.stop()
            self.engine.repeat.reset()
            self.meter.reset()
            self.glow.hide()
            self.mini.hide()
        self.on = on
        self.refresh_state()

    def select_pack(self, name):
        self.settings["pack"] = name
        save_settings(self.settings)
        self.load_current_pack()
        self.refresh_state()
        self._set_window_icon()
        self.preview()

    def preview(self):
        """Play a short typing demo of the selected pack."""
        mixer = self.engine.mixer
        if not mixer.stream:
            try:
                mixer.start()
            except Exception:
                return
            if self.engine.rate != mixer.samplerate:
                self.load_current_pack()
            self._preview_token += 1
            token = self._preview_token
            self.root.after(2200, lambda: self._end_preview(token))
            self.refresh_state()
        demo = [(0x48, 0), (0x45, 110), (0x4C, 200), (0x4C, 290), (0x4F, 390),
                (keys.VK_SPACE, 520), (0x47, 680), (0x47, 760), (keys.VK_RETURN, 950)]
        for vk, t in demo:
            self.root.after(t, lambda v=vk: self.engine.trigger(v, True))
            self.root.after(t + 70, lambda v=vk: self.engine.trigger(v, False))

    def _end_preview(self, token):
        if token == self._preview_token and not self.on:
            self.engine.mixer.stop()
            self.refresh_state()

    def on_volume(self, value):
        value = int(float(value))
        if value == self.settings["volume"] and self.engine.mixer.volume:
            return                                  # no real change (e.g. startup)
        self.settings["volume"] = value
        self.engine.mixer.set_volume(value)
        self.vol_label.configure(text=f"{value}%")
        if self.settings["keep_level"]:
            self.lock_level()                       # this loudness, at this Windows volume, is the one to keep
        save_settings(self.settings)

    def on_hotkey_toggle(self):
        self.settings["hotkey"] = self.var_hotkey.get()
        save_settings(self.settings)
        self.listener.set_hotkey(self.settings["hotkey"])
        self.refresh_state()

    def on_glow_toggle(self):
        self.settings["glow"] = self.var_glow.get()
        save_settings(self.settings)
        if self.settings["glow"] and self.on:
            self.glow.show()
        else:
            self.glow.hide()

    def on_mini_toggle(self):
        self.settings["mini_meter"] = self.var_mini.get()
        save_settings(self.settings)
        if self.settings["mini_meter"] and self.on:
            self.mini.show()
        else:
            self.mini.hide()

    def open_packs_folder(self):
        os.makedirs(PACKS_DIR, exist_ok=True)
        os.startfile(PACKS_DIR)
        self.build_pack_cards()

    # ---------------------------------------------------------- loops
    def poll(self):
        try:
            while True:
                ev = self.events.get_nowait()
                if ev[0] == "key" and self.on:
                    self.glow.pulse(ev[1])
                    if ev[2]:
                        self.meter.hit()
        except queue.Empty:
            pass
        try:
            while True:
                cmd = self.commands.get_nowait()
                self.handle_command(cmd)
        except queue.Empty:
            pass
        self.root.after(15, self.poll)

    def tick_meter(self):
        w = self.meter.wpm() if self.on else 0
        self.wpm_label.configure(text=str(w))
        self.peak_label.configure(text=f"peak {self.meter.peak}")
        self.mini.set(w)
        self.root.after(250, self.tick_meter)

    def handle_command(self, cmd):
        name = cmd[0]
        if name == "toggle":
            self.set_on(not self.on)
        elif name == "show":
            self.show_window()
        elif name == "pack":
            self.select_pack(cmd[1])
        elif name == "quit":
            self.quit()
        elif name == "hotkey_result" and not cmd[1]:
            self.var_hotkey.set(False)
            self.settings["hotkey"] = False
            save_settings(self.settings)
            self.refresh_state()
            messagebox.showwarning(APP_NAME, f"{HOTKEY_TEXT} is already used by another app, so the hotkey was turned off.")

    # ---------------------------------------------------------- tray
    def start_tray(self):
        try:
            import pystray
        except ImportError:
            return
        item = pystray.MenuItem

        def pack_items():
            return [item(n, (lambda n: lambda icon, it: self.commands.put(("pack", n)))(n),
                         checked=(lambda n: lambda it: self.settings["pack"] == n)(n), radio=True)
                    for n in self.all_packs()]

        menu = pystray.Menu(
            item("Open KeyClack", lambda icon, it: self.commands.put(("show",)), default=True),
            item("Sounds ON", lambda icon, it: self.commands.put(("toggle",)), checked=lambda it: self.on),
            item("Switch type", pystray.Menu(pack_items)),
            pystray.Menu.SEPARATOR,
            item("Quit", lambda icon, it: self.commands.put(("quit",))),
        )
        self.tray = pystray.Icon(APP_NAME, make_icon_image(True, self.accent()), APP_NAME, menu)
        self.tray.run_detached()

    def update_tray(self):
        if self.tray:
            try:
                self.tray.icon = make_icon_image(self.on, self.accent())
                state = "OFF" if not self.on else ("ON" if self.engine.allowed else "waiting for headphones")
                self.tray.title = f"{APP_NAME}: {state} ({self.settings['pack']})"
                self.tray.update_menu()
            except Exception:
                pass

    def hide_to_tray(self):
        if not self.tray:
            self.root.iconify()
            return
        self.root.withdraw()
        if not self.tray_notified:
            self.tray_notified = True
            try:
                self.tray.notify("Still running in the tray. Right-click the keycap icon for ON/OFF or Quit.", APP_NAME)
            except Exception:
                pass

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit(self):
        self.listener.set_listening(False)
        self.listener.set_hotkey(False)
        self.listener.stop()
        self.engine.mixer.stop()
        save_settings(self.settings)
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ---------------------------------------------------------------- entry
def _single_instance():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "Local\\KeyClackSingleInstance")
    if ctypes.get_last_error() == 183:          # ERROR_ALREADY_EXISTS
        return None
    return handle


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    mutex = _single_instance()
    if mutex is None:
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(APP_NAME, "KeyClack is already running. Look for the keycap icon in the tray.")
        return
    App().run()


if __name__ == "__main__":
    sys.exit(main())
