"""Low-latency audio mixer.

Opens a WASAPI output stream (falls back to DirectSound, then the default
device) and mixes short sounds on top of each other in the audio callback.
`play()` is safe to call from any thread and returns immediately.
"""
from __future__ import annotations

import threading

import numpy as np

MAX_VOICES = 24
KNEE = 0.7                 # below this nothing changes; above it peaks are rounded off
CEILING = 0.98


def soft_limit(x):
    """In-place soft limiter: untouched below KNEE, smoothly squeezed to CEILING above.
    Lets boosted clicks get louder without harsh digital clipping."""
    a = np.abs(x)
    over = a > KNEE
    if over.any():
        room = CEILING - KNEE
        x[over] = np.sign(x[over]) * (KNEE + room * np.tanh((a[over] - KNEE) / room))
    return x


class Mixer:
    def __init__(self):
        self._voices = []          # [samples, pos, gain_left, gain_right]
        self._lock = threading.Lock()
        self.volume = 0.7          # 0..1, already perceptual (see set_volume)
        self.boost = 1.0           # extra gain that cancels out the Windows volume (keep-level mode)
        self.stream = None
        self.samplerate = 48000
        self.info = "audio off"

    # ---------------------------------------------------------- mixing
    def mix(self, frames):
        """Return a (frames, 2) float32 block. Used by the callback and tests."""
        out = np.zeros((frames, 2), np.float32)
        with self._lock:
            keep = []
            for v in self._voices:
                data, pos, gl, gr = v
                chunk = data[pos:pos + frames]
                n = len(chunk)
                out[:n, 0] += chunk * gl
                out[:n, 1] += chunk * gr
                v[1] = pos + n
                if v[1] < len(data):
                    keep.append(v)
            self._voices = keep
            gain = self.volume * self.boost
        out *= gain
        soft_limit(out)
        return out

    def play(self, samples, gain=1.0, pan=0.0):
        """pan: -1 left .. +1 right (equal-power)."""
        angle = (pan + 1) * np.pi / 4
        gl, gr = gain * np.cos(angle) * 1.414, gain * np.sin(angle) * 1.414
        with self._lock:
            if len(self._voices) >= MAX_VOICES:
                self._voices.pop(0)
            self._voices.append([samples, 0, gl, gr])

    def set_volume(self, percent):
        self.volume = (max(0, min(100, percent)) / 100.0) ** 1.6

    def clear(self):
        with self._lock:
            self._voices = []

    # ---------------------------------------------------------- stream
    def _callback(self, outdata, frames, time_info, status):
        outdata[:] = self.mix(frames)

    def start(self):
        if self.stream is not None:
            return
        import sounddevice as sd
        errors = []
        for api_name in ("Windows WASAPI", "Windows DirectSound", None):
            try:
                if api_name:
                    apis = [h["name"] for h in sd.query_hostapis()]
                    if api_name not in apis:
                        continue
                    dev = sd.query_hostapis(apis.index(api_name))["default_output_device"]
                    if dev < 0:
                        continue
                else:
                    dev = None
                rate = int(sd.query_devices(dev, "output")["default_samplerate"])
                stream = sd.OutputStream(device=dev, samplerate=rate, channels=2,
                                         dtype="float32", latency="low",
                                         callback=self._callback)
                stream.start()
                self.stream = stream
                self.samplerate = rate
                self.info = f"{api_name or 'default'} · {stream.latency * 1000:.0f} ms"
                return
            except Exception as e:  # try the next API
                errors.append(f"{api_name}: {e}")
        self.info = "audio failed"
        raise RuntimeError("Could not open an audio output.\n" + "\n".join(errors))

    def restart(self):
        """Re-open on the current Windows default device. PortAudio only sees
        devices that existed when it started, so a Bluetooth headset that
        connected later needs a fresh PortAudio before it can be used."""
        self.stop()
        import sounddevice as sd
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass
        self.start()

    def stop(self):
        s, self.stream = self.stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        self.clear()
        self.info = "audio off"

    @staticmethod
    def device_samplerate():
        """Rate the stream will use, so sounds can be built before it opens."""
        try:
            import sounddevice as sd
            apis = [h["name"] for h in sd.query_hostapis()]
            if "Windows WASAPI" in apis:
                dev = sd.query_hostapis(apis.index("Windows WASAPI"))["default_output_device"]
                if dev >= 0:
                    return int(sd.query_devices(dev)["default_samplerate"])
            return int(sd.query_devices(None, "output")["default_samplerate"])
        except Exception:
            return 48000
