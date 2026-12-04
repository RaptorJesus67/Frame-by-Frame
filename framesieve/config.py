"""Configuration management with a gallery-dl-inspired nested JSON schema for Frame by Frame (fbf).

Supports:
- Automatic config discovery across CWD, %APPDATA%/fbf, ~/.config/fbf
- Opening active/default config.json in the OS default Notepad / text editor
- Deep merging of user config over defaults
- Overrides via `-o key value`, `-o key=value`, `--key value`, or case-sensitive single-letter flags
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from framesieve.checkpoint import strip_youtube_prefix
from framesieve.enhancer import parse_model_chain


# Chroma subsampling array values (0, 1, 2)
CHROMA_INDEX_TO_SPEC: Dict[int, Dict[str, Any]] = {
    2: {
        "ratio": "4:4:4",
        "label": "4:4:4 (Highest Color Fidelity)",
        "pix_fmt": "yuvj444p",
        "pillow_subsampling": 0,
    },
    1: {
        "ratio": "4:2:2",
        "label": "4:2:2 (Studio Broadcast)",
        "pix_fmt": "yuvj422p",
        "pillow_subsampling": 1,
    },
    0: {
        "ratio": "4:2:0",
        "label": "4:2:0 (Compact Standard)",
        "pix_fmt": "yuvj420p",
        "pillow_subsampling": 2,
    },
}

CHROMA_STRING_TO_INDEX: Dict[str, int] = {
    "4:4:4": 2,
    "444": 2,
    "2": 2,
    "4:2:2": 1,
    "422": 1,
    "1": 1,
    "4:2:0": 0,
    "420": 0,
    "0": 0,
}


def get_max_threads() -> int:
    """Return the host machine's maximum available CPU threads."""
    return max(1, os.cpu_count() or 4)


def get_recommended_max_workers(total_threads: Optional[int] = None) -> int:
    """Return recommended max workers: CPU total threads minus 4 (minimum 4)."""
    total = get_max_threads() if total_threads is None else max(1, int(total_threads))
    return max(4, total - 4)


def _strip_comment_keys(obj: Any) -> Any:
    """Recursively remove '#'-prefixed comment keys from parsed JSON dicts."""
    if isinstance(obj, dict):
        return {k: _strip_comment_keys(v) for k, v in obj.items() if not str(k).startswith("#")}
    if isinstance(obj, list):
        return [_strip_comment_keys(item) for item in obj]
    return obj


def format_config_json(
    config: Dict[str, Any],
    max_workers: Optional[int] = None,
) -> str:
    """Serialize config.json with the two '#max-workers' guidance lines above batch.workers."""
    max_w = get_recommended_max_workers() if max_workers is None else max(4, int(max_workers))
    clean = _strip_comment_keys(config)
    raw = json.dumps(clean, indent=2)

    lines = raw.splitlines()
    out_lines: List[str] = []
    in_batch = False
    inserted = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith('"batch":'):
            in_batch = True
        elif in_batch and stripped.startswith("}"):
            in_batch = False

        if in_batch and not inserted and stripped.startswith('"workers":'):
            indent = line[: len(line) - len(line.lstrip(" "))]
            out_lines.append(
                f'{indent}"#max-workers": "{max_w} max CPU threads available for your PC '
                f'(Your CPU\'s total threads - 4) [4 minimum]",'
            )
            out_lines.append(
                f'{indent}"#max-workers": "DO NOT GO ABOVE THIS UNLESS YOU KNOW WHAT YOU\'RE DOING",'
            )
            inserted = True

        out_lines.append(line)

    return "\n".join(out_lines) + "\n"


DEFAULT_CONFIG: Dict[str, Any] = {
    "extractor": {
        "base-directory": "active",
        "directory": ["{stem}"],
        "filename": "{filename}-frame-{index:04d}.{extension}",
        "extension": "jpg",
        "fps": 5,
        "frame-interval": None,
        "jpeg-quality": 90,
        "chroma": 2,
        "chroma-subsampling": "4:4:4",
        "cpu": 0,
        "scale": None,
        "start-time": None,
        "end-time": None,
        "backend": "auto",
        "skip-existing": False,
        "overwrite": True,
        "recursive": True,
        "get-metadata": False,
        "exif": None,
        "enhance": [],
        "models-directory": "models",
        "enhance-tile-size": 512,
        "enhance-tile-pad": 16,
        "extensions": [
            "mp4",
            "mkv",
            "mov",
            "avi",
            "webm",
            "m4v",
            "wmv",
            "flv",
            "ts",
        ],
        "progress": {
            "mode": "batch",
            "batch-single-bar": True,
            "bar-width": 32,
            "ascii": False,
        },
    },
    "output": {
        "mode": "auto",
        "progress": True,
        "color": True,
        "log": {
            "level": "info",
            "format": "[{asctime}] [{levelname}] {message}",
            "file": None,
            "warnings-as-flags": True,
        },
    },
    "batch": {
        "continue-on-error": True,
        "skip-vid-errors": False,
        "auto-save": True,
        "workers": min(4, get_max_threads()),
        "sort": "name",
        "summary": True,
    },
    "windows": {
        "context-menu-label": "Process with Frame by Frame",
        "shell": "wt",
        "keep-open": True,
        "debounce-ms": 350,
    },
}

# Short CLI / `-o` aliases mapped to canonical gallery-dl-style dotted paths.
CONFIG_ALIASES: Dict[str, str] = {
    "base-directory": "extractor.base-directory",
    "base_directory": "extractor.base-directory",
    "directory": "extractor.directory",
    "filename": "extractor.filename",
    "extension": "extractor.extension",
    "fps": "extractor.fps",
    "frame-interval": "extractor.frame-interval",
    "frame_interval": "extractor.frame-interval",
    "jpeg-quality": "extractor.jpeg-quality",
    "jpeg_quality": "extractor.jpeg-quality",
    "quality": "extractor.jpeg-quality",
    "chroma": "extractor.chroma",
    "chroma-subsampling": "extractor.chroma-subsampling",
    "cpu": "extractor.cpu",
    "scale": "extractor.scale",
    "start-time": "extractor.start-time",
    "end-time": "extractor.end-time",
    "backend": "extractor.backend",
    "skip-existing": "extractor.skip-existing",
    "overwrite": "extractor.overwrite",
    "recursive": "extractor.recursive",
    "get-metadata": "extractor.get-metadata",
    "get_metadata": "extractor.get-metadata",
    "exif": "extractor.exif",
    "enhance": "extractor.enhance",
    "models": "extractor.enhance",
    "model": "extractor.enhance",
    "models-directory": "extractor.models-directory",
    "models_directory": "extractor.models-directory",
    "enhance-tile-size": "extractor.enhance-tile-size",
    "enhance_tile_size": "extractor.enhance-tile-size",
    "enhance-tile-pad": "extractor.enhance-tile-pad",
    "enhance_tile_pad": "extractor.enhance-tile-pad",
    "extensions": "extractor.extensions",
    "progress-mode": "extractor.progress.mode",
    "batch-single-bar": "extractor.progress.batch-single-bar",
    "batch_single_bar": "extractor.progress.batch-single-bar",
    "bar-width": "extractor.progress.bar-width",
    "ascii": "extractor.progress.ascii",
    "progress": "output.progress",
    "color": "output.color",
    "log-level": "output.log.level",
    "log-file": "output.log.file",
    "output-log": "output.log.file",
    "output_log": "output.log.file",
    "log-format": "output.log.format",
    "warnings-as-flags": "output.log.warnings-as-flags",
    "continue-on-error": "batch.continue-on-error",
    "skip-vid-errors": "batch.skip-vid-errors",
    "skip_vid_errors": "batch.skip-vid-errors",
    "auto-save": "batch.auto-save",
    "auto_save": "batch.auto-save",
    "workers": "batch.workers",
    "threads": "batch.workers",
    "batch.threads": "batch.workers",
    "sort": "batch.sort",
    "summary": "batch.summary",
    "context-menu-label": "windows.context-menu-label",
    "shell": "windows.shell",
    "keep-open": "windows.keep-open",
    "debounce-ms": "windows.debounce-ms",
}

CONFIG_DESCRIPTIONS: Dict[str, str] = {
    "extractor.base-directory": "Root output directory ('active' = same folder as input video, or custom path)",
    "extractor.directory": "Subfolder template list inside base-directory (default: ['{stem}'])",
    "extractor.filename": "Output JPEG filename pattern (default: '{filename}-frame-{index:04d}.{extension}', flag: -n)",
    "extractor.extension": "Image extension ('jpg' or 'jpeg')",
    "extractor.fps": "Frames per second to extract (int/float > 0 or 'native'; default: 5, flag: -f)",
    "extractor.frame-interval": "Extract every Nth frame instead of FPS (integer >= 1 or null)",
    "extractor.jpeg-quality": "JPEG quality from 1 to 100 (default: 90, flag: -q)",
    "extractor.chroma": "Chroma subsampling index: 2='4:4:4 (Highest)', 1='4:2:2 (Studio)', 0='4:2:0 (Compact)' (default: 2, flag: -k)",
    "extractor.chroma-subsampling": "Synchronized chroma subsampling ratio ('4:4:4', '4:2:2', or '4:2:0')",
    "extractor.cpu": "Compute device: 0/'cpu' for CPU, or int > 0 / 'gpu' for GPU acceleration (default: 0, flag: -C)",
    "extractor.scale": "Optional resize spec such as '1920:1080' or '1280:-1' (null = native)",
    "extractor.start-time": "Optional start timestamp (seconds or HH:MM:SS)",
    "extractor.end-time": "Optional end timestamp (seconds or HH:MM:SS)",
    "extractor.backend": "Extraction engine: 'auto', 'ffmpeg', or 'opencv'",
    "extractor.skip-existing": "Skip extraction if target frame files already exist (default: false)",
    "extractor.overwrite": "Overwrite existing extracted JPEG files (default: true)",
    "extractor.recursive": "Recursively scan subdirectories when directories are passed (default: true)",
    "extractor.get-metadata": "Extract and display video container/stream metadata tags & EXIF info (flag: -K)",
    "extractor.exif": "Path to EXIF metadata schema file supporting native {tags} (flag: -E)",
    "extractor.enhance": "Ordered OpenModelDB enhancement models to run per frame (flag: -m / --enhance; e.g. ['decompression', 'denoise', 'upscale'])",
    "extractor.models-directory": "Directory storing OpenModelDB model weights (default: 'models')",
    "extractor.enhance-tile-size": "Tile size in pixels for tiled AI inference (0 = disable tiling; default: 512)",
    "extractor.enhance-tile-pad": "Overlap padding in pixels between AI tiles to prevent seams (default: 16)",
    "extractor.extensions": "List of recognized video file extensions",
    "extractor.progress.mode": "'batch' (default) or 'per-file' progress bar",
    "extractor.progress.batch-single-bar": "Enable single in-place progress bar with [X/Y] batch display (default: true)",
    "extractor.progress.bar-width": "Width in characters of the rendered progress bar (default: 32)",
    "extractor.progress.ascii": "Use ASCII (#/-) instead of Unicode block characters",
    "output.mode": "Terminal mode: 'auto', 'tty', or 'plain'",
    "output.progress": "Enable/disable progress bar rendering",
    "output.color": "Enable/disable ANSI color output",
    "output.log.level": "Log verbosity: 'debug', 'info', 'warning', 'error'",
    "output.log.format": "Log line format string",
    "output.log.file": "Path to write persistent output log (flag: -l / --output-log, default when flag used: 'output.txt')",
    "output.log.warnings-as-flags": "Prefix warnings/errors with explicit severity flags ([WARN !], [ERROR !!])",
    "batch.continue-on-error": "Continue processing remaining files if one video fails",
    "batch.skip-vid-errors": "Skip broken videos or unreachable YouTube URLs before fatal errors (flag: -s / --skip-vid-errors)",
    "batch.auto-save": "Auto-save resume checkpoint to OS temp directory after each completed action (default: true)",
    "batch.workers": "Number of concurrent extraction threads (1..max-threads; default: 4, flag: -t / --threads)",
    "batch.sort": "Input batch sort order: 'name', 'mtime', 'size', or 'none'",
    "batch.summary": "Print completion summary table after batch completes",
    "windows.context-menu-label": "Label shown in Windows Explorer right-click menu",
    "windows.shell": "Terminal host for context-menu launch: 'wt', 'powershell', or 'cmd'",
    "windows.keep-open": "Keep terminal window open after processing finishes",
    "windows.debounce-ms": "Milliseconds to collect multi-selected Explorer files into one batch",
}


class ConfigError(ValueError):
    """Raised when configuration loading or validation fails."""


def deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge override dictionary into a copy of base, ignoring '#'-prefixed comment keys."""
    result = copy.deepcopy(base)
    for key, val in override.items():
        if str(key).startswith("#"):
            continue
        if isinstance(val, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], val)
        else:
            result[key] = copy.deepcopy(_strip_comment_keys(val))
    return result


def get_primary_user_config_path() -> Path:
    """Return the canonical per-user config.json path for Frame by Frame (fbf)."""
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "fbf" / "config.json"
        return Path.home() / "fbf" / "config.json"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "fbf" / "config.json"
    return Path.home() / ".config" / "fbf" / "config.json"


def get_default_config_paths() -> List[Path]:
    """Return ordered gallery-dl-style candidate config file paths."""
    candidates: List[Path] = []
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / "fbf" / "config.json")
            candidates.append(Path(appdata) / "framesieve" / "config.json")
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            candidates.append(Path(userprofile) / "fbf" / "config.json")
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg:
            candidates.append(Path(xdg) / "fbf" / "config.json")
            candidates.append(Path(xdg) / "framesieve" / "config.json")
        candidates.append(Path.home() / ".config" / "fbf" / "config.json")
        candidates.append(Path.home() / ".config" / "framesieve" / "config.json")
        candidates.append(Path.home() / ".fbf.conf")

    cwd = Path.cwd()
    candidates.append(cwd / "fbf.conf")
    candidates.append(cwd / "config.json")
    return candidates


def ensure_config_file_exists(
    explicit_path: Optional[str] = None,
    max_workers: Optional[int] = None,
) -> Path:
    """Return the active config file path, creating a default config.json if none exists."""
    if explicit_path:
        target = Path(explicit_path).expanduser()
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(format_config_json(DEFAULT_CONFIG, max_workers=max_workers), encoding="utf-8")
        return target.resolve()

    existing = [p for p in get_default_config_paths() if p.is_file()]
    if existing:
        return existing[-1].resolve()

    primary = get_primary_user_config_path()
    primary.parent.mkdir(parents=True, exist_ok=True)
    primary.write_text(format_config_json(DEFAULT_CONFIG, max_workers=max_workers), encoding="utf-8")
    return primary.resolve()


def open_config_in_default_editor(
    config_path: Path,
    platform_override: Optional[str] = None,
    launcher: Optional[Callable[[List[str]], Any]] = None,
    startfile_fn: Optional[Callable[[str], Any]] = None,
) -> str:
    """Open config_path using the OS's built-in default text editor / Notepad mechanism."""
    plat = (platform_override or sys.platform).lower()
    path_str = str(config_path)
    run_cmd = launcher or (lambda args: subprocess.Popen(args))

    if plat.startswith("win"):
        win_start = startfile_fn or getattr(os, "startfile", None)
        if win_start is not None:
            try:
                win_start(path_str)
                return f"os.startfile({path_str})"
            except OSError:
                pass
        run_cmd(["notepad.exe", path_str])
        return f"notepad.exe {path_str}"

    if plat == "darwin":
        run_cmd(["open", "-t", path_str])
        return f"open -t {path_str}"

    if shutil.which("xdg-open") and (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or launcher is not None
    ):
        run_cmd(["xdg-open", path_str])
        return f"xdg-open {path_str}"

    env_editor = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if env_editor:
        run_cmd([env_editor, path_str])
        return f"{env_editor} {path_str}"

    for fallback in ("nano", "vi"):
        if shutil.which(fallback):
            run_cmd([fallback, path_str])
            return f"{fallback} {path_str}"

    raise ConfigError(
        f"No default text editor mechanism found on this system. Edit '{path_str}' manually."
    )


def resolve_config_key(raw_key: str) -> str:
    """Resolve short aliases and underscore variants to canonical dotted config paths."""
    normalized = raw_key.strip().replace("_", "-")
    if normalized in CONFIG_ALIASES:
        return CONFIG_ALIASES[normalized]
    if raw_key.strip() in CONFIG_ALIASES:
        return CONFIG_ALIASES[raw_key.strip()]
    if normalized.startswith("progress."):
        return f"extractor.{normalized}"
    if normalized.startswith("log."):
        return f"output.{normalized}"
    return normalized


def parse_typed_value(raw_value: Any) -> Any:
    """Parse CLI string values into native JSON/Python types safely."""
    if not isinstance(raw_value, str):
        return raw_value
    stripped = raw_value.strip()
    lower = stripped.lower()
    if lower in ("null", "none", "~"):
        return None
    if lower in ("true", "yes", "on"):
        return True
    if lower in ("false", "no", "off"):
        return False
    if (stripped.startswith("[") and stripped.endswith("]")) or (
        stripped.startswith("{") and stripped.endswith("}")
    ):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass
    try:
        if "." not in stripped and "e" not in lower:
            return int(stripped)
        return float(stripped)
    except ValueError:
        return stripped


def normalize_chroma_index(value: Any) -> int:
    """Normalize chroma value (0, 1, 2 or '4:4:4'/'4:2:2'/'4:2:0') to integer index 0, 1, or 2."""
    if isinstance(value, bool):
        raise ConfigError(f"extractor.chroma must be 0, 1, or 2 (got {value!r})")
    if isinstance(value, int) and value in CHROMA_INDEX_TO_SPEC:
        return value
    key = str(value).strip().lower()
    if key in CHROMA_STRING_TO_INDEX:
        return CHROMA_STRING_TO_INDEX[key]
    raise ConfigError(
        f"extractor.chroma must be 0 (4:2:0 Compact), 1 (4:2:2 Studio), or 2 (4:4:4 Highest); got {value!r}"
    )


def set_nested_value(config: Dict[str, Any], dotted_key: str, value: Any) -> None:
    """Set a value inside nested config dict using dotted path notation."""
    canonical = resolve_config_key(dotted_key)
    parts = canonical.split(".")
    cursor: Dict[str, Any] = config
    for part in parts[:-1]:
        if part not in cursor or not isinstance(cursor[part], dict):
            cursor[part] = {}
        cursor = cursor[part]
    leaf = parts[-1]
    parsed = parse_typed_value(value)

    if canonical == "extractor.directory" and isinstance(parsed, str):
        parsed = [seg for seg in parsed.replace("\\", "/").split("/") if seg]
    if canonical == "extractor.extensions" and isinstance(parsed, str):
        parsed = [ext.strip().lstrip(".").lower() for ext in parsed.split(",") if ext.strip()]
    if canonical == "extractor.enhance":
        try:
            parsed = parse_model_chain(parsed)
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
    if canonical == "extractor.cpu" and isinstance(parsed, str):
        parsed = parsed.strip().lower()

    cursor[leaf] = parsed

    # Synchronize paired settings
    if canonical == "extractor.progress.batch-single-bar":
        cursor["mode"] = "batch" if bool(parsed) else "per-file"
    elif canonical == "extractor.progress.mode":
        cursor["batch-single-bar"] = str(parsed).lower() == "batch"
    elif canonical == "extractor.chroma":
        idx = normalize_chroma_index(parsed)
        cursor["chroma"] = idx
        cursor["chroma-subsampling"] = CHROMA_INDEX_TO_SPEC[idx]["ratio"]
    elif canonical == "extractor.chroma-subsampling":
        idx = normalize_chroma_index(parsed)
        cursor["chroma"] = idx
        cursor["chroma-subsampling"] = CHROMA_INDEX_TO_SPEC[idx]["ratio"]
    elif canonical == "extractor.overwrite":
        cursor["skip-existing"] = not bool(parsed)


def get_nested_value(config: Dict[str, Any], dotted_key: str, default: Any = None) -> Any:
    """Read a nested value from config by dotted key or alias."""
    canonical = resolve_config_key(dotted_key)
    cursor: Any = config
    for part in canonical.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return default
        cursor = cursor[part]
    return cursor


def load_config(
    config_path: Optional[str] = None,
    ignore_default_configs: bool = False,
    overrides: Optional[Iterable[Tuple[str, Any]]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Load merged config and return (config_dict, loaded_file_paths)."""
    config = copy.deepcopy(DEFAULT_CONFIG)
    loaded_files: List[str] = []

    paths_to_check: List[Path] = []
    if not ignore_default_configs:
        paths_to_check.extend(get_default_config_paths())
    if config_path:
        explicit = Path(config_path).expanduser()
        if not explicit.exists():
            raise ConfigError(f"Config file not found: {explicit}")
        paths_to_check.append(explicit)

    seen: set[Path] = set()
    for path in paths_to_check:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        try:
            raw_text = resolved.read_text(encoding="utf-8")
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid JSON in config file '{resolved}': {exc}") from exc
        if not isinstance(parsed, dict):
            raise ConfigError(f"Config root must be a JSON object in '{resolved}'")
        config = deep_merge(config, parsed)
        loaded_files.append(str(resolved))

    if overrides:
        for key, value in overrides:
            set_nested_value(config, key, value)

    validate_config(config)
    return config, loaded_files


def validate_config(config: Dict[str, Any]) -> None:
    """Validate critical configuration invariants."""
    ext = config.get("extractor", {})
    quality = ext.get("jpeg-quality", 90)
    if isinstance(quality, bool) or not isinstance(quality, (int, float)) or not (1 <= int(quality) <= 100):
        raise ConfigError(f"extractor.jpeg-quality must be between 1 and 100 (got {quality!r})")

    fps = ext.get("fps")
    if fps is not None and str(fps).lower() not in ("native", "all"):
        if isinstance(fps, bool) or not isinstance(fps, (int, float)) or float(fps) <= 0:
            raise ConfigError(f"extractor.fps must be a positive number or 'native' (got {fps!r})")

    interval = ext.get("frame-interval")
    if interval is not None:
        if isinstance(interval, bool) or not isinstance(interval, int) or interval < 1:
            raise ConfigError(
                f"extractor.frame-interval must be an integer >= 1 or null (got {interval!r})"
            )

    backend = str(ext.get("backend", "auto")).lower()
    if backend not in ("auto", "ffmpeg", "opencv"):
        raise ConfigError(f"extractor.backend must be 'auto', 'ffmpeg', or 'opencv' (got {backend!r})")

    # Validate and synchronize chroma array index [0, 1, 2]
    if "chroma" in ext:
        idx = normalize_chroma_index(ext["chroma"])
        ext["chroma"] = idx
        ext["chroma-subsampling"] = CHROMA_INDEX_TO_SPEC[idx]["ratio"]
    else:
        idx = normalize_chroma_index(ext.get("chroma-subsampling", "4:4:4"))
        ext["chroma"] = idx
        ext["chroma-subsampling"] = CHROMA_INDEX_TO_SPEC[idx]["ratio"]

    # Validate cpu (-C / --cpu): 0, int > 0, 'cpu', or 'gpu'
    cpu_val = ext.get("cpu", 0)
    if isinstance(cpu_val, bool):
        raise ConfigError(f"extractor.cpu must be 0, int > 0, 'cpu', or 'gpu' (got {cpu_val!r})")
    if isinstance(cpu_val, str):
        if cpu_val.strip().lower() not in ("cpu", "gpu"):
            raise ConfigError(
                f"extractor.cpu string must be 'cpu' or 'gpu' (got {cpu_val!r})"
            )
    elif isinstance(cpu_val, int):
        if cpu_val < 0:
            raise ConfigError(f"extractor.cpu integer must be >= 0 (got {cpu_val!r})")
    else:
        raise ConfigError(f"extractor.cpu must be 0, int > 0, 'cpu', or 'gpu' (got {cpu_val!r})")

    # Validate enhancement models and tiling parameters
    if "enhance" in ext:
        try:
            ext["enhance"] = parse_model_chain(ext["enhance"])
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc

    tile_size = ext.get("enhance-tile-size", 512)
    if isinstance(tile_size, bool) or not isinstance(tile_size, int) or tile_size < 0:
        raise ConfigError(
            f"extractor.enhance-tile-size must be an integer >= 0 (got {tile_size!r})"
        )

    tile_pad = ext.get("enhance-tile-pad", 16)
    if isinstance(tile_pad, bool) or not isinstance(tile_pad, int) or tile_pad < 0:
        raise ConfigError(
            f"extractor.enhance-tile-pad must be an integer >= 0 (got {tile_pad!r})"
        )

    # Validate threads / batch.workers: 0 < x <= max_threads
    max_threads = get_max_threads()
    workers = config.get("batch", {}).get("workers", min(4, max_threads))
    if isinstance(workers, bool) or not isinstance(workers, int) or not (1 <= workers <= max_threads):
        raise ConfigError(
            f"batch.workers (--threads) must be an integer between 1 and {max_threads} available CPU threads (got {workers!r})"
        )


def resolve_output_directory(video_path: Path, config: Dict[str, Any]) -> Path:
    """Resolve output folder for a video file (`<video_dir>/<stem>/` by default)."""
    ext_cfg = config.get("extractor", {})
    base_dir_setting = str(ext_cfg.get("base-directory", "active")).strip()

    if base_dir_setting.lower() in ("active", "same", "source", ""):
        base_dir = video_path.parent
    elif base_dir_setting == ".":
        base_dir = Path.cwd()
    else:
        base_dir = Path(base_dir_setting).expanduser()

    clean_stem = strip_youtube_prefix(video_path.stem)
    template_vars = {
        "stem": clean_stem,
        "filename": clean_stem,
        "name": video_path.name,
        "parent": video_path.parent.name,
        "ext": video_path.suffix.lstrip("."),
    }

    dir_parts = ext_cfg.get("directory", ["{stem}"])
    if isinstance(dir_parts, str):
        dir_parts = [dir_parts]

    target = base_dir
    for segment in dir_parts:
        rendered = str(segment).format(**template_vars).strip()
        sanitized = "".join("_" if ch in '<>:"/\\|?*' else ch for ch in rendered)
        if sanitized:
            target = target / sanitized
    return target


def format_config_help() -> str:
    """Return formatted CLI help listing all gallery-dl-style config keys."""
    lines = [
        "Frame by Frame (fbf) config.json Reference (gallery-dl schema)",
        "Use `-o <key> <value>`, `--<key> <value>`, or single-letter flags (`fbf -H` for full details).",
        "Run `fbf --config` or `fbf -c` (with no inputs) to open config.json in the OS default editor.",
        "",
    ]
    for dotted_key, description in CONFIG_DESCRIPTIONS.items():
        default_val = get_nested_value(DEFAULT_CONFIG, dotted_key)
        lines.append(f"  {dotted_key:<36} default={json.dumps(default_val)}")
        lines.append(f"      {description}")
    return "\n".join(lines)
