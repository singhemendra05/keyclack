"""Sound packs: real recordings of real mechanical keyboards.

Built-in packs are Mechvibes recordings (keyclack/soundpacks/), licensed
CC BY 4.0: "Keyboard sounds from Mechvibes (https://mechvibes.com)".
Each key on the keyboard was recorded separately, press and release.

A loaded pack is a dict:
  "by_vk": {virtual_key: (press_clip, release_clip_or_None)}
  (key_class, event): [clips...]   fallback pools for keys the pack lacks
    key_class: "normal" | "space" | "enter" | "large";  event: "press" | "release"
Clips are mono float32 numpy arrays at the output sample rate.

Also loads your own packs from packs/:
  * Mechvibes packs (a folder with config.json + its audio file), v1 or v2
  * plain .wav packs (normal_press.wav, space_press.wav, ...; see packs/README.txt)
"""
from __future__ import annotations

import json
import os
import wave

import numpy as np

KEY_CLASSES = ("normal", "space", "enter", "large")
EVENTS = ("press", "release")
BUNDLED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "soundpacks")
CREDIT = "Keyboard sounds from Mechvibes (https://mechvibes.com), CC BY 4.0"

# name -> (folder, description, accent colour). Order = order in the app.
BUILTIN_PACKS = {
    "Cherry MX Blue": ("cherrymx-blue-abs", "Clicky gaming classic. Loud click.", "#3da5ff"),
    "MX Blue PBT": ("cherrymx-blue-pbt", "Clicky, thicker PBT caps. Fuller click.", "#6c7bff"),
    "Cherry MX Red": ("cherrymx-red-abs", "Smooth linear. Fast gaming switch.", "#ff4757"),
    "Cherry MX Brown": ("cherrymx-brown-abs", "Tactile bump. Quieter, office-friendly.", "#d08b4f"),
    "Cherry MX Black": ("cherrymx-black-abs", "Heavy linear. Deeper clack.", "#c3cad8"),
    "Topre": ("topre-purple-hybrid-pbt", "Deep, muted thock. Premium board.", "#a66bff"),
}

# KeyboardEvent.code (Mechvibes v2) -> Windows virtual-key code
CODE_TO_VK = {
    "Space": 0x20, "Enter": 0x0D, "Backspace": 0x08, "Tab": 0x09, "CapsLock": 0x14, "Escape": 0x1B,
    "ShiftLeft": 0xA0, "ShiftRight": 0xA1, "ControlLeft": 0xA2, "ControlRight": 0xA3,
    "AltLeft": 0xA4, "AltRight": 0xA5, "MetaLeft": 0x5B, "MetaRight": 0x5C, "ContextMenu": 0x5D,
    "Backquote": 0xC0, "Minus": 0xBD, "Equal": 0xBB, "BracketLeft": 0xDB, "BracketRight": 0xDD,
    "Backslash": 0xDC, "Semicolon": 0xBA, "Quote": 0xDE, "Comma": 0xBC, "Period": 0xBE, "Slash": 0xBF,
    "ArrowLeft": 0x25, "ArrowUp": 0x26, "ArrowRight": 0x27, "ArrowDown": 0x28,
    "Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22,
    "PrintScreen": 0x2C, "ScrollLock": 0x91, "Pause": 0x13, "NumLock": 0x90,
    "NumpadMultiply": 0x6A, "NumpadAdd": 0x6B, "NumpadSubtract": 0x6D, "NumpadDecimal": 0x6E,
    "NumpadDivide": 0x6F,
}
CODE_TO_VK.update({f"Key{c}": ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"})
CODE_TO_VK.update({f"Digit{i}": 0x30 + i for i in range(10)})
CODE_TO_VK.update({f"Numpad{i}": 0x60 + i for i in range(10)})
CODE_TO_VK.update({f"F{i}": 0x6F + i for i in range(1, 25)})

LARGE_VKS = {0x08, 0x09, 0x14, 0xA0, 0xA1}
POOL_VKS = list(range(0x41, 0x5B)) + list(range(0x30, 0x3A))   # letters + digits


# ---------------------------------------------------------------- audio helpers
def resample(data, factor):
    """Linear resample. factor > 1 = shorter / higher pitch."""
    n = max(1, int(len(data) / factor))
    x = np.arange(n) * factor
    return np.interp(x, np.arange(len(data)), data).astype(np.float32)


def read_audio(path, sr):
    """Any audio file soundfile can read (ogg, wav, flac, mp3) as mono float32 at `sr`."""
    if path.lower().endswith(".wav"):
        try:
            return read_wav(path, sr)
        except (wave.Error, ValueError):
            pass                                  # e.g. float wav: let soundfile try
    import soundfile as sf
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    data = data.mean(axis=1)
    if rate != sr:
        data = resample(data, rate / sr)
    return data.astype(np.float32)


def read_wav(path, sr):
    """Read a PCM .wav (no extra libraries needed) as mono float32 at `sr`."""
    with wave.open(path, "rb") as w:
        ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width == 1:
        data = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        data = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        data = v.astype(np.float32) / (1 << 23)
    elif width == 4:
        data = np.frombuffer(raw, "<i4").astype(np.float32) / (1 << 31)
    else:
        raise ValueError(f"unsupported sample width in {path}")
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if rate != sr:
        data = resample(data, rate / sr)
    return data.astype(np.float32)


def _cut(audio, sr, start_ms, end_ms):
    """Slice [start, end) ms out of a recording, with tiny fades so it never clicks."""
    a = max(0, int(start_ms * sr / 1000))
    b = min(len(audio), int(end_ms * sr / 1000))
    if b - a < 16:
        return None
    clip = audio[a:b].copy()
    fi, fo = min(len(clip) // 4, sr // 2000), min(len(clip) // 3, sr // 200)   # 0.5 ms in, 5 ms out
    if fi:
        clip[:fi] *= np.linspace(0, 1, fi)
    clip[-fo:] *= np.linspace(1, 0, fo)
    return clip


def _scan_to_vk(code):
    """Mechvibes v1 key codes are keyboard scan codes (extended keys = 0xE0xx)."""
    import ctypes
    scan = code & 0xFF
    if code > 0xFF:
        scan |= 0xE000
    return ctypes.windll.user32.MapVirtualKeyW(scan, 3) or None      # MAPVK_VSC_TO_VK_EX


# ---------------------------------------------------------------- packs
def finish_pack(by_vk, sr, target_peak=0.9):
    """Normalise loudness across the pack and build fallback pools."""
    peak = max((np.max(np.abs(c)) for pr in by_vk.values() for c in pr if c is not None), default=0)
    if peak > 0:
        g = target_peak / peak
        by_vk = {vk: tuple(None if c is None else (c * g).astype(np.float32) for c in pr)
                 for vk, pr in by_vk.items()}
    pack = {"by_vk": by_vk}

    def pool(vks, ev):
        i = EVENTS.index(ev)
        return [by_vk[v][i] for v in vks if v in by_vk and by_vk[v][i] is not None]

    silent = [np.zeros(8, np.float32)]
    for ev in EVENTS:
        normal = pool(POOL_VKS, ev) or pool(list(by_vk), ev) or silent
        pack[("normal", ev)] = normal
        pack[("space", ev)] = pool([0x20], ev) or normal
        pack[("enter", ev)] = pool([0x0D], ev) or normal
        pack[("large", ev)] = pool(sorted(LARGE_VKS), ev) or normal
    return pack


def load_mechvibes(folder, sr):
    with open(os.path.join(folder, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    method = cfg.get("definition_method") or cfg.get("key_define_type")
    if method != "single":
        raise ValueError("only Mechvibes packs that use one sound file are supported")
    audio_name = cfg.get("audio_file") or cfg.get("sound")
    audio = read_audio(os.path.join(folder, audio_name), sr)
    by_vk = {}
    if "definitions" in cfg:                       # v2: KeyboardEvent.code -> [[start, end] press, release]
        for code, d in cfg["definitions"].items():
            vk = CODE_TO_VK.get(code)
            timing = d.get("timing") or []
            if vk is None or not timing:
                continue
            press = _cut(audio, sr, *timing[0])
            release = _cut(audio, sr, *timing[1]) if len(timing) > 1 else None
            if press is not None:
                by_vk[vk] = (press, release)
    elif "defines" in cfg:                         # v1: scan code -> [start, duration], press only
        for code, d in cfg["defines"].items():
            if not d:
                continue
            vk = _scan_to_vk(int(code))
            press = _cut(audio, sr, d[0], d[0] + d[1])
            if vk and press is not None:
                by_vk[vk] = (press, None)
    if not by_vk:
        raise ValueError("no keys found in config.json")
    return finish_pack(by_vk, sr)


def load_wav_pack(folder, sr):
    """Files: <class>_<event>*.wav, e.g. normal_press.wav, space_press_2.wav.
    Missing classes fall back to normal_*; a missing release is silent.
    Each file also gets slightly pitch-shifted copies so repeats sound natural."""
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith(".wav"))
    found = {}
    for kc in KEY_CLASSES:
        for ev in EVENTS:
            clips = [read_audio(os.path.join(folder, f), sr) for f in files if f.lower().startswith(f"{kc}_{ev}")]
            if clips:
                found[(kc, ev)] = clips
    if ("normal", "press") not in found:
        raise ValueError("a custom pack needs at least normal_press.wav")
    pack = {"by_vk": {}}
    for kc in KEY_CLASSES:
        for ev in EVENTS:
            clips = found.get((kc, ev)) or found.get(("normal", ev))
            if not clips:
                pack[(kc, ev)] = [np.zeros(8, np.float32)]
                continue
            pack[(kc, ev)] = [c if f == 1.0 else resample(c, f) for c in clips for f in (1.0, 0.97, 1.03)]
    return pack


def is_mechvibes(folder):
    return os.path.isfile(os.path.join(folder, "config.json"))


def load_pack_folder(folder, sr):
    return load_mechvibes(folder, sr) if is_mechvibes(folder) else load_wav_pack(folder, sr)


def build_builtin(name, sr):
    return load_mechvibes(os.path.join(BUNDLED_DIR, BUILTIN_PACKS[name][0]), sr)


def list_custom_packs(packs_dir):
    if not os.path.isdir(packs_dir):
        return []
    out = []
    for name in sorted(os.listdir(packs_dir)):
        d = os.path.join(packs_dir, name)
        if os.path.isdir(d) and (is_mechvibes(d) or any(f.lower().endswith(".wav") for f in os.listdir(d))):
            out.append(name)
    return out
