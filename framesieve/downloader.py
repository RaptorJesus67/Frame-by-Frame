"""YouTube URL parsing, server verification, and yt-dlp downloader for Frame by Frame (`fbf`).

Accepts links with `http://`, `https://`, `www.`, or bare `domain.something` (including short
URLs such as `yt.be/...`, `youtu.be/...`, or third-party redirectors), verifies that the link
connects to an official YouTube server, normalizes the address for `yt-dlp`, and downloads the
video with a 10 Hz in-place progress bar displaying live bitrate.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from framesieve.logger import FrameSieveLogger
from framesieve.progress import DownloadProgressBar


# Common local file extensions so schemeless filenames like `clip.mp4` are never treated as domains
_LOCAL_FILE_EXTENSIONS = {
    "mp4", "mkv", "mov", "avi", "webm", "m4v", "wmv", "flv", "ts", "mts", "m2ts",
    "mpg", "mpeg", "3gp", "ogv", "jpg", "jpeg", "png", "webp", "bmp", "tiff",
    "json", "txt", "log", "md", "py", "pyw", "ps1", "sh", "bat", "cmd", "reg",
    "zip", "tar", "gz", "7z", "rar", "exe", "dll", "conf", "cfg", "ini", "yaml", "yml",
}

_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
_TLD_RE = re.compile(r"^[a-z]{2,63}$|^xn--[a-z0-9-]{2,59}$", re.IGNORECASE)

_YOUTUBE_ROOT_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "yt.be",
)

_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class YouTubeValidationError(ValueError):
    """Raised when an input URL is invalid or does not connect to a YouTube server."""


def _is_valid_public_domain(hostname: str) -> bool:
    """Validate that hostname is a `domain.something` DNS name (not an IP or localhost)."""
    host = hostname.strip().lower().rstrip(".")
    if not host or "." not in host or len(host) > 253:
        return False
    if host in ("localhost", "localhost.localdomain"):
        return False
    # Reject raw IP literals
    try:
        ipaddress.ip_address(host.strip("[]"))
        return False
    except ValueError:
        pass

    labels = host.split(".")
    if len(labels) < 2:
        return False
    if not _TLD_RE.match(labels[-1]):
        return False
    return all(_DOMAIN_LABEL_RE.match(lbl) is not None for lbl in labels)


def is_youtube_host(hostname: str) -> bool:
    """Return True if hostname belongs to an official YouTube server domain."""
    host = hostname.strip().lower().rstrip(".")
    if not host:
        return False
    for root in _YOUTUBE_ROOT_DOMAINS:
        if host == root or host.endswith(f".{root}"):
            return True
    return False


_INVISIBLE_URL_CHARS_RE = re.compile(r"[\ufeff\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069]")


def _sanitize_url_token(raw: str) -> str:
    """Strip surrounding whitespace, quotes, and invisible clipboard Unicode control characters."""
    cleaned = _INVISIBLE_URL_CHARS_RE.sub("", raw or "")
    return cleaned.strip().strip('"').strip("'").strip()


def looks_like_url_candidate(raw: str) -> bool:
    """Heuristically determine whether a CLI input token is a web link vs. a local path."""
    token = _sanitize_url_token(raw)
    if not token or token.startswith("-") or any(ch.isspace() for ch in token):
        return False

    lower = token.lower()
    # Explicit HTTP(S) URLs always win immediately before touching the local filesystem
    if lower.startswith(("http://", "https://")):
        return True

    # Existing local file or directory always wins as a local path
    try:
        if Path(token).expanduser().exists():
            return False
    except OSError:
        pass

    # Reject other explicit schemes (file://, ftp://, etc.) or Windows drive paths (C:\...)
    if "://" in token or re.match(r"^[a-zA-Z]:[\\/]", token):
        return False
    if token.startswith(("/", "\\", "./", ".\\", "../", "..\\")):
        return False

    # Wildcard globs without a scheme are local file patterns
    if any(ch in token for ch in ("*", "?", "[")) and "/" not in token:
        return False

    # Extract host portion before optional /path, ?query, #fragment, or :port
    host_part = re.split(r"[/?#]", token, maxsplit=1)[0]
    host_only = host_part.split(":", 1)[0]

    if not _is_valid_public_domain(host_only):
        return False

    # Prevent bare non-existent local filenames like `clip.mp4` from being mistaken for domains
    has_path_or_query = any(sep in token for sep in ("/", "?", "#"))
    if not has_path_or_query and not lower.startswith("www."):
        suffix = host_only.rsplit(".", 1)[-1].lower()
        if suffix in _LOCAL_FILE_EXTENSIONS:
            return False

    return True


def parse_and_normalize_url(raw: str) -> List[str]:
    """Parse a user URL (with `http://`, `https://`, `www.`, or bare `domain.something`)
    into one or more normalized `http(s)://...` URLs suitable for probing and `yt-dlp`.
    """
    token = _sanitize_url_token(raw)
    if not token or any(ch.isspace() for ch in token):
        raise YouTubeValidationError(f"Invalid URL format: {raw!r}")

    has_scheme = "://" in token
    if has_scheme:
        scheme = token.split("://", 1)[0].lower()
        if scheme not in ("http", "https"):
            raise YouTubeValidationError(
                f"Unsupported URL scheme '{scheme}://' (only http:// and https:// are allowed)."
            )
        candidates = [token]
    else:
        # Try HTTPS first, fall back to HTTP for HTTP-only short URL redirectors
        candidates = [f"https://{token}", f"http://{token}"]

    normalized: List[str] = []
    for cand in candidates:
        parts = urllib.parse.urlsplit(cand)
        hostname = (parts.hostname or "").strip().lower()
        if not _is_valid_public_domain(hostname):
            raise YouTubeValidationError(
                f"URL must contain a valid domain name (domain.something): {raw!r}"
            )
        # Rebuild clean URL string so yt-dlp receives a canonical address
        netloc = hostname
        if parts.port is not None:
            netloc = f"{hostname}:{parts.port}"
        path = parts.path or "/"
        rebuilt = urllib.parse.urlunsplit((parts.scheme.lower(), netloc, path, parts.query, parts.fragment))
        if rebuilt not in normalized:
            normalized.append(rebuilt)

    return normalized


def _ensure_public_resolution(hostname: str) -> None:
    """Guard against SSRF by rejecting hostnames that resolve to private/loopback IPs."""
    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise YouTubeValidationError(f"Could not resolve host '{hostname}': {exc}") from exc

    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        ):
            raise YouTubeValidationError(
                f"Host '{hostname}' resolved to a non-public IP address ({ip_str}); blocked for safety."
            )


def _default_probe_url(url: str, timeout: float = 10.0) -> Tuple[str, int]:
    """Connect to `url`, follow HTTP redirects, and return `(final_url, status_code)`."""
    parsed = urllib.parse.urlsplit(url)
    if parsed.hostname:
        _ensure_public_resolution(parsed.hostname)

    headers = {
        "User-Agent": _DEFAULT_USER_AGENT,
        "Accept": "*/*",
    }

    for method in ("HEAD", "GET"):
        req_headers = dict(headers)
        if method == "GET":
            req_headers["Range"] = "bytes=0-0"
        req = urllib.request.Request(url, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                final_url = resp.geturl()
                status = getattr(resp, "status", 200) or 200
                return final_url, int(status)
        except urllib.error.HTTPError as exc:
            # If HEAD is disallowed (405/403/501), retry with lightweight ranged GET
            if method == "HEAD" and exc.code in (403, 405, 501):
                continue
            final_url = exc.geturl() if hasattr(exc, "geturl") else url
            return final_url, int(exc.code)
        except urllib.error.URLError as exc:
            raise YouTubeValidationError(f"Failed to connect to '{url}': {exc.reason}") from exc

    raise YouTubeValidationError(f"Failed to connect to '{url}'.")


def _unwrap_youtube_consent_url(url: str) -> str:
    """If YouTube redirected through consent.youtube.com?continue=..., extract the real video URL."""
    parts = urllib.parse.urlsplit(url)
    if (parts.hostname or "").lower() == "consent.youtube.com":
        qs = urllib.parse.parse_qs(parts.query)
        cont = qs.get("continue")
        if cont and cont[0]:
            cont_parts = urllib.parse.urlsplit(cont[0])
            if cont_parts.scheme in ("http", "https") and is_youtube_host(cont_parts.hostname or ""):
                return cont[0]
    return url


def _format_for_yt_dlp(final_url: str) -> str:
    """Ensure the verified YouTube URL is formatted cleanly so yt-dlp accepts it."""
    unwrapped = _unwrap_youtube_consent_url(final_url)
    parts = urllib.parse.urlsplit(unwrapped)
    host = (parts.hostname or "").lower()
    # Normalize bare `yt.be/<id>` to `https://youtu.be/<id>` if the redirect stayed on yt.be
    if host in ("yt.be", "www.yt.be"):
        return urllib.parse.urlunsplit(("https", "youtu.be", parts.path, parts.query, parts.fragment))
    scheme = parts.scheme.lower() if parts.scheme.lower() in ("http", "https") else "https"
    netloc = host if parts.port is None else f"{host}:{parts.port}"
    return urllib.parse.urlunsplit((scheme, netloc, parts.path, parts.query, parts.fragment))


def resolve_and_verify_youtube_url(
    raw: str,
    timeout: float = 10.0,
    probe_fn: Optional[Callable[[str, float], Tuple[str, int]]] = None,
) -> str:
    """Parse a flexible URL, verify connection to a YouTube server, and return a yt-dlp-ready URL."""
    candidates = parse_and_normalize_url(raw)
    prober = probe_fn or _default_probe_url
    last_error: Optional[Exception] = None

    for candidate in candidates:
        try:
            final_url, status = prober(candidate, timeout)
        except Exception as exc:
            last_error = exc
            continue

        final_parts = urllib.parse.urlsplit(final_url)
        final_host = (final_parts.hostname or "").lower()
        if not is_youtube_host(final_host):
            raise YouTubeValidationError(
                f"URL '{raw}' connected to '{final_host or final_url}', which is not a YouTube server."
            )
        if status >= 500:
            raise YouTubeValidationError(
                f"YouTube server returned HTTP {status} for '{raw}'."
            )
        return _format_for_yt_dlp(final_url)

    raise YouTubeValidationError(
        f"Could not connect to a YouTube server for '{raw}': {last_error}"
    )


class _YtdlpLoggerAdapter:
    """Routes yt-dlp internal messages through FrameSieveLogger without breaking progress bars."""

    def __init__(self, logger: FrameSieveLogger) -> None:
        self._logger = logger

    def debug(self, msg: str) -> None:
        clean = str(msg).strip()
        if clean:
            self._logger.trace("yt-dlp: %s", clean)

    def info(self, msg: str) -> None:
        clean = str(msg).strip()
        if clean:
            self._logger.debug("yt-dlp: %s", clean)

    def warning(self, msg: str) -> None:
        clean = str(msg).strip()
        if clean:
            self._logger.warning("yt-dlp: %s", clean, flag="YTDLP-WARN")

    def error(self, msg: str) -> None:
        clean = str(msg).strip()
        if clean:
            self._logger.error("yt-dlp: %s", clean, flag="YTDLP-ERR")


def _resolve_download_directory(config: Dict[str, Any]) -> Path:
    base_dir_setting = str(config.get("extractor", {}).get("base-directory", "active")).strip()
    if base_dir_setting.lower() in ("active", "same", "source", "", "."):
        return Path.cwd()
    return Path(base_dir_setting).expanduser().resolve()


def download_youtube_video(
    raw_url: str,
    config: Dict[str, Any],
    logger: FrameSieveLogger,
    download_dir: Optional[Path] = None,
    probe_fn: Optional[Callable[[str, float], Tuple[str, int]]] = None,
    ytdlp_module: Any = None,
    item_index: Optional[int] = None,
    total_items: Optional[int] = None,
    resolved_url: Optional[str] = None,
) -> Path:
    """Verify a YouTube link and download the video using yt-dlp with a 10 Hz TrueColor bitrate bar."""
    if not resolved_url:
        resolved_url = resolve_and_verify_youtube_url(raw_url, probe_fn=probe_fn)
        logger.info("Verified YouTube URL: %s -> %s", raw_url, resolved_url)

    if ytdlp_module is None:
        try:
            import yt_dlp as ytdlp_module  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "yt-dlp is required to download YouTube URLs. Install dependencies via `pip install -r requirements.txt`."
            ) from exc

    target_dir = download_dir or _resolve_download_directory(config)
    target_dir.mkdir(parents=True, exist_ok=True)

    ext_cfg = config.get("extractor", {})
    prog_cfg = ext_cfg.get("progress", {})
    out_cfg = config.get("output", {})
    progress_enabled = bool(out_cfg.get("progress", True))
    color_enabled = bool(out_cfg.get("color", True))
    bar_width = int(prog_cfg.get("bar-width", 32))
    ascii_only = bool(prog_cfg.get("ascii", False))

    dl_bar = DownloadProgressBar(
        label=resolved_url,
        bar_width=bar_width,
        ascii_only=ascii_only,
        enabled=progress_enabled,
        refresh_hz=10.0,
        item_index=item_index,
        total_items=total_items,
        color_enabled=color_enabled,
    )
    logger.stream_handler.set_progress_hooks(dl_bar.clear_line, dl_bar.redraw_line)

    downloaded_paths: List[Path] = []

    def _progress_hook(status_dict: Dict[str, Any]) -> None:
        status = status_dict.get("status")
        fname = status_dict.get("filename")
        if fname:
            dl_bar.set_label(Path(str(fname)).name)
        if status == "downloading":
            downloaded = status_dict.get("downloaded_bytes") or 0
            total = status_dict.get("total_bytes") or status_dict.get("total_bytes_estimate") or 0
            speed = status_dict.get("speed")
            eta = status_dict.get("eta")
            dl_bar.update(
                downloaded_bytes=int(downloaded),
                total_bytes=int(total) if total else None,
                speed_bytes_per_sec=float(speed) if speed is not None else None,
                eta_seconds=float(eta) if eta is not None else None,
            )
        elif status == "finished":
            downloaded = status_dict.get("downloaded_bytes") or status_dict.get("total_bytes") or 0
            dl_bar.update(
                downloaded_bytes=int(downloaded),
                total_bytes=int(downloaded) if downloaded else None,
                eta_seconds=0.0,
            )
            if fname:
                downloaded_paths.append(Path(str(fname)))

    ydl_opts: Dict[str, Any] = {
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/bestvideo+bestaudio/best",
        "merge_output_format": "mp4",
        "outtmpl": str(target_dir / "[%(id)s](%(uploader|unknown)s) %(title).120B.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _YtdlpLoggerAdapter(logger),
        "progress_hooks": [_progress_hook],
    }

    final_path: Optional[Path] = None
    dl_bar.start()
    try:
        with ytdlp_module.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(resolved_url, download=True)
            if isinstance(info, dict):
                requested = info.get("requested_downloads") or []
                for entry in requested:
                    fp = entry.get("filepath")
                    if fp and Path(fp).is_file():
                        final_path = Path(fp)
                        break
                if final_path is None:
                    prepared = ydl.prepare_filename(info)
                    if prepared:
                        cand = Path(prepared)
                        mp4_cand = cand.with_suffix(".mp4")
                        if mp4_cand.is_file():
                            final_path = mp4_cand
                        elif cand.is_file():
                            final_path = cand
            if final_path is None and downloaded_paths:
                for p in reversed(downloaded_paths):
                    if p.is_file():
                        final_path = p
                        break
            if final_path is None:
                raise RuntimeError(f"yt-dlp finished downloading '{resolved_url}', but output file could not be located.")
    finally:
        dl_bar.finish(
            final_label=final_path.name if final_path is not None else None,
            success=final_path is not None,
        )
        logger.stream_handler.set_progress_hooks(None, None)

    logger.info("Downloaded YouTube video -> %s", final_path)
    return final_path.resolve()
