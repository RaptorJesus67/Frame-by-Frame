"""Structured progress-safe logging with warning flags and -v / -vv / -vvv levels.

Verbosity mapping:
- 0 (default)            : Warnings & Errors only on screen
- 1 (-v / --verbose)     : INFO logs + WARN ! / ERROR !! flags
- 2 (-vv / --debug)      : DEBUG trace + FFmpeg command args
- 3 (-vvv / --verbose-full): Dumps full -v and -vv trace (including FFmpeg output) to both
                             the screen AND the configured output log file (`-l/--output-log`).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

try:
    import colorama  # type: ignore
except ImportError:  # pragma: no cover - optional fallback
    colorama = None


LEVEL_FLAGS: Dict[int, str] = {
    logging.DEBUG: "DEBUG",
    logging.INFO: "INFO",
    logging.WARNING: "WARN !",
    logging.ERROR: "ERROR !!",
    logging.CRITICAL: "CRITICAL !!!",
}

ANSI_COLORS: Dict[int, str] = {
    logging.DEBUG: "\x1b[90m",
    logging.INFO: "\x1b[36m",
    logging.WARNING: "\x1b[33;1m",
    logging.ERROR: "\x1b[31;1m",
    logging.CRITICAL: "\x1b[41;97;1m",
}
ANSI_RESET = "\x1b[0m"


class ProgressSafeStreamHandler(logging.StreamHandler):
    """StreamHandler that clears any active in-place progress bar before emitting a log line."""

    def __init__(
        self,
        stream=None,
        clear_progress_cb: Optional[Callable[[], None]] = None,
        redraw_progress_cb: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(stream or sys.stderr)
        self._clear_cb = clear_progress_cb
        self._redraw_cb = redraw_progress_cb

    def set_progress_hooks(
        self,
        clear_cb: Optional[Callable[[], None]],
        redraw_cb: Optional[Callable[[], None]],
    ) -> None:
        self._clear_cb = clear_cb
        self._redraw_cb = redraw_cb

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if self._clear_cb:
                self._clear_cb()
            super().emit(record)
            if self._redraw_cb:
                self._redraw_cb()
        except Exception:
            self.handleError(record)


class FlaggedFormatter(logging.Formatter):
    """Formats logs with explicit warning flags ([WARN !], [ERROR !!]) and optional ANSI color."""

    def __init__(
        self,
        fmt: str,
        use_color: bool = True,
        warnings_as_flags: bool = True,
    ) -> None:
        super().__init__(fmt=fmt, datefmt="%H:%M:%S", style="{")
        self.use_color = use_color
        self.warnings_as_flags = warnings_as_flags

    def format(self, record: logging.LogRecord) -> str:
        original_levelname = record.levelname
        try:
            if self.warnings_as_flags:
                flag = LEVEL_FLAGS.get(record.levelno, original_levelname)
            else:
                flag = original_levelname
            if self.use_color and record.levelno in ANSI_COLORS:
                record.levelname = f"{ANSI_COLORS[record.levelno]}{flag}{ANSI_RESET}"
            else:
                record.levelname = flag
            return super().format(record)
        finally:
            record.levelname = original_levelname


class FrameSieveLogger:
    """Wrapper holding configured logger, verbosity level, warning/error counters, and stream hooks."""

    def __init__(
        self,
        logger: logging.Logger,
        stream_handler: ProgressSafeStreamHandler,
        verbosity: int = 0,
        log_file_path: Optional[Path] = None,
    ) -> None:
        self.logger = logger
        self.stream_handler = stream_handler
        self.verbosity = verbosity
        self.log_file_path = log_file_path
        self.warning_count = 0
        self.error_count = 0

    def debug(self, msg: str, *args: Any) -> None:
        self.logger.debug(msg, *args)

    def trace(self, msg: str, *args: Any) -> None:
        """Emit deep trace details (active for -vvv / --verbose-full)."""
        if self.verbosity >= 3:
            self.logger.debug(f"[TRACE] {msg}", *args)

    def info(self, msg: str, *args: Any) -> None:
        self.logger.info(msg, *args)

    def warning(self, msg: str, *args: Any, flag: Optional[str] = None) -> None:
        self.warning_count += 1
        prefix = f"[{flag}] " if flag else ""
        self.logger.warning(f"{prefix}{msg}", *args)

    def error(self, msg: str, *args: Any, flag: Optional[str] = None) -> None:
        self.error_count += 1
        prefix = f"[{flag}] " if flag else ""
        self.logger.error(f"{prefix}{msg}", *args)

    def critical(self, msg: str, *args: Any) -> None:
        self.error_count += 1
        self.logger.critical(msg, *args)


def setup_logging(
    config: Dict[str, Any],
    verbosity: int = 0,
    quiet: bool = False,
) -> FrameSieveLogger:
    """Initialize console + optional file logging based on config and -v/-vv/-vvv flags."""
    if colorama is not None:
        colorama.just_fix_windows_console()

    out_cfg = config.get("output", {})
    log_cfg = out_cfg.get("log", {})

    level_name = str(log_cfg.get("level", "info")).upper()
    level_map = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARN": logging.WARNING,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }
    base_level = level_map.get(level_name, logging.INFO)

    if quiet:
        effective_level = logging.ERROR
    elif verbosity >= 2:
        # Both -vv (--debug) and -vvv (--verbose-full) emit DEBUG + INFO + WARN + ERROR to screen
        effective_level = logging.DEBUG
    elif verbosity == 1:
        effective_level = logging.DEBUG if base_level == logging.DEBUG else logging.INFO
    else:
        effective_level = max(base_level, logging.WARNING)

    logger = logging.getLogger("framesieve")
    logger.setLevel(logging.DEBUG)
    for handler in list(logger.handlers):
        try:
            handler.close()
        except Exception:
            pass
    logger.handlers.clear()
    logger.propagate = False

    use_color = bool(out_cfg.get("color", True)) and sys.stderr.isatty()
    warnings_as_flags = bool(log_cfg.get("warnings-as-flags", True))
    fmt = str(log_cfg.get("format", "[{asctime}] [{levelname}] {message}"))

    stream_handler = ProgressSafeStreamHandler(sys.stderr)
    stream_handler.setLevel(effective_level)
    stream_handler.setFormatter(
        FlaggedFormatter(fmt=fmt, use_color=use_color, warnings_as_flags=warnings_as_flags)
    )
    logger.addHandler(stream_handler)

    log_file = log_cfg.get("file")
    resolved_log_path: Optional[Path] = None
    if log_file:
        resolved_log_path = Path(str(log_file)).expanduser()
        resolved_log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(resolved_log_path, encoding="utf-8")
        # -vvv dumps everything (-v and -vv) to screen AND output log; file always captures full DEBUG when enabled
        file_handler.setLevel(logging.DEBUG if verbosity >= 2 else logging.INFO)
        file_handler.setFormatter(
            FlaggedFormatter(fmt=fmt, use_color=False, warnings_as_flags=warnings_as_flags)
        )
        logger.addHandler(file_handler)

    return FrameSieveLogger(
        logger=logger,
        stream_handler=stream_handler,
        verbosity=verbosity,
        log_file_path=resolved_log_path,
    )
