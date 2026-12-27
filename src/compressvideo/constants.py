from pathlib import Path

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm"}
GIF_EXT = ".gif"

DEFAULT_TARGET = Path(".")
DEFAULT_COMPRESSED_DIR = Path(".") / "Compressed"

SUPPORTED_CODECS = {"hevc", "av1"}

ENCODER_MAP = {
    "hevc": {
        "nvenc": "hevc_nvenc",
        "qsv": "hevc_qsv",
        "amf": "hevc_amf",
        "vulkan": "hevc_vulkan",
        "cpu": "libx265",
    },
    "av1": {
        "nvenc": "av1_nvenc",
        "qsv": "av1_qsv",
        "amf": "av1_amf",
        "vulkan": "av1_vulkan",
        "cpu": "libsvtav1",
    },
}

SUPPORTED_DECODERS = {"cpu", "cuda", "qsv", "d3d11va"}
