"""Tests utils/media_info.py on real files. Needs VLC and ffmpeg, but no Pi:
uv run --project packages/server python packages/tests/test_media_info.py"""
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import vlc

MODULE = Path(__file__).parents[1] / "server/halmp_server/utils/media_info.py"
spec = importlib.util.spec_from_file_location("media_info", MODULE)
media_info = importlib.util.module_from_spec(spec)
spec.loader.exec_module(media_info)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is needed to make the files")
class MediaInfoTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        cls.instance = vlc.Instance("-V dummy" if sys.platform == "darwin" else "--vout dummy")

    def read(self, name, *ffmpeg_args):
        path = self.folder / name
        subprocess.run(["ffmpeg", "-v", "error", *ffmpeg_args, str(path)], check=True)
        return media_info.read_video_format(self.instance, path)

    def test_video(self):
        for size, rate, expected in (
                ("1920x1080", "24000/1001", 23.98),
                ("1920x1080", "25", 25),
                ("1280x720", "60000/1001", 59.94),
                ("3840x2160", "30", 30),
        ):
            width, height = map(int, size.split("x"))
            # The sound track comes first: only the video one counts
            read = self.read(f"{size} {expected}.mp4", "-f", "lavfi", "-i", "sine", "-f", "lavfi",
                             "-i", f"testsrc=s={size}:r={rate}", "-t", "1", "-map", "0", "-map", "1",
                             "-pix_fmt", "yuv420p", "-preset", "ultrafast")
            self.assertEqual(read, {"width": width, "height": height, "frameRate": expected})

    def test_audio(self):
        self.assertIsNone(self.read("sound.wav", "-f", "lavfi", "-i", "sine", "-t", "1"))

    def test_broken_file(self):
        path = self.folder / "broken.mp4"
        path.write_bytes(b"not a video" * 1000)
        self.assertIsNone(media_info.read_video_format(self.instance, path))


if __name__ == "__main__":
    unittest.main()
