import logging
import subprocess
from datetime import datetime
from pathlib import Path

from rich.console import Console

console = Console()

logger = logging.getLogger("compressvideo")
logger.setLevel(logging.DEBUG)
logger.propagate = False


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------


def setup_logging() -> Path:
    """Create a separate detailed log file for each invocation."""

    log_dir = Path.cwd() / "compressvideo_logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = log_dir / f"compressvideo_{timestamp}.log"

    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)

    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )

    logger.addHandler(handler)

    console.clear()

    logger.info("=" * 70)
    logger.info("New compressvideo invocation")
    logger.info("Working directory: %s", Path.cwd())
    logger.info("=" * 70)

    console.print(f"[dim]Detailed log: {log_file}[/dim]\n")

    return log_file


def log_command(cmd: list[str]) -> None:
    """Record a command without printing it to the terminal."""
    logger.debug("Command: %s", subprocess.list2cmdline(cmd))


def format_mb(bytes_size: int) -> str:
    return f"{bytes_size / (1024 * 1024):.2f} MB"
