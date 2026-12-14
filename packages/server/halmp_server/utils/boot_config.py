# Read and write the Raspberry Pi boot files (/boot/firmware on Bookworm and later).
# The server only owns a marked block at the end of config.txt and a few values in
# cmdline.txt; the rest (stock defaults, HiFiBerry overlays, PARTUUID, manual edits)
# is left untouched.
import re
import subprocess
from pathlib import Path

CONFIG_TXT_PATH = "/boot/firmware/config.txt"
CMDLINE_TXT_PATH = "/boot/firmware/cmdline.txt"

MANAGED_BEGIN = "# --- HALMP managed: begin (rewritten by HAL Media Player, do not edit) ---"
MANAGED_END = "# --- HALMP managed: end ---"

# cmdline.txt values owned by the server: any value starting with one of these is replaced
MANAGED_CMDLINE_PREFIXES = ("video=HDMI-A-1:", "video=Composite-1:", "vc4.tv_norm=")

BOOT_CONFIGS_PATH = Path(__file__).parents[1] / "resources" / "boot_configs"

# config.txt fragments (each starts in [all]) and cmdline.txt values for each video mode
VIDEO_MODES = {
    "HDMI": {
        "fragments": ["common.txt"],
        "cmdline": [],
    },
    "HDMIForce1080p60": {
        # D forces the output on even if no display is detected (was hdmi_force_hotplug)
        "fragments": ["common.txt"],
        "cmdline": ["video=HDMI-A-1:1920x1080M@60D"],
    },
    "CompositePAL": {
        "fragments": ["common.txt", "composite.txt"],
        "cmdline": ["vc4.tv_norm=PAL", "video=Composite-1:720x576@50ie"],
    },
    "CompositeNTSC": {
        "fragments": ["common.txt", "composite.txt"],
        "cmdline": ["vc4.tv_norm=NTSC", "video=Composite-1:720x480@60ie"],
    },
}
COMPOSITE_MODES = ("CompositePAL", "CompositeNTSC")


# SoC of each supported model. BCM2712 covers Pi 5, Pi 500 and CM5
PI_MODELS = {b"brcm,bcm2712": "pi5", b"brcm,bcm2711": "pi4", b"brcm,bcm2837": "pi3"}


def get_pi_model() -> str:
    try:
        with open("/proc/device-tree/compatible", "rb") as f:
            compatible = f.read()
    except OSError:
        # Not running on a Pi (development machine)
        return "unknown"
    for soc, model in PI_MODELS.items():
        if soc in compatible:
            return model
    return "unknown"


def is_pi5() -> bool:
    return get_pi_model() == "pi5"


def format_pi_name(model: str) -> str:
    # "Raspberry Pi 3 Model B Plus Rev 1.3" -> "Raspberry Pi 3B+"
    name = re.sub(r"\s+Rev\s+\S+$", "", model.strip())
    name = re.sub(r"\s+Model\s+([A-Z])", r"\1", name)
    name = name.replace("Compute Module ", "CM")
    return re.sub(r"\s+Plus\b", "+", name)


def ram_from_cpuinfo(cpuinfo: str) -> str | None:
    # Revision code: bit 23 marks the new format, bits 20-22 hold the RAM size.
    # More exact than MemTotal, which leaves out what the kernel and GPU reserve.
    match = re.search(r"^Revision\s*:\s*([0-9a-fA-F]+)\s*$", cpuinfo, re.MULTILINE)
    if match is None:
        return None
    revision = int(match.group(1), 16)
    if not revision & (1 << 23):
        return None
    megabytes = 256 << ((revision >> 20) & 0b111)
    return f"{megabytes // 1024} GB" if megabytes >= 1024 else f"{megabytes} MB"


def get_pi_name() -> str | None:
    """ Full board name with its RAM, or None when not running on a Pi """
    try:
        with open("/proc/device-tree/model", "rb") as f:
            model = f.read().rstrip(b"\x00").decode("utf-8", "ignore")
    except OSError:
        return None
    if not model.startswith("Raspberry Pi"):
        return None
    name = format_pi_name(model)
    try:
        with open("/proc/cpuinfo") as f:
            ram = ram_from_cpuinfo(f.read())
    except OSError:
        ram = None
    return f"{name} · {ram}" if ram else name


def default_audio_output() -> str:
    # The Pi 5 has no analog jack
    return "HDMI" if is_pi5() else "jack"


HIFIBERRY_OVERLAY_RE = re.compile(r"^\s*dtoverlay\s*=\s*hifiberry-", re.IGNORECASE)


def has_hifiberry_overlay() -> bool | None:
    """ Whether config.txt loads a HiFiBerry overlay (an uncommented dtoverlay=hifiberry-... line).
    None when config.txt can't be read (not running on a Pi). """
    try:
        with open(CONFIG_TXT_PATH, 'r') as f:
            return any(HIFIBERRY_OVERLAY_RE.match(line) for line in f)
    except OSError:
        return None


def is_overlay_active() -> bool:
    # raspi-config prints 0 when the root filesystem is currently an overlay
    result = subprocess.run(['sudo', 'raspi-config', 'nonint', 'get_overlay_now'],
                            text=True,
                            capture_output=True,
                            check=True)
    return result.stdout.strip() == "0"


def _sudo_tee(path: str, txt: str):
    # /boot stays writable under the overlay, but its changes would persist while
    # everything else is discarded at reboot, so settings are frozen as a whole
    if is_overlay_active():
        raise RuntimeError("Changes disabled while Overlay FS active")
    # sudo tee on this exact path is what /etc/sudoers.d/halmp allows
    subprocess.run(['sudo', 'tee', path],
                   input=txt,
                   text=True,
                   stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE,
                   check=True)


def write_config_txt(txt: str):
    _sudo_tee(CONFIG_TXT_PATH, txt)


def replace_managed_block(config: str, block: str) -> str:
    """Return config with the managed block replaced by block, appended if missing."""
    lines = config.splitlines()
    begins = [i for i, line in enumerate(lines) if line.strip() == MANAGED_BEGIN]
    ends = [i for i, line in enumerate(lines) if line.strip() == MANAGED_END]

    # Wrapped in [all] so a filter like [pi5] before the block can't capture it,
    # and a filter inside the block doesn't leak into lines after it
    managed = [MANAGED_BEGIN, "[all]", *block.strip("\n").splitlines(), "[all]", MANAGED_END]

    if not begins and not ends:
        while lines and lines[-1].strip() == "":
            lines.pop()
        if lines:
            lines.append("")
        lines += managed
    elif len(begins) == 1 and len(ends) == 1 and begins[0] < ends[0]:
        lines[begins[0]:ends[0] + 1] = managed
    else:
        raise ValueError("config.txt has broken HALMP managed markers, fix them by hand")

    return "\n".join(lines) + "\n"


def replace_cmdline_values(cmdline: str, values: list) -> str:
    """Return cmdline with the server-owned values replaced by values, everything else kept in order."""
    if "\"" in cmdline or "\n" in cmdline.strip():
        # Quoted values or several lines: splitting on spaces would corrupt them
        raise ValueError("cmdline.txt has an unexpected format, fix it by hand")
    kept = [v for v in cmdline.split() if not v.startswith(MANAGED_CMDLINE_PREFIXES)]
    return " ".join(kept + values) + "\n"


def apply_video_mode(mode: str):
    if mode not in VIDEO_MODES:
        raise ValueError("Unknown video mode %s" % mode)
    if mode in COMPOSITE_MODES and is_pi5():
        raise ValueError("Composite output is not supported on Raspberry Pi 5")

    video_mode = VIDEO_MODES[mode]
    block = "\n".join((BOOT_CONFIGS_PATH / f).read_text() for f in video_mode["fragments"])

    with open(CONFIG_TXT_PATH, 'r') as f:
        config = replace_managed_block(f.read(), block)
    with open(CMDLINE_TXT_PATH, 'r') as f:
        cmdline = replace_cmdline_values(f.read(), video_mode["cmdline"])

    # Both files are checked above before either is written
    write_config_txt(config)
    _sudo_tee(CMDLINE_TXT_PATH, cmdline)
