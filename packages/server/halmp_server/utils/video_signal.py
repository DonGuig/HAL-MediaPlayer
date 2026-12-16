# Reads the video signal being sent, from the kernel's display driver (DRM). VLC keeps the mode
# the kernel set (--drm-vout-no-modeset), so this is the real output, whatever the media is.
# /sys has the resolution too, but no exact refresh rate.
#
# Only call get_video_signal() while HDMI is on: closing the display when nothing else holds it
# makes the kernel restore the console, which would turn the signal back on.
import ctypes
import fcntl
import glob
import os
import struct
from typing import Optional

CARDS_GLOB = "/dev/dri/card*"

# From the kernel's drm.h and drm_mode.h
CARD_RES = struct.Struct("=4Q8I")        # drm_mode_card_res
MODE_INFO = struct.Struct("=I10H3I32s")  # drm_mode_modeinfo
CRTC = struct.Struct("=Q7I68s")          # drm_mode_crtc, ending with a drm_mode_modeinfo
ENCODER = struct.Struct("=5I")           # drm_mode_get_encoder
CONNECTOR = struct.Struct("=4Q12I")      # drm_mode_get_connector


def _iowr(number: int, size: int) -> int:
    return 3 << 30 | size << 16 | ord("d") << 8 | number


DROP_MASTER = ord("d") << 8 | 0x1f
GET_RESOURCES = _iowr(0xA0, CARD_RES.size)
GET_CRTC = _iowr(0xA1, CRTC.size)
GET_ENCODER = _iowr(0xA6, ENCODER.size)
GET_CONNECTOR = _iowr(0xA7, CONNECTOR.size)

FLAG_INTERLACED = 1 << 4
FLAG_DOUBLESCAN = 1 << 5
DISCONNECTED = 2


def _ask(fd: int, request: int, layout: struct.Struct, *values) -> tuple:
    buffer = bytearray(layout.pack(*values))
    fcntl.ioctl(fd, request, buffer)
    return layout.unpack(buffer)


def parse_mode(mode: bytes) -> dict:
    """ width, height, refresh in Hz and interlaced, from a drm_mode_modeinfo. As in boot_config.py,
    an interlaced refresh is the field rate """
    clock_khz, width, _, _, htotal, _, height, _, _, vtotal, vscan, _, flags, _, _ = MODE_INFO.unpack(mode)
    interlaced = bool(flags & FLAG_INTERLACED)
    refresh = clock_khz * 1000 / (htotal * vtotal)
    if interlaced:
        refresh *= 2
    if flags & FLAG_DOUBLESCAN:
        refresh /= 2
    if vscan > 1:
        refresh /= vscan
    return {"width": width, "height": height, "refresh": round(refresh, 2), "interlaced": interlaced}


def _connector_ids(fd: int) -> list:
    count = _ask(fd, GET_RESOURCES, CARD_RES, *[0] * 12)[6]
    ids = (ctypes.c_uint32 * max(count, 1))()
    # The other lists are left out: their count is 0
    res = _ask(fd, GET_RESOURCES, CARD_RES, 0, 0, ctypes.addressof(ids), 0, 0, 0, count, 0, 0, 0, 0, 0)
    return list(ids[:min(count, res[6])])


def _connector_signal(fd: int, connector_id: int) -> Optional[dict]:
    # Asking for 0 modes would make the kernel probe the display again, which is slow
    mode = ctypes.create_string_buffer(MODE_INFO.size)
    connector = _ask(fd, GET_CONNECTOR, CONNECTOR,
                     0, ctypes.addressof(mode), 0, 0, 1, 0, 0, 0, connector_id, 0, 0, 0, 0, 0, 0, 0)
    encoder_id, connection = connector[7], connector[11]
    if not encoder_id:
        return None
    crtc_id = _ask(fd, GET_ENCODER, ENCODER, encoder_id, 0, 0, 0, 0)[2]
    if not crtc_id:
        return None
    crtc = _ask(fd, GET_CRTC, CRTC, 0, 0, crtc_id, 0, 0, 0, 0, 0, b"")
    mode_valid, crtc_mode = crtc[7], crtc[8]
    if not mode_valid:
        return None
    return {**parse_mode(crtc_mode), "displayDetected": connection != DISCONNECTED}


def get_video_signal() -> Optional[dict]:
    """ The signal of the first active output, or None when there is none """
    for card in sorted(glob.glob(CARDS_GLOB)):
        try:
            fd = os.open(card, os.O_RDWR | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            try:
                # Opening the display while VLC doesn't hold it gives us control of it, and VLC
                # couldn't take it: give it back at once. Fails when VLC has it, which is fine.
                fcntl.ioctl(fd, DROP_MASTER)
            except OSError:
                pass
            for connector_id in _connector_ids(fd):
                signal = _connector_signal(fd, connector_id)
                if signal:
                    return signal
        except OSError:
            # On Pi 4 and 5, one of the cards is the 3D engine, which has no outputs
            continue
        finally:
            os.close(fd)
    return None
