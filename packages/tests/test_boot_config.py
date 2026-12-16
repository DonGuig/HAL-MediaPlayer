"""Tests the HiFiBerry boards and video modes of utils/boot_config.py, without a Pi:
uv run --project packages/server python packages/tests/test_boot_config.py"""
import importlib.util
import re
import unittest
from pathlib import Path
from unittest import mock

PACKAGES = Path(__file__).parents[1]
MODULE = PACKAGES / "server/halmp_server/utils/boot_config.py"
spec = importlib.util.spec_from_file_location("boot_config", MODULE)
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

SECTION = (bc.BOOT_CONFIGS_PATH / "hifiberry.txt").read_text()
STOCK = "dtparam=audio=on\ndtoverlay=vc4-kms-v3d\n\n[cm5]\ndtoverlay=dwc2,dr_mode=host\n\n[all]\n"
CONFIG = bc.replace_managed_block(STOCK + "\n" + SECTION, "max_framebuffers=2")


def active(config):
    return [line for line in config.splitlines() if line.startswith("dtoverlay=hifiberry-")]


class HifiberryTest(unittest.TestCase):

    def test_every_board_round_trips(self):
        self.assertEqual(len(bc.hifiberry_boards()), 16)
        for board in bc.hifiberry_boards():
            config = bc.replace_hifiberry_board(CONFIG, board)
            self.assertEqual(active(config), [f"dtoverlay=hifiberry-{board}"])
            self.assertEqual(bc.hifiberry_from_config(config), {"configured": True, "board": board})
            self.assertEqual(bc.replace_hifiberry_board(config, None), CONFIG)

    def test_switching_boards_leaves_one(self):
        config = bc.replace_hifiberry_board(CONFIG, "dac")
        config = bc.replace_hifiberry_board(config, "dacplus-std")
        self.assertEqual(config, bc.replace_hifiberry_board(CONFIG, "dacplus-std"))

    def test_default_is_none(self):
        self.assertEqual(bc.hifiberry_from_config(CONFIG), {"configured": False, "board": None})

    def test_parameters_are_kept(self):
        config = CONFIG.replace("#dtoverlay=hifiberry-amp100", "dtoverlay=hifiberry-amp100,auto_mute")
        self.assertEqual(bc.hifiberry_from_config(config)["board"], "amp100")
        back = bc.replace_hifiberry_board(bc.replace_hifiberry_board(config, "dac"), "amp100")
        self.assertEqual(active(back), ["dtoverlay=hifiberry-amp100,auto_mute"])

    def test_set_by_hand(self):
        for extra in ("dtoverlay=hifiberry-dacplus\n", "dtoverlay=hifiberry-dac\ndtoverlay=hifiberry-amp3\n"):
            config = extra + CONFIG
            self.assertEqual(bc.hifiberry_from_config(config), {"configured": True, "board": None})
            self.assertEqual(active(bc.replace_hifiberry_board(config, "digi")), ["dtoverlay=hifiberry-digi"])

    def test_missing_list_is_added_before_managed_block(self):
        for stock in (STOCK, bc.replace_managed_block(STOCK, "max_framebuffers=2"), ""):
            config = bc.replace_hifiberry_board(stock, "amp3")
            self.assertEqual(active(config), ["dtoverlay=hifiberry-amp3"])
            self.assertEqual(config.count(bc.HIFIBERRY_BEGIN), 1)
            if bc.MANAGED_BEGIN in config:
                self.assertLess(config.index(bc.HIFIBERRY_END), config.index(bc.MANAGED_BEGIN))

    def test_line_deleted_from_the_list(self):
        config = bc.replace_hifiberry_board(CONFIG.replace("#dtoverlay=hifiberry-amp3\n", ""), "amp3")
        self.assertEqual(active(config), ["dtoverlay=hifiberry-amp3"])
        self.assertLess(config.index("dtoverlay=hifiberry-amp3"), config.index(bc.HIFIBERRY_END))

    def test_broken_markers(self):
        with self.assertRaises(ValueError):
            bc.replace_hifiberry_board(CONFIG.replace(bc.HIFIBERRY_END + "\n", ""), "dac")

    def test_refused_boards(self):
        with mock.patch.object(bc, "write_config_txt") as write:
            for board in ("nope", "", "dac\ndtoverlay=x"):
                with self.assertRaises(ValueError):
                    bc.set_hifiberry_board(board)
            with mock.patch.object(bc, "get_pi_model", return_value="pi4"), self.assertRaises(ValueError):
                bc.set_hifiberry_board("dac8x")
            write.assert_not_called()

    def test_client_lists_the_same_boards(self):
        source = (PACKAGES / "client/src/pages/setup/HifiberryBoard.svelte").read_text()
        self.assertEqual(sorted(re.findall(r'value: "([\w-]+)", label', source)), sorted(bc.hifiberry_boards()))


class HdmiModesTest(unittest.TestCase):

    def test_every_mode_is_read_back(self):
        for mode in (bc.HDMI_AUTO, *bc.HDMI_MODES):
            cmdline = bc.replace_cmdline_values("console=tty1 rootwait\n", bc.hdmi_cmdline(mode))
            self.assertEqual(bc.video_mode_from_cmdline(cmdline), {"videoOutput": "HDMI", "mode": mode})

    def test_kernel_values(self):
        for mode, value in {
                "1080p60": "1920x1080M@60D",
                "1080i50": "1920x1080M@50iD",
                "1920x1200p60": "1920x1200MR@60D",
                "1920x1200p50": "1920x1200M@50D",
                "2560x1440p60": "2560x1440MR@60D",
                "1024x768p25": "1024x768M@25D",
        }.items():
            self.assertEqual(bc.hdmi_cmdline(mode), ["video=HDMI-A-1:" + value])
        self.assertNotIn("1024x768p24", bc.HDMI_MODES)

    def test_pi3_width_limit(self):
        for model, refused in (("pi3", True), ("pi4", False), ("pi5", False)):
            with mock.patch.object(bc, "get_pi_model", return_value=model):
                bc.video_settings("HDMI", "auto")
                bc.video_settings("HDMI", "1920x1200p60")
                for mode in ("2160p30", "2560x1440p24"):
                    if refused:
                        with self.assertRaises(ValueError):
                            bc.video_settings("HDMI", mode)
                    else:
                        bc.video_settings("HDMI", mode)


if __name__ == "__main__":
    unittest.main()
