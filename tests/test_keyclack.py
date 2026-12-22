import json
import os
import queue
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from keyclack import keys, sounds  # noqa: E402
from keyclack.audio import Mixer  # noqa: E402

SR = 48000
_CACHE = {}


def pack(name):
    if name not in _CACHE:
        _CACHE[name] = sounds.build_builtin(name, SR)
    return _CACHE[name]


def write_wav(path, data, rate=44100, channels=1):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.repeat((data * 20000).astype("<i2"), channels).tobytes())


class RealPackTests(unittest.TestCase):
    def test_every_builtin_pack_loads_real_keys(self):
        for name, (folder, desc, accent) in sounds.BUILTIN_PACKS.items():
            p = pack(name)
            by_vk = p["by_vk"]
            for vk in [ord("A"), ord("Z"), ord("5"), 0x20, 0x0D, 0x08, 0xA0]:
                self.assertIn(vk, by_vk, f"{name} is missing key {vk:#x}")
                press, release = by_vk[vk]
                self.assertGreater(np.max(np.abs(press)), 0.02, f"{name} {vk:#x} press is silent")
                self.assertIsNotNone(release)
            peak = max(np.max(np.abs(c)) for pr in by_vk.values() for c in pr if c is not None)
            self.assertAlmostEqual(peak, 0.9, places=2)          # normalised per pack
            for kc in sounds.KEY_CLASSES:
                for ev in sounds.EVENTS:
                    self.assertTrue(p[(kc, ev)], f"{name} has no {kc}/{ev} pool")

    def test_clips_are_short_and_fade(self):
        for vk, (press, release) in pack("Cherry MX Blue")["by_vk"].items():
            self.assertLess(len(press), SR * 0.4)
            self.assertEqual(press[0], 0)                        # fade in
            self.assertLess(abs(press[-1]), 1e-6)                # fade out
            self.assertEqual(press.dtype, np.float32)

    def test_each_key_has_its_own_recording(self):
        by_vk = pack("Cherry MX Blue")["by_vk"]
        a, s = by_vk[ord("A")][0], by_vk[0x20][0]
        n = min(len(a), len(s))
        self.assertFalse(np.allclose(a[:n], s[:n]))

    def test_packs_sound_different(self):
        def centroid(x):
            spec = np.abs(np.fft.rfft(x))
            f = np.fft.rfftfreq(len(x), 1 / SR)
            return (spec * f).sum() / spec.sum()
        blue = np.mean([centroid(pack("Cherry MX Blue")["by_vk"][vk][0]) for vk in range(0x41, 0x5B)])
        topre = np.mean([centroid(pack("Topre")["by_vk"][vk][0]) for vk in range(0x41, 0x5B)])
        self.assertGreater(blue, topre)                         # clicky is brighter than thock

    def test_license_and_credit_shipped(self):
        lic = os.path.join(sounds.BUNDLED_DIR, "LICENSE-sounds.txt")
        self.assertTrue(os.path.isfile(lic))
        with open(lic, encoding="utf-8") as f:
            self.assertIn("CC BY 4.0", f.read())
        self.assertIn("Mechvibes", sounds.CREDIT)


class CustomPackTests(unittest.TestCase):
    def test_mechvibes_v2_folder(self):
        with tempfile.TemporaryDirectory() as d:
            t = np.arange(44100) / 44100
            write_wav(os.path.join(d, "s.wav"), 0.5 * np.sin(2 * np.pi * 600 * t), channels=2)
            cfg = {"audio_file": "s.wav", "definition_method": "single",
                   "definitions": {"KeyA": {"timing": [[100, 200], [200, 280]]},
                                   "Space": {"timing": [[400, 550]]},
                                   "BogusKey": {"timing": [[0, 10]]}}}
            with open(os.path.join(d, "config.json"), "w") as f:
                json.dump(cfg, f)
            p = sounds.load_pack_folder(d, SR)
            self.assertEqual(set(p["by_vk"]), {ord("A"), 0x20})
            self.assertAlmostEqual(len(p["by_vk"][ord("A")][0]), 0.1 * SR, delta=2)
            self.assertIsNone(p["by_vk"][0x20][1])               # no release recorded
            self.assertTrue(p[("enter", "press")])               # falls back to normal

    def test_mechvibes_v1_scan_codes(self):
        with tempfile.TemporaryDirectory() as d:
            write_wav(os.path.join(d, "s.wav"), np.full(44100, 0.3))
            cfg = {"sound": "s.wav", "key_define_type": "single",
                   "defines": {"30": [100, 80], "57": [300, 120], "57416": [500, 50]}}   # A, Space, Up
            with open(os.path.join(d, "config.json"), "w") as f:
                json.dump(cfg, f)
            p = sounds.load_pack_folder(d, SR)
            self.assertIn(ord("A"), p["by_vk"])
            self.assertIn(0x20, p["by_vk"])
            self.assertIn(0x26, p["by_vk"])

    def test_wav_pack(self):
        with tempfile.TemporaryDirectory() as d:
            t = np.arange(4410) / 44100
            write_wav(os.path.join(d, "normal_press.wav"), np.sin(2 * np.pi * 800 * t) * np.exp(-t / 0.01),
                      channels=2)
            self.assertEqual(sounds.list_custom_packs(os.path.dirname(d)).count(os.path.basename(d)), 1)
            p = sounds.load_pack_folder(d, SR)
            self.assertEqual(p["by_vk"], {})
            self.assertAlmostEqual(len(p[("space", "press")][0]), 4410 * SR / 44100, delta=2)
            self.assertEqual(len(p[("normal", "press")]), 3)    # + 2 pitch copies

    def test_wav_pack_needs_normal_press(self):
        with tempfile.TemporaryDirectory() as d:
            write_wav(os.path.join(d, "space_press.wav"), np.zeros(100))
            with self.assertRaises(ValueError):
                sounds.load_pack_folder(d, SR)


class EngineTests(unittest.TestCase):
    def make(self, name="Cherry MX Blue"):
        from keyclack.app import Engine
        e = Engine(queue.SimpleQueue())
        e.sounds, e.rate, e.pack = pack(name), SR, name
        return e

    def test_plays_exact_key_recording(self):
        e = self.make()
        e.on_key(ord("Q"), True)
        self.assertEqual(len(e.mixer._voices), 1)
        played = e.mixer._voices[0][0]
        self.assertIs(played, pack("Cherry MX Blue")["by_vk"][ord("Q")][0])
        e.on_key(ord("Q"), True)                                  # auto-repeat ignored
        self.assertEqual(len(e.mixer._voices), 1)
        e.on_key(ord("Q"), False)
        self.assertIs(e.mixer._voices[1][0], pack("Cherry MX Blue")["by_vk"][ord("Q")][1])

    def test_unknown_key_uses_fallback(self):
        e = self.make()
        e.on_key(0xB3, True)                                      # media play/pause
        self.assertEqual(len(e.mixer._voices), 1)

    def test_silent_when_not_allowed(self):
        e = self.make()
        e.allowed = False
        e.on_key(65, True)
        self.assertEqual(len(e.mixer._voices), 0)
        self.assertEqual(e.events.get_nowait()[0], "key")         # glow / WPM still work

    def test_default_pack_is_real_blue(self):
        from keyclack.app import DEFAULTS
        self.assertEqual(DEFAULTS["pack"], "Cherry MX Blue")
        self.assertEqual(list(sounds.BUILTIN_PACKS)[0], "Cherry MX Blue")


class HeadphoneTests(unittest.TestCase):
    def test_form_factors(self):
        from keyclack.audiodev import OutputDevice
        self.assertTrue(OutputDevice("a", "Headphones (soundcore Q20i)", 3).is_private)
        self.assertTrue(OutputDevice("b", "Headset (Hands-Free)", 5).is_private)
        self.assertFalse(OutputDevice("c", "Speakers (Realtek)", 1).is_private)
        self.assertFalse(OutputDevice("d", "SONY TV", 9).is_private)

    def test_real_device_query(self):
        from keyclack.audiodev import DeviceWatcher
        d = DeviceWatcher().current()
        if d is not None:
            self.assertTrue(d.name)
            self.assertIn(d.form_factor, range(11))


class MixerTests(unittest.TestCase):
    def test_mixes_and_finishes(self):
        m = Mixer()
        m.set_volume(100)
        clip = np.full(100, 0.25, np.float32)
        m.play(clip, pan=0)
        m.play(clip, pan=0)
        out = m.mix(64)
        self.assertAlmostEqual(out[0, 0], 0.5, places=3)
        out = m.mix(64)
        self.assertAlmostEqual(out[35, 0], 0.5, places=3)
        self.assertEqual(out[36, 0], 0)
        self.assertEqual(len(m._voices), 0)

    def test_pan_and_clipping(self):
        m = Mixer()
        m.set_volume(100)
        m.play(np.ones(10, np.float32), pan=-1)
        out = m.mix(10)
        self.assertGreater(out[0, 0], 0.9)
        self.assertAlmostEqual(out[0, 1], 0, places=5)
        for _ in range(10):
            m.play(np.ones(10, np.float32))
        self.assertLessEqual(np.max(m.mix(10)), 0.98)

    def test_soft_limit(self):
        from keyclack.audio import soft_limit, CEILING
        quiet = np.array([0.1, -0.5, 0.69], np.float32)
        self.assertTrue(np.array_equal(soft_limit(quiet.copy()), quiet))     # untouched below knee
        loud = np.array([0.9, 2.0, -4.0, 50.0], np.float32)
        out = soft_limit(loud.copy())
        self.assertTrue(np.all(np.abs(out) <= CEILING))
        self.assertTrue(np.all(np.diff(np.abs(out[[0, 1, 3]])) > 0))        # still monotonic
        self.assertLess(out[2], 0)

    def test_boost_makes_up_for_windows_volume(self):
        m = Mixer()
        m.set_volume(50)
        m.play(np.full(10, 0.1, np.float32))
        base = m.mix(10)[0, 0]
        m.boost = 10 ** (6 / 20)                                              # +6 dB
        m.play(np.full(10, 0.1, np.float32))
        self.assertAlmostEqual(m.mix(10)[0, 0] / base, 10 ** (6 / 20), places=3)

    def test_voice_limit_and_volume(self):
        m = Mixer()
        for _ in range(100):
            m.play(np.ones(1000, np.float32))
        self.assertLessEqual(len(m._voices), 24)
        m.set_volume(0)
        self.assertEqual(np.max(np.abs(m.mix(32))), 0)


class KeyTests(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(keys.key_class(0x20), "space")
        self.assertEqual(keys.key_class(0x0D), "enter")
        self.assertEqual(keys.key_class(0x08), "large")
        self.assertEqual(keys.key_class(ord("A")), "normal")

    def test_positions(self):
        self.assertLess(keys.key_x(ord("Q")), keys.key_x(ord("P")))
        for vk in range(256):
            self.assertTrue(0 <= keys.key_x(vk) <= 1)

    def test_repeat_filter(self):
        f = keys.RepeatFilter()
        self.assertTrue(f.press(65))
        self.assertFalse(f.press(65))
        f.release(65)
        self.assertTrue(f.press(65))

    def test_speed_meter(self):
        now = [0.0]
        m = keys.SpeedMeter(clock=lambda: now[0])
        for _ in range(50):
            m.hit()
            now[0] += 0.2
        self.assertAlmostEqual(m.wpm(), 60, delta=8)
        now[0] += 20
        self.assertEqual(m.wpm(), 0)


if __name__ == "__main__":
    unittest.main()
