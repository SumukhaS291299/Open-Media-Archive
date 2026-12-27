import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from .constants import ENCODER_MAP, GIF_EXT
from .ffmpeg import (
    build_decoder_args,
    build_encoder_args,
    build_vulkan_filter_args,
    build_vulkan_setup_args,
)
from .ffprobe import get_duration, get_video_stream_bitrate
from .logging_utils import format_mb, log_command, logger

# ---------------------------------------------------------------------------
# Estimation
# ---------------------------------------------------------------------------


def estimate_cq_file(
    file_path: Path,
    cq: int,
    codec: str,
    encoder: str,
    decoder: str,
    preset: str,
    samples: int = 3,
    sample_seconds: float = 5.0,
    progress_callback: Callable[[str], None] | None = None,
) -> tuple[int, int, float]:
    """
    Estimate output size by encoding real sample clips.

    Returns:
        original_bytes, estimated_total_bytes, savings_percentage
    """

    orig_bytes = file_path.stat().st_size
    duration = get_duration(file_path)

    logger.info("Estimating: %s", file_path)
    logger.info(
        "Original size: %s | Duration: %.2f seconds",
        format_mb(orig_bytes),
        duration,
    )

    if orig_bytes <= 0 or duration <= 0:
        logger.warning("Skipping estimation due to invalid size or duration.")
        return orig_bytes, orig_bytes, 0.0

    is_gif = file_path.suffix.lower() == GIF_EXT
    encoder_name = ENCODER_MAP[codec][encoder]

    offsets = [
        max(
            0.0,
            duration * (i + 1) / (samples + 1) - sample_seconds / 2,
        )
        for i in range(samples)
    ]

    sampled_sec = 0.0
    sampled_bytes = 0
    successful_samples = 0

    with tempfile.TemporaryDirectory(prefix="compressvideo_") as temp_dir:
        for idx, start in enumerate(offsets, start=1):
            seg_len = min(sample_seconds, duration - start)

            if seg_len <= 0:
                continue

            sample_output = Path(temp_dir) / f"sample_{idx}.mkv"

            if progress_callback:
                progress_callback(f"Encoding sample {idx}/{samples} ({start:.1f}s – {start + seg_len:.1f}s)")

            cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
            ]

            if encoder == "vulkan":
                cmd += build_vulkan_setup_args()

            cmd += [
                "-ss",
                f"{start:.2f}",
                "-t",
                f"{seg_len:.2f}",
            ]

            cmd += build_decoder_args(decoder, is_gif)

            cmd += [
                "-i",
                str(file_path),
                "-map",
                "0:v:0",
                "-an",
            ]

            if encoder == "vulkan":
                cmd += build_vulkan_filter_args()

            cmd += build_encoder_args(
                codec,
                encoder,
                cq,
                preset,
                is_gif,
            )

            cmd += [
                "-y",
                str(sample_output),
            ]

            log_command(cmd)

            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                )

                if res.returncode != 0:
                    logger.error(
                        "Sample %s failed for %s:\n%s",
                        idx,
                        file_path,
                        res.stderr.strip(),
                    )

                    if progress_callback:
                        progress_callback(f"Sample {idx}/{samples} failed. See log.")

                    continue

                clip_bytes = sample_output.stat().st_size

                if clip_bytes > 0:
                    sampled_sec += seg_len
                    sampled_bytes += clip_bytes
                    successful_samples += 1

                    logger.info(
                        "Sample %s: %.2f seconds, %s",
                        idx,
                        seg_len,
                        format_mb(clip_bytes),
                    )

                    if progress_callback:
                        progress_callback(f"Sample {idx}/{samples} completed — {format_mb(clip_bytes)}")

            except OSError:
                logger.exception("Could not encode sample %s", idx)

                if progress_callback:
                    progress_callback(f"Sample {idx}/{samples} failed.")

    if sampled_sec <= 0 or sampled_bytes <= 0:
        logger.error("No usable samples were produced for %s", file_path)
        return orig_bytes, orig_bytes, 0.0

    estimated_video_bytes = (sampled_bytes / sampled_sec) * duration

    if is_gif:
        estimated_total_bytes = int(estimated_video_bytes)

    else:
        vid_bps = get_video_stream_bitrate(file_path)

        if vid_bps > 0:
            known_video_bytes = (vid_bps / 8) * duration
        else:
            known_video_bytes = orig_bytes * 0.9

            logger.warning(
                "No video bitrate metadata for %s; assuming 90%% video data.",
                file_path,
            )

        non_video_bytes = max(0.0, orig_bytes - known_video_bytes)

        estimated_total_bytes = int(estimated_video_bytes + non_video_bytes)

    savings_pct = (1.0 - estimated_total_bytes / orig_bytes) * 100.0

    logger.info(
        "Estimate complete: %s -> %s (%.1f%%). Successful samples: %s/%s",
        format_mb(orig_bytes),
        format_mb(estimated_total_bytes),
        savings_pct,
        successful_samples,
        samples,
    )

    return orig_bytes, estimated_total_bytes, savings_pct
