from pathlib import Path
from typing import Annotated

import typer
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .constants import (
    DEFAULT_COMPRESSED_DIR,
    DEFAULT_TARGET,
    GIF_EXT,
    VIDEO_EXTS,
)
from .estimator import estimate_cq_file
from .ffmpeg import (
    build_decoder_args,
    build_encoder_args,
    build_vulkan_filter_args,
    build_vulkan_setup_args,
    generate_thumbnail,
    run_ffmpeg_with_progress,
    validate_configuration,
    validate_vulkan_configuration,
)
from .ffprobe import (
    check_stream_valid,
    get_duration,
    quick_check_stream_valid,
)
from .files import find_media_files, parse_targets
from .logging_utils import console, format_mb, logger, setup_logging

# ---------------------------------------------------------------------------
# Application setup
# ---------------------------------------------------------------------------

app = typer.Typer(
    help="Batch compress videos and GIFs using selectable FFmpeg encoders.",
    add_completion=False,
)


# ---------------------------------------------------------------------------
# Estimate command
# ---------------------------------------------------------------------------


@app.command()
def estimate(
    target: Annotated[
        str,
        typer.Argument(
            help="Comma-separated file or folder paths.",
        ),
    ] = ".",
    cq: Annotated[
        int,
        typer.Option("--cq", min=1, max=51, help="Target quality value."),
    ] = 25,
    codec: Annotated[
        str,
        typer.Option("--codec", "-c", help="Output codec: hevc or av1."),
    ] = "hevc",
    encoder: Annotated[
        str,
        typer.Option(
            "--encoder",
            "-e",
            help="Output encoder: nvenc, qsv, amf, vulkan, or cpu.",
        ),
    ] = "nvenc",
    decoder: Annotated[
        str,
        typer.Option(
            "--decoder",
            help="Input decoder: cpu, cuda, qsv, or d3d11va.",
        ),
    ] = "cpu",
    preset: Annotated[
        str,
        typer.Option("--preset", "-p", help="Encoder preset."),
    ] = "medium",
    samples: Annotated[
        int,
        typer.Option("--samples", min=1, max=10),
    ] = 5,
    sample_seconds: Annotated[
        float,
        typer.Option("--sample-sec", min=1.0, max=30.0),
    ] = 5.0,
    include_gifs: Annotated[
        bool,
        typer.Option("--gifs/--no-gifs"),
    ] = True,
    recursive: Annotated[
        bool,
        typer.Option("--recursive", "-r"),
    ] = False,
) -> None:
    """Estimate approximate compression savings."""

    setup_logging()

    codec = codec.lower()
    encoder = encoder.lower()
    decoder = decoder.lower()

    encoder_name = validate_configuration(codec, encoder, decoder)

    if encoder == "vulkan":
        validate_vulkan_configuration(codec, encoder_name)

    targets_input = parse_targets(target)

    targets: list[Path] = []

    for base_path in targets_input:
        targets.extend(find_media_files(base_path, recursive, include_gifs))

    targets = sorted(set(targets))

    if not targets:
        console.print("[yellow]No supported media files found.[/yellow]")
        logger.warning("No supported media files found.")
        raise typer.Exit()

    logger.info(
        "Estimate started: %s files | CQ %s | codec=%s | encoder=%s | decoder=%s | preset=%s",
        len(targets),
        cq,
        codec,
        encoder_name,
        decoder,
        preset,
    )

    table = Table(title=f"Estimated Compression (~CQ {cq}, {encoder_name})")

    table.add_column("File", style="cyan")
    table.add_column("Original", justify="right")
    table.add_column("Est. Output", justify="right")
    table.add_column("Est. Savings", justify="right")

    total_before = 0
    total_est = 0
    results = []

    with Live(
        console=console,
        refresh_per_second=5,
        transient=True,
    ) as live:
        for idx, file_path in enumerate(targets, start=1):
            current_status = "Preparing samples..."

            def update_status(message: str) -> None:
                nonlocal current_status

                current_status = message

                live.update(
                    Panel(
                        Text(
                            f"File {idx}/{len(targets)}\n\n"
                            f"{file_path.name}\n\n"
                            f"{current_status}\n\n"
                            f"Completed files: {len(results)}",
                            style="white",
                        ),
                        title="Compression Estimator",
                        border_style="cyan",
                    )
                )

            update_status("Reading file information...")

            try:
                before, est, savings_pct = estimate_cq_file(
                    file_path,
                    cq=cq,
                    codec=codec,
                    encoder=encoder,
                    decoder=decoder,
                    preset=preset,
                    samples=samples,
                    sample_seconds=sample_seconds,
                    progress_callback=update_status,
                )

            except Exception:
                logger.exception("Estimation failed for %s", file_path)
                update_status("Estimation failed. See log.")
                continue

            total_before += before
            total_est += est

            color = "green" if savings_pct >= 0 else "red"

            results.append(
                (
                    file_path.as_posix(),
                    format_mb(before),
                    format_mb(est),
                    f"[{color}]{savings_pct:.1f}%[/{color}]",
                )
            )

            update_status(f"Completed — estimated output: {format_mb(est)}")

    for row in results:
        table.add_row(*row)

    console.print()
    console.print(table)

    if total_before > 0:
        overall_pct = (1.0 - total_est / total_before) * 100.0

        console.print(
            f"\nTotal Est.: {format_mb(total_before)} → "
            f"[bold]{format_mb(total_est)}[/bold] "
            f"([bold green]{overall_pct:.1f}%[/bold green])"
        )

    logger.info("Estimate run finished.")


# ---------------------------------------------------------------------------
# Verify command
# ---------------------------------------------------------------------------


@app.command()
def verify(
    target: Annotated[
        Path,
        typer.Argument(
            help="Compressed video file or folder to verify.",
            exists=True,
        ),
    ] = DEFAULT_COMPRESSED_DIR,
    complete_file: Annotated[
        bool,
        typer.Option(
            "--deep",
            "-d",
            help="Decode every frame to check for mid-stream corruption.",
        ),
    ] = False,
    decoder: Annotated[
        str,
        typer.Option(
            "--decoder",
            help="Input decoder: cpu, cuda, qsv, or d3d11va.",
        ),
    ] = "cpu",
) -> None:
    """Verify compressed videos have valid, playable video streams."""

    setup_logging()

    target = target.resolve()

    files = (
        [target]
        if target.is_file()
        else sorted(f for f in target.glob("*") if f.is_file() and f.suffix.lower() in VIDEO_EXTS)
    )

    if not files:
        console.print(f"[yellow]No video files found in {target}[/yellow]")
        logger.warning("No video files found in %s", target)
        raise typer.Exit()

    failed = 0

    for idx, file_path in enumerate(files, start=1):
        console.print(f"\n[bold cyan][{file_path}/{len(files)}][/bold cyan]")
        console.print(f"\n[bold cyan][{idx}/{len(files)}][/bold cyan] {file_path.name}")

        logger.info("Verifying: %s", file_path)

        if not quick_check_stream_valid(file_path):
            console.print(f"[red]✘ Corrupt/Unreadable: {file_path.name}[/red]")
            logger.error("Basic verification failed: %s", file_path)
            failed += 1
            continue

        console.print("[yellow]✔ Basic checks passed[/yellow]")

        if complete_file:
            console.print("[dim]Performing deep verification...[/dim]")

            if not check_stream_valid(file_path, decoder=decoder):
                console.print(f"[red]✘ Deep verification failed: {file_path.name}[/red]")
                logger.error("Deep verification failed: %s", file_path)
                failed += 1
                continue

        console.print(f"[green]✔ Valid: {file_path.name}[/green]")
        logger.info("Verification passed: %s", file_path)

    logger.info(
        "Verification finished. Total: %s | Failed: %s",
        len(files),
        failed,
    )

    if failed:
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# Compress command
# ---------------------------------------------------------------------------


@app.command()
def compress(
    target: Annotated[
        Path,
        typer.Argument(
            help="File or folder path to compress.",
            exists=True,
        ),
    ] = DEFAULT_TARGET,
    cq: Annotated[
        int,
        typer.Option(
            "--cq",
            min=1,
            max=51,
            help="Target quality value. Quality scales vary by encoder.",
        ),
    ] = 25,
    preset: Annotated[
        str,
        typer.Option("--preset", "-p", help="Encoder preset."),
    ] = "medium",
    codec: Annotated[
        str,
        typer.Option("--codec", "-c", help="Output codec: hevc or av1."),
    ] = "hevc",
    encoder: Annotated[
        str,
        typer.Option(
            "--encoder",
            "-e",
            help="Output encoder: nvenc, qsv, amf, vulkan, or cpu.",
        ),
    ] = "nvenc",
    decoder: Annotated[
        str,
        typer.Option(
            "--decoder",
            help="Input decoder: cpu, cuda, qsv, or d3d11va.",
        ),
    ] = "cpu",
    include_gifs: Annotated[
        bool,
        typer.Option(
            "--gifs/--no-gifs",
            help="Convert GIF animations to MP4.",
        ),
    ] = True,
    recursive: Annotated[
        bool,
        typer.Option("--recursive", "-r"),
    ] = False,
) -> None:
    """Compress a video file or batch-compress a folder."""

    setup_logging()

    target = target.resolve()

    codec = codec.lower()
    encoder = encoder.lower()
    decoder = decoder.lower()

    encoder_name = validate_configuration(codec, encoder, decoder)

    if encoder == "vulkan":
        validate_vulkan_configuration(codec, encoder_name)

    if target.is_file():
        base_dir = target.parent
        targets = find_media_files(target, recursive, include_gifs)
    else:
        base_dir = target
        targets = find_media_files(target, recursive, include_gifs)

    if not targets:
        console.print(f"[yellow]No supported media files found in {base_dir}[/yellow]")
        logger.warning("No supported media files found in %s", base_dir)
        raise typer.Exit()

    output_dir = base_dir / "Compressed"
    output_dir.mkdir(parents=True, exist_ok=True)

    total_files = len(targets)
    total_before = 0
    total_after = 0
    failed = 0
    skipped = 0

    logger.info(
        "Compression started: %s files | CQ %s | codec=%s | encoder=%s | decoder=%s | preset=%s",
        total_files,
        cq,
        codec,
        encoder_name,
        decoder,
        preset,
    )

    for idx, src in enumerate(targets, start=1):
        is_gif = src.suffix.lower() == GIF_EXT

        rel_path = Path(src.name) if target.is_file() else src.relative_to(base_dir)

        dest = (output_dir / rel_path).with_suffix(".mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)

        console.rule(f"[bold]{idx}/{total_files} — {src.name}")

        logger.info("Processing: %s", src)

        if dest.exists():
            console.print(f"[dim]Skipping (already exists): {rel_path}[/dim]")
            logger.info("Skipping existing output: %s", dest)
            skipped += 1
            continue

        duration = get_duration(src)

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-progress",
            "pipe:1",
            "-nostats",
        ]

        if encoder == "vulkan":
            cmd += build_vulkan_setup_args()

        cmd += build_decoder_args(decoder, is_gif)

        cmd += [
            "-i",
            str(src),
            # Explicit stream mapping
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            # Preserve global metadata and chapters
            "-map_metadata",
            "0",
            "-map_chapters",
            "0",
            # Preserve video stream metadata
            "-map_metadata:s:v:0",
            "0:s:v:0",
        ]

        if not is_gif:
            cmd += [
                # Preserve audio stream metadata
                "-map_metadata:s:a:0",
                "0:s:a:0",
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

        if is_gif:
            cmd += [
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
            ]
        else:
            cmd += ["-c:a", "copy"]

        cmd += ["-y", str(dest)]

        label = f"[{idx}/{total_files}] {rel_path.name}"

        returncode = run_ffmpeg_with_progress(
            cmd,
            duration,
            label,
        )

        if returncode == 0 and dest.exists():
            thumbnail_path = dest.with_suffix(".jpg")

            if generate_thumbnail(dest, thumbnail_path):
                console.print("  [green]✔ Thumbnail generated[/green]")
            else:
                console.print("  [yellow]⚠ Thumbnail generation failed[/yellow]")
            before = src.stat().st_size
            after = dest.stat().st_size

            total_before += before
            total_after += after

            saved_pct = (1 - after / before) * 100 if before > 0 else 0

            console.print(
                f"  [green]✔[/green] {format_mb(before)} → "
                f"[bold]{format_mb(after)}[/bold] "
                f"([green]{saved_pct:.1f}% smaller[/green])"
            )

            logger.info(
                "Compression successful: %s -> %s | %.1f%% smaller",
                format_mb(before),
                format_mb(after),
                saved_pct,
            )

        else:
            console.print(f"  [red]✘ Failed to encode:[/red] {src.name}")
            logger.error("Compression failed: %s", src)
            failed += 1

            # Remove a potentially incomplete output.
            if dest.exists():
                try:
                    dest.unlink()
                except OSError:
                    logger.exception(
                        "Could not remove incomplete output: %s",
                        dest,
                    )

    console.rule("[bold]Summary[/bold]")

    if total_before > 0:
        total_saved_pct = (1 - total_after / total_before) * 100

        console.print(f"Total Before: [bold]{format_mb(total_before)}[/bold]")

        console.print(f"Total After:  [bold]{format_mb(total_after)}[/bold]")

        console.print(
            f"Space Saved:  [bold green]{format_mb(total_before - total_after)} ({total_saved_pct:.1f}%)[/bold green]"
        )

    console.print(f"Files processed: {total_files}")
    console.print(f"Skipped: {skipped}")
    console.print(f"Failed: {failed}")

    logger.info(
        "Compression finished. Total: %s | Skipped: %s | Failed: %s",
        total_files,
        skipped,
        failed,
    )

    logger.info(
        "Total before: %s | Total after: %s",
        format_mb(total_before),
        format_mb(total_after),
    )

    if failed:
        raise typer.Exit(code=1)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app()
