"""Which audio output is Windows using right now, and is it headphones?

Asks the Windows audio system (MMDevice API) for the default playback
device and its "form factor": Speakers, Headphones, Headset, HDMI, ...
Bluetooth headphones and earbuds report Headphones (music mode) or
Headset (call mode). The laptop's speakers report Speakers.
Read-only: nothing here changes any audio setting.
"""
from __future__ import annotations

import ctypes
from ctypes import POINTER, Structure, Union, byref, c_ulong, c_ushort, c_void_p, c_wchar_p, wstring_at

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
from ctypes.wintypes import DWORD

ole32 = ctypes.OleDLL("ole32")
ole32.CoTaskMemFree.argtypes = [c_void_p]
ole32.CoTaskMemFree.restype = None
ole32.PropVariantClear.argtypes = [c_void_p]

FORM_FACTORS = {0: "Remote", 1: "Speakers", 2: "Line out", 3: "Headphones", 4: "Microphone",
                5: "Headset", 6: "Handset", 7: "Digital", 8: "S/PDIF", 9: "HDMI / display",
                10: "Unknown"}
PRIVATE_FORM_FACTORS = {3, 5}       # Headphones, Headset (incl. Bluetooth earbuds)

E_RENDER, E_MULTIMEDIA = 0, 1
STGM_READ = 0


class PROPERTYKEY(Structure):
    _fields_ = [("fmtid", GUID), ("pid", DWORD)]


class _PVUnion(Union):
    _fields_ = [("ulVal", c_ulong), ("pwszVal", c_wchar_p), ("pad", ctypes.c_byte * 16)]


class PROPVARIANT(Structure):
    _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("u", _PVUnion)]


PKEY_FORM_FACTOR = PROPERTYKEY(GUID("{1da5d803-d492-4edd-8c23-e0c0ffee7f0e}"), 0)
PKEY_FRIENDLY_NAME = PROPERTYKEY(GUID("{a45c254e-df1c-4efd-8020-67d146a850e0}"), 14)
VT_UI4, VT_LPWSTR = 19, 31


class IPropertyStore(IUnknown):
    _iid_ = GUID("{886d8eeb-8cf2-4446-8d02-cdba1dbdcf99}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(DWORD), "c")),
        COMMETHOD([], HRESULT, "GetAt", (["in"], DWORD, "i"), (["out"], POINTER(PROPERTYKEY), "k")),
        COMMETHOD([], HRESULT, "GetValue", (["in"], POINTER(PROPERTYKEY), "k"), (["in"], POINTER(PROPVARIANT), "v")),
        COMMETHOD([], HRESULT, "SetValue", (["in"], POINTER(PROPERTYKEY), "k"), (["in"], POINTER(PROPVARIANT), "v")),
        COMMETHOD([], HRESULT, "Commit"),
    ]


class IAudioEndpointVolume(IUnknown):
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p, "n")),
        COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p, "n")),
        COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(ctypes.c_uint), "c")),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], ctypes.c_float, "db"), (["in"], c_void_p, "ctx")),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], ctypes.c_float, "s"), (["in"], c_void_p, "ctx")),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(ctypes.c_float), "db")),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(ctypes.c_float), "s")),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], ctypes.c_uint, "ch"), (["in"], ctypes.c_float, "db"),
                  (["in"], c_void_p, "ctx")),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], ctypes.c_uint, "ch"), (["in"], ctypes.c_float, "s"),
                  (["in"], c_void_p, "ctx")),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], ctypes.c_uint, "ch"),
                  (["out"], POINTER(ctypes.c_float), "db")),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], ctypes.c_uint, "ch"),
                  (["out"], POINTER(ctypes.c_float), "s")),
        COMMETHOD([], HRESULT, "SetMute", (["in"], ctypes.c_int, "m"), (["in"], c_void_p, "ctx")),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(ctypes.c_int), "m")),
    ]


CLSCTX_ALL = 23


class IMMDevice(IUnknown):
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], DWORD, "ctx"),
                  (["in"], c_void_p, "params"), (["in"], POINTER(POINTER(IAudioEndpointVolume)), "out")),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD, "access"),
                  (["out"], POINTER(POINTER(IPropertyStore)), "store")),
        COMMETHOD([], HRESULT, "GetId", (["in"], POINTER(c_void_p), "id")),
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(DWORD), "state")),
    ]


class IMMDeviceEnumerator(IUnknown):
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], DWORD, "flow"), (["in"], DWORD, "mask"),
                  (["out"], POINTER(c_void_p), "devices")),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], DWORD, "flow"), (["in"], DWORD, "role"),
                  (["out"], POINTER(POINTER(IMMDevice)), "device")),
    ]


CLSID_MMDeviceEnumerator = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")


class OutputDevice:
    def __init__(self, dev_id, name, form_factor, volume=None):
        self.id = dev_id
        self.name = name
        self.form_factor = form_factor
        self._volume = volume            # IAudioEndpointVolume, or None

    def windows_volume(self):
        """(level_dB, percent, muted) of the Windows volume for this device, or None."""
        if self._volume is None:
            return None
        try:
            return (float(self._volume.GetMasterVolumeLevel()),
                    int(round(self._volume.GetMasterVolumeLevelScalar() * 100)),
                    bool(self._volume.GetMute()))
        except comtypes.COMError:
            return None

    @property
    def kind(self):
        return FORM_FACTORS.get(self.form_factor, "Unknown")

    @property
    def is_private(self):
        """True for headphones / earphones / headsets (wired or Bluetooth)."""
        return self.form_factor in PRIVATE_FORM_FACTORS

    def __repr__(self):
        return f"OutputDevice({self.name!r}, {self.kind})"


class DeviceWatcher:
    """Call current() from one thread (the UI thread). Cheap enough to poll every second."""

    def __init__(self):
        comtypes.CoInitialize()
        self._enum = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator,
                                               comtypes.CLSCTX_ALL)
        self._names = {}
        self._last = None                     # cached OutputDevice for the current id

    def current(self):
        """The default playback device, or None if there is none."""
        try:
            dev = self._enum.GetDefaultAudioEndpoint(E_RENDER, E_MULTIMEDIA)
        except comtypes.COMError:
            return None                       # no playback device at all
        p = c_void_p()
        dev.GetId(byref(p))
        dev_id = wstring_at(p.value)
        ole32.CoTaskMemFree(p)
        if self._last is not None and self._last.id == dev_id:
            return self._last                 # same device: reuse (keeps the volume control)
        store = dev.OpenPropertyStore(STGM_READ)
        form = self._read(store, PKEY_FORM_FACTOR)
        if dev_id not in self._names:
            self._names[dev_id] = self._read(store, PKEY_FRIENDLY_NAME) or "Audio device"
        volume = None
        try:
            vol_ptr = POINTER(IAudioEndpointVolume)()
            dev.Activate(byref(IAudioEndpointVolume._iid_), CLSCTX_ALL, None, byref(vol_ptr))
            volume = vol_ptr
        except comtypes.COMError:
            pass
        self._last = OutputDevice(dev_id, self._names[dev_id], form if isinstance(form, int) else 10, volume)
        return self._last

    @staticmethod
    def _read(store, key):
        pv = PROPVARIANT()
        store.GetValue(byref(key), byref(pv))
        try:
            if pv.vt == VT_UI4:
                return int(pv.u.ulVal)
            if pv.vt == VT_LPWSTR:
                return pv.u.pwszVal
            return None
        finally:
            ole32.PropVariantClear(byref(pv))
