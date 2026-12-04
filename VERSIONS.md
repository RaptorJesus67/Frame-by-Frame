# VERSIONS.md — Frame by Frame (`fbf`) Changelog

> **Versioning Policy**: Semantic version format `MAJOR.MINOR.PATCH` (starting at `1.0.0`).
> Every change set logs its changes here and increments `PATCH` by `0.0.1` (`1.0.0` → `1.0.1` → `1.0.2`, ...).
> **MAJOR** (first number) and **MINOR** (middle number) are updated **ONLY** upon explicit user approval.

---

## v1.0.2 (2026-12-03)

### Added
- **9 Curated OpenModelDB Neural-Network Models (`/models/` + `/models/manifest.json`)**: Downloaded and SHA-256 verified directly from `https://openmodeldb.info/`, focused strictly on **1x restoration** for all restoration categories and **2x scaling** exclusively for the upscale model:
  - `denoise` (`1x-DeNoise-realplksr-otf`, `realplksr`, 1x)
  - `deblur` / `deblue` (`1x-HurrDeblur-SuperUltraCompact`, `compact`, 1x)
  - `decompression` / `remove-compression` (`1x-DeH264-realplksr`, `realplksr`, 1x)
  - `upscale` / `x2` (`2x-LiveActionV1-SPAN`, `span`, 2x — only scaling model)
  - `dehalo` (`1x-Epsilon-one-compact`, `compact`, 1x)
  - `dedither` (`1x-DitherDeleterV3-Smooth`, `esrgan`, 1x)
  - `dehalftone` / `descreen` (`1x-wtp-descreentone-compact`, `compact`, 1x)
  - `colorize` (`1x-SpongeColor-Lite`, `esrgan`, 1x)
  - `antialias` / `anti-aliasing` (`1x-SuperScale`, `span`, 1x)
- **Ordered Multi-Model CLI Argument (`-m` / `--enhance`, alias `--models`, `-o extractor.enhance`)**: Users can select one or multiple models via comma-separated lists (`fbf -m decompression,denoise,upscale clip.mp4`) or repeated flags (`fbf --enhance dehalftone --enhance colorize clip.mp4`). Models execute strictly in the exact order specified by the user (chained in-memory before final JPEG encoding & EXIF embedding) and persist in exact order inside structured v2 resume checkpoints (`--continue`).
- **Optional AI Enhancement Runtime Extras (`framesieve/enhancer.py`, `requirements-enhance.txt`, `pyproject.toml`, `setup.py`)**: Packaged `torch`, `spandrel`, `spandrel-extra-arches`, `safetensors`, and `numpy` as optional extras (`pip install -e ".[enhance]"`, `pip install -r requirements-enhance.txt`, `install.ps1 -WithEnhance`, `install.sh --with-enhance`) with overlap-blended tiled inference (`extractor.enhance-tile-size`, `extractor.enhance-tile-pad`), `-C` CPU/CUDA/MPS device routing, and FP16 CUDA acceleration.
- **`fbf models` Subcommand & `fbf doctor` AI Diagnostics**: Added `fbf models list`, `fbf models download [names...|all]`, and `fbf models verify` (SHA-256 integrity checks), plus AI runtime & downloaded model count reporting in `fbf doctor`.

---

## v1.0.1 (2026-11-30)

### Added
- **`VERSIONS.md` & `AGENTS.md` Versioning Anchor**: Added `VERSIONS.md` changelog tracking and linked it in `AGENTS.md` with strict `+0.0.1` patch bump rules.
- **5-Stage YouTube & Local Pipeline (`framesieve/checkpoint.py`, `framesieve/cli.py`)**:
  - **Stage 1 (Scan)**: Queues full normalized YouTube URLs into `%TEMP%/fbf/fbf_ytdlp_<session_id>.tmp` and all ordered inputs (local paths + `[<video_id>]` tags) into `%TEMP%/fbf/fbf_extractor_<session_id>.tmp`.
  - **Stage 2 (YouTube Download via `yt-dlp`)**: Accepts `http://`, `https://`, `www.`, or bare `domain.something` / short links (`yt.be`, `youtu.be`, etc.), verifies connection to YouTube servers, and downloads all YouTube videos first as `[<video_id>](<username>) <title>.mp4` with a 10 Hz live-bitrate progress bar.
  - **Stage 3 (Ordered Extraction)**: Extracts frames from all local and downloaded videos in exact user input order, stripping only the initial `[<video_id>]` for output folders, JPEG frame names, and metadata JSON.
  - **Stage 4 (Post-Extraction Rename)**: Single animated line (`Renaming Downloaded Videos to Proper Configurations`, cycling `.`, `..`, `...` every 330ms) stripping only the initial `[<video_id>]` (preserving `(<username>) <title>.mp4`), starting collision suffixes at ` (1)` and logging `[warning]` to console and `-l` output logs.
  - **Stage 5 (Cleanup)**: Removes temp queue files and checkpoint automatically upon clean completion.
- **Structured v2 Auto-Save Checkpointing & Resume**: Atomically saves `%TEMP%/fbf/fbf_checkpoint.json` after every completed action using `"argv": {}` (typed JSON Object) and `"vids": []` (Array). Supports resuming interrupted or partially failed runs via either `fbf --continue` or re-running the exact same command.
- **Universal Error-Skipping Flag (`-s` / `--skip-vid-errors`)**: Works across all runs and `--continue` to skip missing/corrupt local videos or unreachable YouTube URLs cleanly (`[WARN !] [SKIP-VID]`) before fatal errors occur.
- **Unified 24-Bit TrueColor Progress Nomenclature (`framesieve/progress.py`)**: Shared color scheme across downloader and extractor (white active label, blue `rgb(94, 136, 235)` bar/ETA, red `rgb(255, 48, 48)` sizes/frames, orange `rgb(250, 156, 55)` bitrate/fps), erasing progress bars on completion and turning completed labels green `rgb(59, 161, 80)`.
- **Dynamic `#max-workers` Config Guidance**: `install.ps1`, `install.sh`, and `fbf config --init` calculate `max(4, total_cpu_threads - 4)` and write the two commented `#max-workers` warning lines above `batch.workers` in `config.json`.

### Fixed
- **YouTube Shorts & Pasted URL Detection**: Hardened `looks_like_url_candidate`, `parse_and_normalize_url`, and `extract_youtube_video_id` to check `http://` / `https://` before filesystem checks and strip invisible Unicode control/BOM characters that could cause pasted URLs (e.g., `https://www.youtube.com/shorts/bd-B_V3S6a8`) to fall through to `[NO-INPUTS]`.
- **Installer Upgrade & Diagnostics**: Updated `scripts/install.ps1` and `scripts/install.sh` to force-refresh editable package entry points cleanly when upgrading from an earlier ZIP, and added `Package` install path reporting to `fbf doctor`.

---

## v1.0.0

### Initial Release
- Primary CLI command `fbf` (with hidden aliases `framebyframe`, `frame-by-frame`, `frame-bf`) and `python -m fbf` entry point.
- `gallery-dl`-inspired `config.json` schema with three interchangeable argument styles (`-o key value`, `--long-flag`, and case-sensitive single-letter flags `-c`/`-C`, `-f`, `-q`, `-n`, `-k`/`-K`, `-E`, `-t`, `-l`, `-v`/`-vv`/`-vvv`, `-h`/`-H`).
- High-resolution JPEG extraction via FFmpeg (with OpenCV/Pillow fallback), chroma subsampling selection (`4:4:4`, `4:2:2`, `4:2:0`), CPU/GPU selection, container metadata export (`-K`), and lossless EXIF APP1 embedding (`-E`).
- Windows Explorer & third-party file manager multi-select right-click context menu (`fbf context-menu` / `fbf-context`).
- Interactive browser-based Web Workbench (`/src/`) with client-side extraction, config/CLI studio, `.reg` generator, and downloadable CLI `.zip` archive.
