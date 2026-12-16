# Reads the resolution and frame rate of a media file with VLC, without playing it.
import ctypes
import time
from pathlib import Path
from typing import Optional

import vlc

PARSE_TIMEOUT_S = 2.0


def read_video_format(vlc_instance: vlc.Instance, path: Path) -> Optional[dict]:
    """ width, height and frameRate (None if unknown) of the file's video. None for audio files.
    Raises TimeoutError if VLC takes too long """
    # A media of its own, so the one being played isn't touched
    media = vlc_instance.media_new_path(str(path))
    try:
        media.parse_with_options(vlc.MediaParseFlag.local, int(PARSE_TIMEOUT_S * 1000))
        deadline = time.monotonic() + PARSE_TIMEOUT_S
        # 0 until parsed
        while not media.get_parsed_status():
            if time.monotonic() > deadline:
                raise TimeoutError("VLC took too long to read the media file")
            time.sleep(0.01)
        if media.get_parsed_status() == vlc.MediaParsedStatus.timeout:
            raise TimeoutError("VLC took too long to read the media file")

        for track in media.tracks_get() or ():
            if track.type != vlc.TrackType.video:
                continue
            # VLC has a single pointer here, to audio, video or subtitle details. python-vlc
            # wrongly declares three, so only the first one, "audio", holds it.
            video = ctypes.cast(track.audio, ctypes.POINTER(vlc.VideoTrack)).contents
            has_rate = video.frame_rate_num and video.frame_rate_den
            return {
                "width": video.width,
                "height": video.height,
                "frameRate": round(video.frame_rate_num / video.frame_rate_den, 2) if has_rate else None,
            }
        return None
    finally:
        media.release()
