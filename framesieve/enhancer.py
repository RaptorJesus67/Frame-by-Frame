"""OpenModelDB neural-network frame enhancement engine for Frame by Frame (`fbf`).

Includes a curated catalog of 9 lightweight, powerful OpenModelDB models:
- 8 native 1x restoration models (Denoise, DeBlur, Remove Compression, DeHalo,
  DeDither, DeHalftone, Colorize, Anti-Aliasing)
- 1 dedicated 2x video super-resolution model (x2 Upscale)

All runtime inference tools (`torch`, `spandrel`, `spandrel-extra-arches`,
`safetensors`, `numpy`) are optional extras (`pip install -e ".[enhance]"` or
`pip install -r requirements-enhance.txt`). Selected models execute strictly in
the exact order provided by the user (`-m` / `--enhance`).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from framesieve.logger import FrameSieveLogger
from framesieve.progress import DownloadProgressBar, InPlaceProgressBar


@dataclass(frozen=True)
class EnhancementModelSpec:
    """Metadata and verified OpenModelDB provenance for a bundled enhancement model."""

    key: str
    aliases: Tuple[str, ...]
    label: str
    openmodeldb_id: str
    openmodeldb_url: str
    architecture: str
    scale: int
    license: Optional[str]
    filename: str
    format: str
    size_bytes: int
    sha256: str
    download_url: str


# Authoritative fallback catalog matching models/manifest.json (sourced from https://openmodeldb.info/)
ENHANCEMENT_MODEL_CATALOG: Dict[str, EnhancementModelSpec] = {
    "denoise": EnhancementModelSpec(
        key="denoise",
        aliases=("dn", "denoising"),
        label="Denoise (1x)",
        openmodeldb_id="1x-DeNoise-realplksr-otf",
        openmodeldb_url="https://openmodeldb.info/models/1x-DeNoise-realplksr-otf",
        architecture="realplksr",
        scale=1,
        license="CC-BY-4.0",
        filename="1xDeNoise_realplksr_otf.safetensors",
        format="safetensors",
        size_bytes=29489576,
        sha256="0a3e22bdcb70dd791847791b7438328640710a960303fa96d64fd755cc68773f",
        download_url="https://github.com/Phhofm/models/releases/download/1xDeNoise_realplksr_otf/1xDeNoise_realplksr_otf.safetensors",
    ),
    "deblur": EnhancementModelSpec(
        key="deblur",
        aliases=("deblue", "db", "deblurring", "sharpen"),
        label="DeBlur (1x)",
        openmodeldb_id="1x-HurrDeblur-SuperUltraCompact",
        openmodeldb_url="https://openmodeldb.info/models/1x-HurrDeblur-SuperUltraCompact",
        architecture="compact",
        scale=1,
        license="WTFPL",
        filename="1x-HurrDeblur-SuperUltraCompact.pth",
        format="pth",
        size_bytes=369297,
        sha256="d91fa17c4392918a9ff31f5184d3782c6403c49d13e14c5f5ec65bc73521e172",
        download_url="https://objectstorage.us-phoenix-1.oraclecloud.com/n/ax6ygfvpvzka/b/open-modeldb-files/o/1x-HurrDeblur-SuperUltraCompact.pth",
    ),
    "decompression": EnhancementModelSpec(
        key="decompression",
        aliases=("remove-compression", "compression", "dejpeg", "deh264", "dc"),
        label="Remove Compression (1x)",
        openmodeldb_id="1x-DeH264-realplksr",
        openmodeldb_url="https://openmodeldb.info/models/1x-DeH264-realplksr",
        architecture="realplksr",
        scale=1,
        license="CC-BY-4.0",
        filename="1xDeH264_realplksr.safetensors",
        format="safetensors",
        size_bytes=29489576,
        sha256="91f054af6308e37b11521a2d6b9a0f44d2fb5d73eb7b1bc8e081453e9be9eb03",
        download_url="https://github.com/Phhofm/models/releases/download/1xDeH264_realplksr/1xDeH264_realplksr.safetensors",
    ),
    "upscale": EnhancementModelSpec(
        key="upscale",
        aliases=("x2", "2x", "x2-upscale", "upscale-2x", "upscale2x"),
        label="x2 Upscale (2x)",
        openmodeldb_id="2x-LiveActionV1-SPAN",
        openmodeldb_url="https://openmodeldb.info/models/2x-LiveActionV1-SPAN",
        architecture="span",
        scale=2,
        license="CC-BY-NC-SA-4.0",
        filename="2xLiveActionV1_SPAN_490000.pth",
        format="pth",
        size_bytes=8940850,
        sha256="8b166c75831ea7f63a8b87bf7d66b6374b761f86bfbc9619b0a0fc13399a32f3",
        download_url="https://raw.githubusercontent.com/jcj83429/upscaling/f73a3a02874360ec6ced18f8bdd8e43b5d7bba57/2xLiveActionV1_SPAN/2xLiveActionV1_SPAN_490000.pth",
    ),
    "dehalo": EnhancementModelSpec(
        key="dehalo",
        aliases=("dh", "dering"),
        label="DeHalo (1x)",
        openmodeldb_id="1x-Epsilon-one-compact",
        openmodeldb_url="https://openmodeldb.info/models/1x-Epsilon-one-compact",
        architecture="compact",
        scale=1,
        license="CC-BY-NC-SA-4.0",
        filename="1x-Epsilon-one-compact.pth",
        format="pth",
        size_bytes=4796786,
        sha256="1326bd9e45a198be0ec10a77145cb4bb3482442c4c63a153a86b3a7f2d037f92",
        download_url="https://objectstorage.us-phoenix-1.oraclecloud.com/n/ax6ygfvpvzka/b/open-modeldb-files/o/1x-Epsilon-one-compact.pth",
    ),
    "dedither": EnhancementModelSpec(
        key="dedither",
        aliases=("dd", "dither"),
        label="DeDither (1x)",
        openmodeldb_id="1x-DitherDeleterV3-Smooth",
        openmodeldb_url="https://openmodeldb.info/models/1x-DitherDeleterV3-Smooth",
        architecture="esrgan",
        scale=1,
        license="WTFPL",
        filename="1x-DitherDeleterV3-Smooth.pth",
        format="pth",
        size_bytes=66665765,
        sha256="1e98cb5427d16bae41d3c9f5f87be64b13c24dd9c47f89c8719518677250e996",
        download_url="https://drive.usercontent.google.com/download?id=1C6RTSFkBnidfBxBI6HjasgUEIgAzG3l3&export=download&confirm=t",
    ),
    "dehalftone": EnhancementModelSpec(
        key="dehalftone",
        aliases=("descreen", "descreentone", "halftone", "dht"),
        label="DeHalftone (1x)",
        openmodeldb_id="1x-wtp-descreentone-compact",
        openmodeldb_url="https://openmodeldb.info/models/1x-wtp-descreentone-compact",
        architecture="compact",
        scale=1,
        license=None,
        filename="1x-wtp-descreentone-compact.pth",
        format="pth",
        size_bytes=4796937,
        sha256="7d71a687f80c6655640423790920c5c7f6f9aa2be71e9aa8294bb1ec1e60e592",
        download_url="https://drive.usercontent.google.com/download?id=1UNit4mE0DLQjq2niHp_U-gTnv8k5twAd&export=download&confirm=t",
    ),
    "colorize": EnhancementModelSpec(
        key="colorize",
        aliases=("color", "colorization", "col"),
        label="Colorize (1x)",
        openmodeldb_id="1x-SpongeColor-Lite",
        openmodeldb_url="https://openmodeldb.info/models/1x-SpongeColor-Lite",
        architecture="esrgan",
        scale=1,
        license="CC-BY-NC-SA-4.0",
        filename="1x-SpongeColor-Lite.pth",
        format="pth",
        size_bytes=20102944,
        sha256="60bb61bffe5b22604db61280c82e74a57c6fb2be679a6f44888e0ec32a27d294",
        download_url="https://objectstorage.us-phoenix-1.oraclecloud.com/n/ax6ygfvpvzka/b/open-modeldb-files/o/1x-SpongeColor-Lite.pth",
    ),
    "antialias": EnhancementModelSpec(
        key="antialias",
        aliases=("anti-aliasing", "aliasing", "aa", "dealias"),
        label="Anti-Aliasing (1x)",
        openmodeldb_id="1x-SuperScale",
        openmodeldb_url="https://openmodeldb.info/models/1x-SuperScale",
        architecture="span",
        scale=1,
        license="CC-BY-NC-SA-4.0",
        filename="1x-SuperScale_SPAN.safetensors",
        format="safetensors",
        size_bytes=8892884,
        sha256="703e497308ec1ba02f514f9976bb29c749e13d1c120554ba8c4e4195c03f7a44",
        download_url="https://github.com/Kim2091/Kim2091-Models/releases/download/1x-SuperScale/1x-SuperScale_SPAN.safetensors",
    ),
}

_MODEL_ALIAS_LOOKUP: Dict[str, str] = {}
for _canonical, _spec in ENHANCEMENT_MODEL_CATALOG.items():
    _MODEL_ALIAS_LOOKUP[_canonical] = _canonical
    _MODEL_ALIAS_LOOKUP[_spec.openmodeldb_id.lower()] = _canonical
    for _alias in _spec.aliases:
        _MODEL_ALIAS_LOOKUP[_alias.lower()] = _canonical

_CHAIN_SPLIT_RE = re.compile(r"[,;+]+")
_CUSTOM_MODEL_EXTS = (".pth", ".pt", ".safetensors", ".ckpt")


def get_bundled_models_dir() -> Path:
    """Return the repository/package bundled `models/` directory."""
    return Path(__file__).resolve().parent.parent / "models"


def get_models_search_dirs(models_dir_setting: Optional[str] = None) -> List[Path]:
    """Return ordered search directories for OpenModelDB weight files."""
    dirs: List[Path] = []
    if models_dir_setting and str(models_dir_setting).strip() not in ("", "models", "default", "auto"):
        dirs.append(Path(str(models_dir_setting)).expanduser().resolve())
    dirs.append(get_bundled_models_dir())
    dirs.append(Path.cwd() / "models")
    dirs.append(Path.home() / ".fbf" / "models")
    unique: List[Path] = []
    seen: set[Path] = set()
    for d in dirs:
        try:
            r = d.resolve()
        except OSError:
            r = d
        if r not in seen:
            seen.add(r)
            unique.append(r)
    return unique


def load_manifest_specs(models_dir: Optional[Path] = None) -> Dict[str, EnhancementModelSpec]:
    """Load catalog from `models/manifest.json` when available, falling back to built-in specs."""
    specs = dict(ENHANCEMENT_MODEL_CATALOG)
    search_dirs = [models_dir] if models_dir else get_models_search_dirs()
    for directory in search_dirs:
        if directory is None:
            continue
        manifest_path = directory / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            raw_models = payload.get("models", {})
            if isinstance(raw_models, dict):
                for key, item in raw_models.items():
                    if not isinstance(item, dict):
                        continue
                    k = str(item.get("key") or key).strip().lower()
                    specs[k] = EnhancementModelSpec(
                        key=k,
                        aliases=tuple(str(a).lower() for a in (item.get("aliases") or [])),
                        label=str(item.get("label") or k),
                        openmodeldb_id=str(item.get("openmodeldb_id") or k),
                        openmodeldb_url=str(item.get("openmodeldb_url") or "https://openmodeldb.info/"),
                        architecture=str(item.get("architecture") or "unknown"),
                        scale=int(item.get("scale") or 1),
                        license=item.get("license"),
                        filename=str(item.get("filename") or ""),
                        format=str(item.get("format") or "pth"),
                        size_bytes=int(item.get("size_bytes") or 0),
                        sha256=str(item.get("sha256") or "").lower(),
                        download_url=str(item.get("download_url") or ""),
                    )
            break
        except (OSError, json.JSONDecodeError, ValueError):
            continue
    return specs


def normalize_model_token(raw_token: str) -> str:
    """Resolve a single enhancement token (built-in key/alias or custom `.pth`/`.safetensors` path)."""
    token = str(raw_token).strip().strip('"').strip("'")
    if not token:
        raise ValueError("Empty enhancement model name.")
    lower_key = token.lower().replace("_", "-")
    if lower_key in _MODEL_ALIAS_LOOKUP:
        return _MODEL_ALIAS_LOOKUP[lower_key]
    compact_key = lower_key.replace("-", "")
    if compact_key in _MODEL_ALIAS_LOOKUP:
        return _MODEL_ALIAS_LOOKUP[compact_key]
    # Allow explicit local model file paths (`.pth`, `.safetensors`, `.pt`, `.ckpt`)
    if token.lower().endswith(_CUSTOM_MODEL_EXTS):
        return token
    valid_keys = ", ".join(ENHANCEMENT_MODEL_CATALOG.keys())
    raise ValueError(
        f"Unknown enhancement model '{token}'. Valid models: {valid_keys} "
        "(aliases: deblue->deblur, remove-compression/compression/dejpeg/deh264->decompression, "
        "x2/2x->upscale, anti-aliasing/aa->antialias; or pass a local .pth/.safetensors path)."
    )


def parse_model_chain(raw_value: Any) -> List[str]:
    """Parse one or multiple model selections into an ordered list preserving exact execution order.

    Accepts:
    - Comma/semicolon/plus-separated string: `"decompression,denoise,upscale"`
    - List/tuple of strings (including repeated CLI flags): `["dehalftone", "colorize"]`
    - None / empty -> `[]`
    """
    if raw_value is None:
        return []
    raw_items: List[str] = []
    if isinstance(raw_value, str):
        stripped = raw_value.strip()
        if not stripped or stripped.lower() in ("none", "off", "false", "[]"):
            return []
        if stripped.startswith("[") and stripped.endswith("]"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    raw_items = [str(x) for x in parsed]
                else:
                    raw_items = [stripped]
            except json.JSONDecodeError:
                raw_items = _CHAIN_SPLIT_RE.split(stripped)
        else:
            raw_items = _CHAIN_SPLIT_RE.split(stripped)
    elif isinstance(raw_value, (list, tuple)):
        for entry in raw_value:
            entry_str = str(entry).strip()
            if not entry_str:
                continue
            if entry_str.lower().endswith(_CUSTOM_MODEL_EXTS):
                raw_items.append(entry_str)
            else:
                raw_items.extend(_CHAIN_SPLIT_RE.split(entry_str))
    else:
        raise ValueError(f"extractor.enhance must be a list or comma-separated string (got {raw_value!r})")

    ordered: List[str] = []
    for part in raw_items:
        part = part.strip()
        if not part:
            continue
        ordered.append(normalize_model_token(part))
    return ordered


def compute_file_sha256(file_path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 checksum of a model file."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(262_144), b""):
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def resolve_model_path(
    model_token: str,
    models_dir_setting: Optional[str] = None,
) -> Optional[Path]:
    """Locate the local weight file for a canonical model key or explicit file path."""
    if model_token in ENHANCEMENT_MODEL_CATALOG:
        specs = load_manifest_specs()
        spec = specs[model_token]
        for directory in get_models_search_dirs(models_dir_setting):
            candidate = directory / spec.filename
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate.resolve()
        return None

    direct = Path(model_token).expanduser()
    if direct.is_file():
        return direct.resolve()
    for directory in get_models_search_dirs(models_dir_setting):
        cand = directory / model_token
        if cand.is_file():
            return cand.resolve()
    return None


def download_enhancement_model(
    model_key: str,
    target_dir: Optional[Path] = None,
    logger: Optional[FrameSieveLogger] = None,
    show_progress: bool = True,
    color_enabled: bool = True,
    item_index: Optional[int] = None,
    total_items: Optional[int] = None,
) -> Path:
    """Download a curated OpenModelDB model and verify its official SHA-256 hash."""
    canonical = normalize_model_token(model_key)
    specs = load_manifest_specs()
    if canonical not in specs:
        raise ValueError(f"Cannot download non-catalog model '{model_key}'.")

    spec = specs[canonical]
    dest_dir = (target_dir or get_bundled_models_dir()).expanduser()
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        dest_dir = Path.home() / ".fbf" / "models"
        dest_dir.mkdir(parents=True, exist_ok=True)

    dest_path = dest_dir / spec.filename
    if dest_path.is_file() and dest_path.stat().st_size == spec.size_bytes:
        if not spec.sha256 or compute_file_sha256(dest_path) == spec.sha256:
            return dest_path.resolve()

    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    bar = DownloadProgressBar(
        label=f"{spec.key}: {spec.filename}",
        item_index=item_index,
        total_items=total_items,
        enabled=show_progress,
        color_enabled=color_enabled,
        refresh_hz=10.0,
    )
    if logger is not None:
        logger.stream_handler.set_progress_hooks(bar.clear_line, bar.redraw_line)

    req = urllib.request.Request(
        spec.download_url,
        headers={"User-Agent": "FrameByFrame/1.0 (OpenModelDB Client)"},
    )
    success = False
    bar.start()
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            header_len = resp.headers.get("Content-Length")
            total_bytes = int(header_len) if (header_len and header_len.isdigit()) else spec.size_bytes
            downloaded = 0
            hasher = hashlib.sha256()
            with tmp_path.open("wb") as fh:
                while True:
                    chunk = resp.read(262_144)
                    if not chunk:
                        break
                    fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    bar.update(downloaded_bytes=downloaded, total_bytes=total_bytes)

        actual_sha = hasher.hexdigest().lower()
        if spec.sha256 and actual_sha != spec.sha256:
            tmp_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"SHA-256 verification failed for '{spec.openmodeldb_id}': "
                f"expected {spec.sha256[:16]}..., got {actual_sha[:16]}..."
            )
        os.replace(tmp_path, dest_path)
        success = True
    finally:
        bar.finish(final_label=f"{spec.key}: {spec.filename}", success=success)
        if logger is not None:
            logger.stream_handler.set_progress_hooks(None, None)
        if not success:
            tmp_path.unlink(missing_ok=True)

    return dest_path.resolve()


def list_models_status(models_dir_setting: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return status metadata for all 9 curated OpenModelDB models."""
    specs = load_manifest_specs()
    rows: List[Dict[str, Any]] = []
    for key, spec in specs.items():
        found = resolve_model_path(key, models_dir_setting=models_dir_setting)
        rows.append(
            {
                "key": spec.key,
                "aliases": list(spec.aliases),
                "label": spec.label,
                "openmodeldb_id": spec.openmodeldb_id,
                "openmodeldb_url": spec.openmodeldb_url,
                "architecture": spec.architecture,
                "scale": spec.scale,
                "license": spec.license or "Unspecified",
                "filename": spec.filename,
                "size_mb": round(spec.size_bytes / (1024 * 1024), 2),
                "installed": found is not None,
                "path": str(found) if found else None,
            }
        )
    return rows


def check_enhancement_runtime() -> Dict[str, Any]:
    """Inspect whether the optional AI enhancement runtime extras are installed."""
    info: Dict[str, Any] = {
        "torch": False,
        "torch_version": None,
        "cuda_available": False,
        "mps_available": False,
        "spandrel": False,
        "spandrel_version": None,
        "safetensors": False,
        "numpy": False,
        "pillow": False,
        "ready": False,
    }
    try:
        import torch  # type: ignore

        info["torch"] = True
        info["torch_version"] = getattr(torch, "__version__", "installed")
        info["cuda_available"] = bool(torch.cuda.is_available())
        mps = getattr(getattr(torch, "backends", None), "mps", None)
        info["mps_available"] = bool(mps and mps.is_available())
    except ImportError:
        pass
    try:
        import spandrel  # type: ignore

        info["spandrel"] = True
        info["spandrel_version"] = getattr(spandrel, "__version__", "installed")
    except ImportError:
        pass
    try:
        import safetensors  # type: ignore  # noqa: F401

        info["safetensors"] = True
    except ImportError:
        pass
    try:
        import numpy  # type: ignore  # noqa: F401

        info["numpy"] = True
    except ImportError:
        pass
    try:
        import PIL  # type: ignore  # noqa: F401

        info["pillow"] = True
    except ImportError:
        pass

    info["ready"] = bool(info["torch"] and info["spandrel"] and info["numpy"] and info["pillow"])
    return info


def _require_enhancement_runtime() -> Tuple[Any, Any, Any, Any]:
    """Import optional AI enhancement dependencies or raise a clear installation error."""
    missing: List[str] = []
    torch_mod = spandrel_mod = np_mod = pil_image_mod = None
    try:
        import torch as torch_mod  # type: ignore
    except ImportError:
        missing.append("torch")
    try:
        import spandrel as spandrel_mod  # type: ignore
    except ImportError:
        missing.append("spandrel")
    try:
        import numpy as np_mod  # type: ignore
    except ImportError:
        missing.append("numpy")
    try:
        from PIL import Image as pil_image_mod  # type: ignore
    except ImportError:
        missing.append("Pillow")

    if missing:
        raise RuntimeError(
            f"Optional AI enhancement extras are missing ({', '.join(missing)}). "
            "Install them via `pip install -e \".[enhance]\"` or `pip install -r requirements-enhance.txt` "
            "(Windows PowerShell: `.\\scripts\\install.ps1 -WithEnhance`)."
        )

    # Register extra spandrel architectures when installed (best effort)
    try:
        import spandrel_extra_arches  # type: ignore

        spandrel_extra_arches.install()
    except Exception:
        pass

    return torch_mod, spandrel_mod, np_mod, pil_image_mod


def _select_torch_device(
    torch_mod: Any,
    cpu_setting: Any,
    workers: int,
    logger: FrameSieveLogger,
) -> Any:
    """Resolve PyTorch compute device from `-C` / `extractor.cpu`."""
    want_gpu = False
    gpu_index = 0
    if isinstance(cpu_setting, str):
        want_gpu = cpu_setting.strip().lower() == "gpu"
    elif isinstance(cpu_setting, int) and cpu_setting > 0:
        want_gpu = True
        gpu_index = max(0, cpu_setting - 1)

    if want_gpu:
        if torch_mod.cuda.is_available():
            count = torch_mod.cuda.device_count()
            idx = gpu_index if gpu_index < count else 0
            return torch_mod.device(f"cuda:{idx}")
        mps = getattr(getattr(torch_mod, "backends", None), "mps", None)
        if mps and mps.is_available():
            return torch_mod.device("mps")
        logger.warning(
            "GPU enhancement requested (-C %s), but no CUDA/MPS accelerator was detected; falling back to CPU.",
            cpu_setting,
            flag="ENHANCE-CPU-FALLBACK",
        )

    try:
        torch_mod.set_num_threads(max(1, int(workers)))
    except Exception:
        pass
    return torch_mod.device("cpu")


def _run_model_tiled(
    descriptor: Any,
    tensor: Any,
    torch_mod: Any,
    tile_size: int,
    tile_pad: int,
) -> Any:
    """Run a spandrel ImageModelDescriptor on an NCHW float tensor using overlap-blended tiling."""
    _, _, height, width = tensor.shape
    scale = int(getattr(descriptor, "scale", 1) or 1)
    model = descriptor.model

    if tile_size <= 0 or (height <= tile_size and width <= tile_size):
        with torch_mod.inference_mode():
            return model(tensor).clamp_(0.0, 1.0)

    out_channels = int(getattr(descriptor, "output_channels", 3) or 3)
    output = tensor.new_zeros((1, out_channels, height * scale, width * scale))

    tiles_x = math.ceil(width / tile_size)
    tiles_y = math.ceil(height / tile_size)

    with torch_mod.inference_mode():
        for ty in range(tiles_y):
            for tx in range(tiles_x):
                ofs_x = tx * tile_size
                ofs_y = ty * tile_size

                in_start_x = ofs_x
                in_end_x = min(ofs_x + tile_size, width)
                in_start_y = ofs_y
                in_end_y = min(ofs_y + tile_size, height)

                pad_start_x = max(in_start_x - tile_pad, 0)
                pad_end_x = min(in_end_x + tile_pad, width)
                pad_start_y = max(in_start_y - tile_pad, 0)
                pad_end_y = min(in_end_y + tile_pad, height)

                tile_in = tensor[:, :, pad_start_y:pad_end_y, pad_start_x:pad_end_x]
                tile_out = model(tile_in).clamp_(0.0, 1.0)

                out_start_x = in_start_x * scale
                out_end_x = in_end_x * scale
                out_start_y = in_start_y * scale
                out_end_y = in_end_y * scale

                crop_start_x = (in_start_x - pad_start_x) * scale
                crop_end_x = (in_end_x - pad_start_x) * scale
                crop_start_y = (in_start_y - pad_start_y) * scale
                crop_end_y = (in_end_y - pad_start_y) * scale

                output[:, :, out_start_y:out_end_y, out_start_x:out_end_x] = tile_out[
                    :, :, crop_start_y:crop_end_y, crop_start_x:crop_end_x
                ]

    return output


class ModelEnhancementPipeline:
    """Executes an ordered sequence of OpenModelDB models over extracted JPEG frames."""

    def __init__(
        self,
        model_tokens: Sequence[str],
        config: Dict[str, Any],
        logger: FrameSieveLogger,
        model_runner: Optional[Callable[[str, Path, Any], Any]] = None,
    ) -> None:
        self.model_tokens: List[str] = parse_model_chain(list(model_tokens))
        self.config = config
        self.logger = logger
        self._custom_runner = model_runner
        self._loaded_steps: List[Tuple[str, Path, Any]] = []
        self._torch: Any = None
        self._np: Any = None
        self._pil_image: Any = None
        self._device: Any = None
        self._use_half: bool = False

    def prepare(self) -> List[Tuple[str, Path]]:
        """Resolve (auto-downloading if missing) and load all selected models in exact user order."""
        if not self.model_tokens:
            return []

        ext_cfg = self.config.get("extractor", {})
        out_cfg = self.config.get("output", {})
        models_dir_setting = ext_cfg.get("models-directory", "models")
        progress_enabled = bool(out_cfg.get("progress", True))
        color_enabled = bool(out_cfg.get("color", True))

        resolved_pairs: List[Tuple[str, Path]] = []
        for idx, token in enumerate(self.model_tokens, start=1):
            path = resolve_model_path(token, models_dir_setting=models_dir_setting)
            if path is None:
                if token in ENHANCEMENT_MODEL_CATALOG:
                    self.logger.info(
                        "Model '%s' not found locally; downloading verified OpenModelDB weights...",
                        token,
                    )
                    target_dir = (
                        Path(str(models_dir_setting)).expanduser()
                        if models_dir_setting and str(models_dir_setting).strip() not in ("", "models", "default", "auto")
                        else get_bundled_models_dir()
                    )
                    path = download_enhancement_model(
                        token,
                        target_dir=target_dir,
                        logger=self.logger,
                        show_progress=progress_enabled,
                        color_enabled=color_enabled,
                        item_index=idx,
                        total_items=len(self.model_tokens),
                    )
                else:
                    raise FileNotFoundError(f"Custom enhancement model file not found: '{token}'")
            resolved_pairs.append((token, path))

        if self._custom_runner is not None:
            self._loaded_steps = [(tok, p, None) for tok, p in resolved_pairs]
            return resolved_pairs

        torch_mod, spandrel_mod, np_mod, pil_image_mod = _require_enhancement_runtime()
        self._torch = torch_mod
        self._np = np_mod
        self._pil_image = pil_image_mod
        workers = int(self.config.get("batch", {}).get("workers", 4))
        self._device = _select_torch_device(torch_mod, ext_cfg.get("cpu", 0), workers, self.logger)
        self._use_half = self._device.type == "cuda"

        loader = spandrel_mod.ModelLoader(device=self._device)
        loaded_cache: Dict[Path, Any] = {}
        self._loaded_steps = []

        for token, path in resolved_pairs:
            if path not in loaded_cache:
                descriptor = loader.load_from_file(str(path))
                if not hasattr(descriptor, "model"):
                    raise RuntimeError(f"Unsupported model file '{path.name}' loaded by spandrel.")
                descriptor.model.eval()
                descriptor.model.to(self._device)
                if self._use_half and getattr(descriptor, "supports_half", False):
                    descriptor.model.half()
                loaded_cache[path] = descriptor
                self.logger.debug(
                    "Loaded OpenModelDB model '%s' (%s, arch=%s, scale=%dx, device=%s)",
                    token,
                    path.name,
                    getattr(descriptor, "architecture", "unknown"),
                    int(getattr(descriptor, "scale", 1) or 1),
                    self._device,
                )
            self._loaded_steps.append((token, path, loaded_cache[path]))

        return resolved_pairs

    def enhance_image_file(self, image_path: Path) -> List[str]:
        """Run all loaded models sequentially in user order on a single frame file and overwrite it."""
        if not self._loaded_steps:
            self.prepare()

        executed_order: List[str] = []

        if self._custom_runner is not None:
            state: Any = image_path
            for token, model_path, _ in self._loaded_steps:
                state = self._custom_runner(token, model_path, state)
                executed_order.append(token)
            return executed_order

        ext_cfg = self.config.get("extractor", {})
        quality = int(ext_cfg.get("jpeg-quality", 90))
        chroma_idx = int(ext_cfg.get("chroma", 2))
        pillow_subsampling = {2: 0, 1: 1, 0: 2}.get(chroma_idx, 0)
        tile_size = int(ext_cfg.get("enhance-tile-size", 512))
        tile_pad = int(ext_cfg.get("enhance-tile-pad", 16))

        with self._pil_image.open(image_path) as img:
            rgb_img = img.convert("RGB")
            arr = self._np.asarray(rgb_img, dtype=self._np.float32) / 255.0

        # HWC -> NCHW tensor on target device
        tensor = (
            self._torch.from_numpy(arr)
            .permute(2, 0, 1)
            .unsqueeze(0)
            .to(self._device)
        )

        for token, _model_path, descriptor in self._loaded_steps:
            want_half = self._use_half and getattr(descriptor, "supports_half", False)
            step_tensor = tensor.half() if want_half else tensor.float()
            in_ch = int(getattr(descriptor, "input_channels", 3) or 3)
            if in_ch == 1 and step_tensor.shape[1] == 3:
                # Luma conversion for single-channel models
                step_tensor = (
                    0.299 * step_tensor[:, 0:1]
                    + 0.587 * step_tensor[:, 1:2]
                    + 0.114 * step_tensor[:, 2:3]
                )
            out_tensor = _run_model_tiled(
                descriptor=descriptor,
                tensor=step_tensor,
                torch_mod=self._torch,
                tile_size=tile_size,
                tile_pad=tile_pad,
            )
            if out_tensor.shape[1] == 1:
                out_tensor = out_tensor.repeat(1, 3, 1, 1)
            tensor = out_tensor.float()
            executed_order.append(token)

        out_arr = (
            tensor.squeeze(0)
            .permute(1, 2, 0)
            .clamp(0.0, 1.0)
            .mul(255.0)
            .round()
            .byte()
            .cpu()
            .numpy()
        )
        out_img = self._pil_image.fromarray(out_arr, mode="RGB")
        tmp_out = image_path.with_suffix(image_path.suffix + ".enh.tmp")
        out_img.save(
            tmp_out,
            format="JPEG",
            quality=quality,
            subsampling=pillow_subsampling,
            optimize=True,
        )
        os.replace(tmp_out, image_path)
        return executed_order

    def enhance_frames(
        self,
        frame_files: Sequence[Path],
        video_label: str = "frames",
        on_frame_done: Optional[Callable[[int], None]] = None,
    ) -> int:
        """Apply the ordered model chain to every extracted JPEG frame in `frame_files`."""
        if not frame_files or not self.model_tokens:
            return 0
        if not self._loaded_steps:
            self.prepare()

        chain_label = " -> ".join(self.model_tokens)
        self.logger.info(
            "Enhancing %d frame(s) for '%s' using ordered OpenModelDB chain: %s",
            len(frame_files),
            video_label,
            chain_label,
        )

        ext_cfg = self.config.get("extractor", {})
        prog_cfg = ext_cfg.get("progress", {})
        out_cfg = self.config.get("output", {})
        progress_enabled = bool(out_cfg.get("progress", True)) and on_frame_done is None
        color_enabled = bool(out_cfg.get("color", True))

        bar = InPlaceProgressBar(
            total_files=1,
            batch_single_bar=False,
            bar_width=int(prog_cfg.get("bar-width", 32)),
            ascii_only=bool(prog_cfg.get("ascii", False)),
            enabled=progress_enabled,
            color_enabled=color_enabled,
            erase_bar_on_finish=True,
        )
        if progress_enabled:
            self.logger.stream_handler.set_progress_hooks(bar.clear_line, bar.redraw_line)
            bar.start_file(1, f"[AI {chain_label}] {video_label}", len(frame_files))

        processed = 0
        try:
            for idx, frame_path in enumerate(frame_files, start=1):
                self.enhance_image_file(frame_path)
                processed = idx
                if on_frame_done is not None:
                    on_frame_done(idx)
                elif progress_enabled:
                    bar.update(idx)
            if progress_enabled:
                bar.finish_file(processed, success=True)
        except Exception:
            if progress_enabled:
                bar.finish_file(processed, success=False)
            raise
        finally:
            if progress_enabled:
                bar.finish_batch()
                self.logger.stream_handler.set_progress_hooks(None, None)

        return processed


def format_models_table(models_dir_setting: Optional[str] = None) -> str:
    """Return a clean human-readable CLI summary table of all 9 curated OpenModelDB models."""
    rows = list_models_status(models_dir_setting=models_dir_setting)
    lines = [
        "Frame by Frame (fbf) — Curated OpenModelDB Enhancement Models (https://openmodeldb.info/)",
        "Run in exact order with: fbf -m <m1,m2,...> <video>  OR  fbf --enhance <m1> --enhance <m2> <video>",
        "",
        f"  {'KEY':<14} {'SCALE':<6} {'ARCH':<10} {'SIZE':>8}  {'STATUS':<10} {'OPENMODELDB MODEL (ALIASES)'}",
        "  " + "-" * 92,
    ]
    for r in rows:
        status = "INSTALLED" if r["installed"] else "missing"
        aliases = ", ".join(r["aliases"][:4])
        lines.append(
            f"  {r['key']:<14} {str(r['scale']) + 'x':<6} {r['architecture']:<10} "
            f"{r['size_mb']:>6.2f}MB  {status:<10} {r['openmodeldb_id']} ({aliases})"
        )
    lines.append("")
    lines.append("Optional runtime extras: pip install -e \".[enhance]\"  (or pip install -r requirements-enhance.txt)")
    return "\n".join(lines)
