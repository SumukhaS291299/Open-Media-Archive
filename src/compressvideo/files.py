from pathlib import Path

import typer

from .constants import GIF_EXT, VIDEO_EXTS

# ---------------------------------------------------------------------------
# Target parsing
# ---------------------------------------------------------------------------


def parse_targets(value: str) -> list[Path]:
    """Parse comma-separated absolute or relative paths."""

    paths = [Path(p.strip()).expanduser() for p in value.split(",") if p.strip()]

    if not paths:
        raise typer.BadParameter("At least one path must be provided.")

    invalid = [str(p) for p in paths if not p.exists()]

    if invalid:
        raise typer.BadParameter(f"Paths do not exist: {', '.join(invalid)}")

    return [p.resolve() for p in paths]


def find_media_files(
    target: Path,
    recursive: bool,
    include_gifs: bool,
) -> list[Path]:
    """Find supported media files while excluding the output folder."""

    if target.is_file():
        if target.suffix.lower() in VIDEO_EXTS:
            return [target]

        if include_gifs and target.suffix.lower() == GIF_EXT:
            return [target]

        return []

    output_dir = target / "Compressed"
    pattern = "**/*" if recursive else "*"

    files = [f for f in target.glob(pattern) if f.is_file() and output_dir not in f.parents]

    return sorted(f for f in files if f.suffix.lower() in VIDEO_EXTS or (include_gifs and f.suffix.lower() == GIF_EXT))
