"""Key helpers: which sound a key gets, where it sits on the keyboard,
auto-repeat filtering and the typing-speed meter.

Nothing here stores which keys were typed. The speed meter keeps only
timestamps (no key codes) from the last few seconds, in memory.
"""
from __future__ import annotations

import collections
import time

VK_BACK, VK_TAB, VK_RETURN, VK_SHIFT, VK_CONTROL, VK_CAPITAL, VK_SPACE = 0x08, 0x09, 0x0D, 0x10, 0x11, 0x14, 0x20
LARGE_KEYS = {VK_BACK, VK_TAB, VK_SHIFT, VK_CAPITAL, 0xA0, 0xA1}  # + L/R shift

# Approximate horizontal position (0 = left edge, 1 = right) for the glow and stereo pan.
_ROWS = [
    (0.00, [0xC0, *b"1234567890", 0xBD, 0xBB]),          # ` 1..0 - =
    (0.05, [*b"QWERTYUIOP", 0xDB, 0xDD, 0xDC]),          # Q..P [ ] \
    (0.07, [*b"ASDFGHJKL", 0xBA, 0xDE]),                 # A..L ; '
    (0.10, [*b"ZXCVBNM", 0xBC, 0xBE, 0xBF]),             # Z..M , . /
]
_X = {}
for offset, row in _ROWS:
    for i, vk in enumerate(row):
        _X[vk] = min(0.97, offset + (i + 0.5) / 14.5)
_X.update({VK_SPACE: 0.42, VK_RETURN: 0.90, VK_BACK: 0.93, VK_TAB: 0.04, VK_CAPITAL: 0.04,
           0xA0: 0.06, 0xA1: 0.85, VK_SHIFT: 0.06, 0xA2: 0.04, 0xA3: 0.78, 0x1B: 0.02,
           0x25: 0.90, 0x26: 0.94, 0x28: 0.94, 0x27: 0.98})
for i in range(12):                                       # F1..F12
    _X[0x70 + i] = 0.08 + i * 0.075


def key_class(vk):
    if vk == VK_SPACE:
        return "space"
    if vk == VK_RETURN:
        return "enter"
    if vk in LARGE_KEYS:
        return "large"
    return "normal"


def key_x(vk):
    return _X.get(vk, 0.5)


def is_typing_key(vk):
    """Keys that count as characters for the speed meter."""
    return (0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A or vk == VK_SPACE
            or 0xBA <= vk <= 0xC0 or 0xDB <= vk <= 0xDE or 0x60 <= vk <= 0x6F)


class RepeatFilter:
    """Windows repeats key-down while a key is held; play only the first."""

    def __init__(self):
        self.down = set()

    def press(self, vk):
        if vk in self.down:
            return False
        self.down.add(vk)
        return True

    def release(self, vk):
        self.down.discard(vk)
        return True

    def reset(self):
        self.down.clear()


class SpeedMeter:
    """Words per minute over a sliding window (1 word = 5 characters)."""

    WINDOW = 8.0

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.times = collections.deque()
        self.peak = 0

    def hit(self):
        self.times.append(self.clock())

    def wpm(self):
        now = self.clock()
        while self.times and now - self.times[0] > self.WINDOW:
            self.times.popleft()
        if len(self.times) < 3:
            return 0
        span = max(now - self.times[0], 2.0)
        value = int(round(len(self.times) / 5 / span * 60))
        self.peak = max(self.peak, value)
        return value

    def reset(self):
        self.times.clear()
        self.peak = 0
