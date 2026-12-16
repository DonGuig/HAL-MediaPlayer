"""Tests utils/video_signal.py against a fake display driver, without a Pi:
uv run --project packages/server python packages/tests/test_video_signal.py"""
import ctypes
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

MODULE = Path(__file__).parents[1] / "server/halmp_server/utils/video_signal.py"
spec = importlib.util.spec_from_file_location("video_signal", MODULE)
vs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vs)


def mode(clock, width, htotal, height, vtotal, flags=0):
    return vs.MODE_INFO.pack(clock, width, 0, 0, htotal, 0, height, 0, 0, vtotal, 0, 0, flags, 0, b"")


HD_5994 = mode(148352, 1920, 2200, 1080, 1125)


class FakeDriver:
    """ connectors: id -> (encoder id, connection). Encoder 10 feeds CRTC 20 """

    def __init__(self, connectors, crtc_mode=HD_5994, mode_valid=1, vlc_has_display=False):
        self.connectors, self.crtc_mode, self.mode_valid = connectors, crtc_mode, mode_valid
        self.vlc_has_display = vlc_has_display
        self.requests = []

    def ioctl(self, fd, request, buffer=None):
        self.requests.append(request)
        if request == vs.DROP_MASTER:
            if self.vlc_has_display:
                raise OSError(22, "Invalid argument")
        elif request == vs.GET_RESOURCES:
            if self.connectors is None:
                raise OSError(95, "Operation not supported")
            values = list(vs.CARD_RES.unpack(buffer))
            if values[6] >= len(self.connectors):
                for i, connector_id in enumerate(self.connectors):
                    ctypes.c_uint32.from_address(values[2] + 4 * i).value = connector_id
            values[6] = len(self.connectors)
            buffer[:] = vs.CARD_RES.pack(*values)
        elif request == vs.GET_CONNECTOR:
            values = list(vs.CONNECTOR.unpack(buffer))
            assert values[4] != 0, "0 modes makes the kernel probe the display"
            values[7], values[11] = self.connectors[values[8]]
            buffer[:] = vs.CONNECTOR.pack(*values)
        elif request == vs.GET_ENCODER:
            assert vs.ENCODER.unpack(buffer)[0] == 10
            buffer[:] = vs.ENCODER.pack(10, 0, 20, 0, 0)
        elif request == vs.GET_CRTC:
            values = list(vs.CRTC.unpack(buffer))
            assert values[2] == 20
            values[7], values[8] = self.mode_valid, self.crtc_mode
            buffer[:] = vs.CRTC.pack(*values)
        else:
            raise AssertionError(hex(request))


def read(*drivers):
    """ One driver per card. Checks that every card opened is closed """
    cards = [f"/dev/dri/card{i}" for i in range(len(drivers))]
    opened = []

    def fake_open(path, flags):
        opened.append(cards.index(path))
        return opened[-1]

    with mock.patch.object(vs.glob, "glob", return_value=cards), \
            mock.patch.object(vs.os, "open", fake_open), \
            mock.patch.object(vs.os, "close", opened.remove), \
            mock.patch.object(vs.fcntl, "ioctl", lambda fd, *args: drivers[fd].ioctl(fd, *args)):
        signal = vs.get_video_signal()
    assert opened == []
    return signal


class VideoSignalTest(unittest.TestCase):

    def test_request_numbers(self):
        # DRM_IOCTL_MODE_* values of the kernel headers: a wrong struct size changes them
        self.assertEqual([vs.DROP_MASTER, vs.GET_RESOURCES, vs.GET_CRTC, vs.GET_ENCODER, vs.GET_CONNECTOR],
                         [0x641F, 0xC04064A0, 0xC06864A1, 0xC01464A6, 0xC05064A7])
        self.assertEqual(vs.MODE_INFO.size, 68)

    def test_refresh_rates(self):
        interlaced = vs.FLAG_INTERLACED
        for raw, expected in (
                (mode(148500, 1920, 2200, 1080, 1125), (1920, 1080, 60, False)),
                (HD_5994, (1920, 1080, 59.94, False)),
                (mode(74176, 1920, 2750, 1080, 1125), (1920, 1080, 23.98, False)),
                (mode(154000, 1920, 2080, 1200, 1235), (1920, 1200, 59.95, False)),
                (mode(74250, 1920, 2640, 1080, 1125, interlaced), (1920, 1080, 50, True)),
                (mode(13500, 720, 858, 480, 525, interlaced), (720, 480, 59.94, True)),
                (mode(13500, 720, 864, 576, 625, interlaced), (720, 576, 50, True)),
        ):
            self.assertEqual(tuple(vs.parse_mode(raw).values()), expected)

    def test_active_output(self):
        expected = {"width": 1920, "height": 1080, "refresh": 59.94, "interlaced": False, "displayDetected": True}
        self.assertEqual(read(FakeDriver({30: (10, 1)})), expected)
        self.assertEqual(read(FakeDriver({30: (10, 1)}, vlc_has_display=True)), expected)
        # Second HDMI port of a Pi 4, behind the 3D engine's card
        self.assertEqual(read(FakeDriver(None), FakeDriver({30: (0, 2), 31: (10, 1)})), expected)

    def test_unplugged_while_sending(self):
        self.assertFalse(read(FakeDriver({30: (10, 2)}))["displayDetected"])

    def test_no_signal(self):
        self.assertIsNone(read())
        self.assertIsNone(read(FakeDriver({})))
        self.assertIsNone(read(FakeDriver({30: (0, 2)})))
        self.assertIsNone(read(FakeDriver({30: (10, 1)}, mode_valid=0)))

    def test_display_given_back_first(self):
        driver = FakeDriver({30: (10, 1)})
        read(driver)
        self.assertEqual(driver.requests[0], vs.DROP_MASTER)


if __name__ == "__main__":
    unittest.main()
