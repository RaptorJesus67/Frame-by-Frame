# Frame by Frame (`fbf`)

**Frame by Frame** (`fbf`) is a cross-platform command-line video frame extractor (`cmd`, `PowerShell`, and POSIX terminals) that saves individual frames as high-resolution JPEG images.

It features a `gallery-dl`-inspired `config.json` schema, three interchangeable argument styles (`-o extractor.<option> value`, `--<option> value`, and case-sensitive single-letter flags), lossless EXIF schema embedding (`-E`) and video metadata extraction (`-K`), in-place terminal progress bars (unified `[X/Y]` batch bar by default), three verbosity levels (`-v`, `-vv`, `-vvv`), simplistic & extended help (`-h` / `-H`), pip packaging (`pyproject.toml` / `setup.py`), and Windows Explorer multi-file right-click context-menu integration.

> Start at [`AGENTS.md`](./AGENTS.md) for the repository anchor guide and architecture overview.

---

## Key Features

- **Short Primary Command (`fbf`)**: Invoked via `fbf` in CMD, PowerShell, and Bash (with `framebyframe`, `frame-by-frame`, and `frame-bf` also installed as hidden usable aliases).
- **Three Interchangeable Argument Styles**: Pass any option as `-o extractor.base-directory ./out`, `--base-directory ./out`, or compact case-sensitive single-letter flags (`-f 5 -q 90 -k 2 -t 4`).
- **Instant Config Editing (`-c` / `--config`)**: Pass `-c [path]` with videos to load a config file (default `"config.json"`), or run `fbf --config` / `fbf -c` with no inputs to open `config.json` in your OS's built-in default Notepad / text editor.
- **High-Resolution JPEG & Chroma Control (`-q`, `-k`, `-C`, `-t`)**: FFmpeg primary engine with OpenCV/Pillow fallback, chroma subsampling indices (`2=4:4:4`, `1=4:2:2`, `0=4:2:0`), CPU/GPU selection (`-C`), and multi-threaded workers (`-t 1..max_threads`).
- **Metadata Extraction (`-K`) & Lossless EXIF Embedding (`-E`)**: Probe container/stream tags into `<stem>_metadata.json` and inject EXIF-aligned metadata into extracted JPEGs using native `{tags}` from a schema file (`exif.example.json`).
- **Active-Directory Output & Smart Defaults**: Saves frames into `<video_directory>/<video_stem>/{filename}-frame-{index:04d}.{extension}` with `recursive=true`, `batch-single-bar=true`, and `overwrite=true` enabled by default.
- **Staged YouTube Pipeline (`yt-dlp`) & Auto-Save Resume (`--continue`)**: Pass any YouTube link or short URL (`https://`, `http://`, `www.`, or bare `domain.something` like `yt.be/<id>` or `youtu.be/<id>`). Frame by Frame queues inputs in `%TEMP%/fbf`, downloads YouTube videos first as `[<video_id>](<username>) <title>.mp4` with a TrueColor 10 Hz bitrate progress bar, extracts frames for all local and downloaded videos in exact user order, strips only the initial `[<video_id>]` afterward (logging `[warning]` on collisions starting at `(1)`), and auto-saves checkpoints after every action so `--continue` or re-running the exact same command resumes where it left off.
- **Universal Error Skipping (`-s` / `--skip-vid-errors`)**: Gracefully skip missing/corrupt local videos or unreachable YouTube URLs with `[WARN !] [SKIP-VID]` before fatal errors are thrown (works across normal runs and `--continue`).
- **Optional OpenModelDB AI Restoration & x2 Upscaling (`-m` / `--enhance`)**: Includes 9 curated, SHA-256 verified models from [OpenModelDB](https://openmodeldb.info/) (`denoise`, `deblur`/`deblue`, `decompression`, `upscale` 2x, `dehalo`, `dedither`, `dehalftone`, `colorize`, `antialias`) — strictly 1x for all restoration models and 2x only for `upscale`. Chain one or multiple models in any order; they execute strictly in the exact order specified.
- **Windows Explorer & 3rd-Party Context Menu**: Right-click any number of selected video files and choose **"Process with Frame by Frame"** to open all selected files together in a single terminal window.

---

## Case-Sensitive Single-Letter & Long Arguments

| Short | Long Flag | Config Key (`-o`) | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `-c` | `--config [PATH]` | *(loader)* | `"config.json"` | Load config from active dir; opens OS default Notepad/editor if invoked with no video inputs |
| `-C` | `--cpu VAL` | `extractor.cpu` | `0` (`'cpu'`) | Compute device: `0`/`"cpu"` for CPU, or `int > 0`/`"gpu"` for GPU hwaccel with CPU fallback |
| `-f` | `--fps RATE` | `extractor.fps` | `5` | Frames per second (`int > 1`, numeric `> 0`, or `'native'`) |
| `-q` | `--jpeg-quality N` | `extractor.jpeg-quality` | `90` | High-resolution JPEG quality (`1–100`) |
| `-n` | `--filename TPL` | `extractor.filename` | `"{filename}-frame-{index:04d}.{extension}"` | Output frame filename pattern |
| `-k` | `--chroma 0\|1\|2` | `extractor.chroma` | `2` | Chroma subsampling: `2` = `4:4:4 (Highest Color Fidelity)`, `1` = `4:2:2 (Studio Broadcast)`, `0` = `4:2:0 (Compact Standard)` |
| `-K` | `--get-metadata` | `extractor.get-metadata` | `false` | Probe container/stream metadata & write `<stem>_metadata.json` |
| `-E` | `--exif FILE` | `extractor.exif` | `null` | Embed EXIF-aligned metadata from a JSON or `Key=Value` schema using native `{tags}` |
| `-m` | `--enhance MODELS` | `extractor.enhance` | `[]` | Optional ordered OpenModelDB AI model chain (`denoise`, `deblur`, `decompression`, `upscale`, `dehalo`, `dedither`, `dehalftone`, `colorize`, `antialias`). Executes in exact user order. |
| `-t` | `--threads N` | `batch.workers` | `4` | Worker threads (`0 < x <= max CPU threads`) |
| `-l` | `--output-log [PATH]` | `output.log.file` | `"output.txt"` | Write timestamped log with warning flags to active dir |
| `-s` | `--skip-vid-errors` | `batch.skip-vid-errors` | `false` | Universal flag to skip broken/missing videos or unreachable YouTube URLs cleanly before fatal errors |
| — | `--continue` | *(runtime)* | off | Resume the most recent interrupted or partially failed run from `%TEMP%/fbf/fbf_checkpoint.json` |
| `-v` | `--verbose` | *(runtime)* | off | Logs and Warnings (`[INFO]`, `[WARN !]`, `[ERROR !!]`) |
| `-vv` | `--debug` | *(runtime)* | off | Trace logs and exact FFmpeg CLI arguments |
| `-vvv` | `--verbose-full` | *(runtime)* | off | Dumps full `-v` and `-vv` logs to both screen and output log |
| `-h` | `--help` | *(runtime)* | — | Simplistic quick-reference help |
| `-H` | `--help-ext` | *(runtime)* | — | Detailed reference showing every argument in vivid detail |

### Defaults Outside the Command Line
- `extractor.recursive = true`
- `extractor.progress.batch-single-bar = true`
- `extractor.overwrite = true`
- `batch.auto-save = true`

---

## Quick Installation

### Windows (PowerShell)

```powershell
.\scripts\install.ps1 -WithContextMenu
# Include optional PyTorch + Spandrel AI enhancement extras:
.\scripts\install.ps1 -WithContextMenu -WithEnhance
```

### macOS / Linux (Bash)

```bash
chmod +x scripts/install.sh
./scripts/install.sh
# Include optional PyTorch + Spandrel AI enhancement extras:
./scripts/install.sh --with-enhance
```

### Manual pip / `requirements.txt` Installation

```bash
pip install -r requirements.txt
pip install -e .
# Optional AI restoration/upscaling extras (PyTorch + Spandrel):
pip install -e ".[enhance]"   # or: pip install -r requirements-enhance.txt
fbf doctor
```

---

## CLI Usage & Examples

### Three Equivalent Argument Styles

```bash
# 1. Gallery-dl key override (-o)
fbf -o extractor.base-directory ./exports -o extractor.fps 10 -o extractor.chroma 2 clip.mp4

# 2. Long CLI flags (--)
fbf --base-directory ./exports --fps 10 --chroma 2 --threads 4 --output-log output.txt clip.mp4

# 3. Case-sensitive single-letter flags
fbf -f 10 -q 95 -k 2 -C gpu -t 4 -K -E exif.example.json -l -vvv ./footage

# 4. Direct YouTube URLs & short links (http://, www., or bare domain.something)
fbf yt.be/dQw4w9WgXcQ
fbf www.youtube.com/watch?v=dQw4w9WgXcQ -f 5 -q 90
fbf http://youtu.be/dQw4w9WgXcQ --fps 2
```

### Open Config in OS Default Notepad / Text Editor

```bash
# Opens config.json in Windows Notepad / default editor, macOS TextEdit, or Linux default app
fbf --config
fbf -c

# Open a specific config file in the default editor
fbf -c ./project-config.json
```

### Metadata & Custom EXIF Schema (`-K` & `-E`)

Create or customize `exif.example.json` using native `{tags}` (`{filename}`, `{stem}`, `{index:04d}`, `{timestamp}`, `{width}`, `{height}`, `{codec}`, `{fps}`, `{duration}`, `{creation_time}`, `{quality}`, `{chroma}`, `{tag.<container_tag>}`):

```json
{
  "ImageDescription": "Frame {index:04d} extracted from {filename} at {timestamp}s ({width}x{height} {codec})",
  "Artist": "{tag.artist}",
  "Software": "Frame by Frame (fbf) - Q{quality} {chroma}"
}
```

Then run:

```bash
fbf -K -E exif.example.json clip.mp4
```

### Optional OpenModelDB AI Restoration & Upscaling (`-m` / `--enhance`)

All 9 curated models from [OpenModelDB](https://openmodeldb.info/) are stored in `models/` (with SHA-256 verification in `models/manifest.json`). Restoration models are strictly **1x**; only `upscale` performs **2x** scaling. Models run **strictly in the exact order you provide**:

| Key | Aliases | Scale | OpenModelDB Model | Arch |
| :--- | :--- | :---: | :--- | :--- |
| `denoise` | — | `1x` | `1x-DeNoise-realplksr-otf` | `realplksr` |
| `deblur` | `deblue` | `1x` | `1x-HurrDeblur-SuperUltraCompact` | `compact` |
| `decompression` | `remove-compression`, `dejpeg`, `deh264` | `1x` | `1x-DeH264-realplksr` | `realplksr` |
| `upscale` | `x2`, `2x`, `x2-upscale` | `2x` | `2x-LiveActionV1-SPAN` | `span` |
| `dehalo` | — | `1x` | `1x-Epsilon-one-compact` | `compact` |
| `dedither` | — | `1x` | `1x-DitherDeleterV3-Smooth` | `esrgan` |
| `dehalftone` | `descreen`, `descreentone` | `1x` | `1x-wtp-descreentone-compact` | `compact` |
| `colorize` | `color` | `1x` | `1x-SpongeColor-Lite` | `esrgan` |
| `antialias` | `anti-aliasing`, `aa` | `1x` | `1x-SuperScale` | `span` |

```bash
# Comma-separated ordered chain (decompression -> denoise -> 2x upscale):
fbf -m decompression,denoise,upscale clip.mp4

# Repeated flags preserve exact order (dehalftone -> colorize -> antialias):
fbf --enhance dehalftone --enhance colorize --enhance antialias -C gpu clip.mp4

# Manage & verify bundled OpenModelDB weights:
fbf models list
fbf models verify
fbf models download all
```

### Help Commands (`-h` vs `-H`)

```bash
fbf -h                  # Simplistic quick help
fbf -H                  # Vivid detailed argument reference (--help-ext)
fbf --help-config       # Full config.json key reference & defaults
fbf models --help       # List, download, or SHA-256 verify OpenModelDB models
fbf config --help       # Config inspection, initialization & --open
fbf context-menu --help # Windows Explorer context menu commands
fbf doctor --help       # Environment diagnostics, AI extras & max thread count
```

---

## Windows Explorer & 3rd-Party Context Menu

```powershell
# Current user (HKCU — no Administrator UAC required)
fbf context-menu install

# Export .reg files for manual inspection or enterprise deployment
fbf context-menu export-reg --out-dir .\dist
```

Windows Explorer multi-selection is unified into a single terminal window via `fbf-context` (`windows.debounce-ms`, default `350ms`). Third-party file managers (Directory Opus, Total Commander, XYplorer, OneCommander) are supported natively.

---

## Building & Running Tests

```bash
python3 -m unittest discover -s tests -v
python -m build
```
