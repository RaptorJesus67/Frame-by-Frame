"""High-resolution JPEG video frame extraction engine (FFmpeg primary + OpenCV/Pillow fallback).

Supports:
- Native `{filename}` and `{stem}` filename templating (`{filename}-frame-{index:04d}.{extension}`)
- Chroma subsampling array indices (`0`: 4:2:0 Compact, `1`: 4:2:2 Studio, `2`: 4:4:4 Highest)
- Compute selection via `-C / --cpu` (`0`/`'cpu'` or int > 0 / `'gpu'` with automatic fallback)
- Parallel batch execution via `-t / --threads` (`batch.workers`)
- Container/stream metadata extraction (`-K / --get-metadata`)
- Native `{tags}` EXIF embedding into extracted JPEGs (`-E / --exif`)
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import glob
import json
import math
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from framesieve.checkpoint import strip_youtube_prefix

from framesieve.config import (
    CHROMA_INDEX_TO_SPEC,
    normalize_chroma_index,
    resolve_output_directory,
)
from framesieve.enhancer import ModelEnhancementPipeline, parse_model_chain
from framesieve.logger import FrameSieveLogger
from framesieve.metadata import (
    build_tag_context,
    embed_exif_into_jpeg,
    extract_video_metadata,
    format_metadata_report,
    load_exif_schema,
    render_exif_tags,
)
from framesieve.progress import InPlaceProgressBar


@dataclasses.dataclass
class VideoProbe:
    path: Path
    duration_sec: float
    source_fps: float
    total_source_frames: int
    width: int
    height: int
    codec: str


@dataclasses.dataclass
class ExtractionResult:
    video_path: Path
    output_dir: Path
    extracted_count: int
    skipped_count: int
    elapsed_sec: float
    backend_used: str
    success: bool
    error: Optional[str] = None
    warnings: List[str] = dataclasses.field(default_factory=list)
    metadata: Optional[Dict[str, Any]] = None
    exif_embedded_count: int = 0
    enhanced_models: List[str] = dataclasses.field(default_factory=list)


def expand_input_paths(inputs: List[str], config: Dict[str, Any]) -> List[Path]:
    """Expand files, globs (Windows cmd safe), and directories into a deduplicated video list."""
    ext_cfg = config.get("extractor", {})
    allowed_exts = {
        f".{str(e).strip().lstrip('.').lower()}"
        for e in ext_cfg.get("extensions", ["mp4", "mkv", "mov", "avi", "webm"])
    }
    recursive = bool(ext_cfg.get("recursive", True))
    sort_mode = str(config.get("batch", {}).get("sort", "name")).lower()

    collected: List[Path] = []
    seen: set[Path] = set()

    def add_if_video(candidate: Path, explicit_file: bool = False) -> None:
        try:
            resolved = candidate.resolve()
        except OSError:
            return
        if resolved in seen or not resolved.is_file():
            return
        if explicit_file or resolved.suffix.lower() in allowed_exts:
            seen.add(resolved)
            collected.append(resolved)

    for raw in inputs:
        if any(ch in raw for ch in ("*", "?", "[")):
            matches = glob.glob(raw, recursive=recursive)
            for match in matches:
                p = Path(match)
                if p.is_file():
                    add_if_video(p, explicit_file=False)
            continue

        p = Path(raw).expanduser()
        if p.is_file():
            add_if_video(p, explicit_file=True)
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.glob("*")
            for child in iterator:
                if child.is_file():
                    add_if_video(child, explicit_file=False)

    if sort_mode == "name":
        collected.sort(key=lambda item: item.name.lower())
    elif sort_mode == "mtime":
        collected.sort(key=lambda item: item.stat().st_mtime)
    elif sort_mode == "size":
        collected.sort(key=lambda item: item.stat().st_size)

    return collected


def _parse_rate(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            den_f = float(den)
            return float(num) / den_f if den_f else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate_str)
    except ValueError:
        return 0.0


def probe_video_ffprobe(video_path: Path) -> Optional[VideoProbe]:
    """Inspect video metadata using ffprobe if available."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,codec_name,duration",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    streams = data.get("streams") or []
    if not streams:
        return None
    stream = streams[0]
    fmt = data.get("format") or {}

    fps = _parse_rate(stream.get("avg_frame_rate", "")) or _parse_rate(
        stream.get("r_frame_rate", "")
    )
    if fps <= 0:
        fps = 24.0

    duration = 0.0
    for candidate in (stream.get("duration"), fmt.get("duration")):
        if candidate not in (None, "N/A", ""):
            try:
                duration = float(candidate)
                break
            except ValueError:
                pass

    nb_frames = 0
    if stream.get("nb_frames") not in (None, "N/A", ""):
        try:
            nb_frames = int(stream["nb_frames"])
        except ValueError:
            nb_frames = 0
    if nb_frames <= 0 and duration > 0:
        nb_frames = int(round(duration * fps))

    return VideoProbe(
        path=video_path,
        duration_sec=duration,
        source_fps=fps,
        total_source_frames=nb_frames,
        width=int(stream.get("width", 0) or 0),
        height=int(stream.get("height", 0) or 0),
        codec=str(stream.get("codec_name", "unknown")),
    )


def estimate_target_frames(probe: Optional[VideoProbe], config: Dict[str, Any]) -> int:
    """Estimate number of JPEG frames that will be produced for progress reporting."""
    if probe is None:
        return 0
    ext_cfg = config.get("extractor", {})
    interval = ext_cfg.get("frame-interval")
    if interval is not None and int(interval) >= 1:
        if probe.total_source_frames > 0:
            return max(1, math.ceil(probe.total_source_frames / int(interval)))
        return 0

    fps_setting = ext_cfg.get("fps", 5)
    if fps_setting is None or str(fps_setting).lower() in ("native", "all"):
        return max(1, probe.total_source_frames)
    target_fps = float(fps_setting)
    if probe.duration_sec > 0:
        return max(1, int(math.ceil(probe.duration_sec * target_fps)))
    return max(1, probe.total_source_frames)


def quality_100_to_ffmpeg_qscale(quality: int) -> int:
    """Map JPEG quality (1-100) to FFmpeg mjpeg `-q:v` (1-2=best, 31=worst)."""
    clamped = max(1, min(100, int(quality)))
    if clamped >= 98:
        return 1
    if clamped >= 92:
        return 2
    return max(2, min(31, int(round(31 - ((clamped - 1) / 91.0) * 29))))


def resolve_backend(config: Dict[str, Any]) -> str:
    requested = str(config.get("extractor", {}).get("backend", "auto")).lower()
    has_ffmpeg = shutil.which("ffmpeg") is not None
    if requested == "ffmpeg":
        if not has_ffmpeg:
            raise RuntimeError("FFmpeg backend requested, but `ffmpeg` was not found on PATH.")
        return "ffmpeg"
    if requested == "opencv":
        return "opencv"
    return "ffmpeg" if has_ffmpeg else "opencv"


def _build_ffmpeg_output_pattern(video_path: Path, output_dir: Path, config: Dict[str, Any]) -> Path:
    """Convert Frame by Frame filename template into an FFmpeg printf-style pattern."""
    ext_cfg = config.get("extractor", {})
    extension = str(ext_cfg.get("extension", "jpg")).lstrip(".") or "jpg"
    template = str(ext_cfg.get("filename", "{filename}-frame-{index:04d}.{extension}"))

    def _replace_index(match: re.Match[str]) -> str:
        spec = match.group(1) or "04d"
        digits_match = re.search(r"0?(\d+)d", spec)
        width = digits_match.group(1) if digits_match else "4"
        return f"%0{width}d"

    clean_stem = strip_youtube_prefix(video_path.stem)
    pattern = re.sub(r"\{index(?::([^}]+))?\}", _replace_index, template)
    pattern = (
        pattern.replace("{filename}", clean_stem)
        .replace("{stem}", clean_stem)
        .replace("{extension}", extension)
    )
    return output_dir / pattern


def _resolve_chroma_spec(config: Dict[str, Any]) -> Dict[str, Any]:
    ext_cfg = config.get("extractor", {})
    raw = ext_cfg.get("chroma", ext_cfg.get("chroma-subsampling", 2))
    idx = normalize_chroma_index(raw)
    return CHROMA_INDEX_TO_SPEC[idx]


def _should_use_gpu(config: Dict[str, Any]) -> bool:
    cpu_val = config.get("extractor", {}).get("cpu", 0)
    if isinstance(cpu_val, str):
        return cpu_val.strip().lower() == "gpu"
    return isinstance(cpu_val, int) and cpu_val > 0


def _build_ffmpeg_cmd(
    ffmpeg_bin: str,
    video_path: Path,
    output_pattern: Path,
    config: Dict[str, Any],
    probe: Optional[VideoProbe],
    logger: FrameSieveLogger,
    warnings_list: List[str],
    use_hwaccel: bool,
) -> List[str]:
    ext_cfg = config.get("extractor", {})
    cmd: List[str] = [ffmpeg_bin, "-hide_banner", "-nostats", "-loglevel", "warning"]
    if bool(ext_cfg.get("overwrite", True)):
        cmd.append("-y")
    else:
        cmd.append("-n")

    if use_hwaccel:
        cmd.extend(["-hwaccel", "auto"])

    threads = int(config.get("batch", {}).get("workers", 4))
    cmd.extend(["-threads", str(max(1, threads))])

    start_time = ext_cfg.get("start-time")
    if start_time is not None:
        cmd.extend(["-ss", str(start_time)])

    cmd.extend(["-i", str(video_path)])

    end_time = ext_cfg.get("end-time")
    if end_time is not None:
        cmd.extend(["-to", str(end_time)])

    vf_parts: List[str] = []
    interval = ext_cfg.get("frame-interval")
    fps_setting = ext_cfg.get("fps", 5)

    if interval is not None and int(interval) >= 1:
        vf_parts.append(f"select=not(mod(n\\,{int(interval)}))")
    elif fps_setting is not None and str(fps_setting).lower() not in ("native", "all"):
        target_fps = float(fps_setting)
        if probe and probe.source_fps > 0 and target_fps > probe.source_fps:
            msg = (
                f"Requested fps ({target_fps}) exceeds source fps ({probe.source_fps:.2f}) "
                f"for '{video_path.name}'; duplicate frames may be generated."
            )
            warnings_list.append(msg)
            logger.warning(msg, flag="UPSAMPLE-FPS")
        vf_parts.append(f"fps={target_fps}")

    scale = ext_cfg.get("scale")
    if scale:
        vf_parts.append(f"scale={scale}:flags=lanczos")

    if vf_parts:
        cmd.extend(["-vf", ",".join(vf_parts)])

    if interval is not None:
        cmd.extend(["-vsync", "vfr"])

    quality = int(ext_cfg.get("jpeg-quality", 90))
    qscale = quality_100_to_ffmpeg_qscale(quality)
    chroma_spec = _resolve_chroma_spec(config)
    pix_fmt = chroma_spec["pix_fmt"]

    cmd.extend(
        [
            "-q:v",
            str(qscale),
            "-qmin",
            "1",
            "-pix_fmt",
            pix_fmt,
            "-progress",
            "pipe:1",
            str(output_pattern),
        ]
    )
    return cmd


def extract_with_ffmpeg(
    video_path: Path,
    output_dir: Path,
    config: Dict[str, Any],
    probe: Optional[VideoProbe],
    logger: FrameSieveLogger,
    on_progress: Callable[[int], None],
) -> Tuple[int, List[str], List[Path]]:
    """Run FFmpeg to extract high-resolution JPEG frames while streaming progress."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary is not available on PATH.")

    ext_cfg = config.get("extractor", {})
    warnings_list: List[str] = []
    output_dir.mkdir(parents=True, exist_ok=True)
    output_pattern = _build_ffmpeg_output_pattern(video_path, output_dir, config)

    want_gpu = _should_use_gpu(config)
    cmd = _build_ffmpeg_cmd(
        ffmpeg_bin, video_path, output_pattern, config, probe, logger, warnings_list, use_hwaccel=want_gpu
    )

    def _run_once(run_cmd: List[str]) -> Tuple[int, int, str]:
        logger.debug("Executing FFmpeg command: %s", " ".join(run_cmd))
        extracted = 0
        with subprocess.Popen(
            run_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        ) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if line:
                    logger.trace("ffmpeg progress: %s", line)
                if line.startswith("frame="):
                    raw_num = line.split("=", 1)[1].strip()
                    if raw_num.isdigit():
                        extracted = int(raw_num)
                        on_progress(extracted)

            stderr_text = proc.stderr.read() if proc.stderr else ""
            rc = proc.wait()
        return rc, extracted, stderr_text

    returncode, frames_extracted, stderr_output = _run_once(cmd)

    # Graceful CPU fallback if GPU hwaccel failed
    if returncode != 0 and want_gpu:
        warn_msg = f"GPU acceleration unavailable for '{video_path.name}'; retrying on CPU."
        warnings_list.append(warn_msg)
        logger.warning(warn_msg, flag="GPU-FALLBACK")
        cpu_cmd = _build_ffmpeg_cmd(
            ffmpeg_bin, video_path, output_pattern, config, probe, logger, warnings_list, use_hwaccel=False
        )
        returncode, frames_extracted, stderr_output = _run_once(cpu_cmd)

    if stderr_output.strip():
        for err_line in stderr_output.strip().splitlines():
            clean = err_line.strip()
            if clean and "deprecated pixel format" not in clean.lower():
                logger.warning("FFmpeg: %s", clean, flag="FFMPEG-WARN")
                warnings_list.append(clean)

    if returncode != 0:
        raise RuntimeError(
            f"FFmpeg exited with status {returncode}: {stderr_output.strip() or 'unknown error'}"
        )

    ext = str(ext_cfg.get("extension", "jpg")).lstrip(".") or "jpg"
    actual_files = sorted(output_dir.glob(f"*.{ext}"))
    if actual_files and len(actual_files) >= frames_extracted:
        frames_extracted = len(actual_files)
    on_progress(frames_extracted)
    return frames_extracted, warnings_list, actual_files


def extract_with_opencv(
    video_path: Path,
    output_dir: Path,
    config: Dict[str, Any],
    logger: FrameSieveLogger,
    on_progress: Callable[[int], None],
) -> Tuple[int, List[str], List[Path]]:
    """OpenCV + Pillow fallback extractor when FFmpeg is unavailable."""
    try:
        import cv2  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Neither FFmpeg nor opencv-python is installed. Run `pip install -r requirements.txt`."
        ) from exc

    try:
        from PIL import Image  # type: ignore
    except ImportError:
        Image = None

    ext_cfg = config.get("extractor", {})
    extension = str(ext_cfg.get("extension", "jpg")).lstrip(".") or "jpg"
    template = str(ext_cfg.get("filename", "{filename}-frame-{index:04d}.{extension}"))
    quality = int(ext_cfg.get("jpeg-quality", 90))
    chroma_spec = _resolve_chroma_spec(config)
    overwrite = bool(ext_cfg.get("overwrite", True))
    interval = ext_cfg.get("frame-interval")
    fps_setting = ext_cfg.get("fps", 5)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"OpenCV could not open video file: {video_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    source_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    warnings_list: List[str] = []
    written_files: List[Path] = []

    if interval is not None and int(interval) >= 1:
        step = int(interval)
    elif fps_setting is None or str(fps_setting).lower() in ("native", "all"):
        step = 1
    else:
        target_fps = float(fps_setting)
        step = max(1, int(round(source_fps / target_fps)))

    frame_idx = 0
    saved_idx = 0

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_idx % step == 0:
                saved_idx += 1
                clean_stem = strip_youtube_prefix(video_path.stem)
                filename = template.format(
                    filename=clean_stem,
                    stem=clean_stem,
                    index=saved_idx,
                    extension=extension,
                )
                out_path = output_dir / filename
                written_files.append(out_path)
                if out_path.exists() and not overwrite:
                    on_progress(saved_idx)
                else:
                    if Image is not None:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        img = Image.fromarray(rgb)
                        img.save(
                            out_path,
                            format="JPEG",
                            quality=quality,
                            subsampling=chroma_spec["pillow_subsampling"],
                            optimize=True,
                        )
                    else:
                        cv2.imwrite(
                            str(out_path),
                            frame,
                            [int(cv2.IMWRITE_JPEG_QUALITY), quality],
                        )
                    on_progress(saved_idx)
            frame_idx += 1
    finally:
        cap.release()

    return saved_idx, warnings_list, written_files


def _apply_exif_to_files(
    jpeg_files: List[Path],
    video_metadata: Dict[str, Any],
    exif_schema: Dict[str, str],
    config: Dict[str, Any],
    logger: FrameSieveLogger,
) -> int:
    """Embed rendered native `{tags}` EXIF metadata into all extracted JPEG files."""
    ext_cfg = config.get("extractor", {})
    quality = int(ext_cfg.get("jpeg-quality", 90))
    chroma_spec = _resolve_chroma_spec(config)
    extension = str(ext_cfg.get("extension", "jpg")).lstrip(".") or "jpg"
    fps_setting = ext_cfg.get("fps", 5)
    step_sec = (
        1.0 / float(fps_setting)
        if fps_setting not in (None, "native", "all") and float(fps_setting) > 0
        else (1.0 / max(1.0, float(video_metadata.get("fps") or 24.0)))
    )

    embedded = 0
    for idx, jpg_path in enumerate(jpeg_files, start=1):
        ctx = build_tag_context(
            video_metadata=video_metadata,
            frame_index=idx,
            timestamp_sec=(idx - 1) * step_sec,
            quality=quality,
            chroma_label=chroma_spec["label"],
            extension=extension,
        )
        rendered_tags = render_exif_tags(exif_schema, ctx)
        if embed_exif_into_jpeg(jpg_path, rendered_tags):
            embedded += 1
            logger.trace("Embedded EXIF into %s: %s", jpg_path.name, rendered_tags)
    return embedded


def process_batch(
    video_paths: List[Path],
    config: Dict[str, Any],
    logger: FrameSieveLogger,
    total_batch_files: Optional[int] = None,
    index_map: Optional[Dict[Path, int]] = None,
    on_item_complete: Optional[Callable[[ExtractionResult], None]] = None,
    skip_errors: bool = False,
    preserve_order: bool = False,
) -> List[ExtractionResult]:
    """Extract frames for a batch of videos with TrueColor in-place progress, EXIF, and resume hooks."""
    ext_cfg = config.get("extractor", {})
    prog_cfg = ext_cfg.get("progress", {})
    out_cfg = config.get("output", {})
    batch_cfg = config.get("batch", {})

    batch_single_bar = bool(prog_cfg.get("batch-single-bar", True)) or (
        str(prog_cfg.get("mode", "batch")).lower() == "batch"
    )
    progress_enabled = bool(out_cfg.get("progress", True))
    color_enabled = bool(out_cfg.get("color", True))
    bar_width = int(prog_cfg.get("bar-width", 32))
    ascii_only = bool(prog_cfg.get("ascii", False))
    continue_on_error = bool(batch_cfg.get("continue-on-error", True))
    workers = max(1, int(batch_cfg.get("workers", 4)))
    want_metadata = bool(ext_cfg.get("get-metadata", False))
    exif_path_raw = ext_cfg.get("exif")
    exif_schema: Optional[Dict[str, str]] = None
    enhance_models = parse_model_chain(ext_cfg.get("enhance", []))
    enhancer_pipeline: Optional[ModelEnhancementPipeline] = None

    if exif_path_raw:
        exif_schema = load_exif_schema(Path(str(exif_path_raw)))
        logger.debug("Loaded EXIF schema from '%s' with %d tag template(s)", exif_path_raw, len(exif_schema))

    if enhance_models:
        enhancer_pipeline = ModelEnhancementPipeline(enhance_models, config, logger)
        enhancer_pipeline.prepare()
        logger.info("Loaded ordered OpenModelDB enhancement pipeline: %s", " -> ".join(enhance_models))

    display_total = max(len(video_paths), int(total_batch_files or len(video_paths)))
    progress = InPlaceProgressBar(
        total_files=display_total,
        batch_single_bar=batch_single_bar,
        bar_width=bar_width,
        ascii_only=ascii_only,
        enabled=progress_enabled,
        color_enabled=color_enabled,
        erase_bar_on_finish=True,
    )
    progress_lock = threading.Lock()
    callback_lock = threading.Lock()
    enhance_lock = threading.Lock()
    logger.stream_handler.set_progress_hooks(progress.clear_line, progress.redraw_line)

    backend = resolve_backend(config)
    chroma_spec = _resolve_chroma_spec(config)
    logger.info(
        "Starting batch extraction for %d file(s) using backend=%s, threads=%d, chroma=%s, cpu=%s",
        len(video_paths),
        backend,
        workers,
        chroma_spec["ratio"],
        ext_cfg.get("cpu", 0),
    )

    def _process_single(idx: int, video_path: Path) -> ExtractionResult:
        t0 = time.monotonic()
        display_idx = index_map.get(video_path.resolve(), idx) if index_map else idx
        output_dir = resolve_output_directory(video_path, config)
        probe = probe_video_ffprobe(video_path)
        estimated = estimate_target_frames(probe, config)
        video_meta: Optional[Dict[str, Any]] = None

        if want_metadata or exif_schema is not None:
            video_meta = extract_video_metadata(video_path)
            if want_metadata:
                report = format_metadata_report(video_meta)
                with progress_lock:
                    progress.clear_line()
                    print(report)
                    progress.redraw_line()
                logger.info(
                    "Extracted metadata for '%s' (%dx%d, %s)",
                    video_path.name,
                    video_meta["width"],
                    video_meta["height"],
                    video_meta["codec"],
                )

        logger.info(
            "[%d/%d] Processing '%s' -> '%s' (est. %d frames)",
            display_idx,
            display_total,
            video_path.name,
            output_dir,
            estimated,
        )

        with progress_lock:
            progress.start_file(display_idx, video_path.name, estimated)

        def _on_prog(n: int) -> None:
            with progress_lock:
                progress.update(n)

        try:
            if not video_path.is_file():
                raise RuntimeError(f"Video file not found: {video_path}")

            if backend == "ffmpeg":
                count, warns, written_files = extract_with_ffmpeg(
                    video_path=video_path,
                    output_dir=output_dir,
                    config=config,
                    probe=probe,
                    logger=logger,
                    on_progress=_on_prog,
                )
            else:
                count, warns, written_files = extract_with_opencv(
                    video_path=video_path,
                    output_dir=output_dir,
                    config=config,
                    logger=logger,
                    on_progress=_on_prog,
                )

            if enhancer_pipeline is not None and written_files:
                with enhance_lock:
                    with progress_lock:
                        progress.clear_line()
                    enhancer_pipeline.enhance_frames(written_files, video_label=video_path.name)
                    logger.stream_handler.set_progress_hooks(progress.clear_line, progress.redraw_line)

            exif_count = 0
            if exif_schema and video_meta is not None and written_files:
                exif_count = _apply_exif_to_files(written_files, video_meta, exif_schema, config, logger)
                logger.info("Embedded EXIF metadata into %d JPEG(s) for '%s'", exif_count, video_path.name)

            if want_metadata and video_meta is not None:
                clean_stem = strip_youtube_prefix(video_path.stem)
                meta_out = output_dir / f"{clean_stem}_metadata.json"
                meta_out.write_text(json.dumps(video_meta, indent=2) + "\n", encoding="utf-8")

            with progress_lock:
                progress.finish_file(count, success=True)

            elapsed = time.monotonic() - t0
            logger.info(
                "Completed '%s': %d high-res JPEG frame(s) in %.2fs -> %s",
                video_path.name,
                count,
                elapsed,
                output_dir,
            )
            res = ExtractionResult(
                video_path=video_path,
                output_dir=output_dir,
                extracted_count=count,
                skipped_count=0,
                elapsed_sec=elapsed,
                backend_used=backend,
                success=True,
                warnings=warns,
                metadata=video_meta,
                exif_embedded_count=exif_count,
                enhanced_models=list(enhance_models),
            )
        except Exception as exc:
            elapsed = time.monotonic() - t0
            with progress_lock:
                progress.finish_file(0, success=False)
            if skip_errors:
                logger.warning(
                    "Skipping '%s': %s (error skipped via -s/--skip-vid-errors)",
                    video_path.name,
                    exc,
                    flag="SKIP-VID",
                )
            else:
                logger.error(
                    "Failed extracting '%s': %s",
                    video_path.name,
                    exc,
                    flag="EXTRACT-FAIL",
                )
            res = ExtractionResult(
                video_path=video_path,
                output_dir=output_dir,
                extracted_count=0,
                skipped_count=1 if skip_errors else 0,
                elapsed_sec=elapsed,
                backend_used=backend,
                success=False,
                error=str(exc),
                metadata=video_meta,
            )

        if on_item_complete is not None:
            with callback_lock:
                on_item_complete(res)

        return res

    results: List[ExtractionResult] = []
    try:
        if preserve_order or workers == 1 or len(video_paths) == 1 or (not continue_on_error and not skip_errors):
            for idx, video_path in enumerate(video_paths, start=1):
                res = _process_single(idx, video_path)
                results.append(res)
                if not res.success and not continue_on_error and not skip_errors:
                    break
        else:
            pool_size = min(workers, len(video_paths))
            with concurrent.futures.ThreadPoolExecutor(max_workers=pool_size) as executor:
                futures = [
                    executor.submit(_process_single, idx, vp)
                    for idx, vp in enumerate(video_paths, start=1)
                ]
                for fut in futures:
                    results.append(fut.result())
    finally:
        progress.finish_batch()
        logger.stream_handler.set_progress_hooks(None, None)

    return results
