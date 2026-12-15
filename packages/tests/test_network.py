"""Tests the Wi-Fi country and open networks in utils/network.py, with every command faked:
uv run --project packages/server python packages/tests/test_network.py"""
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).parents[1] / "server/halmp_server"
# As a package of its own: importing halmp_server itself isn't needed
package = types.ModuleType("halmp_utils")
package.__path__ = [str(SERVER / "utils")]
sys.modules["halmp_utils"] = package
from halmp_utils import network  # noqa: E402

COUNTRIES = "# comment\nBD\tBangladesh\nFR\tFrance\nGB\tBritain (UK)\nXX\tNot in regulatory.db\n"
REGULATORY_DB = b"RGDB" + struct.pack(">I", 20) + b"".join(
    code + b"\x00\x10" for code in (b"00", b"BD", b"FR", b"GB")) + bytes(4) + b"XX\x00\x10"


class FakePlayer:
    """Stands for the commands run by network.py, and records them."""

    def __init__(self, folder, mode="join", scan="", hotspot_refuses=()):
        self.cmdline = folder / "cmdline.txt"
        self.cmdline.write_text("console=tty1 root=PARTUUID=1 cfg80211.ieee80211_regdom=FR rootwait\n")
        self.hostapd = folder / "halmp.conf"
        self.hostapd.write_text(network.hostapd_conf("Lobby", "pass=word1", "5", "FR"))
        self.mode = mode
        self.scan = scan
        self.hotspot_refuses = hotspot_refuses
        self.commands = []

    def country_in_hostapd(self):
        return self.hostapd.read_text().split("country_code=")[1][:2]

    def run(self, command, input=None, **_):
        command = [c for c in command if c != "sudo"]
        self.commands.append(command)
        out, code = "", 0
        if command[:2] == ["systemctl", "is-active"]:
            code = 0 if self.mode == "hotspot" else 3
        elif command[:2] == ["systemctl", "is-enabled"]:
            code = 0 if self.mode == "hotspot" else 1
        elif command[:2] == ["systemctl", "restart"]:
            self.mode = "hotspot"
            if self.country_in_hostapd() in self.hotspot_refuses:
                self.mode, code = "join", 1
        elif command[:2] == ["systemctl", "disable"]:
            self.mode = "join"
        elif command == ["nmcli", "radio", "wifi"]:
            out = "disabled" if self.mode == "off" else "enabled"
        elif command[:3] == ["nmcli", "radio", "wifi"]:
            self.mode = "join" if command[3] == "on" else "off"
        elif command[:3] == ["raspi-config", "nonint", "do_wifi_country"]:
            self.cmdline.write_text(f"console=tty1 rootwait cfg80211.ieee80211_regdom={command[3]}\n")
            if self.mode == "off":
                self.mode = "join"
        elif command[0] == "cat":
            out = self.hostapd.read_text()
        elif command[0] == "tee":
            self.hostapd.write_text(input)
        elif "GENERAL.STATE" in command:
            out = "30 (disconnected)"
        elif "SSID,SECURITY" in command:
            out = self.scan
        if code and _.get("check"):
            raise subprocess.CalledProcessError(code, command, stderr="failed")
        return subprocess.CompletedProcess(command, code, stdout=out, stderr="")


class NetworkTest(unittest.TestCase):

    def player(self, **options):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        folder = Path(folder.name)
        player = FakePlayer(folder, **options)
        (folder / "iso3166.tab").write_text(COUNTRIES)
        (folder / "regulatory.db").write_bytes(REGULATORY_DB)
        for name, value in {
                "CMDLINE_TXT_PATH": str(player.cmdline),
                "HOSTAPD_CONF": str(player.hostapd),
                "COUNTRY_CODES_PATH": str(folder / "iso3166.tab"),
                "REGULATORY_DB_PATH": str(folder / "regulatory.db"),
                "is_overlay_active": lambda: False,
        }.items():
            self.patch(network, name, value)
        self.patch(network.subprocess, "run", player.run)
        return player

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    # Country

    def test_countries(self):
        self.player()
        self.assertEqual(network.get_wifi_countries(), ["BD", "FR", "GB"])
        self.assertEqual(network.get_wifi_country(), "FR")

    def test_no_country(self):
        self.player().cmdline.write_text("console=tty1\n")
        self.assertEqual(network.get_wifi_country(), "")

    def test_change_keeps_the_mode_and_hotspot_settings(self):
        for mode in ("off", "join", "hotspot"):
            player = self.player(mode=mode)
            network.set_wifi_country("GB")
            self.assertEqual(player.mode, mode)
            self.assertEqual(network.get_wifi_country(), "GB")
            self.assertEqual(player.hostapd.read_text(), network.hostapd_conf("Lobby", "pass=word1", "5", "GB"))
            restarted = ["systemctl", "restart", network.HOTSPOT_UNIT] in player.commands
            self.assertEqual(restarted, mode == "hotspot")

    def test_hotspot_refused_puts_the_country_back(self):
        player = self.player(mode="hotspot", hotspot_refuses=("BD",))
        with self.assertRaisesRegex(ValueError, "2.4 GHz"):
            network.set_wifi_country("BD")
        self.assertEqual((player.mode, network.get_wifi_country(), player.country_in_hostapd()),
                         ("hotspot", "FR", "FR"))

    def test_refused_countries(self):
        player = self.player()
        for country in ("XX", "fr", "", "00", "FR x", None):
            with self.assertRaises(ValueError):
                network.set_wifi_country(country)
        self.assertEqual(player.commands, [])

    def test_read_only(self):
        player = self.player()
        self.patch(network, "is_overlay_active", lambda: True)
        with self.assertRaises(RuntimeError):
            network.set_wifi_country("GB")
        self.assertEqual(player.commands, [])

    # Open networks

    FIXED = ("192.168.1.5", "255.255.255.0", "")

    def command(self, player, *start):
        return next(c for c in player.commands if [x for x in c if x in start] == list(start))

    def test_dhcp(self):
        for password in ("", "password1"):
            player = self.player()
            network.connect_wifi("Cafe", password, False)
            self.assertEqual("password" in self.command(player, "wifi", "connect"), bool(password))

    def test_fixed_ip(self):
        for security, password, key_mgmt in (("", "", None), ("--", "", None), ("", "password1", None),
                                             ("WPA2", "password1", "wpa-psk"), ("WPA3", "password1", "sae")):
            player = self.player(scan=f"Other:WPA2\nCafe:{security}")
            network.connect_wifi("Cafe", password, False, self.FIXED)
            add = self.command(player, "connection", "add")
            if key_mgmt is None:
                self.assertFalse([a for a in add if "security" in a or a == "password1"])
            else:
                self.assertEqual(add[add.index("802-11-wireless-security.key-mgmt") + 1], key_mgmt)

    def test_fixed_ip_hidden_open(self):
        player = self.player()
        network.connect_wifi("Cafe", "", True, self.FIXED)
        self.assertFalse([a for a in self.command(player, "connection", "add") if "security" in a])

    def test_password_missing(self):
        self.player(scan="Cafe:WPA2")
        with self.assertRaisesRegex(ValueError, "needs a password"):
            network.connect_wifi("Cafe", "", False, self.FIXED)
        error = subprocess.CalledProcessError(4, "nmcli", stderr="Error: Secrets were required, but not provided.")
        self.assertIn("needs a password", network._wifi_connect_failure_message(error, "Cafe", ""))
        self.assertIn("refused the password", network._wifi_connect_failure_message(error, "Cafe", "password1"))

    def test_short_password(self):
        player = self.player()
        with self.assertRaises(ValueError):
            network.connect_wifi("Cafe", "short", False)
        self.assertEqual(player.commands, [])


if __name__ == "__main__":
    unittest.main()
