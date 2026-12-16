# Read and write the Raspberry Pi boot files (/boot/firmware on Bookworm and later).
# The server only owns a marked block at the end of config.txt, which HiFiBerry overlay
# is uncommented, and a few values in cmdline.txt; the rest (stock defaults, PARTUUID,
# manual edits) is left untouched.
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

# HDMI signal types: id -> (width, height, refresh in Hz, interlaced). "auto" lets the display decide.
# An interlaced refresh is the field rate (1080i50 = 25 frames, 50 fields per second).
HDMI_MODES = {
    "2160p60": (3840, 2160, 60, False),
    "2160p50": (3840, 2160, 50, False),
    "2160p30": (3840, 2160, 30, False),
    "2160p25": (3840, 2160, 25, False),
    "2160p24": (3840, 2160, 24, False),
    "1080p60": (1920, 1080, 60, False),
    "1080p50": (1920, 1080, 50, False),
    "1080p30": (1920, 1080, 30, False),
    "1080p25": (1920, 1080, 25, False),
    "1080p24": (1920, 1080, 24, False),
    "1080i60": (1920, 1080, 60, True),
    "1080i50": (1920, 1080, 50, True),
    "720p60": (1280, 720, 60, False),
    "720p50": (1280, 720, 50, False),
    "576p50": (720, 576, 50, False),
    "480p60": (720, 480, 60, False),
    "576i50": (720, 576, 50, True),
    "480i60": (720, 480, 60, True),
}
# Computer screens and projectors: "1920x1200p60"...
for _width, _height in ((2560, 1440), (1920, 1200), (1600, 1200), (1280, 1024), (1280, 800), (1024, 768)):
    for _refresh in (60, 50, 30, 25, 24):
        HDMI_MODES[f"{_width}x{_height}p{_refresh}"] = (_width, _height, _refresh, False)
# Its pixel clock (24 MHz) is below the 25 MHz minimum of HDMI
del HDMI_MODES["1024x768p24"]
# Modes asked with reduced blanking, as these screens use. Without it, 1920x1200 takes 193 MHz,
# and the Pi 3 stops at 162.
HDMI_REDUCED_BLANKING = ("2560x1440p60", "1920x1200p60")
# The Pi 3 can't display anything wider
PI3_MAX_WIDTH = 2048
HDMI_AUTO = "auto"

# Composite norms: id -> vc4.tv_norm value and line count (576 = 625 lines/50 Hz, 480 = 525 lines/60 Hz).
# PAL60 has no tv_norm name of its own: the driver uses PAL colour on a 525-line mode for it.
COMPOSITE_NORMS = {
    "PAL": ("PAL", 576),
    "NTSC": ("NTSC", 480),
    "SECAM": ("SECAM", 576),
    "NTSC-J": ("NTSC-J", 480),
    "PAL-M": ("PAL-M", 480),
    "PAL-N": ("PAL-N", 576),
    "PAL60": ("PAL", 480),
}
COMPOSITE_MODELINES = {576: "video=Composite-1:720x576@50ie", 480: "video=Composite-1:720x480@60ie"}


def hdmi_cmdline(mode: str) -> list:
    if mode == HDMI_AUTO:
        return []
    width, height, refresh, interlaced = HDMI_MODES[mode]
    # M: CVT timings if the display's EDID has no matching mode, R: with reduced blanking;
    # D: output on even with no display detected
    timings = "MR" if mode in HDMI_REDUCED_BLANKING else "M"
    return [f"video=HDMI-A-1:{width}x{height}{timings}@{refresh}{'i' if interlaced else ''}D"]


def composite_cmdline(norm: str) -> list:
    tv_norm, lines = COMPOSITE_NORMS[norm]
    return [f"vc4.tv_norm={tv_norm}", COMPOSITE_MODELINES[lines]]


def video_settings(output: str, mode: str):
    """ config.txt fragments (each starts in [all]) and cmdline.txt values for a video setting """
    if output == "HDMI":
        if mode != HDMI_AUTO and mode not in HDMI_MODES:
            raise ValueError("Unknown HDMI mode %s" % mode)
        if mode != HDMI_AUTO and HDMI_MODES[mode][0] > PI3_MAX_WIDTH and get_pi_model() == "pi3":
            raise ValueError("This resolution needs a Raspberry Pi 4 or 5")
        return ["common.txt"], hdmi_cmdline(mode)
    if output == "Composite":
        if mode not in COMPOSITE_NORMS:
            raise ValueError("Unknown composite norm %s" % mode)
        if is_pi5():
            raise ValueError("Composite output is not supported on Raspberry Pi 5")
        return ["common.txt", "composite.txt"], composite_cmdline(mode)
    raise ValueError("Unknown video output %s" % output)


def video_mode_from_cmdline(cmdline: str) -> dict:
    """ The video setting that matches cmdline.txt. mode is None when its values weren't set
    by HAL Media Player (edited by hand) """
    values = sorted(v for v in cmdline.split() if v.startswith(MANAGED_CMDLINE_PREFIXES))
    if not values:
        return {"videoOutput": "HDMI", "mode": HDMI_AUTO}
    for mode in HDMI_MODES:
        if values == sorted(hdmi_cmdline(mode)):
            return {"videoOutput": "HDMI", "mode": mode}
    for norm in COMPOSITE_NORMS:
        if values == sorted(composite_cmdline(norm)):
            return {"videoOutput": "Composite", "mode": norm}
    return {"videoOutput": "Composite" if any("Composite" in v or "tv_norm" in v for v in values) else "HDMI",
            "mode": None}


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


HIFIBERRY_BEGIN = "# --- HiFiBerry ---"
HIFIBERRY_END = "# --- HiFiBerry: end ---"
# An overlay line, commented or not. Groups: the "#" if any, the overlay name without "hifiberry-"
HIFIBERRY_OVERLAY_RE = re.compile(r"^\s*(#?)[\s#]*dtoverlay\s*=\s*hifiberry-([\w-]+)", re.IGNORECASE)
# These need the Pi 5's extra I2S lanes
HIFIBERRY_PI5_BOARDS = ("dac8x",)


def _hifiberry_overlay(line: str, commented: bool) -> str | None:
    match = HIFIBERRY_OVERLAY_RE.match(line)
    if match is None or bool(match.group(1)) != commented:
        return None
    return match.group(2).lower()


def hifiberry_boards() -> list:
    """ The boards that can be chosen: overlay names without "hifiberry-", from the list added to config.txt """
    lines = (BOOT_CONFIGS_PATH / "hifiberry.txt").read_text().splitlines()
    return [board for line in lines if (board := _hifiberry_overlay(line, commented=True))]


def hifiberry_from_config(config: str) -> dict:
    """ configured: whether a HiFiBerry overlay is loaded. board: which one, None when there is none
    or when it was set by hand to something else than one of the known boards """
    active = {board for line in config.splitlines() if (board := _hifiberry_overlay(line, commented=False))}
    board = next(iter(active)) if len(active) == 1 else None
    return {"configured": bool(active), "board": board if board in hifiberry_boards() else None}


def get_hifiberry() -> dict:
    try:
        with open(CONFIG_TXT_PATH, 'r') as f:
            return hifiberry_from_config(f.read())
    except OSError:
        # Not running on a Pi
        return {"configured": None, "board": None}


def replace_hifiberry_board(config: str, board: str | None) -> str:
    """ Return config with only the overlay of board loaded, or no HiFiBerry overlay if board is None.
    Lines are commented and uncommented rather than rewritten, which keeps parameters added by hand. """
    lines = ["#" + line if _hifiberry_overlay(line, commented=False) else line
             for line in config.splitlines()]

    if board is not None:
        stripped = [line.strip() for line in lines]
        if HIFIBERRY_BEGIN not in stripped:
            # Installed before the list existed, or deleted by hand: add it before the managed block
            at = stripped.index(MANAGED_BEGIN) if MANAGED_BEGIN in stripped else len(lines)
            section = (BOOT_CONFIGS_PATH / "hifiberry.txt").read_text().splitlines()
            lines[at:at] = [*([""] if at > 0 and stripped[at - 1] else []), *section, ""]
            stripped = [line.strip() for line in lines]
        begin = stripped.index(HIFIBERRY_BEGIN)
        if HIFIBERRY_END not in stripped[begin:]:
            raise ValueError("config.txt has broken HiFiBerry markers, fix them by hand")
        end = stripped.index(HIFIBERRY_END, begin)

        for i in range(begin, end):
            if _hifiberry_overlay(lines[i], commented=True) == board:
                lines[i] = lines[i].lstrip("# \t")
                break
        else:
            lines.insert(end, f"dtoverlay=hifiberry-{board}")

    return "\n".join(lines).rstrip("\n") + "\n"


def set_hifiberry_board(board: str | None):
    if board is not None:
        if board not in hifiberry_boards():
            raise ValueError("Unknown HiFiBerry board %s" % board)
        if board in HIFIBERRY_PI5_BOARDS and get_pi_model() in ("pi3", "pi4"):
            raise ValueError("This HiFiBerry board needs a Raspberry Pi 5")
    with open(CONFIG_TXT_PATH, 'r') as f:
        config = f.read()
    write_config_txt(replace_hifiberry_board(config, board))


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


def get_video_mode() -> dict:
    with open(CMDLINE_TXT_PATH, 'r') as f:
        return video_mode_from_cmdline(f.read())


def apply_video_mode(output: str, mode: str):
    fragments, cmdline_values = video_settings(output, mode)
    block = "\n".join((BOOT_CONFIGS_PATH / f).read_text() for f in fragments)

    with open(CONFIG_TXT_PATH, 'r') as f:
        config = replace_managed_block(f.read(), block)
    with open(CMDLINE_TXT_PATH, 'r') as f:
        cmdline = replace_cmdline_values(f.read(), cmdline_values)

    # Both files are checked above before either is written
    write_config_txt(config)
    _sudo_tee(CMDLINE_TXT_PATH, cmdline)
