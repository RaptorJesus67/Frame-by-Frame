# AGENTS.md — Frame by Frame (`fbf`) Anchor Reference

This file is the authoritative starting point for **Frame by Frame** (primary CLI command `fbf`), a high-resolution video frame extractor for `cmd`, `PowerShell`, and POSIX terminals, paired with an interactive browser workbench.

## 1. Project Overview & Architecture

Frame by Frame consists of two synchronized layers in this repository:

1. **Python CLI Package (`/fbf/`, `/framesieve/`, `/scripts/`, `/tests/`)**:
   - Primary terminal command: `fbf` (also runnable as `python -m fbf`).
   - Hidden, usable CLI aliases registered in `pyproject.toml` & `setup.py`: `framebyframe`, `frame-by-frame`, and `frame-bf`.
   - Saves individual video frames as high-resolution JPEG images into `<video_active_dir>/<video_stem>/` using default pattern `{filename}-frame-{index:04d}.{extension}`.
   - Uses a `gallery-dl`-inspired nested `config.json` schema (`extractor`, `output`, `batch`, `windows`).
   - **Three Equivalent Argument Forms**:
     1. Gallery-dl key override: `-o extractor.base-directory ./out` (or `-o key=value`)
     2. Long flag: `--base-directory ./out`
     3. Case-sensitive single-letter flags:
        - `-c` / `--config [PATH]` (default `"config.json"` in active dir; opens in OS default Notepad/text editor when invoked with no inputs)
        - `-C` / `--cpu [0 | int>0 | cpu | gpu]` (default `0` `'cpu'`)
        - `-v` / `--verbose` (Logs and Warnings)
        - `-vv` / `--debug` (Trace and FFmpeg args)
        - `-vvv` / `--verbose-full` (Dumps `-v` and `-vv` to both screen and configured output log)
        - `-l` / `--output-log [PATH]` (default `"output.txt"` in active dir)
        - `-q` / `--jpeg-quality [1-100]` (default `90`)
        - `-f` / `--fps [int>1 | numeric | native]` (default `5`)
        - `-n` / `--filename [TEMPLATE]` (default `"{filename}-frame-{index:04d}.{extension}"`)
        - `-k` / `--chroma [0 | 1 | 2]` (default `2`: `2="4:4:4 (Highest Color Fidelity)"`, `1="4:2:2 (Studio Broadcast)"`, `0="4:2:0 (Compact Standard)"`)
        - `-K` / `--get-metadata` (extracts container/stream metadata tags & EXIF info)
        - `-E` / `--exif [SCHEMA_FILE]` (embeds EXIF-aligned metadata using native `{tags}`)
        - `-m` / `--enhance [M1,M2,...]` (optional ordered OpenModelDB AI restoration/2x-upscale chain; executes strictly in user-specified order -> `extractor.enhance`)
        - `-t` / `--threads [1..max-threads]` (default `4`, bounded by host CPU threads -> `batch.workers`)
        - `-s` / `--skip-vid-errors` (universal error-skipping flag across all runs & `--continue` -> `batch.skip-vid-errors`)
        - `--continue` (resumes the last interrupted or partially failed command from `%TEMP%/fbf/fbf_checkpoint.json`)
        - `-h` / `--help` (simplistic quick help)
        - `-H` / `--help-ext` (detailed vivid argument reference)
   - **Defaults Outside Command Line**:
     - `extractor.recursive = true`
     - `extractor.progress.batch-single-bar = true`
     - `extractor.overwrite = true`
     - `batch.auto-save = true`, `batch.skip-vid-errors = false`
     - `extractor.fps = 5`, `extractor.jpeg-quality = 90`, `extractor.chroma = 2`, `extractor.cpu = 0`, `batch.workers = 4`
   - **Staged 5-Phase Pipeline & Auto-Save Resume (`framesieve/checkpoint.py`)**:
     - Scans inputs into OS temp queues (`%TEMP%/fbf/fbf_ytdlp_<id>.tmp` & `fbf_extractor_<id>.tmp`), downloads YouTube videos first as `[<video_id>](<username>) <title>.mp4` via `yt-dlp` (10 Hz bitrate bar), extracts ALL videos in exact user input order stripping only `[<video_id>]` for folders/frames, runs animated (`330ms` `.`/`..`/`...`) `Renaming Downloaded Videos to Proper Configurations` stripping only `[<video_id>]` (collision numbering starts at ` (1)` with `[warning]`), and removes temp files & checkpoint upon clean completion.
     - Unified 24-bit TrueColor progress nomenclature shared across downloader & extractor (white active label, blue bar/ETA `rgb(94, 136, 235)`, red sizes/frames `rgb(255, 48, 48)`, orange bitrate/fps `rgb(250, 156, 55)`), erasing bars upon completion and turning the final label green `rgb(59, 161, 80)`.
     - Structured v2 checkpoint (`fbf_checkpoint.json`) stores options in `"argv": {}` (Object) and inputs in `"vids": []` (Array), auto-saved atomically after every completed action.
   - **Optional OpenModelDB AI Enhancement Models (`framesieve/enhancer.py`, `/models/`)**:
     - Curated 9-model library from `https://openmodeldb.info/` (`manifest.json` + SHA-256 verified weights): 8 strictly 1x restoration models (`denoise`, `deblur`/`deblue`, `decompression`, `dehalo`, `dedither`, `dehalftone`, `colorize`, `antialias`) plus 1 scaling model (`upscale` 2x).
     - Powered by optional extras (`pip install -e ".[enhance]"` / `requirements-enhance.txt`: `torch`, `spandrel`, `spandrel-extra-arches`, `safetensors`, `numpy`) with tiled overlap-blended inference and `fbf models list|download|verify`.
   - Packaging via `requirements.txt`, `requirements-enhance.txt`, `pyproject.toml`, `setup.py`, and one-click setup scripts (`scripts/install.ps1`, `scripts/install.sh`).
   - Windows Explorer & third-party file manager context menu (`"Process with Frame by Frame"`) supporting simultaneous multi-file selection in a single terminal window via a lockfile-debounced batch coordinator (`fbf-context` -> `framesieve/win_context.py`).

2. **Interactive Web Workbench (`/src/`)**:
   - Browser-based HTML5 video frame extractor (real client-side JPEG extraction + ZIP export).
   - Live `gallery-dl`-style `config.json` editor & `fbf` CLI command generator (`cmd`, `PowerShell`, `Bash`) with 3-way flag syntax switching (`-o` / `--` / single-letter) and `-h` / `-H` help drawers.
   - Windows Explorer `.reg` generator & third-party file manager configurator.
   - Full Python CLI project source explorer & downloadable ready-to-install `.zip` archive generator.

## 2. Repository Map

```text
/
├── AGENTS.md                         # Master anchor file (start here)
├── VERSIONS.md                       # Changelog & version history (+0.0.1 per change set)
├── README.md                         # Full user documentation & CLI reference
├── requirements.txt                  # Python runtime dependencies
├── requirements-enhance.txt          # Optional AI restoration/upscaling extras (PyTorch + Spandrel)
├── pyproject.toml                    # PEP 621 / setuptools packaging (`fbf` + hidden aliases + `[enhance]` extra)
├── setup.py                          # Backwards-compatible setuptools shim
├── config.example.json               # Gallery-dl-inspired default configuration template
├── exif.example.json                 # Sample EXIF metadata schema with native {tags}
├── models/                           # Bundled SHA-256 verified OpenModelDB model weights & manifest.json
│   └── manifest.json                 # OpenModelDB catalog (8x 1x restoration + 1x 2x upscale)
├── fbf/                              # `python -m fbf` package entry namespace
│   ├── __init__.py                   # App name, CLI name (`fbf`), and hidden aliases
│   └── __main__.py                   # Allows `python -m fbf`
├── framesieve/                       # Core Python CLI implementation modules
│   ├── __init__.py                   # Version & command metadata
│   ├── __main__.py                   # Backwards-compatible module entry point
│   ├── config.py                     # Schema, discovery, OS editor launcher, `-o/--`/1-char overrides
│   ├── checkpoint.py                 # OS-temp queues, structured v2 auto-save resume (`argv` obj + `vids` arr), YouTube `[id]` helpers
│   ├── metadata.py                   # FFprobe metadata extractor (`-K`) & lossless EXIF APP1 writer (`-E`)
│   ├── downloader.py                 # YouTube URL verifier (`http://`/`www.`/bare `domain.tld`) & `yt-dlp` 10 Hz downloader
│   ├── enhancer.py                   # Optional OpenModelDB tiled PyTorch/Spandrel restoration & 2x upscale pipeline (`-m`)
│   ├── logger.py                     # Structured logging (`-v`/`-vv`/`-vvv`), warning flags, `-l` log files
│   ├── progress.py                   # TrueColor in-place progress bars (downloader + extractor) & 330ms animated status line
│   ├── extractor.py                  # FFmpeg + OpenCV/Pillow high-res JPEG extraction engine (`-C`, `-t`, `-k`, `-m`)
│   ├── win_context.py                # Windows Explorer registry installer & multi-select IPC (`fbf-context`)
│   └── cli.py                        # Argument parser (`prog="fbf"`), `-h`/`-H`, `-m`, `-s`, `--continue`, `models`, 5-stage pipeline
├── scripts/                          # Installation & Windows integration scripts
│   ├── install.ps1                   # Windows PowerShell installer (venv/pip + context menu)
│   ├── install.sh                    # macOS / Linux installer
│   ├── install_context_menu.ps1      # Standalone Windows context menu registrar
│   └── uninstall_context_menu.ps1    # Standalone Windows context menu remover
├── tests/                            # Python unit & integration tests
│   └── test_framesieve.py            # End-to-end CLI, flags, metadata/EXIF & FFmpeg extraction tests
└── src/                              # Interactive React + Vite Web Workbench
    ├── App.tsx                       # Main 3-zone navigation shell
    ├── components/                   # ExtractorWorkspace, ConfigCliStudio, ContextMenuPanel, PackageExplorer
    ├── data/                         # Bundled Python source manifest for browser viewer & ZIP export
    └── utils/                        # Pure TypeScript CLI builder, config validator, .reg generator & tests
```

## 3. Coding Conventions & Versioning

- **Versioning (`VERSIONS.md`)**: Every change set must log all changes in `VERSIONS.md` and increment the patch version by `0.0.1` (`1.0.0` -> `1.0.1` -> `1.0.2`, etc.) across `framesieve/__init__.py`, `pyproject.toml`, `setup.py`, and synced UI help headers. Update the first (major) and middle (minor) version numbers **ONLY** upon explicit user instruction.
- **HTML/JSX Element IDs**: Semantic, deterministic `id` attributes are applied to container and structural elements (`div`, `span`, `main`, `header`, `aside`, `p`, `footer`, `section`, `nav`).
- **Testing**:
  - Run Python tests: `python3 -m unittest discover -s tests -v`
  - Run TypeScript unit tests: `npx --yes tsx --test src/utils/cliBuilder.test.ts`
  - Run frontend build & typecheck: `npm run build` and `npm run lint`
- **No Unsolicited Changes**: Only modify files explicitly related to requested tasks and never delete existing project files without permission.
