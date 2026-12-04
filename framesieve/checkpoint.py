"""Session management, OS-temp queue files, structured auto-save checkpoints, and resume logic for Frame by Frame (fbf)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


_YT_ID_PREFIX_RE = re.compile(r"^\[[^\]]+\]")
_YT_UPLOADER_PREFIX_RE = re.compile(r"^\[[^\]]+\]\(([^)]+)\)")


def get_fbf_temp_dir() -> Path:
    """Return OS system temp directory for fbf queue and checkpoint files (%TEMP%/fbf or /tmp/fbf)."""
    d = Path(tempfile.gettempdir()) / "fbf"
    d.mkdir(parents=True, exist_ok=True)
    return d


def strip_youtube_prefix(filename: str) -> str:
    """Strip ONLY the initial bracketed `[<video_id>]` tag from a downloaded YouTube video name.

    Preserves `(<username>) <title>` intact:
      '[lHobJxs6rsE](JohnDoe) pretty much how the midterms went.mp4'
        -> '(JohnDoe) pretty much how the midterms went.mp4'
      '[q9NeN4AYNWc]Katie Carter's Take on Dating.mp4'
        -> 'Katie Carter's Take on Dating.mp4'
    """
    cleaned = _YT_ID_PREFIX_RE.sub("", filename, count=1)
    return cleaned if cleaned.strip() else filename


def extract_uploader_from_filename(filename: str) -> Optional[str]:
    """Extract `<username>` from `[<video_id>](<username>) <title>.mp4` if present."""
    match = _YT_UPLOADER_PREFIX_RE.match(filename)
    if match:
        return match.group(1)
    return None


_INVISIBLE_URL_CHARS_RE = re.compile(r"[\ufeff\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069]")


def extract_youtube_video_id(url: str) -> Optional[str]:
    """Extract the YouTube video ID tag from standard, Shorts, embed, live, or short URLs."""
    token = _INVISIBLE_URL_CHARS_RE.sub("", url or "").strip().strip('"').strip("'")
    if not token:
        return None
    if "://" not in token:
        token = f"https://{token}"
    parts = urllib.parse.urlsplit(token)
    host = (parts.hostname or "").lower().lstrip("www.")
    path_segments = [seg for seg in parts.path.split("/") if seg]

    # https://www.youtube.com/watch?v=lHobJxs6rsE
    qs = urllib.parse.parse_qs(parts.query)
    if "v" in qs and qs["v"] and qs["v"][0].strip():
        return qs["v"][0].strip()

    # https://www.youtube.com/shorts/q9NeN4AYNWc, /embed/<id>, /live/<id>, /v/<id>
    if len(path_segments) >= 2 and path_segments[0].lower() in ("shorts", "embed", "live", "v"):
        return path_segments[1].strip()

    # https://youtu.be/<id> or https://yt.be/<id>
    if host in ("youtu.be", "yt.be") and path_segments:
        return path_segments[0].strip()

    return None


def _coerce_typed_cli_value(raw: str) -> Any:
    """Parse CLI flag values into typed JSON primitives (int, float, bool, str) cleanly."""
    stripped = raw.strip()
    lower = stripped.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    try:
        if "." not in stripped and "e" not in lower:
            return int(stripped)
        return float(stripped)
    except ValueError:
        return stripped


def parse_structured_argv(raw_argv: List[str], vids: List[str]) -> Dict[str, Any]:
    """Convert raw CLI arguments into a typed JSON Object (`argv: { "-f": 5, ... }`),
    excluding positional video targets (stored separately under `vids: [...]`).
    """
    vid_set = set(vids)
    # Single-letter flags that take a following value
    value_flags = {
        "-C", "-q", "-f", "-n", "-k", "-E", "-t", "-m",
        "--cpu", "--jpeg-quality", "--quality", "--fps", "--frame-interval",
        "--filename", "--chroma", "--chroma-subsampling", "--exif",
        "--enhance", "--models", "--model", "--models-directory",
        "--enhance-tile-size", "--enhance-tile-pad",
        "--threads", "--workers", "--base-directory", "--directory",
        "--extension", "--scale", "--start-time", "--end-time", "--backend",
        "--progress-mode", "--bar-width", "--log-level", "--log-file",
        "--log-format", "--sort", "--batch-file",
    }
    repeatable_list_flags = {"-m", "--enhance", "--models", "--model"}
    optional_value_flags = {"-c", "--config", "--config-file", "-l", "--output-log"}
    transient_flags = {"--continue", "-s", "--skip-vid-errors"}

    argv_obj: Dict[str, Any] = {}
    i = 0
    while i < len(raw_argv):
        tok = raw_argv[i]
        if tok == "--":
            break
        if tok in transient_flags or tok.startswith("--skip-vid-errors="):
            i += 1
            continue
        if tok in vid_set:
            i += 1
            continue

        if tok in ("-o", "--option"):
            if i + 1 < len(raw_argv):
                nxt = raw_argv[i + 1]
                if "=" in nxt:
                    k, v = nxt.split("=", 1)
                    argv_obj[f"-o:{k.strip()}"] = _coerce_typed_cli_value(v)
                    i += 2
                    continue
                elif i + 2 < len(raw_argv):
                    argv_obj[f"-o:{nxt.strip()}"] = _coerce_typed_cli_value(raw_argv[i + 2])
                    i += 3
                    continue
            i += 1
            continue

        if tok.startswith("--") and "=" in tok:
            k, v = tok.split("=", 1)
            if k in repeatable_list_flags:
                existing = argv_obj.get("-m")
                if not isinstance(existing, list):
                    existing = []
                existing.append(v)
                argv_obj["-m"] = existing
            else:
                argv_obj[k] = _coerce_typed_cli_value(v)
            i += 1
            continue

        if tok in value_flags:
            if i + 1 < len(raw_argv):
                if tok in repeatable_list_flags:
                    existing = argv_obj.get("-m")
                    if not isinstance(existing, list):
                        existing = []
                    existing.append(raw_argv[i + 1])
                    argv_obj["-m"] = existing
                else:
                    argv_obj[tok] = _coerce_typed_cli_value(raw_argv[i + 1])
                i += 2
                continue
            argv_obj[tok] = True
            i += 1
            continue

        if tok in optional_value_flags:
            if i + 1 < len(raw_argv) and not raw_argv[i + 1].startswith("-") and raw_argv[i + 1] not in vid_set:
                argv_obj[tok] = raw_argv[i + 1]
                i += 2
                continue
            argv_obj[tok] = "config.json" if tok in ("-c", "--config", "--config-file") else "output.txt"
            i += 1
            continue

        if tok.startswith("-"):
            argv_obj[tok] = True
            i += 1
            continue

        i += 1

    return argv_obj


def reconstruct_cli_argv(argv_obj: Dict[str, Any], vids: List[str]) -> List[str]:
    """Rebuild a CLI token list from a saved structured `argv` object and `vids` array."""
    tokens: List[str] = []
    for key, val in argv_obj.items():
        if key.startswith("-o:"):
            opt_key = key[3:]
            tokens.extend(["-o", opt_key, str(val).lower() if isinstance(val, bool) else str(val)])
        elif isinstance(val, list):
            for item in val:
                tokens.extend([key, str(item)])
        elif isinstance(val, bool):
            if val:
                tokens.append(key)
        elif val is not None:
            tokens.extend([key, str(val)])
    tokens.extend(vids)
    return tokens


def compute_command_signature(
    argv_obj: Dict[str, Any],
    vids: List[str],
    cwd: Optional[Path] = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint of CWD, structured options, and ordered vids."""
    cwd_str = str((cwd or Path.cwd()).resolve())
    canonical_payload = json.dumps(
        {
            "cwd": cwd_str,
            "argv": argv_obj,
            "vids": [v.strip().strip('"').strip("'") for v in vids],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def load_saved_checkpoint_data() -> Optional[Dict[str, Any]]:
    """Read the active `fbf_checkpoint.json` from OS temp dir if present and valid."""
    ckpt_path = get_fbf_temp_dir() / "fbf_checkpoint.json"
    if not ckpt_path.is_file():
        return None
    try:
        data = json.loads(ckpt_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("stage") != "done":
            return data
    except (json.JSONDecodeError, OSError):
        return None
    return None


class CheckpointManager:
    """Manages staged execution, OS-temp queue files, atomic structured checkpoints, and resume."""

    def __init__(
        self,
        argv_obj: Dict[str, Any],
        vids: List[str],
        continue_requested: bool = False,
        skip_errors: bool = False,
        enabled: bool = True,
    ) -> None:
        self.argv_obj: Dict[str, Any] = dict(argv_obj)
        self.vids: List[str] = list(vids)
        self.continue_requested = continue_requested
        self.skip_errors = skip_errors
        self.enabled = enabled

        self.temp_dir = get_fbf_temp_dir()
        self.checkpoint_path = self.temp_dir / "fbf_checkpoint.json"

        self.session_id = time.strftime("%Y%m%d_%H%M%S") + "_" + os.urandom(2).hex()
        self.cwd = str(Path.cwd().resolve())
        self.command_sig = compute_command_signature(self.argv_obj, self.vids)

        self.ytdlp_queue_path = self.temp_dir / f"fbf_ytdlp_{self.session_id}.tmp"
        self.extractor_queue_path = self.temp_dir / f"fbf_extractor_{self.session_id}.tmp"

        self.stage = "scan"  # scan -> download -> extract -> rename -> done
        self.items: List[Dict[str, Any]] = []
        self.resumed = False
        self._lock = threading.Lock()

        self._try_restore()

    def _try_restore(self) -> None:
        """Restore an existing unfinished checkpoint on `--continue` OR exact command match."""
        data = load_saved_checkpoint_data()
        if not data:
            return

        saved_sig = data.get("command_signature")
        saved_stage = str(data.get("stage", "done"))
        if saved_stage == "done":
            return

        if self.continue_requested or (self.vids and saved_sig == self.command_sig):
            self.session_id = str(data.get("session_id", self.session_id))
            self.command_sig = str(saved_sig or self.command_sig)
            self.cwd = str(data.get("cwd", self.cwd))
            saved_argv = data.get("argv")
            if isinstance(saved_argv, dict):
                self.argv_obj = dict(saved_argv)
            saved_vids = data.get("vids")
            if isinstance(saved_vids, list):
                self.vids = [str(v) for v in saved_vids]
            self.stage = saved_stage
            saved_items = data.get("items")
            if isinstance(saved_items, list):
                self.items = saved_items

            temp_files = data.get("temp_files") or {}
            ydlp_q = temp_files.get("ytdlp_queue")
            ext_q = temp_files.get("extractor_queue")
            if ydlp_q:
                self.ytdlp_queue_path = Path(str(ydlp_q))
            if ext_q:
                self.extractor_queue_path = Path(str(ext_q))

            self.resumed = True

    def save(self, current_stage: Optional[str] = None) -> None:
        """Atomically persist the structured checkpoint JSON (.tmp + os.replace)."""
        with self._lock:
            if current_stage:
                self.stage = current_stage
            if not self.enabled:
                return

            payload = {
                "version": 2,
                "session_id": self.session_id,
                "command_signature": self.command_sig,
                "cwd": self.cwd,
                "argv": self.argv_obj,
                "vids": self.vids,
                "stage": self.stage,
                "temp_files": {
                    "ytdlp_queue": str(self.ytdlp_queue_path.resolve()),
                    "extractor_queue": str(self.extractor_queue_path.resolve()),
                },
                "items": self.items,
            }

            tmp_file = self.checkpoint_path.with_suffix(".json.tmp")
            try:
                self.temp_dir.mkdir(parents=True, exist_ok=True)
                tmp_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
                os.replace(tmp_file, self.checkpoint_path)
            except OSError:
                pass

    def write_queues(self, ytdlp_urls: List[str], extractor_entries: List[str]) -> None:
        """Write full verified YouTube URLs and ordered extractor entries to OS-temp queue files."""
        with self._lock:
            self.temp_dir.mkdir(parents=True, exist_ok=True)
            self.ytdlp_queue_path.write_text(
                "\n".join(ytdlp_urls) + ("\n" if ytdlp_urls else ""),
                encoding="utf-8",
            )
            self.extractor_queue_path.write_text(
                "\n".join(extractor_entries) + ("\n" if extractor_entries else ""),
                encoding="utf-8",
            )
        self.save("scan")

    def sync_extractor_queue_from_items(self) -> None:
        """Rewrite extractor queue temp file in exact user order using resolved paths or `[video_id]` tags."""
        lines: List[str] = []
        ordered = sorted(self.items, key=lambda it: int(it.get("order", 0)))
        for it in ordered:
            if it.get("status") == "skipped":
                continue
            vp = it.get("video_path")
            if vp:
                lines.append(str(vp))
            elif it.get("video_tag"):
                lines.append(f"[{it['video_tag']}]")
            elif it.get("resolved_url"):
                lines.append(str(it["resolved_url"]))
        with self._lock:
            self.temp_dir.mkdir(parents=True, exist_ok=True)
            self.extractor_queue_path.write_text(
                "\n".join(lines) + ("\n" if lines else ""),
                encoding="utf-8",
            )

    def cleanup_completed(self) -> None:
        """Delete both temporary queue files and the checkpoint JSON upon clean completion."""
        with self._lock:
            targets = (
                self.ytdlp_queue_path,
                self.extractor_queue_path,
                self.checkpoint_path,
                self.checkpoint_path.with_suffix(".json.tmp"),
            )
            for p in targets:
                try:
                    if p.is_file():
                        p.unlink()
                except OSError:
                    pass
