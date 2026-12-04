"""Metadata extraction (`-K/--get-metadata`) and native `{tag}` EXIF embedding (`-E/--exif`).

Provides:
- Container & video stream metadata inspection via `ffprobe`
- Native `{tags}` template rendering for user-provided EXIF schema files
- Lossless pure-Python JPEG APP1 (`Exif\\x00\\x00`) TIFF IFD0 writer & reader so EXIF
  metadata is embedded cleanly into extracted JPEGs with zero pixel recompression.
"""

from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# Standard TIFF / EXIF IFD0 ASCII tag IDs
EXIF_TAG_IDS: Dict[str, int] = {
    "documentname": 0x010D,
    "imagedescription": 0x010E,
    "make": 0x010F,
    "model": 0x0110,
    "software": 0x0131,
    "datetime": 0x0132,
    "artist": 0x013B,
    "hostcomputer": 0x013C,
    "copyright": 0x8298,
    "usercomment": 0x9286,
}

EXIF_ID_TO_NAME: Dict[int, str] = {
    0x010D: "DocumentName",
    0x010E: "ImageDescription",
    0x010F: "Make",
    0x0110: "Model",
    0x0131: "Software",
    0x0132: "DateTime",
    0x013B: "Artist",
    0x013C: "HostComputer",
    0x8298: "Copyright",
    0x9286: "UserComment",
}


class _SafeFormatDict(dict):
    """Formatting map that supports dotted keys (`tag.encoder`) and leaves missing tags empty."""

    def __missing__(self, key: str) -> str:
        return ""


def extract_video_metadata(video_path: Path) -> Dict[str, Any]:
    """Extract container, stream, and tag metadata from a video file using ffprobe."""
    base_meta: Dict[str, Any] = {
        "filename": video_path.stem,
        "stem": video_path.stem,
        "name": video_path.name,
        "extension": video_path.suffix.lstrip("."),
        "source_path": str(video_path.resolve()),
        "file_size_bytes": video_path.stat().st_size if video_path.exists() else 0,
        "codec": "unknown",
        "width": 0,
        "height": 0,
        "fps": 0.0,
        "duration": 0.0,
        "bit_rate": 0,
        "format_name": "",
        "creation_time": datetime.now(timezone.utc).strftime("%Y:%m:%d %H:%M:%S"),
        "format_tags": {},
        "stream_tags": {},
    }

    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return base_meta

    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return base_meta

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return base_meta

    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), streams[0] if streams else {})

    fmt_tags = {str(k): str(v) for k, v in (fmt.get("tags") or {}).items()}
    stream_tags = {str(k): str(v) for k, v in (video_stream.get("tags") or {}).items()}

    rate_raw = str(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "0/0")
    fps_val = 0.0
    if "/" in rate_raw:
        num, den = rate_raw.split("/", 1)
        try:
            den_f = float(den)
            fps_val = float(num) / den_f if den_f else 0.0
        except ValueError:
            fps_val = 0.0
    else:
        try:
            fps_val = float(rate_raw)
        except ValueError:
            fps_val = 0.0

    duration_val = 0.0
    for candidate in (video_stream.get("duration"), fmt.get("duration")):
        if candidate not in (None, "", "N/A"):
            try:
                duration_val = float(candidate)
                break
            except ValueError:
                pass

    raw_creation = (
        fmt_tags.get("creation_time")
        or stream_tags.get("creation_time")
        or base_meta["creation_time"]
    )
    # Normalize ISO-8601 creation_time into EXIF YYYY:MM:DD HH:MM:SS when possible
    iso_match = re.match(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}:\d{2}:\d{2})", str(raw_creation))
    exif_creation = (
        f"{iso_match.group(1)}:{iso_match.group(2)}:{iso_match.group(3)} {iso_match.group(4)}"
        if iso_match
        else str(raw_creation)
    )

    base_meta.update(
        {
            "codec": str(video_stream.get("codec_name") or "unknown"),
            "width": int(video_stream.get("width") or 0),
            "height": int(video_stream.get("height") or 0),
            "fps": round(fps_val, 3),
            "duration": round(duration_val, 3),
            "bit_rate": int(fmt.get("bit_rate") or 0),
            "format_name": str(fmt.get("format_name") or ""),
            "creation_time": exif_creation,
            "format_tags": fmt_tags,
            "stream_tags": stream_tags,
        }
    )
    return base_meta


def format_metadata_report(metadata: Dict[str, Any]) -> str:
    """Format extracted video metadata and tags for terminal display (`-K/--get-metadata`)."""
    lines = [
        f"Metadata Report: {metadata.get('name', 'unknown')}",
        f"  Source Path   : {metadata.get('source_path', '')}",
        f"  Resolution    : {metadata.get('width', 0)}x{metadata.get('height', 0)}",
        f"  Codec         : {metadata.get('codec', 'unknown')}",
        f"  Frame Rate    : {metadata.get('fps', 0)} fps",
        f"  Duration      : {metadata.get('duration', 0)} s",
        f"  Creation Time : {metadata.get('creation_time', '')}",
    ]
    fmt_tags = metadata.get("format_tags") or {}
    stream_tags = metadata.get("stream_tags") or {}
    if fmt_tags:
        lines.append("  Format Tags   :")
        for k, v in fmt_tags.items():
            lines.append(f"    {k} = {v}")
    if stream_tags:
        lines.append("  Stream Tags   :")
        for k, v in stream_tags.items():
            lines.append(f"    {k} = {v}")
    return "\n".join(lines)


def load_exif_schema(schema_path: Path) -> Dict[str, str]:
    """Load an EXIF schema file (JSON object or Key=Value lines) for `-E/--exif`."""
    resolved = schema_path.expanduser()
    if not resolved.is_file():
        raise ValueError(f"EXIF schema file not found: {resolved}")

    raw_text = resolved.read_text(encoding="utf-8").strip()
    if not raw_text:
        return {}

    if raw_text.startswith("{"):
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError(f"EXIF schema JSON root must be an object: {resolved}")
        return {str(k): str(v) for k, v in parsed.items() if v is not None}

    schema: Dict[str, str] = {}
    for line in raw_text.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#") or clean.startswith(";"):
            continue
        if "=" in clean:
            key, val = clean.split("=", 1)
            schema[key.strip()] = val.strip()
        elif ":" in clean:
            key, val = clean.split(":", 1)
            schema[key.strip()] = val.strip()
    return schema


def build_tag_context(
    video_metadata: Dict[str, Any],
    frame_index: int,
    timestamp_sec: float,
    quality: int,
    chroma_label: str,
    extension: str,
) -> Dict[str, Any]:
    """Build native `{tags}` context dictionary available inside `-E/--exif` templates."""
    ctx: Dict[str, Any] = {
        "filename": video_metadata.get("filename", ""),
        "stem": video_metadata.get("stem", ""),
        "name": video_metadata.get("name", ""),
        "extension": extension,
        "index": frame_index,
        "timestamp": round(timestamp_sec, 3),
        "width": video_metadata.get("width", 0),
        "height": video_metadata.get("height", 0),
        "codec": video_metadata.get("codec", ""),
        "fps": video_metadata.get("fps", 0),
        "duration": video_metadata.get("duration", 0),
        "creation_time": video_metadata.get("creation_time", ""),
        "source_path": video_metadata.get("source_path", ""),
        "quality": quality,
        "chroma": chroma_label,
    }
    merged_tags: Dict[str, str] = {}
    merged_tags.update(video_metadata.get("stream_tags") or {})
    merged_tags.update(video_metadata.get("format_tags") or {})
    for k, v in merged_tags.items():
        norm_key = k.lower().replace(" ", "_")
        ctx[f"tag_{norm_key}"] = v
        ctx[norm_key] = v
    return ctx


def render_exif_tags(schema: Dict[str, str], context: Dict[str, Any]) -> Dict[str, str]:
    """Render EXIF template values using native `{tags}` (including `{tag.foo}` and `{index:04d}`)."""
    # Normalize dotted `{tag.foo}` to `{tag_foo}` before str.format_map
    safe_ctx = _SafeFormatDict(context)
    rendered: Dict[str, str] = {}
    for key, template in schema.items():
        normalized_tpl = re.sub(r"\{tag\.([A-Za-z0-9_-]+)\}", lambda m: f"{{tag_{m.group(1).lower()}}}", str(template))
        try:
            val = normalized_tpl.format_map(safe_ctx).strip()
        except Exception:
            val = str(template)
        if val:
            rendered[key] = val
    return rendered


def build_exif_app1_segment(tags: Dict[str, str]) -> bytes:
    """Build a standards-compliant JPEG APP1 (`FF E1`) EXIF segment containing IFD0 ASCII tags."""
    entries: List[Tuple[int, bytes]] = []
    for raw_name, raw_val in tags.items():
        tag_id = EXIF_TAG_IDS.get(raw_name.strip().lower().replace("_", "").replace("-", ""))
        if tag_id is None:
            continue
        encoded = raw_val.encode("utf-8", errors="replace") + b"\x00"
        entries.append((tag_id, encoded))

    if not entries:
        return b""

    # TIFF IFD entries must be sorted strictly by ascending tag ID
    entries.sort(key=lambda item: item[0])

    # Little-endian TIFF header ("II", 42, offset to IFD0 = 8)
    tiff_header = struct.pack("<2sHI", b"II", 42, 8)
    num_entries = len(entries)
    ifd_count = struct.pack("<H", num_entries)
    next_ifd_offset = struct.pack("<I", 0)

    # Calculate offset where out-of-line data begins:
    # 8 (TIFF header) + 2 (entry count) + 12 * num_entries + 4 (next IFD ptr)
    data_offset = 8 + 2 + (12 * num_entries) + 4
    ifd_records = bytearray()
    data_blob = bytearray()

    for tag_id, payload in entries:
        count = len(payload)
        if count <= 4:
            padded = payload.ljust(4, b"\x00")
            # Type 2 = ASCII
            ifd_records.extend(struct.pack("<HHI", tag_id, 2, count))
            ifd_records.extend(padded)
        else:
            ifd_records.extend(struct.pack("<HHII", tag_id, 2, count, data_offset))
            data_blob.extend(payload)
            data_offset += count

    exif_payload = b"Exif\x00\x00" + tiff_header + ifd_count + bytes(ifd_records) + next_ifd_offset + bytes(data_blob)
    segment_length = len(exif_payload) + 2
    return b"\xff\xe1" + struct.pack(">H", segment_length) + exif_payload


def embed_exif_into_jpeg(jpeg_path: Path, tags: Dict[str, str]) -> bool:
    """Losslessly inject an EXIF APP1 segment into an existing JPEG file on disk."""
    app1 = build_exif_app1_segment(tags)
    if not app1:
        return False

    data = jpeg_path.read_bytes()
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        return False

    # Strip any pre-existing APP1 Exif header right after SOI so we never duplicate it
    pos = 2
    rebuilt = bytearray(b"\xff\xd8")
    rebuilt.extend(app1)

    while pos + 4 <= len(data) and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker in (0xDA, 0xD9):  # Start of Scan (SOS) or EOI -> copy remainder verbatim
            rebuilt.extend(data[pos:])
            pos = len(data)
            break
        seg_len = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
        seg_end = pos + 2 + seg_len
        if marker == 0xE1 and data[pos + 4 : pos + 10] == b"Exif\x00\x00":
            pos = seg_end
            continue
        rebuilt.extend(data[pos:seg_end])
        pos = seg_end

    if pos < len(data):
        rebuilt.extend(data[pos:])

    jpeg_path.write_bytes(bytes(rebuilt))
    return True


def read_exif_from_jpeg(jpeg_path: Path) -> Dict[str, str]:
    """Read IFD0 ASCII EXIF tags back from a JPEG APP1 segment."""
    data = jpeg_path.read_bytes()
    if not data.startswith(b"\xff\xd8"):
        return {}

    pos = 2
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        marker = data[pos + 1]
        if marker in (0xDA, 0xD9):
            break
        seg_len = struct.unpack(">H", data[pos + 2 : pos + 4])[0]
        seg_data = data[pos + 4 : pos + 2 + seg_len]
        if marker == 0xE1 and seg_data.startswith(b"Exif\x00\x00"):
            tiff = seg_data[6:]
            if len(tiff) < 10:
                return {}
            endian = "<" if tiff[:2] == b"II" else ">"
            ifd_offset = struct.unpack(f"{endian}I", tiff[4:8])[0]
            count = struct.unpack(f"{endian}H", tiff[ifd_offset : ifd_offset + 2])[0]
            result: Dict[str, str] = {}
            for idx in range(count):
                rec_start = ifd_offset + 2 + idx * 12
                tag_id, tag_type, val_count, val_or_off = struct.unpack(
                    f"{endian}HHII", tiff[rec_start : rec_start + 12]
                )
                if tag_type != 2:
                    continue
                if val_count <= 4:
                    raw_bytes = tiff[rec_start + 8 : rec_start + 8 + val_count]
                else:
                    raw_bytes = tiff[val_or_off : val_or_off + val_count]
                text = raw_bytes.rstrip(b"\x00").decode("utf-8", errors="replace")
                result[EXIF_ID_TO_NAME.get(tag_id, f"0x{tag_id:04X}")] = text
            return result
        pos += 2 + seg_len
    return {}
