import json
import subprocess
from pathlib import Path

from .logging_utils import log_command, logger

# ---------------------------------------------------------------------------
# FFprobe helpers
# ---------------------------------------------------------------------------


def get_duration(file_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]

    log_command(cmd)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True)

        if res.returncode != 0:
            logger.error(
                "ffprobe failed for %s: %s",
                file_path,
                res.stderr.strip(),
            )
            return 0.0

        return float(res.stdout.strip())

    except (ValueError, OSError):
        logger.exception("Could not determine duration: %s", file_path)
        return 0.0


def quick_check_stream_valid(file_path: Path) -> bool:
    """Check whether a readable video stream exists."""

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=codec_name,width,height",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]

    log_command(cmd)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True)

        if res.returncode != 0:
            logger.error("Basic stream check failed: %s", file_path)
            logger.error("%s", res.stderr.strip())
            return False

        return bool(res.stdout.strip())

    except OSError:
        logger.exception("Could not run ffprobe for %s", file_path)
        return False


def check_stream_valid(file_path: Path, decoder="cpu") -> bool:
    """Decode the entire video stream to check for corruption."""

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-v",
        "error",
        *([] if decoder == "cpu" else ["-hwaccel", decoder]),
        "-i",
        str(file_path),
        "-f",
        "null",
        "-",
    ]

    log_command(cmd)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True)

        if res.stderr.strip():
            logger.warning(
                "Deep verification messages for %s:\n%s",
                file_path,
                res.stderr.strip(),
            )

        return res.returncode == 0

    except OSError:
        logger.exception("Deep verification could not run: %s", file_path)
        return False


def get_video_stream_bitrate(file_path: Path) -> int:
    """Return video stream bitrate in bps, or zero if unavailable."""

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=bit_rate",
        "-of",
        "json",
        str(file_path),
    ]

    log_command(cmd)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True)

        if res.returncode != 0:
            logger.warning("Could not read video bitrate: %s", file_path)
            return 0

        streams = json.loads(res.stdout).get("streams", [])

        if not streams:
            return 0

        return int(streams[0].get("bit_rate") or 0)

    except (ValueError, IndexError, json.JSONDecodeError, OSError):
        logger.exception("Failed to parse video bitrate: %s", file_path)
        return 0
