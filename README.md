# compressvideo

Batch compress videos and GIFs using selectable FFmpeg encoders (**HEVC** and **AV1** across NVIDIA NVENC, Intel QSV, AMD AMF, Vulkan, and CPU).

## Features

- **Multiple codecs & encoders**: HEVC (`hevc_nvenc`, `hevc_qsv`, `hevc_amf`, `hevc_vulkan`, `libx265`) and AV1 (`av1_nvenc`, `av1_qsv`, `av1_amf`, `av1_vulkan`, `libsvtav1`).
- **Selectable hardware decoding**: `cpu`, `cuda`, `qsv`, or `d3d11va`.
- **Compression estimator**: Samples clips from your videos to estimate output size and savings before encoding.
- **Stream verification**: Basic FFprobe stream check or full frame-by-frame deep verification (`--deep`).
- **GIF conversion**: Optionally converts animated GIFs to MP4 (`--gifs` / `--no-gifs`).
- **Metadata & chapters preserved**: Copies audio, global metadata, chapters, and stream metadata.
- **Thumbnails & logging**: Automatically generates a JPEG thumbnail alongside each compressed video and writes detailed per-run logs to `compressvideo_logs/`.

## Prerequisites

- [FFmpeg](https://ffmpeg.org/) and `ffprobe` available on your `PATH`.
- Python `>=3.13` (not required if using a prebuilt binary).

## Installation

### Using `uv tool install` (recommended)

Install directly from GitHub:

```bash
uv tool install git+https://github.com/SumukhaS291299/CompresVideo.git
```

Or install locally from this repository:

```bash
uv tool install .
```

### Prebuilt binaries (GitHub Actions)

Standalone binaries for **Linux**, **macOS**, and **Windows** are built automatically via GitHub Actions (`.github/workflows/build.yml`).

- Push a version tag (e.g., `v0.1.0`) to automatically build and attach binaries to a GitHub Release.
- Or trigger the **Build Binaries** workflow manually from the Actions tab to download artifacts.

### Run as a Python module

```bash
python -m compressvideo --help
```

## Usage

### 1. Estimate compression savings

```bash
compressvideo estimate [TARGET] [OPTIONS]
```

Examples:

```bash
# Estimate all supported files in the current folder
compressvideo estimate

# Estimate specific comma-separated paths recursively
compressvideo estimate "video1.mp4, D:/Clips" -r --cq 24 --codec hevc --encoder nvenc
```

### 2. Compress videos and GIFs

```bash
compressvideo compress [TARGET] [OPTIONS]
```

Compressed files are written to a `Compressed/` folder next to the source files.

Examples:

```bash
# Compress the current folder using default settings (HEVC, NVENC, CQ 25)
compressvideo compress

# Compress recursively with AV1 on CPU (SVT-AV1)
compressvideo compress ./videos -r -c av1 -e cpu --cq 28 -p medium

# Skip GIFs
compressvideo compress ./videos --no-gifs
```

### 3. Verify compressed outputs

```bash
compressvideo verify [TARGET] [OPTIONS]
```

Examples:

```bash
# Quick check on ./Compressed
compressvideo verify

# Deep decode verification using CUDA
compressvideo verify ./Compressed --deep --decoder cuda
```

## Common Options

| Option | Short | Default | Description |
| --- | --- | --- | --- |
| `--cq` | | `25` | Target quality value (`1`–`51`). Scales vary by encoder. |
| `--codec` | `-c` | `hevc` | Output codec: `hevc` or `av1`. |
| `--encoder` | `-e` | `nvenc` | Output encoder: `nvenc`, `qsv`, `amf`, `vulkan`, or `cpu`. |
| `--decoder` | | `cpu` | Input decoder: `cpu`, `cuda`, `qsv`, or `d3d11va`. |
| `--preset` | `-p` | `medium` | Encoder preset. |
| `--gifs / --no-gifs` | | `--gifs` | Include/convert GIF animations to MP4. |
| `--recursive` | `-r` | `false` | Scan folders recursively. |

## Project Structure

```text
CompresVideo/
├── .github/
│   └── workflows/
│       └── build.yml          # GitHub Actions binary build & release workflow
├── src/
│   └── compressvideo/
│       ├── __init__.py        # Package exports
│       ├── __main__.py        # Module entry point (python -m compressvideo)
│       ├── cli.py             # Typer CLI commands (estimate, verify, compress)
│       ├── constants.py       # Supported extensions, codecs, encoders, decoders
│       ├── estimator.py       # Sample-based size/savings estimator
│       ├── ffmpeg.py          # FFmpeg detection, validation, arg builders, runner
│       ├── ffprobe.py         # FFprobe helpers (duration, bitrate, stream checks)
│       ├── files.py           # Target parsing and media file discovery
│       └── logging_utils.py   # Rich console, file logging, formatting helpers
├── pyproject.toml
├── README.md
└── uv.lock
```

## More Examples

### By Hardware / Encoder

#### NVIDIA GPU (NVENC)

```bash
# Default fast HEVC compression with NVENC
compressvideo compress ./videos --codec hevc --encoder nvenc --cq 25

# High quality HEVC with CUDA hardware decoding
compressvideo compress ./videos -c hevc -e nvenc --decoder cuda --cq 21 -p p6

# AV1 compression on RTX 40-series+ with CUDA decoding
compressvideo compress ./videos -c av1 -e nvenc --decoder cuda --cq 28 -p p5

# Smaller files for archiving (higher CQ, slower preset)
compressvideo compress ./archive -r -c hevc -e nvenc --cq 29 -p p7
```

#### Intel GPU / iGPU (QSV)

```bash
# HEVC with Intel Quick Sync encoding and decoding
compressvideo compress ./videos -c hevc -e qsv --decoder qsv --cq 24 -p medium

# AV1 with Intel Arc QSV
compressvideo compress ./videos -c av1 -e qsv --decoder qsv --cq 28 -p slow
```

#### AMD GPU (AMF)

```bash
# HEVC with AMF (quality mode via preset mapping)
compressvideo compress ./videos -c hevc -e amf --decoder d3d11va --cq 24 -p slow

# Fast AV1 encoding with AMF (speed mode)
compressvideo compress ./videos -c av1 -e amf --cq 28 -p fast
```

#### Vulkan

```bash
# HEVC via Vulkan encoder
compressvideo compress ./videos -c hevc -e vulkan --cq 25

# AV1 via Vulkan encoder
compressvideo compress ./videos -c av1 -e vulkan --cq 28
```

#### CPU (Software Encoding)

```bash
# HEVC (libx265) balanced quality/speed
compressvideo compress ./videos -c hevc -e cpu --cq 24 -p medium

# HEVC (libx265) maximum compression for long-term storage
compressvideo compress ./videos -r -c hevc -e cpu --cq 26 -p slow

# AV1 (SVT-AV1) using numeric preset (0 = slowest/best, 13 = fastest)
compressvideo compress ./videos -c av1 -e cpu --cq 30 -p 6

# AV1 (SVT-AV1) fast preview encode
compressvideo compress ./videos -c av1 -e cpu --cq 32 -p fast
```

### Single File & Batch Workflows

```bash
# Compress a single video file
compressvideo compress "D:/Recordings/gameplay.mkv" --cq 23 -p p5

# Compress a single GIF into MP4
compressvideo compress ./reaction.gif -c hevc -e nvenc --cq 24

# Batch compress a folder tree recursively, ignoring GIFs
compressvideo compress "D:/Media/Trips" -r --no-gifs --cq 25

# Compress the current directory with defaults
compressvideo compress
```

### Estimation Examples

```bash
# Quick estimate with default settings (5 samples of 5 seconds each)
compressvideo estimate

# Higher-accuracy estimate with more and longer samples
compressvideo estimate ./videos --samples 8 --sample-sec 8 --cq 24

# Fast rough estimate with fewer, shorter samples
compressvideo estimate ./videos --samples 3 --sample-sec 3 --cq 26

# Estimate multiple specific files and folders at once (comma-separated)
compressvideo estimate "clip1.mp4, clip2.mkv, D:/Captures" -r -c av1 -e nvenc --cq 28

# Estimate only videos (exclude GIFs)
compressvideo estimate ./mixed_media --no-gifs --cq 25

# Compare HEVC vs AV1 estimated savings on the same folder
compressvideo estimate ./videos -c hevc -e cpu --cq 24 -p medium
compressvideo estimate ./videos -c av1 -e cpu --cq 28 -p 6
```

### Verification Examples

```bash
# Quick FFprobe header/stream check on ./Compressed
compressvideo verify

# Quick check on a custom output folder
compressvideo verify "D:/Media/Trips/Compressed"

# Verify a single compressed file
compressvideo verify "./Compressed/movie.mp4"

# Deep frame-by-frame decode check using CPU
compressvideo verify ./Compressed --deep

# Deep frame-by-frame decode check using hardware decoding
compressvideo verify ./Compressed --deep --decoder cuda
compressvideo verify ./Compressed --deep --decoder qsv
compressvideo verify ./Compressed --deep --decoder d3d11va
```

### Recommended End-to-End Workflow

```bash
# 1. Preview expected savings before spending time encoding
compressvideo estimate ./raw_videos -r -c hevc -e nvenc --cq 25

# 2. Compress the folder
compressvideo compress ./raw_videos -r -c hevc -e nvenc --decoder cuda --cq 25 -p p5

# 3. Deep-verify every compressed video
compressvideo verify ./raw_videos/Compressed --deep --decoder cuda
```

### Running via `python -m`

```bash
python -m compressvideo estimate ./videos --cq 24
python -m compressvideo compress ./videos -r -c hevc -e cpu --cq 25
python -m compressvideo verify ./videos/Compressed --deep
```
