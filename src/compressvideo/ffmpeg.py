import re
import subprocess
from pathlib import Path

import typer
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from .constants import ENCODER_MAP, SUPPORTED_CODECS, SUPPORTED_DECODERS
from .ffprobe import get_duration
from .logging_utils import console, log_command, logger

# ---------------------------------------------------------------------------
# FFmpeg capability detection and validation
# ---------------------------------------------------------------------------


def get_ffmpeg_output(args: list[str]) -> str:
    """Run an FFmpeg information command."""

    try:
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "FFmpeg command failed.")

        return result.stdout + result.stderr

    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Could not execute FFmpeg: {exc}") from exc


def get_available_encoders() -> set[str]:
    """Return encoder names exposed by the installed FFmpeg build."""

    output = get_ffmpeg_output(["-encoders"])

    encoders = set()

    for line in output.splitlines():
        match = re.match(
            r"^\s*[A-Z.]{6}\s+(\S+)",
            line,
        )

        if match:
            encoders.add(match.group(1))

    return encoders


def get_available_decoders() -> set[str]:
    """Return hardware acceleration methods exposed by FFmpeg."""

    output = get_ffmpeg_output(["-hwaccels"])

    decoders = set()

    for line in output.splitlines():
        value = line.strip()

        if value and not value.startswith("Hardware acceleration"):
            decoders.add(value)

    return decoders


def validate_configuration(
    codec: str,
    encoder: str,
    decoder: str,
) -> str:
    """Validate the selected codec, encoder and decoder."""

    codec = codec.lower()
    encoder = encoder.lower()
    decoder = decoder.lower()

    if codec not in SUPPORTED_CODECS:
        raise typer.BadParameter(f"Unsupported codec '{codec}'. Choose: {', '.join(sorted(SUPPORTED_CODECS))}")

    if encoder not in ENCODER_MAP[codec]:
        raise typer.BadParameter(f"Encoder '{encoder}' is not supported for {codec}.")

    if decoder not in SUPPORTED_DECODERS:
        raise typer.BadParameter(f"Unsupported decoder '{decoder}'. Choose: {', '.join(sorted(SUPPORTED_DECODERS))}")

    encoder_name = ENCODER_MAP[codec][encoder]

    available_encoders = get_available_encoders()

    if encoder_name not in available_encoders:
        raise typer.BadParameter(f"FFmpeg does not expose encoder '{encoder_name}'. Check your FFmpeg build.")

    if decoder != "cpu":
        available_decoders = get_available_decoders()

        if decoder not in available_decoders:
            raise typer.BadParameter(f"FFmpeg does not expose hardware decoder '{decoder}'. Check your FFmpeg build.")

    logger.info(
        "Selected configuration: codec=%s encoder=%s (%s) decoder=%s",
        codec,
        encoder,
        encoder_name,
        decoder,
    )

    return encoder_name


# ---------------------------------------------------------------------------
# FFmpeg argument builders
# ---------------------------------------------------------------------------


def build_decoder_args(decoder: str, is_gif: bool = False) -> list[str]:
    """Build input decoding arguments.

    Input decoding is independent of output encoding.
    GIFs always use normal software decoding.
    """

    if is_gif or decoder == "cpu":
        return []

    return ["-hwaccel", decoder]


def map_svtav1_preset(preset: str) -> str:
    """Translate common preset names into SVT-AV1 preset values."""

    mapping = {
        "fast": "8",
        "medium": "6",
        "slow": "4",
        "p1": "13",
        "p2": "11",
        "p3": "10",
        "p4": "8",
        "p5": "6",
        "p6": "4",
        "p7": "2",
    }

    if preset.isdigit() and 0 <= int(preset) <= 13:
        return preset

    if preset.lower() not in mapping:
        raise typer.BadParameter("SVT-AV1 preset must be fast, medium, slow, p1-p7, or 0-13.")

    return mapping[preset.lower()]


def map_amf_quality(preset: str) -> str:
    """Translate common preset names into AMF quality modes."""

    preset = preset.lower()

    if preset in {"fast", "p1", "p2", "p3"}:
        return "speed"

    if preset in {"slow", "p5", "p6", "p7"}:
        return "quality"

    return "balanced"


def build_encoder_args(
    codec: str,
    encoder: str,
    cq: int,
    preset: str,
    is_gif: bool = False,
) -> list[str]:
    """Build encoder-specific output arguments."""

    encoder_name = ENCODER_MAP[codec][encoder]

    if encoder == "nvenc":
        return [
            "-c:v",
            encoder_name,
            "-rc",
            "vbr",
            "-cq",
            str(cq),
            "-preset",
            preset,
            "-spatial-aq",
            "1",
        ]

    if encoder == "qsv":
        return [
            "-c:v",
            encoder_name,
            "-global_quality",
            str(cq),
            "-preset",
            preset,
        ]

    if encoder == "amf":
        return [
            "-c:v",
            encoder_name,
            "-rc",
            "cqp",
            "-qp_i",
            str(cq),
            "-qp_p",
            str(cq),
            "-quality",
            map_amf_quality(preset),
        ]

    if encoder == "cpu":
        if codec == "hevc":
            return [
                "-c:v",
                "libx265",
                "-crf",
                str(cq),
                "-preset",
                preset,
            ]

        return [
            "-c:v",
            "libsvtav1",
            "-crf",
            str(cq),
            "-preset",
            map_svtav1_preset(preset),
        ]

    if encoder == "vulkan":
        return [
            "-c:v",
            encoder_name,
            "-rc_mode",
            "cqp",
            "-qp",
            str(cq),
        ]

    raise ValueError(f"Unsupported encoder: {encoder}")


def build_vulkan_setup_args() -> list[str]:
    """Initialize a Vulkan device for Vulkan hardware encoding."""

    return [
        "-init_hw_device",
        "vulkan=vk:0",
        "-filter_hw_device",
        "vk",
    ]


def build_vulkan_filter_args() -> list[str]:
    """Upload software-decoded frames to Vulkan hardware frames."""

    return [
        "-vf",
        "format=yuv420p,hwupload",
    ]


def validate_vulkan_configuration(codec: str, encoder_name: str) -> None:
    """Warn about Vulkan encoders without exposed quality options."""

    try:
        output = get_ffmpeg_output(["-h", f"encoder={encoder_name}"])

        if not re.search(r"^\s{4,}-", output, re.MULTILINE):
            console.print(
                "[yellow]Warning: This Vulkan encoder exposes no "
                "encoder-specific quality options in FFmpeg help. "
                "The requested CQ and preset may not be applied.[/yellow]"
            )
            logger.warning(
                "No encoder-specific options exposed for %s",
                encoder_name,
            )

    except RuntimeError:
        logger.warning("Could not inspect Vulkan encoder options for %s", codec)


# ---------------------------------------------------------------------------
# FFmpeg execution
# ---------------------------------------------------------------------------


def run_ffmpeg_with_progress(
    cmd: list[str],
    duration: float,
    label: str,
) -> int:
    """Run FFmpeg while displaying progress and logging diagnostics."""

    log_command(cmd)

    time_pattern = re.compile(r"out_time_us=(\d+)")
    error_lines: list[str] = []

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        with Progress(
            SpinnerColumn(),
            TextColumn("[bold cyan]{task.description}"),
            BarColumn(bar_width=28),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        ) as progress:
            task_id = progress.add_task(label, total=100.0)

            assert process.stdout is not None

            for line in process.stdout:
                line = line.strip()

                if not line:
                    continue

                match = time_pattern.search(line)

                if match and duration > 0:
                    current_sec = int(match.group(1)) / 1_000_000
                    pct = min(100.0, (current_sec / duration) * 100)
                    progress.update(task_id, completed=pct)

                elif line.startswith(
                    (
                        "frame=",
                        "fps=",
                        "stream_",
                        "bitrate=",
                        "total_size=",
                        "out_time",
                        "dup_frames=",
                        "drop_frames=",
                        "speed=",
                        "progress=",
                    )
                ):
                    continue

                else:
                    logger.warning("FFmpeg: %s", line)
                    error_lines.append(line)

            returncode = process.wait()

            if returncode == 0:
                progress.update(task_id, completed=100.0)

        if returncode != 0:
            logger.error("FFmpeg exited with code %s", returncode)

            console.print("[red]FFmpeg failed. Latest diagnostics:[/red]")

            for err in error_lines[-5:]:
                console.print(f"  [red]{err}[/red]")

        else:
            logger.info("FFmpeg completed successfully: %s", label)

        return returncode

    except OSError:
        logger.exception("Could not start FFmpeg")
        console.print("[red]Could not start FFmpeg. Check your installation.[/red]")
        return 1


def generate_thumbnail(
    video_path: Path,
    thumbnail_path: Path,
) -> bool:
    """Generate a JPEG thumbnail from the middle of a video."""

    duration = get_duration(video_path)

    if duration <= 0:
        return False

    timestamp = duration * 0.25

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        str(timestamp),
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "scale=640:-2",
        "-q:v",
        "3",
        "-y",
        str(thumbnail_path),
    ]

    log_command(cmd)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            logger.error(
                "Thumbnail generation failed: %s",
                result.stderr.strip(),
            )
            return False

        return thumbnail_path.exists()

    except OSError:
        logger.exception("Could not generate thumbnail.")
        return False
