"""In-place TrueColor terminal progress bars and animated status line for Frame by Frame (fbf).

Shared RGB TrueColor Nomenclature (Download & Extract):
- Active item label text      : White  rgb(255, 255, 255)
- Completed item label text   : Green  rgb(59, 161, 80)   (shown immediately after bar is erased)
- Progress bar |████░░░░|     : Blue   rgb(94, 136, 235)
- Current & Total size/frames : Red    rgb(255, 48, 48)
- Bitrate (Mbps) / Speed (fps): Orange rgb(250, 156, 55)
- ETA (ETA 00:00)             : Blue   rgb(94, 136, 235)
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import time
from typing import IO, Optional, Tuple


# Exact RGB TrueColor palette
RGB_WHITE: Tuple[int, int, int] = (255, 255, 255)
RGB_GREEN: Tuple[int, int, int] = (59, 161, 80)
RGB_BLUE: Tuple[int, int, int] = (94, 136, 235)
RGB_RED: Tuple[int, int, int] = (255, 48, 48)
RGB_ORANGE: Tuple[int, int, int] = (250, 156, 55)

ANSI_RESET = "\x1b[0m"
_ANSI_STRIP_RE = re.compile(r"\x1b\[[0-9;]*m")

_WIN_VT_ENABLED = False


def enable_windows_vt_mode() -> None:
    """Enable Windows 10/11 Virtual Terminal ANSI escape processing if available."""
    global _WIN_VT_ENABLED
    if _WIN_VT_ENABLED or os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
            _WIN_VT_ENABLED = True
    except Exception:
        pass


def ansi_rgb(text: str, rgb: Tuple[int, int, int], enabled: bool = True) -> str:
    """Wrap text in a 24-bit ANSI TrueColor foreground escape sequence."""
    if not enabled:
        return text
    r, g, b = rgb
    return f"\x1b[38;2;{r};{g};{b}m{text}{ANSI_RESET}"


def visible_len(text: str) -> int:
    """Return printable character length ignoring ANSI escape sequences."""
    return len(_ANSI_STRIP_RE.sub("", text))


def format_duration(seconds: Optional[float]) -> str:
    """Format seconds as MM:SS or HH:MM:SS."""
    if seconds is None or seconds < 0 or seconds == float("inf"):
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def truncate_label(label: str, max_len: int = 24) -> str:
    """Truncate filename cleanly for fixed-width single-line rendering."""
    if len(label) <= max_len:
        return label.ljust(max_len)
    if max_len <= 5:
        return label[:max_len]
    return f"{label[: max_len - 3]}..."


def format_bytes(num_bytes: Optional[float]) -> str:
    """Format byte counts into compact human-readable strings."""
    if num_bytes is None or num_bytes < 0:
        return "--"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{val:.1f} TB"


def format_bitrate(bytes_per_sec: Optional[float]) -> str:
    """Format transfer speed (bytes/sec) as live bitrate (bps / kbps / Mbps / Gbps)."""
    if bytes_per_sec is None or bytes_per_sec <= 0:
        return "  0.0 kbps"
    bits_per_sec = float(bytes_per_sec) * 8.0
    if bits_per_sec >= 1_000_000_000.0:
        return f"{bits_per_sec / 1_000_000_000.0:6.2f} Gbps"
    if bits_per_sec >= 1_000_000.0:
        return f"{bits_per_sec / 1_000_000.0:6.2f} Mbps"
    if bits_per_sec >= 1_000.0:
        return f"{bits_per_sec / 1_000.0:6.1f} kbps"
    return f"{bits_per_sec:6.0f} bps"


class InPlaceProgressBar:
    """Renders an updating TrueColor single-line progress bar via carriage return (`\\r`).

    Follows the exact same color nomenclature as `DownloadProgressBar`:
    - White active text, Blue bar & ETA, Red current/total frames, Orange fps speed.
    - When `erase_bar_on_finish=True` (default in staged runs), removes the progress bar &
      metrics immediately upon each video's completion and commits ONLY the completed
      `[X/Y] <filename>` label in green `rgb(59, 161, 80)` to prevent terminal clutter.
    """

    def __init__(
        self,
        total_files: int,
        batch_single_bar: bool = False,
        bar_width: int = 32,
        ascii_only: bool = False,
        enabled: bool = True,
        color_enabled: bool = True,
        erase_bar_on_finish: bool = True,
        stream: Optional[IO[str]] = None,
    ) -> None:
        enable_windows_vt_mode()
        self.total_files = max(1, total_files)
        self.batch_single_bar = batch_single_bar
        self.bar_width = max(10, bar_width)
        self.ascii_only = ascii_only
        self.enabled = enabled
        self.color_enabled = color_enabled
        self.erase_bar_on_finish = erase_bar_on_finish
        self.stream = stream or sys.stdout

        self.current_file_index = 0
        self.current_filename = ""
        self.current_frames = 0
        self.total_frames = 0
        self.file_started_at = time.monotonic()
        self.batch_started_at = time.monotonic()
        self._last_line = ""
        self._line_active = False

    def start_file(self, file_index: int, filename: str, estimated_frames: int) -> None:
        self.current_file_index = file_index
        self.current_filename = filename
        self.current_frames = 0
        self.total_frames = max(0, estimated_frames)
        self.file_started_at = time.monotonic()
        self.render(force=True)

    def update(self, extracted_frames: int, total_frames: Optional[int] = None) -> None:
        self.current_frames = max(0, extracted_frames)
        if total_frames is not None and total_frames > 0:
            self.total_frames = total_frames
        self.render()

    def build_completed_line(self, file_index: Optional[int] = None, filename: Optional[str] = None) -> str:
        """Build the clutter-free green completed line displayed immediately after bar erasure."""
        idx = self.current_file_index if file_index is None else file_index
        fname = self.current_filename if filename is None else filename
        if self.batch_single_bar or self.total_files > 1:
            text = f"[{idx}/{self.total_files}] {fname}"
        else:
            text = f"[1/1] {fname}"
        return ansi_rgb(text, RGB_GREEN, enabled=self.color_enabled)

    def build_line(self) -> str:
        """Build the formatted TrueColor single-line progress bar string."""
        if self.total_frames > 0:
            file_ratio = min(1.0, self.current_frames / self.total_frames)
        else:
            file_ratio = 0.0

        ratio = file_ratio
        if self.batch_single_bar or self.total_files > 1:
            prefix_raw = f"[{self.current_file_index}/{self.total_files}] {truncate_label(self.current_filename, 24)}"
        else:
            prefix_raw = f"[1/1] {truncate_label(self.current_filename, 24)}"

        filled = int(round(ratio * self.bar_width))
        empty = self.bar_width - filled
        fill_char = "#" if self.ascii_only else "█"
        empty_char = "-" if self.ascii_only else "░"
        bar_raw = f"|{fill_char * filled}{empty_char * empty}|"

        elapsed = max(0.001, time.monotonic() - self.file_started_at)
        speed = self.current_frames / elapsed
        if self.total_frames > 0 and self.current_frames > 0:
            remaining = max(0, self.total_frames - self.current_frames)
            eta = remaining / speed if speed > 0 else None
            count_raw = f"{self.current_frames}/{self.total_frames} frames"
        else:
            eta = None
            count_raw = f"{self.current_frames} frames"

        pct = ratio * 100.0
        speed_raw = f"{speed:5.1f} fps"
        eta_raw = f"ETA {format_duration(eta)}"

        # Check terminal width against uncolored visible length
        plain_line = f"{prefix_raw} {bar_raw} {pct:5.1f}% ({count_raw}) {speed_raw} {eta_raw}"
        cols = shutil.get_terminal_size((120, 24)).columns
        if len(plain_line) >= cols and cols >= 40:
            # Shrink label cleanly to avoid wrapping ANSI lines
            overflow = len(plain_line) - (cols - 1)
            new_max = max(8, 24 - overflow)
            if self.batch_single_bar or self.total_files > 1:
                prefix_raw = f"[{self.current_file_index}/{self.total_files}] {truncate_label(self.current_filename, new_max)}"
            else:
                prefix_raw = f"[1/1] {truncate_label(self.current_filename, new_max)}"

        prefix_col = ansi_rgb(prefix_raw, RGB_WHITE, enabled=self.color_enabled)
        bar_col = ansi_rgb(bar_raw, RGB_BLUE, enabled=self.color_enabled)
        count_col = ansi_rgb(count_raw, RGB_RED, enabled=self.color_enabled)
        speed_col = ansi_rgb(speed_raw, RGB_ORANGE, enabled=self.color_enabled)
        eta_col = ansi_rgb(eta_raw, RGB_BLUE, enabled=self.color_enabled)

        return f"{prefix_col} {bar_col} {pct:5.1f}% ({count_col}) {speed_col} {eta_col}"

    def render(self, force: bool = False) -> None:
        if not self.enabled:
            return
        line = self.build_line()
        if not force and line == self._last_line:
            return
        self._last_line = line
        self.stream.write(f"\r\x1b[2K{line}")
        self.stream.flush()
        self._line_active = True

    def clear_line(self) -> None:
        """Temporarily clear the in-place line before a log message prints."""
        if not self.enabled or not self._line_active:
            return
        self.stream.write("\r\x1b[2K")
        self.stream.flush()

    def redraw_line(self) -> None:
        """Redraw the active progress bar after a log message has printed."""
        if not self.enabled or not self._line_active or not self._last_line:
            return
        self.stream.write(f"\r\x1b[2K{self._last_line}")
        self.stream.flush()

    def finish_file(self, extracted_frames: int, success: bool = True) -> None:
        """Erase the active progress bar and commit ONLY the green completed item label."""
        self.current_frames = extracted_frames
        if self.total_frames < extracted_frames:
            self.total_frames = extracted_frames
        if not self.enabled:
            return

        if self.erase_bar_on_finish:
            if success:
                done_line = self.build_completed_line()
                self.stream.write(f"\r\x1b[2K{done_line}\n")
            else:
                self.stream.write("\r\x1b[2K")
            self.stream.flush()
            self._line_active = False
            self._last_line = ""
            return

        self.render(force=True)
        if not self.batch_single_bar:
            self.stream.write("\n")
            self.stream.flush()
            self._line_active = False

    def finish_batch(self) -> None:
        if not self.enabled:
            return
        if self._line_active:
            if self.erase_bar_on_finish:
                self.stream.write("\r\x1b[2K")
            else:
                self.stream.write("\n")
            self.stream.flush()
            self._line_active = False
            self._last_line = ""


class DownloadProgressBar:
    """In-place TrueColor terminal progress bar for yt-dlp downloads with live bitrate updated 10 Hz.

    Color nomenclature:
    - Active label (`[DL X/Y] <name>`) : White  rgb(255, 255, 255)
    - Progress bar `|████░░░░|`        : Blue   rgb(94, 136, 235)
    - Current & Total bytes            : Red    rgb(255, 48, 48)
    - Live bitrate                     : Orange rgb(250, 156, 55)
    - ETA                              : Blue   rgb(94, 136, 235)
    - Upon finish                      : Progress bar & telemetry erased; label turns Green rgb(59, 161, 80)
    """

    def __init__(
        self,
        label: str = "YouTube download",
        bar_width: int = 32,
        ascii_only: bool = False,
        enabled: bool = True,
        refresh_hz: float = 10.0,
        item_index: Optional[int] = None,
        total_items: Optional[int] = None,
        color_enabled: bool = True,
        stream: Optional[IO[str]] = None,
    ) -> None:
        enable_windows_vt_mode()
        self.label = label
        self.bar_width = max(10, bar_width)
        self.ascii_only = ascii_only
        self.enabled = enabled
        self.refresh_hz = max(1.0, float(refresh_hz))
        self.refresh_interval = 1.0 / self.refresh_hz
        self.item_index = item_index
        self.total_items = total_items
        self.color_enabled = color_enabled
        self.stream = stream or sys.stdout

        self.downloaded_bytes = 0
        self.total_bytes = 0
        self.speed_bytes_per_sec: Optional[float] = None
        self.eta_seconds: Optional[float] = None
        self._started_at = time.monotonic()
        self._last_sample_time = self._started_at
        self._last_sample_bytes = 0
        self._last_line = ""
        self._line_active = False
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._ticker_thread: Optional[threading.Thread] = None

    def _prefix_tag(self) -> str:
        if self.item_index is not None and self.total_items is not None:
            return f"[DL {self.item_index}/{self.total_items}]"
        return "[DL]"

    def set_label(self, label: str) -> None:
        with self._lock:
            self.label = label

    def update(
        self,
        downloaded_bytes: int,
        total_bytes: Optional[int] = None,
        speed_bytes_per_sec: Optional[float] = None,
        eta_seconds: Optional[float] = None,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            self.downloaded_bytes = max(0, int(downloaded_bytes))
            if total_bytes is not None and total_bytes > 0:
                self.total_bytes = int(total_bytes)

            if speed_bytes_per_sec is not None and speed_bytes_per_sec >= 0:
                self.speed_bytes_per_sec = float(speed_bytes_per_sec)
            else:
                dt = now - self._last_sample_time
                if dt >= 0.05:
                    delta_b = max(0, self.downloaded_bytes - self._last_sample_bytes)
                    self.speed_bytes_per_sec = delta_b / dt
                    self._last_sample_time = now
                    self._last_sample_bytes = self.downloaded_bytes

            if eta_seconds is not None and eta_seconds >= 0:
                self.eta_seconds = float(eta_seconds)
            elif (
                self.total_bytes > 0
                and self.speed_bytes_per_sec
                and self.speed_bytes_per_sec > 0
            ):
                remaining = max(0, self.total_bytes - self.downloaded_bytes)
                self.eta_seconds = remaining / self.speed_bytes_per_sec

    def build_completed_line(self, final_label: Optional[str] = None) -> str:
        """Build the clutter-free green completed line displayed immediately after bar erasure."""
        label_text = final_label or self.label
        return ansi_rgb(f"{self._prefix_tag()} {label_text}", RGB_GREEN, enabled=self.color_enabled)

    def build_line(self) -> str:
        """Build the single-line TrueColor download progress bar string with live bitrate."""
        ratio = (
            min(1.0, self.downloaded_bytes / self.total_bytes)
            if self.total_bytes > 0
            else 0.0
        )
        filled = int(round(ratio * self.bar_width))
        empty = self.bar_width - filled
        fill_char = "#" if self.ascii_only else "█"
        empty_char = "-" if self.ascii_only else "░"
        bar_raw = f"|{fill_char * filled}{empty_char * empty}|"

        tag = self._prefix_tag()
        prefix_raw = f"{tag} {truncate_label(self.label, 22)}"
        pct = ratio * 100.0

        if self.total_bytes > 0:
            cur_sz = format_bytes(self.downloaded_bytes)
            tot_sz = format_bytes(self.total_bytes)
            size_plain = f"{cur_sz}/{tot_sz}"
            size_col = f"{ansi_rgb(cur_sz, RGB_RED, self.color_enabled)}/{ansi_rgb(tot_sz, RGB_RED, self.color_enabled)}"
        else:
            cur_sz = format_bytes(self.downloaded_bytes)
            size_plain = cur_sz
            size_col = ansi_rgb(cur_sz, RGB_RED, self.color_enabled)

        bitrate_raw = format_bitrate(self.speed_bytes_per_sec)
        eta_raw = f"ETA {format_duration(self.eta_seconds)}"

        plain_line = f"{prefix_raw} {bar_raw} {pct:5.1f}% ({size_plain}) {bitrate_raw} {eta_raw}"
        cols = shutil.get_terminal_size((120, 24)).columns
        if len(plain_line) >= cols and cols >= 40:
            overflow = len(plain_line) - (cols - 1)
            new_max = max(8, 22 - overflow)
            prefix_raw = f"{tag} {truncate_label(self.label, new_max)}"

        prefix_col = ansi_rgb(prefix_raw, RGB_WHITE, enabled=self.color_enabled)
        bar_col = ansi_rgb(bar_raw, RGB_BLUE, enabled=self.color_enabled)
        bitrate_col = ansi_rgb(bitrate_raw, RGB_ORANGE, enabled=self.color_enabled)
        eta_col = ansi_rgb(eta_raw, RGB_BLUE, enabled=self.color_enabled)

        return f"{prefix_col} {bar_col} {pct:5.1f}% ({size_col}) {bitrate_col} {eta_col}"

    def render(self, force: bool = False) -> None:
        if not self.enabled:
            return
        with self._lock:
            line = self.build_line()
            if not force and line == self._last_line:
                return
            self._last_line = line
            self.stream.write(f"\r\x1b[2K{line}")
            self.stream.flush()
            self._line_active = True

    def clear_line(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            if not self._line_active:
                return
            self.stream.write("\r\x1b[2K")
            self.stream.flush()

    def redraw_line(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            if not self._line_active or not self._last_line:
                return
            self.stream.write(f"\r\x1b[2K{self._last_line}")
            self.stream.flush()

    def _ticker_loop(self) -> None:
        while not self._stop_event.wait(self.refresh_interval):
            self.render(force=True)

    def start(self) -> None:
        """Start the 10 Hz background render ticker."""
        if not self.enabled:
            return
        self._stop_event.clear()
        self.render(force=True)
        self._ticker_thread = threading.Thread(
            target=self._ticker_loop,
            name="fbf-download-progress",
            daemon=True,
        )
        self._ticker_thread.start()

    def finish(self, final_label: Optional[str] = None, success: bool = True) -> None:
        """Stop the 10 Hz ticker, erase progress bar & telemetry, and display green label."""
        self._stop_event.set()
        if self._ticker_thread is not None and self._ticker_thread.is_alive():
            self._ticker_thread.join(timeout=1.0)
        self._ticker_thread = None
        if not self.enabled:
            return
        with self._lock:
            if success:
                done_line = self.build_completed_line(final_label=final_label)
                self.stream.write(f"\r\x1b[2K{done_line}\n")
            elif self._line_active:
                self.stream.write("\r\x1b[2K")
            self.stream.flush()
            self._line_active = False
            self._last_line = ""


class AnimatedStatusLine:
    """In-place status message with a repeating `.`, `..`, `...` animation updated every 330ms."""

    def __init__(
        self,
        message: str,
        interval_sec: float = 0.33,
        enabled: bool = True,
        color_enabled: bool = True,
        stream: Optional[IO[str]] = None,
    ) -> None:
        enable_windows_vt_mode()
        self.message = message
        self.interval_sec = max(0.05, float(interval_sec))
        self.enabled = enabled
        self.color_enabled = color_enabled
        self.stream = stream or sys.stdout

        self._dot_phase = 0
        self._line_active = False
        self._last_line = ""
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _render_locked(self) -> None:
        dots = "." * ((self._dot_phase % 3) + 1)
        self._dot_phase += 1
        line = ansi_rgb(f"{self.message}{dots}", RGB_WHITE, enabled=self.color_enabled)
        self._last_line = line
        self.stream.write(f"\r\x1b[2K{line}")
        self.stream.flush()
        self._line_active = True

    def _loop(self) -> None:
        while not self._stop_event.wait(self.interval_sec):
            with self._lock:
                self._render_locked()

    def clear_line(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            if not self._line_active:
                return
            self.stream.write("\r\x1b[2K")
            self.stream.flush()

    def redraw_line(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            if not self._line_active or not self._last_line:
                return
            self.stream.write(f"\r\x1b[2K{self._last_line}")
            self.stream.flush()

    def start(self) -> None:
        if not self.enabled:
            self.stream.write(f"{self.message}...\n")
            self.stream.flush()
            return
        self._stop_event.clear()
        with self._lock:
            self._render_locked()
        self._thread = threading.Thread(
            target=self._loop,
            name="fbf-animated-status",
            daemon=True,
        )
        self._thread.start()

    def finish(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        if not self.enabled:
            return
        with self._lock:
            final_line = ansi_rgb(f"{self.message}...", RGB_GREEN, enabled=self.color_enabled)
            self.stream.write(f"\r\x1b[2K{final_line}\n")
            self.stream.flush()
            self._line_active = False
            self._last_line = ""
