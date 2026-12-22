"""On-screen extras (both optional, switched in the app):

* GlowBar: a thin RGB light strip along the bottom of the screen (just above
  the taskbar). Each key press sends a coloured ripple out from where that
  key sits on the keyboard. Clicks pass straight through it.
* MiniMeter: a small always-on-top typing-speed badge you can drag anywhere.
"""
from __future__ import annotations

import colorsys
import ctypes
import math
import time
import tkinter as tk
from ctypes import wintypes

user32 = ctypes.WinDLL("user32")
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x8000000
GA_ROOT = 2
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]

KEY_COLOR = "#010203"          # painted pixels of this colour are see-through


def work_area():
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA
    return r.left, r.top, r.right, r.bottom


def _set_ex_style(win, add):
    win.update_idletasks()
    hwnd = user32.GetAncestor(win.winfo_id(), GA_ROOT)
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | add)


class GlowBar:
    HEIGHT = 8
    COLUMNS = 120
    LIFE = 0.9                 # seconds a ripple lasts

    def __init__(self, root):
        self.root = root
        self.win = None
        self.pulses = []           # (x 0..1, start time, hue)
        self.hue = 0.0
        self._running = False

    def show(self):
        if self.win:
            return
        left, _, right, bottom = work_area()
        width = right - left
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-transparentcolor", KEY_COLOR)
        w.configure(bg=KEY_COLOR)
        w.geometry(f"{width}x{self.HEIGHT}+{left}+{bottom - self.HEIGHT}")
        c = tk.Canvas(w, width=width, height=self.HEIGHT, bg=KEY_COLOR, highlightthickness=0)
        c.pack(fill="both", expand=True)
        col_w = width / self.COLUMNS
        self.rects = [c.create_rectangle(i * col_w, 0, (i + 1) * col_w + 1, self.HEIGHT,
                                         fill=KEY_COLOR, outline="") for i in range(self.COLUMNS)]
        self.canvas, self.win = c, w
        _set_ex_style(w, WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    def hide(self):
        if self.win:
            self.win.destroy()
        self.win = None
        self.pulses = []
        self._running = False

    def pulse(self, x):
        if not self.win:
            return
        self.hue = (self.hue + 0.07) % 1.0
        self.pulses.append((x, time.monotonic(), self.hue))
        if len(self.pulses) > 30:
            self.pulses.pop(0)
        if not self._running:
            self._running = True
            self._frame()

    def _frame(self):
        if not self.win:
            self._running = False
            return
        now = time.monotonic()
        self.pulses = [p for p in self.pulses if now - p[1] < self.LIFE]
        n = self.COLUMNS
        level = [0.0] * n
        hues = [0.0] * n
        for x, t0, hue in self.pulses:
            age = (now - t0) / self.LIFE
            spread = 0.02 + age * 0.22                 # ripple widens
            fade = (1 - age) ** 1.5
            centre = x * n
            lo, hi = int(max(0, centre - spread * n * 2.5)), int(min(n, centre + spread * n * 2.5 + 1))
            for i in range(lo, hi):
                d = (i - centre) / (spread * n)
                v = fade * math.exp(-d * d)
                if v > level[i]:
                    level[i] = v
                    hues[i] = (hue + (i - centre) / n * 0.6) % 1.0   # rainbow across the ripple
        for i, r in enumerate(self.rects):
            v = min(1.0, level[i])
            if v < 0.06:
                color = KEY_COLOR
            else:
                rr, gg, bb = colorsys.hsv_to_rgb(hues[i], 0.85, v)
                color = "#%02x%02x%02x" % (max(4, int(rr * 255)), max(4, int(gg * 255)), max(4, int(bb * 255)))
            self.canvas.itemconfigure(r, fill=color)
        if self.pulses:
            self.root.after(16, self._frame)
        else:
            self._running = False


class MiniMeter:
    def __init__(self, root, accent):
        self.root = root
        self.accent = accent
        self.win = None
        self.pos = None

    def show(self):
        if self.win:
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.92)
        w.configure(bg="#0d0f14")
        f = tk.Frame(w, bg="#0d0f14", highlightthickness=1, highlightbackground=self.accent)
        f.pack()
        self.num = tk.Label(f, text="0", fg="white", bg="#0d0f14", font=("Segoe UI Black", 20), width=3)
        self.num.pack(side="left", padx=(10, 2), pady=4)
        tk.Label(f, text="WPM", fg=self.accent, bg="#0d0f14", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 10))
        if self.pos is None:
            left, top, right, bottom = work_area()
            self.pos = (right - 150, bottom - 70)
        w.geometry(f"+{self.pos[0]}+{self.pos[1]}")
        for widget in (w, f, self.num):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag)
        _set_ex_style(w, WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        self.win = w

    def hide(self):
        if self.win:
            self.pos = (self.win.winfo_x(), self.win.winfo_y())
            self.win.destroy()
        self.win = None

    def set(self, wpm):
        if self.win:
            self.num.configure(text=str(wpm))

    def _start_drag(self, e):
        self._dx, self._dy = e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y()

    def _drag(self, e):
        self.win.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")
