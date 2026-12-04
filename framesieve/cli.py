"""Command-line interface for Frame by Frame (`fbf`).

Supports three equivalent ways to pass configuration & runtime options:
1. Gallery-dl style: `-o extractor.base-directory ./out` (or `-o fps=5`)
2. Long flags      : `--base-directory ./out`, `--fps 5`, `--jpeg-quality 90`
3. Case-sensitive single-letter arguments:
   -c  --config [PATH]         Default: "config.json" (opens in OS editor if run with no inputs)
   -C  --cpu [0|int>0|cpu|gpu] Default: 0 ('cpu')
   -v  --verbose               Logs and Warnings
   -vv --debug                 Trace and FFmpeg args
   -vvv --verbose-full         Dumps -v and -vv to screen and output log
   -l  --output-log [PATH]     Default: "output.txt"
   -q  --jpeg-quality [1-100]  Default: 90
   -f  --fps [int>0|native]    Default: 5
   -n  --filename [TEMPLATE]   Default: "{filename}-frame-{index:04d}.{extension}"
   -k  --chroma [0|1|2]        Default: 2 (4:4:4 Highest)
   -K  --get-metadata          Extract container/stream metadata & EXIF tags
   -E  --exif [SCHEMA_FILE]    Apply EXIF metadata schema with native {tags}
   -t  --threads [1..max]      Default: 4 (max = host CPU threads)
   -h  --help                  Simplistic quick help
   -H  --help-ext              Detailed vivid argument reference
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from framesieve import __app_name__, __cli_name__, __version__
from framesieve.config import (
    CHROMA_INDEX_TO_SPEC,
    CONFIG_ALIASES,
    DEFAULT_CONFIG,
    ConfigError,
    ensure_config_file_exists,
    format_config_help,
    format_config_json,
    get_max_threads,
    get_recommended_max_workers,
    load_config,
    open_config_in_default_editor,
)
from framesieve.checkpoint import (
    CheckpointManager,
    extract_uploader_from_filename,
    extract_youtube_video_id,
    load_saved_checkpoint_data,
    parse_structured_argv,
    reconstruct_cli_argv,
    strip_youtube_prefix,
)
from framesieve.downloader import (
    YouTubeValidationError,
    download_youtube_video,
    looks_like_url_candidate,
    parse_and_normalize_url,
)
from framesieve.enhancer import (
    ENHANCEMENT_MODEL_CATALOG,
    check_enhancement_runtime,
    compute_file_sha256,
    download_enhancement_model,
    format_models_table,
    get_bundled_models_dir,
    list_models_status,
    load_manifest_specs,
    normalize_model_token,
    parse_model_chain,
    resolve_model_path,
)
from framesieve.extractor import ExtractionResult, expand_input_paths, process_batch
from framesieve.logger import FrameSieveLogger, setup_logging
from framesieve.progress import AnimatedStatusLine
from framesieve.win_context import (
    DEFAULT_VIDEO_EXTENSIONS,
    generate_install_reg,
    generate_uninstall_reg,
    install_windows_registry,
    uninstall_windows_registry,
)


SUBCOMMANDS = {"extract", "config", "context-menu", "doctor", "models"}


def format_simple_help() -> str:
    """Concise, simplistic quick help (`-h` / `--help`)."""
    max_t = get_max_threads()
    return (
        f"{__app_name__} ({__cli_name__}) v{__version__} — High-resolution JPEG video frame extractor\n\n"
        f"Usage:\n"
        f"  fbf [OPTIONS] <video_files_dirs_or_youtube_urls...>\n\n"
        f"Common Options (also supported via --long-option or -o extractor.<option> value):\n"
        f"  -c, --config [PATH]        Config file in active dir (default: config.json; opens editor if no inputs)\n"
        f"  -C, --cpu VAL              Compute target: 0/'cpu' or int>0/'gpu' (default: 0)\n"
        f"  -f, --fps N                Frames per second (default: 5)\n"
        f"  -q, --jpeg-quality 1-100   JPEG quality (default: 90)\n"
        f"  -n, --filename TPL         Output name (default: '{{filename}}-frame-{{index:04d}}.{{extension}}')\n"
        f"  -k, --chroma 0|1|2         Chroma subsampling: 2=4:4:4, 1=4:2:2, 0=4:2:0 (default: 2)\n"
        f"  -K, --get-metadata         Extract and print/save video metadata tags\n"
        f"  -E, --exif FILE            Embed EXIF metadata using a schema file with native {{tags}}\n"
        f"  -m, --enhance MODELS       Ordered OpenModelDB models (e.g. decompression,denoise,upscale)\n"
        f"  -t, --threads 1..{max_t:<2}        Worker threads (default: {min(4, max_t)}, max: {max_t})\n"
        f"  -s, --skip-vid-errors      Skip broken videos / unreachable YouTube URLs before fatal errors\n"
        f"  --continue                 Resume the last unfinished job from its auto-saved checkpoint\n"
        f"  -l, --output-log [FILE]    Write log file in active dir (default: output.txt)\n"
        f"  -v / -vv / -vvv            Verbose / Debug (FFmpeg args) / Verbose-full (screen + log)\n"
        f"  -o KEY VALUE               Override any config.json option (e.g. -o extractor.base-directory ./out)\n"
        f"  -h, --help                 Show this concise help\n"
        f"  -H, --help-ext             Show detailed reference with vivid descriptions & examples\n\n"
        f"Subcommands: extract | config | models | context-menu | doctor\n"
    )


def format_extended_help() -> str:
    """Vivid, comprehensive argument reference (`-H` / `--help-ext`)."""
    max_t = get_max_threads()
    default_t = min(4, max_t)
    return f"""{__app_name__} ({__cli_name__}) v{__version__} — Detailed Reference (-H / --help-ext)
================================================================================

ARGUMENT EQUIVALENCE
  Every option can be supplied in any of three interchangeable forms:
    1. Gallery-dl key override :  fbf -o extractor.base-directory ./out clip.mp4
    2. Long CLI flag           :  fbf --base-directory ./out clip.mp4
    3. Case-sensitive 1-letter :  fbf -f 5 -q 90 -k 2 -t 4 clip.mp4

CASE-SENSITIVE SINGLE-LETTER & LONG ARGUMENTS
  -c, --config [PATH]
      Type/Default : string (active directory) | Default: "config.json"
      Behavior     : Loads a gallery-dl-style JSON config file when video inputs are given.
                     When invoked WITHOUT video inputs (`fbf --config` or `fbf -c`), opens
                     the config file in the OS built-in Notepad / default text editor
                     (creating a starter config.json automatically if none exists).
      Config Key   : N/A (loader) — also available via `fbf config --open`

  -C, --cpu VALUE
      Type/Default : int (0 or x > 0) or string ("cpu" | "gpu") | Default: 0 ('cpu')
      Behavior     : Selects processing hardware. Use `0` or `"cpu"` for CPU decoding, or a
                     positive device integer (`1`, `2`, ...) / `"gpu"` to request FFmpeg
                     hardware acceleration (`-hwaccel auto`) with automatic CPU fallback.
      Config Key   : -o extractor.cpu <value>

  -f, --fps RATE
      Type/Default : int (>1, or numeric >0 / 'native') | Default: 5
      Behavior     : Frames extracted per second of video. Higher values capture finer
                     motion slices; use `native` to extract every single decoded frame.
      Config Key   : -o extractor.fps <rate>

  -q, --jpeg-quality SCORE
      Type/Default : int (1–100) | Default: 90
      Behavior     : High-resolution JPEG compression quality. Mapped to FFmpeg `-q:v`
                     (and Pillow/OpenCV JPEG quality on fallback).
      Config Key   : -o extractor.jpeg-quality <1-100>

  -n, --filename TEMPLATE
      Type/Default : string | Default: "{{filename}}-frame-{{index:04d}}.{{extension}}"
      Behavior     : Controls output JPEG naming inside `<active_dir>/<video_stem>/`.
                     Supports {{filename}}, {{stem}}, {{index:04d}}, and {{extension}}.
      Config Key   : -o extractor.filename <template>

  -k, --chroma INDEX
      Type/Default : int array index (0, 1, 2) | Default: 2
      Mapping      :
        2 -> 4:4:4 (Highest Color Fidelity)  [FFmpeg: yuvj444p, Pillow subsampling=0]
        1 -> 4:2:2 (Studio Broadcast)        [FFmpeg: yuvj422p, Pillow subsampling=1]
        0 -> 4:2:0 (Compact Standard)        [FFmpeg: yuvj420p, Pillow subsampling=2]
      Config Key   : -o extractor.chroma <0|1|2>

  -K, --get-metadata
      Type/Default : boolean flag | Default: false
      Behavior     : Probes container & stream metadata tags (resolution, codec, fps,
                     bitrate, creation_time, encoder, custom tags), prints a structured
                     report, and writes `<stem>_metadata.json` beside the extracted frames.
      Config Key   : -o extractor.get-metadata true

  -E, --exif FILE
      Type/Default : string path (JSON or Key=Value schema) | Default: null
      Behavior     : Reads an EXIF metadata schema file and losslessly embeds standard
                     TIFF/EXIF APP1 headers into every extracted JPEG without recompressing
                     pixels. Supports native {{tags}}:
                       {{filename}}, {{stem}}, {{index:04d}}, {{timestamp}}, {{width}},
                       {{height}}, {{codec}}, {{fps}}, {{duration}}, {{creation_time}},
                       {{quality}}, {{chroma}}, {{tag.<container_tag>}}
      Config Key   : -o extractor.exif <path>

  -m, --enhance MODELS (also --models)
      Type/Default : comma-separated list or repeated flags | Default: [] (disabled)
      Behavior     : Runs one or more OpenModelDB restoration/upscaling models over each
                     extracted frame in the EXACT order specified (extras required:
                     `pip install -e ".[enhance]"` or `pip install -r requirements-enhance.txt`).
                     All restoration models use 1x scaling; only `upscale` (`x2`) scales 2x:
                       denoise        (1x)  1x-DeNoise-realplksr-otf
                       deblur         (1x)  1x-HurrDeblur-SuperUltraCompact (alias: deblue)
                       decompression  (1x)  1x-DeH264-realplksr (aliases: remove-compression, dejpeg)
                       upscale        (2x)  2x-LiveActionV1-SPAN (aliases: x2, 2x, x2-upscale)
                       dehalo         (1x)  1x-Epsilon-one-compact
                       dedither       (1x)  1x-DitherDeleterV3-Smooth
                       dehalftone     (1x)  1x-wtp-descreentone-compact (alias: descreen)
                       colorize       (1x)  1x-SpongeColor-Lite (alias: color)
                       antialias      (1x)  1x-SuperScale (aliases: anti-aliasing, aa)
                     Example: `fbf -m decompression,denoise,upscale clip.mp4`
                              `fbf --enhance dehalftone --enhance colorize clip.mp4`
                     Manage models: `fbf models list` | `fbf models download all`
      Config Key   : -o extractor.enhance decompression,denoise,upscale

  -t, --threads COUNT
      Type/Default : int (0 < x <= {max_t} available CPU threads) | Default: {default_t}
      Behavior     : Controls concurrent batch workers (`batch.workers`) and FFmpeg thread
                     allocation. Automatically bounded by this machine's {max_t} threads.
      Config Key   : -o batch.workers <count>  (or -o threads <count>)

  -s, --skip-vid-errors
      Type/Default : boolean flag | Default: false
      Behavior     : Universal error-skipping flag across all runs (including `--continue`).
                     Skips missing/corrupt local videos or unreachable YouTube links cleanly
                     with `[WARN !] [SKIP-VID]` before fatal errors are thrown.
      Config Key   : -o batch.skip-vid-errors true

  --continue
      Type/Default : boolean flag | Default: false
      Behavior     : Resumes the last unfinished job from the auto-saved checkpoint in OS
                     temp (`%TEMP%/fbf/fbf_checkpoint.json`). Re-running the exact same
                     command also resumes automatically. Completed runs delete the checkpoint.

  -l, --output-log [PATH]
      Type/Default : string (active directory) | Default: "output.txt"
      Behavior     : Writes persistent timestamped logs (with warning flags) to disk.
                     Passing `-l` or `--output-log` with no path defaults to `output.txt`.
      Config Key   : -o output.log.file <path>

  -v, --verbose
      Logs INFO progress updates, warning flags (`[WARN !]`), and errors (`[ERROR !!]`).

  -vv, --debug
      Adds DEBUG trace messages and exact FFmpeg command-line arguments.

  -vvv, --verbose-full
      Dumps complete `-v` and `-vv` logs plus live FFmpeg trace lines to BOTH the terminal
      screen and the configured output log file (`-l` / `output.log.file`).

  -h, --help          Show simplistic quick-reference help.
  -H, --help-ext      Show this detailed argument reference.
  --help-config       List every config.json key, type, and default value.

DEFAULTS OUTSIDE THE COMMAND LINE
  extractor.recursive                  = true   (scans subfolders automatically)
  extractor.progress.batch-single-bar  = true   (unified in-place [X/Y] batch bar)
  extractor.overwrite                  = true   (overwrites existing frame files)
  extractor.base-directory             = "active"  (saves in <video_dir>/<stem>/)
  extractor.fps                        = 5
  extractor.jpeg-quality               = 90
  extractor.chroma                     = 2      (4:4:4 Highest Color Fidelity)
  extractor.cpu                        = 0      ('cpu')
  batch.workers                        = {default_t}
  batch.auto-save                      = true   (saves progress after every action)

EXAMPLES
  fbf clip.mp4
  fbf yt.be/dQw4w9WgXcQ
  fbf www.youtube.com/watch?v=dQw4w9WgXcQ -f 5 -q 90
  fbf -s local.mp4 https://www.youtube.com/shorts/q9NeN4AYNWc
  fbf --continue
  fbf -f 10 -q 95 -k 2 -t {default_t} -l -vvv ./footage
  fbf --base-directory ./exports --fps 5 --exif exif.example.json -K ./clips
  fbf -o extractor.base-directory ./out -o extractor.chroma 1 clip1.mp4 clip2.mkv
  fbf --config

YOUTUBE LINKS (via yt-dlp)
  Pass any YouTube URL or short URL (with http://, https://, www., or bare
  domain.something such as yt.be/... or youtu.be/...). Frame by Frame queues
  YouTube links into OS temp files, downloads them first as
  `[<video_id>](<username>) <title>.mp4` with a 10 Hz TrueColor bitrate bar,
  immediately extracts all videos in user-provided order, and strips ONLY the
  initial `[<video_id>]` tag afterward.
"""


def _looks_like_video_or_dir(token: str) -> bool:
    """Heuristic to distinguish an input media target or URL from an optional config/log filename."""
    lower = token.lower()
    if lower.endswith((".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts")):
        return True
    if looks_like_url_candidate(token):
        return True
    p = Path(token)
    if p.exists() and p.is_dir():
        return True
    return False


def _extract_dynamic_overrides(
    argv: List[str],
) -> Tuple[List[str], List[Tuple[str, Any]], Dict[str, Any]]:
    """Pre-parse `-o`, `--<config-option>`, and case-sensitive single-letter arguments."""
    remaining: List[str] = []
    overrides: List[Tuple[str, Any]] = []
    meta: Dict[str, Any] = {
        "verbosity": 0,
        "config_flag_used": False,
        "config_path": None,
        "help_simple": False,
        "help_ext": False,
        "continue_requested": False,
        "skip_errors": False,
    }

    known_boolean_flags = {
        "batch-single-bar",
        "skip-existing",
        "overwrite",
        "recursive",
        "ascii",
        "progress",
        "color",
        "warnings-as-flags",
        "continue-on-error",
        "skip-vid-errors",
        "auto-save",
        "summary",
        "keep-open",
        "get-metadata",
    }

    # Case-sensitive single-letter value flags -> canonical config key
    single_value_map = {
        "-C": "extractor.cpu",
        "-q": "extractor.jpeg-quality",
        "-f": "extractor.fps",
        "-n": "extractor.filename",
        "-k": "extractor.chroma",
        "-E": "extractor.exif",
        "-t": "batch.workers",
    }
    ordered_enhance_tokens: List[str] = []

    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--":
            remaining.extend(argv[i + 1 :])
            break

        # Ordered OpenModelDB model chain: `-m a,b` or `-m a -m b` or `--enhance a,b` or `--models a`
        if tok in ("-m", "--enhance", "--models", "--model"):
            if i + 1 >= len(argv):
                raise ConfigError(f"`{tok}` requires one or more model names (e.g. `{tok} denoise,upscale`).")
            try:
                ordered_enhance_tokens.extend(parse_model_chain(argv[i + 1]))
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
            i += 2
            continue
        if tok.startswith(("--enhance=", "--models=", "--model=")):
            val = tok.split("=", 1)[1]
            try:
                ordered_enhance_tokens.extend(parse_model_chain(val))
            except ValueError as exc:
                raise ConfigError(str(exc)) from exc
            i += 1
            continue

        # Resume & error skipping flags
        if tok == "--continue":
            meta["continue_requested"] = True
            i += 1
            continue
        if tok in ("-s", "--skip-vid-errors"):
            meta["skip_errors"] = True
            overrides.append(("batch.skip-vid-errors", "true"))
            i += 1
            continue
        if tok.startswith("--skip-vid-errors="):
            meta["skip_errors"] = True
            val = tok.split("=", 1)[1]
            overrides.append(("batch.skip-vid-errors", val))
            i += 1
            continue

        # Help flags: -h/--help (simple) vs -H/--help-ext (detailed)
        if tok in ("-h", "--help"):
            meta["help_simple"] = True
            i += 1
            continue
        if tok in ("-H", "--help-ext"):
            meta["help_ext"] = True
            i += 1
            continue

        # Verbosity levels: -v/--verbose, -vv/--debug, -vvv/--verbose-full
        if tok in ("-v", "--verbose"):
            meta["verbosity"] = max(meta["verbosity"], 1)
            i += 1
            continue
        if tok in ("-vv", "--debug"):
            meta["verbosity"] = max(meta["verbosity"], 2)
            i += 1
            continue
        if tok in ("-vvv", "--verbose-full"):
            meta["verbosity"] = max(meta["verbosity"], 3)
            i += 1
            continue

        # -K / --get-metadata (uppercase K)
        if tok in ("-K", "--get-metadata"):
            overrides.append(("extractor.get-metadata", "true"))
            i += 1
            continue

        # -c / --config [optional string path | Default: "config.json"]
        if tok in ("-c", "--config", "--config-file"):
            meta["config_flag_used"] = True
            if (
                i + 1 < len(argv)
                and not argv[i + 1].startswith("-")
                and not _looks_like_video_or_dir(argv[i + 1])
            ):
                meta["config_path"] = argv[i + 1]
                i += 2
            else:
                meta["config_path"] = "config.json"
                i += 1
            continue
        if tok.startswith("--config=") or tok.startswith("--config-file="):
            meta["config_flag_used"] = True
            meta["config_path"] = tok.split("=", 1)[1] or "config.json"
            i += 1
            continue

        # -l / --output-log [optional string path | Default: "output.txt"]
        if tok in ("-l", "--output-log"):
            if (
                i + 1 < len(argv)
                and not argv[i + 1].startswith("-")
                and not _looks_like_video_or_dir(argv[i + 1])
            ):
                overrides.append(("output.log.file", argv[i + 1]))
                i += 2
            else:
                overrides.append(("output.log.file", "output.txt"))
                i += 1
            continue
        if tok.startswith("--output-log="):
            overrides.append(("output.log.file", tok.split("=", 1)[1] or "output.txt"))
            i += 1
            continue

        # Case-sensitive single-letter value flags (-C, -q, -f, -n, -k, -E, -t)
        if tok in single_value_map:
            if i + 1 >= len(argv):
                raise ConfigError(f"`{tok}` requires a value.")
            overrides.append((single_value_map[tok], argv[i + 1]))
            i += 2
            continue

        # Handle `-o key=value` or `-o key value`
        if tok in ("-o", "--option"):
            if i + 1 >= len(argv):
                raise ConfigError("`-o/--option` requires a key and value.")
            nxt = argv[i + 1]
            if "=" in nxt:
                key, val = nxt.split("=", 1)
                overrides.append((key.strip(), val.strip()))
                i += 2
            elif i + 2 < len(argv):
                overrides.append((nxt.strip(), argv[i + 2]))
                i += 3
            else:
                raise ConfigError(f"`-o {nxt}` is missing its value.")
            continue

        # Handle `--<config-option> value` or `--<config-option>=value`
        if tok.startswith("--") and len(tok) > 2:
            raw_flag = tok[2:]
            if "=" in raw_flag:
                flag_name, flag_val = raw_flag.split("=", 1)
                norm = flag_name.replace("_", "-")
                if norm in CONFIG_ALIASES or "." in norm:
                    overrides.append((norm, flag_val))
                    i += 1
                    continue
            else:
                norm = raw_flag.replace("_", "-")
                if norm.startswith("no-") and norm[3:] in known_boolean_flags:
                    overrides.append((norm[3:], "false"))
                    i += 1
                    continue
                if norm in CONFIG_ALIASES or "." in norm:
                    if norm in known_boolean_flags:
                        if i + 1 < len(argv) and argv[i + 1].lower() in (
                            "true",
                            "false",
                            "yes",
                            "no",
                            "1",
                            "0",
                        ):
                            overrides.append((norm, argv[i + 1]))
                            i += 2
                        else:
                            overrides.append((norm, "true"))
                            i += 1
                    else:
                        if i + 1 >= len(argv):
                            raise ConfigError(f"`--{norm}` requires a value.")
                        overrides.append((norm, argv[i + 1]))
                        i += 2
                    continue

        remaining.append(tok)
        i += 1

    if ordered_enhance_tokens:
        overrides.append(("extractor.enhance", ordered_enhance_tokens))

    return remaining, overrides, meta


def build_extract_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=__cli_name__,
        add_help=False,
    )
    parser.add_argument("inputs", nargs="*")
    parser.add_argument("--config-ignore", action="store_true")
    parser.add_argument("--batch-file", metavar="FILE")
    parser.add_argument("--no-progress", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--help-config", action="store_true")
    parser.add_argument("--continue", action="store_true", dest="continue_flag")
    parser.add_argument("-s", "--skip-vid-errors", action="store_true")
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    return parser


def build_config_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fbf config",
        description="Inspect, initialize, open, or validate Frame by Frame config.json files.",
    )
    parser.add_argument(
        "--init",
        metavar="PATH",
        nargs="?",
        const="config.json",
        help="Write a default gallery-dl-style config.json to PATH (default: ./config.json).",
    )
    parser.add_argument(
        "--if-missing",
        action="store_true",
        help="With --init, only write config.json if the target file does not already exist.",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=None,
        metavar="N",
        help="Override detected #max-workers guidance value when initializing config.json.",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Open the config.json file in the OS default Notepad / text editor.",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Print the active merged configuration as formatted JSON.",
    )
    parser.add_argument(
        "--keys",
        action="store_true",
        help="List all config.json keys and descriptions.",
    )
    parser.add_argument("-c", "--config-file", dest="config_file", metavar="PATH")
    return parser


def build_context_menu_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fbf context-menu",
        description=(
            "Manage the Windows Explorer (and 3rd-party file manager) right-click menu "
            "'Process with Frame by Frame' supporting simultaneous multi-file selection."
        ),
    )
    sub = parser.add_subparsers(dest="action", required=True)

    p_install = sub.add_parser("install", help="Register 'Process with Frame by Frame' in Windows Registry.")
    p_install.add_argument("--label", default="Process with Frame by Frame")
    p_install.add_argument("--scope", choices=["hkcu", "hklm"], default="hkcu")
    p_install.add_argument("--extensions", default=",".join(DEFAULT_VIDEO_EXTENSIONS))

    p_uninstall = sub.add_parser("uninstall", help="Remove 'Process with Frame by Frame' from Windows Registry.")
    p_uninstall.add_argument("--scope", choices=["hkcu", "hklm"], default="hkcu")
    p_uninstall.add_argument("--extensions", default=",".join(DEFAULT_VIDEO_EXTENSIONS))

    p_export = sub.add_parser("export-reg", help="Generate install and uninstall .reg files.")
    p_export.add_argument("--out-dir", default=".")
    p_export.add_argument("--label", default="Process with Frame by Frame")
    p_export.add_argument("--scope", choices=["hkcu", "hklm"], default="hkcu")
    p_export.add_argument("--extensions", default=",".join(DEFAULT_VIDEO_EXTENSIONS))
    return parser


def handle_config_subcommand(
    argv: List[str],
    overrides: List[Tuple[str, Any]],
    explicit_cfg: Optional[str] = None,
) -> int:
    parser = build_config_parser()
    args = parser.parse_args(argv)
    cfg_target = args.config_file or explicit_cfg
    if args.keys:
        print(format_config_help())
        return 0
    if args.open:
        target = ensure_config_file_exists(cfg_target)
        mechanism = open_config_in_default_editor(target)
        print(f"Opened config file in default editor ({mechanism}): {target}")
        return 0
    if args.init:
        target = Path(args.init).expanduser()
        if args.if_missing and target.exists():
            print(f"Existing Frame by Frame config preserved: {target.resolve()}")
            return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        resolved_max = (
            max(4, args.max_workers)
            if args.max_workers is not None
            else get_recommended_max_workers()
        )
        target.write_text(
            format_config_json(DEFAULT_CONFIG, max_workers=resolved_max),
            encoding="utf-8",
        )
        print(f"Wrote default Frame by Frame config (#max-workers={resolved_max}) to: {target.resolve()}")
        return 0
    config, loaded = load_config(config_path=cfg_target, overrides=overrides)
    if loaded:
        print(f"# Loaded from: {', '.join(loaded)}", file=sys.stderr)
    print(format_config_json(config), end="")
    return 0


def handle_context_menu_subcommand(argv: List[str]) -> int:
    parser = build_context_menu_parser()
    args = parser.parse_args(argv)
    exts = [e.strip() for e in args.extensions.split(",") if e.strip()]

    if args.action == "export-reg":
        out_dir = Path(args.out_dir).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        install_path = out_dir / "fbf_install_context_menu.reg"
        uninstall_path = out_dir / "fbf_uninstall_context_menu.reg"
        install_path.write_text(
            generate_install_reg(label=args.label, extensions=exts, scope=args.scope),
            encoding="utf-8",
        )
        uninstall_path.write_text(
            generate_uninstall_reg(extensions=exts, scope=args.scope),
            encoding="utf-8",
        )
        print(f"Generated: {install_path.resolve()}")
        print(f"Generated: {uninstall_path.resolve()}")
        return 0

    if args.action == "install":
        count = install_windows_registry(label=args.label, extensions=exts, scope=args.scope)
        print(f"Registered '{args.label}' across {count} Windows file/folder associations ({args.scope.upper()}).")
        return 0

    if args.action == "uninstall":
        removed = uninstall_windows_registry(extensions=exts, scope=args.scope)
        print(f"Removed {removed} registry key(s) from {args.scope.upper()}.")
        return 0
    return 0


def handle_doctor_subcommand(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="fbf doctor",
        description="Check system environment, FFmpeg/OpenCV/Pillow availability, and CPU threads.",
    )
    parser.parse_args(argv)

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    has_cv2 = False
    has_pil = False
    has_colorama = False
    has_ytdlp = False
    try:
        import cv2  # type: ignore  # noqa: F401
        has_cv2 = True
    except ImportError:
        pass
    try:
        import PIL  # type: ignore  # noqa: F401
        has_pil = True
    except ImportError:
        pass
    try:
        import colorama  # type: ignore  # noqa: F401
        has_colorama = True
    except ImportError:
        pass
    try:
        import yt_dlp  # type: ignore  # noqa: F401
        has_ytdlp = True
    except ImportError:
        pass

    enh_rt = check_enhancement_runtime()
    model_rows = list_models_status()
    installed_models = sum(1 for r in model_rows if r["installed"])
    accel_str = "CUDA" if enh_rt["cuda_available"] else ("MPS" if enh_rt["mps_available"] else "CPU")

    print(f"{__app_name__} ({__cli_name__}) v{__version__} Environment Diagnostics")
    print(f"  Package     : {Path(__file__).resolve().parent}")
    print(f"  Python      : {platform.python_version()} ({sys.executable})")
    print(f"  Platform    : {platform.system()} {platform.release()}")
    print(f"  Max Threads : {get_max_threads()} (default -t: {min(4, get_max_threads())})")
    print(f"  FFmpeg      : {ffmpeg_path or 'NOT FOUND (install FFmpeg for fastest extraction)'}")
    print(f"  FFprobe     : {ffprobe_path or 'NOT FOUND'}")
    print(f"  OpenCV      : {'installed' if has_cv2 else 'not installed'}")
    print(f"  Pillow      : {'installed' if has_pil else 'not installed'}")
    print(f"  Colorama    : {'installed' if has_colorama else 'not installed'}")
    print(f"  yt-dlp      : {'installed' if has_ytdlp else 'not installed (pip install yt-dlp for YouTube URLs)'}")
    ai_status = (
        f"ready ({accel_str})"
        if enh_rt["ready"]
        else 'not installed (pip install -e ".[enhance]")'
    )
    print(
        f"  AI Extras   : {ai_status}"
        f" [torch={enh_rt['torch_version'] or 'no'}, spandrel={enh_rt['spandrel_version'] or 'no'}]"
    )
    print(f"  OpenModelDB : {installed_models}/{len(model_rows)} model(s) ready in {get_bundled_models_dir()}")
    return 0 if (ffmpeg_path or has_cv2) else 1


def handle_models_subcommand(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="fbf models",
        description="List, download, or SHA-256 verify curated OpenModelDB enhancement models.",
    )
    sub = parser.add_subparsers(dest="action")

    p_list = sub.add_parser("list", help="Show all 9 curated OpenModelDB models and local status.")
    p_list.add_argument("--models-dir", default=None)

    p_dl = sub.add_parser("download", help="Download one, multiple, or 'all' OpenModelDB models.")
    p_dl.add_argument("names", nargs="+", help="Model keys (e.g. denoise upscale) or 'all'.")
    p_dl.add_argument("--models-dir", default=None)

    p_ver = sub.add_parser("verify", help="Verify SHA-256 hashes of all installed OpenModelDB models.")
    p_ver.add_argument("--models-dir", default=None)

    args = parser.parse_args(argv)
    action = args.action or "list"
    models_dir_opt = getattr(args, "models_dir", None)

    if action == "list":
        print(format_models_table(models_dir_setting=models_dir_opt))
        return 0

    if action == "download":
        targets: List[str] = []
        for raw in args.names:
            if raw.strip().lower() == "all":
                targets.extend(ENHANCEMENT_MODEL_CATALOG.keys())
            else:
                try:
                    targets.extend(parse_model_chain(raw))
                except ValueError as exc:
                    print(f"[ERROR !!] {exc}", file=sys.stderr)
                    return 2
        # Deduplicate preserving order
        ordered_targets = list(dict.fromkeys(targets))
        dest_dir = Path(models_dir_opt).expanduser() if models_dir_opt else get_bundled_models_dir()
        for idx, key in enumerate(ordered_targets, start=1):
            try:
                path = download_enhancement_model(
                    key,
                    target_dir=dest_dir,
                    show_progress=True,
                    item_index=idx,
                    total_items=len(ordered_targets),
                )
                print(f"[Models] Ready ({idx}/{len(ordered_targets)}): {key} -> {path}")
            except Exception as exc:
                print(f"[ERROR !!] Failed downloading '{key}': {exc}", file=sys.stderr)
                return 1
        return 0

    if action == "verify":
        specs = load_manifest_specs()
        ok_all = True
        for key, spec in specs.items():
            path = resolve_model_path(key, models_dir_setting=models_dir_opt)
            if path is None:
                print(f"  [MISSING] {key:<14} ({spec.filename})")
                ok_all = False
                continue
            actual = compute_file_sha256(path)
            if spec.sha256 and actual != spec.sha256:
                print(f"  [CORRUPT] {key:<14} ({path.name}) expected {spec.sha256[:12]} got {actual[:12]}")
                ok_all = False
            else:
                print(f"  [OK]      {key:<14} ({path.name}, sha256={actual[:12]}...)")
        return 0 if ok_all else 1

    return 0


def _resolve_collision_path(target_path: Path, old_path: Path) -> Tuple[Path, bool]:
    """Return `(resolved_path, had_collision)`. Collision numbering starts at ` (1)`, then ` (2)`, ..."""
    if not target_path.exists() or target_path.resolve() == old_path.resolve():
        return target_path, False

    stem = target_path.stem
    ext = target_path.suffix
    counter = 1
    while True:
        cand = target_path.parent / f"{stem} ({counter}){ext}"
        if not cand.exists() or cand.resolve() == old_path.resolve():
            return cand, True
        counter += 1


def _execute_staged_pipeline(
    raw_inputs: List[str],
    config: Dict[str, Any],
    logger: FrameSieveLogger,
    checkpoint: CheckpointManager,
    args: argparse.Namespace,
    meta: Dict[str, Any],
) -> int:
    continue_on_error = bool(config.get("batch", {}).get("continue-on-error", True))
    skip_errors = checkpoint.skip_errors
    progress_enabled = bool(config.get("output", {}).get("progress", True)) and not args.quiet
    color_enabled = bool(config.get("output", {}).get("color", True))

    # =========================================================================
    # STAGE 1: SCANNING & QUEUE CREATION (Preserving Exact User Input Order)
    # =========================================================================
    if not checkpoint.resumed:
        items: List[Dict[str, Any]] = []
        ytdlp_urls: List[str] = []
        extractor_entries: List[str] = []
        seen_local: set[Path] = set()
        local_count = 0
        yt_count = 0
        order_counter = 0

        for raw_token in raw_inputs:
            if looks_like_url_candidate(raw_token):
                try:
                    normalized_candidates = parse_and_normalize_url(raw_token)
                    full_url = normalized_candidates[0]
                except YouTubeValidationError as exc:
                    order_counter += 1
                    if skip_errors:
                        logger.warning(
                            "Skipping YouTube URL '%s': %s (error skipped via -s/--skip-vid-errors)",
                            raw_token,
                            exc,
                            flag="SKIP-VID",
                        )
                        items.append(
                            {
                                "id": f"item_{order_counter:03d}",
                                "order": order_counter,
                                "kind": "youtube",
                                "source": raw_token,
                                "status": "skipped",
                                "error": str(exc),
                            }
                        )
                        continue
                    logger.error("Failed YouTube URL '%s': %s", raw_token, exc, flag="YOUTUBE-URL")
                    items.append(
                        {
                            "id": f"item_{order_counter:03d}",
                            "order": order_counter,
                            "kind": "youtube",
                            "source": raw_token,
                            "status": "failed",
                            "error": str(exc),
                        }
                    )
                    if not continue_on_error:
                        checkpoint.items = items
                        checkpoint.write_queues(ytdlp_urls, extractor_entries)
                        return 1
                    continue

                order_counter += 1
                yt_count += 1
                video_tag = extract_youtube_video_id(full_url) or extract_youtube_video_id(raw_token)
                ytdlp_urls.append(full_url)
                extractor_entries.append(f"[{video_tag}]" if video_tag else full_url)
                items.append(
                    {
                        "id": f"item_{order_counter:03d}",
                        "order": order_counter,
                        "kind": "youtube",
                        "source": raw_token,
                        "resolved_url": full_url,
                        "video_tag": video_tag,
                        "status": "pending",
                    }
                )
            else:
                expanded = expand_input_paths([raw_token], config)
                if not expanded:
                    if skip_errors:
                        order_counter += 1
                        logger.warning(
                            "Skipping '%s': No matching local video file found (error skipped via -s/--skip-vid-errors)",
                            raw_token,
                            flag="SKIP-VID",
                        )
                        items.append(
                            {
                                "id": f"item_{order_counter:03d}",
                                "order": order_counter,
                                "kind": "local",
                                "source": raw_token,
                                "status": "skipped",
                                "error": "File not found",
                            }
                        )
                    continue
                for p in expanded:
                    resolved_p = p.resolve()
                    if resolved_p in seen_local:
                        continue
                    seen_local.add(resolved_p)
                    order_counter += 1
                    local_count += 1
                    extractor_entries.append(str(resolved_p))
                    items.append(
                        {
                            "id": f"item_{order_counter:03d}",
                            "order": order_counter,
                            "kind": "local",
                            "source": raw_token,
                            "video_path": str(resolved_p),
                            "clean_stem": strip_youtube_prefix(resolved_p.stem),
                            "status": "pending",
                        }
                    )

        checkpoint.items = items
        if not items:
            logger.error("No matching video files found for inputs: %s", ", ".join(raw_inputs), flag="NO-INPUTS")
            return 1

        checkpoint.write_queues(ytdlp_urls, extractor_entries)
        if not args.quiet:
            print(f"[Scan] Discovered {local_count} local video(s) and {yt_count} YouTube URL(s) ({len(items)} total).")
            if ytdlp_urls:
                print(f"[Scan] Queued yt-dlp list    -> {checkpoint.ytdlp_queue_path}")
            print(f"[Scan] Queued extractor list -> {checkpoint.extractor_queue_path}")
    else:
        done_count = sum(1 for it in checkpoint.items if it.get("status") in ("extracted", "renamed"))
        if not args.quiet:
            print(
                f"[Resume] Restoring saved session {checkpoint.session_id} "
                f"(stage: {checkpoint.stage}, {done_count}/{len(checkpoint.items)} already completed)..."
            )

    # =========================================================================
    # STAGE 2: YT-DLP DOWNLOADS — DOWNLOAD ONLY (Processes yt-dlp queue FIRST)
    # =========================================================================
    yt_items = sorted(
        [it for it in checkpoint.items if it.get("kind") == "youtube" and it.get("status") != "skipped"],
        key=lambda it: int(it.get("order", 0)),
    )
    pending_yt = [it for it in yt_items if it.get("status") in ("pending", "failed")]

    if yt_items:
        if pending_yt:
            if not args.quiet:
                print(f"[YouTube Download] Processing {len(pending_yt)} video(s) from yt-dlp queue...")
            for idx, it in enumerate(yt_items, start=1):
                if it.get("status") in ("downloaded", "extracted", "renamed", "skipped"):
                    continue
                raw_url = str(it.get("source") or it.get("resolved_url") or "")
                try:
                    downloaded_path = download_youtube_video(
                        raw_url,
                        config,
                        logger,
                        item_index=idx,
                        total_items=len(yt_items),
                    )
                    it["video_path"] = str(downloaded_path)
                    it["clean_stem"] = strip_youtube_prefix(downloaded_path.stem)
                    uploader = extract_uploader_from_filename(downloaded_path.name)
                    if uploader:
                        it["uploader"] = uploader
                    if not it.get("video_tag"):
                        tag_match = downloaded_path.name
                        if tag_match.startswith("[") and "]" in tag_match:
                            it["video_tag"] = tag_match[1 : tag_match.index("]")]
                    it["status"] = "downloaded"
                    it.pop("error", None)
                    checkpoint.sync_extractor_queue_from_items()
                    checkpoint.save("download")
                except (YouTubeValidationError, RuntimeError, Exception) as exc:
                    if skip_errors:
                        it["status"] = "skipped"
                        it["error"] = str(exc)
                        logger.warning(
                            "Skipping YouTube URL '%s': %s (error skipped via -s/--skip-vid-errors)",
                            raw_url,
                            exc,
                            flag="SKIP-VID",
                        )
                        checkpoint.sync_extractor_queue_from_items()
                        checkpoint.save("download")
                    else:
                        it["status"] = "failed"
                        it["error"] = str(exc)
                        logger.error("Failed YouTube URL '%s': %s", raw_url, exc, flag="YOUTUBE-URL")
                        checkpoint.save("download")
                        if not continue_on_error:
                            return 1

            completed_dl = sum(1 for it in yt_items if it.get("status") in ("downloaded", "extracted", "renamed"))
            if not args.quiet:
                print(f"[YouTube Download] Completed {completed_dl}/{len(yt_items)} download(s). Starting Frame by Frame extraction...")
        elif checkpoint.resumed and not args.quiet:
            print(f"[YouTube Download] All {len(yt_items)}/{len(yt_items)} YouTube download(s) already completed — skipping download phase.")

    checkpoint.sync_extractor_queue_from_items()
    checkpoint.save("extract")

    # =========================================================================
    # STAGE 3: FBF FRAME EXTRACTION — ALL VIDEOS IN EXACT USER INPUT ORDER
    # =========================================================================
    ordered_items = sorted(checkpoint.items, key=lambda it: int(it.get("order", 0)))
    all_extractable_items = [
        it for it in ordered_items
        if it.get("video_path") and it.get("status") != "skipped"
    ]
    pending_extract_items = [
        it for it in all_extractable_items
        if it.get("status") in ("pending", "downloaded", "failed")
    ]

    total_frames_written = 0
    if pending_extract_items:
        ext_cfg = config.get("extractor", {})
        chroma_label = ext_cfg.get("chroma-subsampling", "4:4:4")
        if not args.quiet:
            if checkpoint.resumed and len(pending_extract_items) < len(all_extractable_items):
                first_idx = all_extractable_items.index(pending_extract_items[0]) + 1
                print(
                    f"[Extract] Resuming extraction from [{first_idx}/{len(all_extractable_items)}] "
                    f"({len(pending_extract_items)} remaining of {len(all_extractable_items)} total)..."
                )
            else:
                print(
                    f"[Extract] Processing {len(pending_extract_items)} video(s) from extractor queue "
                    f"in user order (fps={ext_cfg.get('fps', 5)}, quality={ext_cfg.get('jpeg-quality', 90)}, chroma={chroma_label})..."
                )

        # Map resolved path -> exact 1-based user order index + item dict
        path_to_item: Dict[Path, Dict[str, Any]] = {}
        index_map: Dict[Path, int] = {}
        for display_i, it in enumerate(all_extractable_items, start=1):
            vp = Path(str(it["video_path"])).resolve()
            index_map[vp] = display_i
            path_to_item[vp] = it

        video_paths_to_extract = [Path(str(it["video_path"])) for it in pending_extract_items]

        def _on_extract_done(res: ExtractionResult) -> None:
            nonlocal total_frames_written
            resolved_vp = res.video_path.resolve()
            item_ref = path_to_item.get(resolved_vp)
            if item_ref is not None:
                if res.success:
                    item_ref["status"] = "extracted"
                    item_ref["extracted_count"] = res.extracted_count
                    item_ref.pop("error", None)
                else:
                    if skip_errors:
                        item_ref["status"] = "skipped"
                    else:
                        item_ref["status"] = "failed"
                    item_ref["error"] = res.error or "Extraction failed"
                checkpoint.save("extract")
            total_frames_written += res.extracted_count

        process_batch(
            video_paths_to_extract,
            config,
            logger,
            total_batch_files=len(all_extractable_items),
            index_map=index_map,
            on_item_complete=_on_extract_done,
            skip_errors=skip_errors,
            preserve_order=True,
        )

    # =========================================================================
    # STAGE 4: RENAMING DOWNLOADED VIDEOS TO PROPER CONFIGURATIONS (330ms ...)
    # =========================================================================
    rename_items = [
        it for it in ordered_items
        if it.get("kind") == "youtube" and it.get("status") == "extracted" and it.get("video_path")
    ]
    if rename_items:
        checkpoint.save("rename")
        anim = AnimatedStatusLine(
            message="Renaming Downloaded Videos to Proper Configurations",
            interval_sec=0.33,
            enabled=progress_enabled,
            color_enabled=color_enabled,
        )
        logger.stream_handler.set_progress_hooks(anim.clear_line, anim.redraw_line)
        anim.start()
        try:
            for it in rename_items:
                old_path = Path(str(it["video_path"]))
                if not old_path.is_file():
                    it["status"] = "renamed"
                    checkpoint.save("rename")
                    continue
                orig_name = old_path.name
                clean_name = strip_youtube_prefix(orig_name)
                desired_target = old_path.parent / clean_name
                try:
                    resolved_target, had_collision = _resolve_collision_path(desired_target, old_path)
                    if had_collision:
                        logger.warning(
                            "[warning] Target '%s' already exists; renamed to '%s'",
                            desired_target.name,
                            resolved_target.name,
                            flag="RENAME-COLLISION",
                        )
                    if resolved_target.resolve() != old_path.resolve():
                        old_path.rename(resolved_target)
                    it["video_path"] = str(resolved_target.resolve())
                    it["status"] = "renamed"
                    it.pop("error", None)
                    checkpoint.save("rename")
                except OSError as exc:
                    if skip_errors:
                        it["status"] = "skipped"
                        it["error"] = str(exc)
                        logger.warning(
                            "Skipping rename for '%s': %s (error skipped via -s/--skip-vid-errors)",
                            orig_name,
                            exc,
                            flag="SKIP-VID",
                        )
                    else:
                        it["status"] = "failed"
                        it["error"] = str(exc)
                        logger.error("Failed renaming '%s': %s", orig_name, exc, flag="RENAME-FAIL")
                    checkpoint.save("rename")
        finally:
            anim.finish()
            logger.stream_handler.set_progress_hooks(None, None)

    # =========================================================================
    # STAGE 5: TERMINATION & CLEANUP
    # =========================================================================
    succeeded = sum(1 for it in checkpoint.items if it.get("status") in ("extracted", "renamed"))
    skipped_count = sum(1 for it in checkpoint.items if it.get("status") == "skipped")
    failed_count = sum(1 for it in checkpoint.items if it.get("status") in ("failed", "pending", "downloaded"))

    if failed_count == 0:
        checkpoint.save("done")
        checkpoint.cleanup_completed()
        if not args.quiet:
            print("[Cleanup] Removed temporary queue files and completed auto-save checkpoint.")
    else:
        checkpoint.save()
        if not args.quiet:
            print(
                f"[Resume] {failed_count} item(s) did not complete. Checkpoint preserved — "
                f"re-run the exact same command or run `fbf --continue` to retry."
            )

    if bool(config.get("batch", {}).get("summary", True)) and not args.quiet:
        skip_segment = f", {skipped_count} skipped (-s)" if skipped_count > 0 else ""
        print(
            f"Summary: {succeeded}/{len(checkpoint.items)} file(s) succeeded{skip_segment}, "
            f"{total_frames_written} JPEG frame(s) written, "
            f"{logger.warning_count} warning(s), {failed_count} failure(s)."
        )

    return 0 if failed_count == 0 else 1


def main(argv: Optional[List[str]] = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    if raw_argv and raw_argv[0] in SUBCOMMANDS:
        subcmd = raw_argv[0]
        rest = raw_argv[1:]
        if subcmd == "context-menu":
            return handle_context_menu_subcommand(rest)
        if subcmd == "doctor":
            return handle_doctor_subcommand(rest)
        if subcmd == "models":
            return handle_models_subcommand(rest)
        if subcmd == "config":
            clean_rest, overrides, meta = _extract_dynamic_overrides(rest)
            if meta["help_simple"] or meta["help_ext"]:
                clean_rest.append("--help")
            return handle_config_subcommand(clean_rest, overrides, explicit_cfg=meta["config_path"])
        raw_argv = rest

    try:
        clean_argv, dynamic_overrides, meta = _extract_dynamic_overrides(raw_argv)
    except ConfigError as exc:
        print(f"[ERROR !!] {exc}", file=sys.stderr)
        return 2

    if meta["help_ext"]:
        print(format_extended_help())
        return 0
    if meta["help_simple"]:
        print(format_simple_help())
        return 0

    parser = build_extract_parser()
    args = parser.parse_args(clean_argv)

    if args.help_config:
        print(format_config_help())
        return 0

    raw_inputs = list(args.inputs)
    if args.batch_file:
        bf = Path(args.batch_file).expanduser()
        if not bf.is_file():
            print(f"[ERROR !!] Batch file not found: {bf}", file=sys.stderr)
            return 2
        raw_inputs.extend(
            line.strip() for line in bf.read_text(encoding="utf-8").splitlines() if line.strip()
        )

    continue_requested = bool(meta["continue_requested"] or getattr(args, "continue_flag", False))

    # If `--continue` was invoked with no explicit inputs, restore saved argv options & vids first
    if continue_requested and not raw_inputs:
        saved_ckpt = load_saved_checkpoint_data()
        if not saved_ckpt:
            print("[WARN !] [RESUME] No unfinished save point found to continue.", file=sys.stderr)
            return 1
        saved_argv_obj = saved_ckpt.get("argv") if isinstance(saved_ckpt.get("argv"), dict) else {}
        saved_vids = [str(v) for v in (saved_ckpt.get("vids") or [])]
        reconstructed_opts = reconstruct_cli_argv(saved_argv_obj, [])
        try:
            _, restored_overrides, restored_meta = _extract_dynamic_overrides(reconstructed_opts)
        except ConfigError:
            restored_overrides, restored_meta = [], {}
        # Current run overrides take precedence over saved checkpoint overrides
        dynamic_overrides = restored_overrides + dynamic_overrides
        if not meta["config_flag_used"] and restored_meta.get("config_flag_used"):
            meta["config_flag_used"] = True
            meta["config_path"] = restored_meta.get("config_path")
        meta["verbosity"] = max(meta["verbosity"], int(restored_meta.get("verbosity", 0)))
        raw_inputs = saved_vids

    # If `-c` / `--config` was invoked with NO video inputs, open config in OS default Notepad/editor
    if meta["config_flag_used"] and not raw_inputs and not continue_requested:
        try:
            target_cfg = ensure_config_file_exists(meta["config_path"])
            mechanism = open_config_in_default_editor(target_cfg)
            print(f"Opened config file in OS default editor ({mechanism}): {target_cfg}")
            return 0
        except ConfigError as exc:
            print(f"[ERROR !!] {exc}", file=sys.stderr)
            return 2

    if args.no_progress:
        dynamic_overrides.append(("output.progress", "false"))

    try:
        config, loaded_configs = load_config(
            config_path=meta["config_path"] if meta["config_flag_used"] else None,
            ignore_default_configs=args.config_ignore,
            overrides=dynamic_overrides,
        )
    except ConfigError as exc:
        print(f"[ERROR !!] Configuration error: {exc}", file=sys.stderr)
        return 2

    logger = setup_logging(config, verbosity=meta["verbosity"], quiet=args.quiet)
    if loaded_configs:
        logger.debug("Loaded config file(s): %s", ", ".join(loaded_configs))

    if not raw_inputs and not continue_requested:
        print(format_simple_help())
        return 0

    skip_errors = bool(
        meta["skip_errors"]
        or getattr(args, "skip_vid_errors", False)
        or config.get("batch", {}).get("skip-vid-errors", False)
    )
    auto_save_enabled = bool(config.get("batch", {}).get("auto-save", True))
    structured_argv = parse_structured_argv(raw_argv, raw_inputs)

    checkpoint = CheckpointManager(
        argv_obj=structured_argv,
        vids=raw_inputs,
        continue_requested=continue_requested,
        skip_errors=skip_errors,
        enabled=auto_save_enabled,
    )

    if not raw_inputs and not checkpoint.resumed:
        print(format_simple_help())
        return 0

    try:
        return _execute_staged_pipeline(raw_inputs, config, logger, checkpoint, args, meta)
    except KeyboardInterrupt:
        done_count = sum(1 for it in checkpoint.items if it.get("status") in ("extracted", "renamed"))
        checkpoint.save()
        print(
            f"\n[WARN !] [INTERRUPTED] Execution interrupted by user. "
            f"Progress saved to checkpoint ({done_count}/{len(checkpoint.items)} extracted)."
        )
        print("[Resume] Re-run the exact same command or run `fbf --continue` to resume from your last save point.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
