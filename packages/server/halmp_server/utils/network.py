# Network configuration through NetworkManager (nmcli) and raspi-config.
# Commands are always argument lists, never shell strings: values coming from the API
# stay single arguments, whatever characters they hold. Functions that change the
# system raise ValueError on invalid input, and CalledProcessError if a command fails.
import json
import re
import subprocess
import time
import uuid as uuidlib
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path

from .boot_config import CMDLINE_TXT_PATH, is_overlay_active

WIRED_INTERFACE = "eth0"
# Created by systemd/setup_network.sh
WIRED_PROFILE = "eth0"
WIFI_INTERFACE = "wlan0"
WIFI_CONNECTION_TYPE = "802-11-wireless"
# nmcli waits 90 s by default, too long for the web UI. With a rescan (up to 8 s), this has
# to stay below the client's timeout (WIFI_CONNECT_TIMEOUT_MS in Wifi.tsx).
WIFI_CONNECT_WAIT_S = "25"
NMCLI_TIMEOUT = 3
NMCLI_NOT_FOUND = 10
DEFAULT_HOSTNAME = "raspberrypi"
FACTORY_WIRED_IP = "192.168.1.2"
FACTORY_WIRED_NETMASK = "255.255.255.0"

# The player's own Wi-Fi network, run by hostapd through systemd/halmp-hotspot.service
# (NetworkManager's built-in hotspot fails the WPA2 handshake with the Pi 3B's chip on
# Trixie). Its settings file always exists: written with the factory settings at server
# startup when missing, and again by a factory reset.
HOTSPOT_UNIT = "halmp-hotspot.service"
HOSTAPD_CONF = "/etc/hostapd/halmp.conf"
HOTSPOT_IP = "192.168.4.1"
# The SSID gets the end of the Wi-Fi MAC address, so players in one room don't collide
FACTORY_HOTSPOT_SSID_PREFIX = "HAL-MediaPlayer"
FACTORY_HOTSPOT_PASSWORD = "halmediaplayer"
FACTORY_HOTSPOT_BAND = "2.4"
# Band: hostapd hw_mode and channel. Fixed channels: 6 is allowed everywhere, 36 is an
# indoor 5 GHz channel allowed in Europe and the US.
HOTSPOT_BANDS = {"2.4": ("g", "6"), "5": ("a", "36")}
# raspi-config keeps the Wi-Fi country in cmdline.txt, where the kernel reads it at boot
WIFI_COUNTRY_RE = re.compile(r"(?:^|\s)cfg80211\.ieee80211_regdom=([A-Z]{2})(?=\s|$)")
# Same as setup_network.sh, for the hotspot when cmdline.txt holds no country
DEFAULT_WIFI_COUNTRY = "FR"
# Country codes and names, and the kernel's rules for each country
COUNTRY_CODES_PATH = "/usr/share/zoneinfo/iso3166.tab"
REGULATORY_DB_PATH = "/lib/firmware/regulatory.db"
# NetworkManager owned profile of the first hotspot version, removed when found
OLD_HOTSPOT_PROFILE = "halmp-hotspot"
# Time for NetworkManager to take wlan0 back after the hotspot stops
WIFI_MANAGED_WAIT_S = 10

HOSTNAME_LABEL = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def _run(*command):
    return subprocess.run(command,
                          text=True,
                          check=True,
                          capture_output=True).stdout.strip()


def _require_string(value, name):
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"{name} must not contain control characters")
    return value


# Wired

def get_wired_config():
    return {
        **_get_ipv4_config(("id", WIRED_PROFILE), WIRED_INTERFACE),
        "connected": _wired_has_carrier(),
    }


def _wired_has_carrier():
    return _run("nmcli", "-g", "WIRED-PROPERTIES.CARRIER", "device", "show",
                WIRED_INTERFACE) == "on"


# IPv4 settings, shared by wired and Wi-Fi

def _get_ipv4_config(profile, interface):
    """The address mode of a profile, given as ("id", name) or ("uuid", uuid), with
    the addresses it was configured with, or else those the interface has now."""
    # One line per field, an empty one when the field is unset
    method, configured_address, configured_gateway = (_run(
        "nmcli", "-g", "ipv4.method,ipv4.addresses,ipv4.gateway", "connection",
        "show", *profile).split("\n") + ["", ""])[:3]
    if method == "manual" and configured_address:
        # What was configured, so it still shows while the profile is down
        address = IPv4Interface(configured_address.split(",")[0].strip())
        ip_address, netmask = str(address.ip), str(address.netmask)
        gateway = configured_gateway
    else:
        ip_address, netmask = _get_current_address(interface)
        gateway = _get_current_gateway(interface)
    return {
        "DHCPorFixed": "DHCP" if method == "auto" else "Fixed IP",
        "ipAddress": ip_address,
        "netmask": netmask,
        "gateway": gateway,
    }


def _get_current_address(interface):
    links = json.loads(_run("ip", "-j", "-4", "addr", "show", interface))
    addresses = [
        IPv4Interface(f"{address['local']}/{address['prefixlen']}")
        for link in links for address in link.get("addr_info", [])
    ]
    if not addresses:
        return "", ""
    # A link-local address only matters when the interface has nothing else
    address = min(addresses, key=lambda a: a.ip.is_link_local)
    return str(address.ip), str(address.netmask)


def _get_current_gateway(interface):
    routes = json.loads(
        _run("ip", "-j", "-4", "route", "show", "default", "dev", interface))
    return next((route["gateway"] for route in routes if "gateway" in route),
                "")


def _set_wired_ipv4(method, addresses, gateway):
    has_carrier = _wired_has_carrier()
    if not has_carrier and _run("nmcli", "-g", "GENERAL.STATE", "connection",
                                "show", "id", WIRED_PROFILE):
        # Without a cable, DHCP can't be activated and an active fixed address would
        # stay. Deactivating blocks autoconnect until the profile is next modified, so
        # it comes first: the new settings then apply when a cable is plugged.
        _run("sudo", "nmcli", "connection", "down", "id", WIRED_PROFILE)
    _run("sudo", "nmcli", "connection", "modify", "id", WIRED_PROFILE,
         "ipv4.method", method, "ipv4.addresses", addresses, "ipv4.gateway",
         gateway)
    if has_carrier:
        # Doesn't wait: without a DHCP server, activation can last until nmcli
        # gives up (90 s), and a new address can cut off the client anyway
        _run("sudo", "nmcli", "--wait", "0", "connection", "up", "id",
             WIRED_PROFILE)


def set_wired_dhcp():
    # A gateway set here would replace the one given by the DHCP server
    _set_wired_ipv4("auto", "", "")


def set_wired_fixed(ip_address, netmask, gateway=""):
    """gateway is optional: an empty string means none."""
    _set_wired_ipv4("manual", *_parse_fixed_ipv4(ip_address, netmask, gateway))


def _parse_fixed_ipv4(ip_address, netmask, gateway):
    """Checks fixed IP settings, and returns the address with its prefix length and
    the gateway, empty for none, as nmcli takes them."""
    address = IPv4Address(_require_string(ip_address, "IP address"))
    if address.is_unspecified or address.is_multicast or address.is_loopback:
        raise ValueError(f"{address} can't be used as an IP address")
    interface = IPv4Interface(
        f"{address}/{_require_string(netmask, 'Netmask')}")
    gateway = _require_string(gateway, "Gateway").strip()
    if gateway:
        try:
            gateway_address = IPv4Address(gateway)
        except ValueError:
            raise ValueError("Incorrect gateway format") from None
        network = interface.network
        if gateway_address not in network:
            raise ValueError(
                f"Gateway {gateway_address} is outside the {network} network "
                f"set by the IP address and netmask")
        if gateway_address == address:
            raise ValueError(
                f"Gateway {gateway_address} can't be the player's own address")
        # /31 and /32 networks have no network or broadcast address
        if network.prefixlen < 31:
            if gateway_address == network.network_address:
                raise ValueError(
                    f"Gateway {gateway_address} is the network address of "
                    f"{network}, not a device")
            if gateway_address == network.broadcast_address:
                raise ValueError(
                    f"Gateway {gateway_address} is the broadcast address of "
                    f"{network}, not a device")
        gateway = str(gateway_address)
    return interface.with_prefixlen, gateway


# Wi-Fi

def _check_ssid_and_password(ssid, password):
    _require_string(ssid, "SSID")
    _require_string(password, "Password")
    if not 1 <= len(ssid.encode()) <= 32:
        raise ValueError("SSID must be 1 to 32 bytes long")
    if password and not 8 <= len(password) <= 64:
        raise ValueError("Password must be 8 to 64 characters long, or empty for an open network")


def connect_wifi(ssid, password, hidden, fixed_ipv4=None):
    """Joins a network, leaving Off or Hotspot mode. password is empty for an open network.
    fixed_ipv4 is None for DHCP, or (ip_address, netmask, gateway), gateway being optional:
    an empty string means none."""
    _check_ssid_and_password(ssid, password)
    if not isinstance(hidden, bool):
        raise ValueError("Hidden must be true or false")
    if fixed_ipv4 is not None:
        fixed_ipv4 = _parse_fixed_ipv4(*fixed_ipv4)
    # The chip can't scan or join a network while it runs the hotspot
    was_hotspot = _is_hotspot_active()
    _stop_hotspot()
    set_wifi_active(True)
    _wait_wifi_managed()
    # With a profile already saved for this SSID, nmcli tries to update it and fails with
    # "802-11-wireless-security.key-mgmt: property is missing"
    _delete_wifi_profiles(ssid)
    try:
        if fixed_ipv4 is None:
            _connect_wifi_dhcp(ssid, password, hidden)
        else:
            _connect_wifi_fixed(ssid, password, hidden, *fixed_ipv4)
    except (subprocess.CalledProcessError, ValueError) as e:
        # Don't keep a profile holding a password that doesn't work
        _delete_wifi_profiles(ssid)
        if was_hotspot:
            # Keeps the player reachable the way it was
            _restart_hotspot_after_failure()
        if isinstance(e, ValueError):
            raise
        message = _wifi_connect_failure_message(e, ssid, password)
        if message:
            raise ValueError(message) from e
        raise


def _connect_wifi_dhcp(ssid, password, hidden):
    command = ("sudo", "nmcli", "--wait", WIFI_CONNECT_WAIT_S, "device", "wifi",
               "connect", ssid, *(("password", password) if password else ()),
               "hidden", "yes" if hidden else "no")
    try:
        _run(*command)
    except subprocess.CalledProcessError as e:
        if e.returncode != NMCLI_NOT_FOUND:
            raise
        # nmcli only looks at the latest scan, which can miss a network in range
        _rescan_wifi()
        _run(*command)


def _connect_wifi_fixed(ssid, password, hidden, addresses, gateway):
    # "device wifi connect" always sets up DHCP, and fails on a network without a
    # DHCP server before the address could be changed: the profile is made here.
    if hidden:
        # Not in the scan list, so there's nothing to tell WPA3 from WPA2
        key_mgmt = "wpa-psk" if password else None
    else:
        security = _get_wifi_security(ssid)
        if security is None:
            _rescan_wifi()
            security = _get_wifi_security(ssid)
        if security is None:
            raise ValueError(_wifi_not_found_message(ssid))
        if security in ("", "--"):
            # Open. A password given anyway isn't used, like with "device wifi connect"
            key_mgmt = None
        elif not password:
            raise ValueError(_wifi_password_needed_message(ssid))
        else:
            # Like "device wifi connect": WPA2 when the network takes it, even alongside
            # WPA3, as some Wi-Fi chips don't do WPA3
            key_mgmt = "sae" if "WPA3" in security and not re.search(
                r"WPA[12]", security) else "wpa-psk"
    security_settings = () if key_mgmt is None else (
        "802-11-wireless-security.key-mgmt", key_mgmt,
        "802-11-wireless-security.psk", password)
    uuid = str(uuidlib.uuid4())
    _run("sudo", "nmcli", "connection", "add", "type", "wifi", "con-name", ssid,
         "connection.uuid", uuid, "ifname", WIFI_INTERFACE, "ssid", ssid,
         "802-11-wireless.hidden", "yes" if hidden else "no",
         *security_settings, "ipv4.method", "manual",
         "ipv4.addresses", addresses, "ipv4.gateway", gateway)
    _run("sudo", "nmcli", "--wait", WIFI_CONNECT_WAIT_S, "connection", "up",
         "uuid", uuid)


def _get_wifi_security(ssid):
    """The security of a network in the latest scan, like "WPA2 WPA3", empty when it is
    open, or None if it isn't there."""
    # No escaping: SECURITY is the last field, so an SSID holding a ":" still splits
    # right from the end
    for line in _run("nmcli", "--escape", "no", "-t", "-f", "SSID,SECURITY",
                     "device", "wifi", "list").splitlines():
        scanned_ssid, _, security = line.rpartition(":")
        if scanned_ssid == ssid:
            return security
    return None


def _rescan_wifi():
    try:
        # Waits for the scan to finish, unlike "device wifi rescan"
        _run("sudo", "nmcli", "-f", "SSID", "device", "wifi", "list", "--rescan",
             "yes")
    except subprocess.CalledProcessError as e:
        # Connecting again will report what's wrong
        print(f"Wi-Fi rescan failed: {e.stderr}")


def _wifi_connect_failure_message(error, ssid, password):
    """A clear message for the usual failures, or None to keep nmcli's own."""
    if error.returncode == NMCLI_TIMEOUT:
        return f"Timed out while connecting to {ssid}."
    if error.returncode == NMCLI_NOT_FOUND:
        return _wifi_not_found_message(ssid)
    # No exit code for this one. NetworkManager asks for a new password when the network
    # refuses the one given, and nmcli can't ask, as it isn't run interactively.
    stderr = error.stderr or ""
    if "Secrets were required" in stderr:
        if not password:
            return _wifi_password_needed_message(ssid)
        return f"Could not connect to {ssid}: the network refused the password."
    # From "connection up", for a hidden network with a fixed IP
    if "network could not be found" in stderr:
        return _wifi_not_found_message(ssid)
    return None


def _wifi_not_found_message(ssid):
    return f"Wi-Fi network {ssid} not found. Check its name and that it is in range."


def _wifi_password_needed_message(ssid):
    return f"{ssid} isn't an open network: it needs a password."


def _wifi_profile_uuids():
    lines = _run("nmcli", "-t", "-f", "TYPE,UUID", "connection",
                 "show").splitlines()
    return [
        uuid for connection_type, uuid in (line.split(":") for line in lines)
        if connection_type == WIFI_CONNECTION_TYPE
    ]


def _delete_wifi_profiles(ssid):
    for uuid in _wifi_profile_uuids():
        if _get_profile_ssid(uuid) == ssid:
            _run("sudo", "nmcli", "connection", "delete", "uuid", uuid)


def _get_profile_ssid(uuid):
    # No escaping: there is a single field, and an SSID can hold a ":"
    return _run("nmcli", "--escape", "no", "-g", "802-11-wireless.ssid",
                "connection", "show", "uuid", uuid)


def is_wifi_active():
    return _run("nmcli", "radio", "wifi") == "enabled"


def set_wifi_active(active):
    _run("sudo", "nmcli", "radio", "wifi", "on" if active else "off")


def get_current_wifi():
    """The SSID of the network the player is connected to, empty when none, and its
    IPv4 settings, those of a DHCP connection without address when there is none."""
    # Asks the active profile rather than the scan list, which may not name a hidden network
    for line in _run("nmcli", "-t", "-f", "TYPE,STATE,UUID", "connection",
                     "show", "--active").splitlines():
        connection_type, state, uuid = line.split(":")
        if connection_type == WIFI_CONNECTION_TYPE and state == "activated":
            return {
                "SSID": _get_profile_ssid(uuid),
                **_get_ipv4_config(("uuid", uuid), WIFI_INTERFACE),
            }
    return {
        "SSID": "",
        "DHCPorFixed": "DHCP",
        "ipAddress": "",
        "netmask": "",
        "gateway": "",
    }


def forget_known_wifis():
    """Forget the networks the player joins and turn Wi-Fi off. The hotspot settings are kept."""
    set_wifi_off()
    # By UUID: profile names are usually SSIDs, which can hold spaces
    for uuid in _wifi_profile_uuids():
        _run("sudo", "nmcli", "connection", "delete", "uuid", uuid)


def get_wifi_mode():
    """ "off", "hotspot", or "join" (joining or joined a network, or trying to) """
    if _is_hotspot_active():
        return "hotspot"
    return "join" if is_wifi_active() else "off"


def set_wifi_off():
    _stop_hotspot()
    set_wifi_active(False)


# Wi-Fi country

def get_wifi_country():
    """The two-letter country code set in cmdline.txt, empty when there is none."""
    match = WIFI_COUNTRY_RE.search(Path(CMDLINE_TXT_PATH).read_text())
    return match.group(1) if match else ""


def _regulatory_db_countries(db):
    """The country codes in the kernel's binary regulatory.db: an 8 byte header, then 4
    bytes per country (its code and where its rules are), up to a null entry."""
    countries = set()
    if db[:4] != b"RGDB":
        raise ValueError("Unknown regulatory.db format")
    for i in range(8, len(db) - 3, 4):
        if db[i:i + 4] == bytes(4):
            break
        countries.add(db[i:i + 2].decode("ascii", "replace"))
    return countries


def get_wifi_countries():
    """The country codes that can be chosen: those raspi-config takes, and the kernel knows."""
    codes = [line.split("\t")[0] for line in Path(COUNTRY_CODES_PATH).read_text().splitlines()
             if line and not line.startswith("#")]
    try:
        known = _regulatory_db_countries(Path(REGULATORY_DB_PATH).read_bytes())
    except (OSError, ValueError) as e:
        print(f"Could not read the Wi-Fi countries: {e}")
        return codes
    return [code for code in codes if code in known]


def set_wifi_country(country):
    """Applied right away, which restarts the hotspot when it runs."""
    _require_string(country, "Country")
    if country not in get_wifi_countries():
        raise ValueError(f"Unknown Wi-Fi country {country}")
    if is_overlay_active():
        # /boot stays writable then: see boot_config.py
        raise RuntimeError("Changes disabled while Overlay FS active")
    previous = get_wifi_country()
    mode = get_wifi_mode()
    _apply_wifi_country(country, mode)
    if mode != "hotspot":
        return
    try:
        _start_hotspot()
    except ValueError as e:
        # The 5 GHz channel isn't allowed everywhere
        _apply_wifi_country(previous or DEFAULT_WIFI_COUNTRY, mode)
        _restart_hotspot_after_failure()
        raise ValueError("The hotspot could not start with this country's rules, so the country "
                         "was not changed. If the hotspot uses 5 GHz, switch it to 2.4 GHz "
                         "first.") from e


def _apply_wifi_country(country, mode):
    try:
        _run("sudo", "raspi-config", "nonint", "do_wifi_country", country)
    finally:
        # raspi-config turns Wi-Fi on
        if mode == "off":
            set_wifi_active(False)
    if _hostapd_conf_exists():
        # The hotspot's settings hold the country too
        settings = _read_hostapd_conf()
        _write_hostapd_conf(settings["SSID"], settings["password"], settings["band"])


# Hotspot

def _is_hotspot_active():
    # Exit code 0 only when active: not an error otherwise
    return subprocess.run(["systemctl", "is-active", "--quiet", HOTSPOT_UNIT]).returncode == 0


def _wait_wifi_managed():
    """Waits for NetworkManager to have wlan0 back after the hotspot stopped."""
    for _ in range(WIFI_MANAGED_WAIT_S * 2):
        state = _run("nmcli", "-g", "GENERAL.STATE", "device", "show", WIFI_INTERFACE)
        if not state.startswith(("10 ", "20 ")):  # unmanaged, unavailable
            return
        time.sleep(0.5)


def supports_5ghz():
    try:
        return _run("nmcli", "-g", "WIFI-PROPERTIES.5GHZ", "device", "show",
                    WIFI_INTERFACE) == "yes"
    except subprocess.CalledProcessError:
        return False


def _factory_hotspot_ssid():
    try:
        mac = Path(f"/sys/class/net/{WIFI_INTERFACE}/address").read_text()
    except OSError:
        return FACTORY_HOTSPOT_SSID_PREFIX
    return f"{FACTORY_HOTSPOT_SSID_PREFIX}-{mac.strip().replace(':', '')[-4:].upper()}"


def _check_hotspot_password(password):
    # hostapd takes 8 to 63 printable ASCII characters as a passphrase
    _require_string(password, "Password")
    if not 8 <= len(password) <= 63 or any(not 32 <= ord(c) <= 126 for c in password):
        raise ValueError("Password must be 8 to 63 characters long, without accents or "
                         "special letters")


def hostapd_conf(ssid, password, band, country):
    hw_mode, channel = HOTSPOT_BANDS[band]
    return "\n".join([
        "# HAL Media Player hotspot, written by the server (utils/network.py).",
        "# Change it from the web UI.",
        f"interface={WIFI_INTERFACE}",
        "driver=nl80211",
        # Hex: any SSID, whatever characters it holds
        f"ssid2={ssid.encode().hex()}",
        f"country_code={country}",
        "ieee80211d=1",
        f"hw_mode={hw_mode}",
        f"channel={channel}",
        "ieee80211n=1",
        "wmm_enabled=1",
        "auth_algs=1",
        # WPA2 with AES only
        "wpa=2",
        "wpa_key_mgmt=WPA-PSK",
        "rsn_pairwise=CCMP",
        f"wpa_passphrase={password}",
    ]) + "\n"


def parse_hostapd_conf(text):
    values = dict(line.split("=", 1) for line in text.splitlines()
                  if "=" in line and not line.startswith("#"))
    return {
        "SSID": bytes.fromhex(values.get("ssid2", "")).decode("utf-8", "replace"),
        "password": values.get("wpa_passphrase", ""),
        "band": "5" if values.get("hw_mode") == "a" else "2.4",
    }


def _hostapd_conf_exists():
    return Path(HOSTAPD_CONF).exists()


def _write_hostapd_conf(ssid, password, band):
    if not _hostapd_conf_exists():
        # Created empty first: only root reads it, as it holds the password
        _run("sudo", "install", "-m", "600", "/dev/null", HOSTAPD_CONF)
    subprocess.run(["sudo", "tee", HOSTAPD_CONF],
                   input=hostapd_conf(ssid, password, band,
                                      get_wifi_country() or DEFAULT_WIFI_COUNTRY),
                   text=True,
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE,
                   check=True)


def _read_hostapd_conf():
    # sudo: the file holds the password, so only root reads it
    return parse_hostapd_conf(_run("sudo", "cat", HOSTAPD_CONF))


def _write_factory_hotspot():
    _write_hostapd_conf(_factory_hotspot_ssid(), FACTORY_HOTSPOT_PASSWORD,
                        FACTORY_HOTSPOT_BAND)


def _start_hotspot():
    """Starts the hotspot, or restarts it to apply new settings, and keeps it at boot."""
    _run("sudo", "systemctl", "enable", HOTSPOT_UNIT)
    try:
        # Fails when hostapd can't start the access point
        _run("sudo", "systemctl", "restart", HOTSPOT_UNIT)
    except subprocess.CalledProcessError as e:
        _run("sudo", "systemctl", "disable", HOTSPOT_UNIT)
        raise ValueError("The hotspot could not start. Check its settings, or the "
                         "player's log (journalctl -u halmp-hotspot).") from e


def _stop_hotspot():
    enabled = subprocess.run(["systemctl", "is-enabled", "--quiet",
                              HOTSPOT_UNIT]).returncode == 0
    if enabled or _is_hotspot_active():
        # Not started again at boot. The unit gives wlan0 back to NetworkManager.
        _run("sudo", "systemctl", "disable", "--now", HOTSPOT_UNIT)


def _restart_hotspot_after_failure():
    try:
        _start_hotspot()
    except (subprocess.CalledProcessError, ValueError) as e:
        print(f"Could not restart the hotspot: {e}")


def _remove_old_hotspot_profile():
    """The first hotspot version used a NetworkManager profile."""
    try:
        _run("sudo", "nmcli", "connection", "delete", "id", OLD_HOTSPOT_PROFILE)
    except subprocess.CalledProcessError:
        # Not there: the usual case
        pass


def ensure_hotspot():
    """Writes the factory settings when there are none, as on a new install. The hotspot
    is started then, unless Wi-Fi is already connected to a network (a player updated from
    a version without hotspot keeps its connection)."""
    had_old_profile = subprocess.run(
        ["nmcli", "-g", "connection.uuid", "connection", "show", "id",
         OLD_HOTSPOT_PROFILE], capture_output=True).returncode == 0
    if had_old_profile:
        _remove_old_hotspot_profile()
    if _hostapd_conf_exists():
        return
    _write_factory_hotspot()
    if had_old_profile or not get_current_wifi()["SSID"]:
        _start_hotspot()


def reset_hotspot():
    """Factory settings, started."""
    _write_factory_hotspot()
    _start_hotspot()


def get_hotspot():
    settings = _read_hostapd_conf()
    return {
        **settings,
        "supports5GHz": supports_5ghz(),
        "address": HOTSPOT_IP,
        "isFactoryPassword": settings["password"] == FACTORY_HOTSPOT_PASSWORD,
    }


def set_hotspot(ssid, password, band):
    """Saves the hotspot settings and switches Wi-Fi to Hotspot mode."""
    _require_string(ssid, "SSID")
    if not 1 <= len(ssid.encode()) <= 32:
        raise ValueError("SSID must be 1 to 32 bytes long")
    _check_hotspot_password(password)
    if band not in HOTSPOT_BANDS:
        raise ValueError("Band must be 2.4 or 5")
    if band == "5" and not supports_5ghz():
        raise ValueError("This Raspberry Pi's Wi-Fi has no 5 GHz band")
    _write_hostapd_conf(ssid, password, band)
    _start_hotspot()


# Hostname

def get_hostname():
    return "".join(Path("/etc/hostname").read_text().split())


def set_hostname(hostname):
    _require_string(hostname, "Hostname")
    if len(hostname) > 253 or not all(
            HOSTNAME_LABEL.fullmatch(label) for label in hostname.split(".")):
        raise ValueError("Incorrect hostname format")
    _run("sudo", "raspi-config", "nonint", "do_hostname", hostname)
