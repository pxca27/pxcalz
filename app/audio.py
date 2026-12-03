"""Audio COM objects belong only to the isolated media helper process."""
import time


class AudioPeak:
    def __init__(self):
        self.meter = None
        self.refreshed = 0

    def read(self):
        try:
            if self.meter is None or time.monotonic() - self.refreshed > 15:
                from ctypes import POINTER, cast
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities
                from pycaw.api.endpointvolume import IAudioMeterInformation
                device = AudioUtilities.GetSpeakers()
                interface = device._dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
                self.meter = cast(interface, POINTER(IAudioMeterInformation))
                self.refreshed = time.monotonic()
            return self.meter.GetPeakValue() > .001
        except Exception:
            self.meter = None
            return False

    def close(self):
        self.meter = None
