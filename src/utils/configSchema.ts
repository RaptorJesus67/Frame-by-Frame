export type ProgressMode = 'per-file' | 'batch';
export type BackendType = 'auto' | 'ffmpeg' | 'opencv';
export type ChromaIndex = 0 | 1 | 2;
export type ChromaSubsampling = '4:4:4' | '4:2:2' | '4:2:0';
export type CpuTarget = number | 'cpu' | 'gpu';
export type LogLevel = 'debug' | 'info' | 'warning' | 'error';
export type SortMode = 'name' | 'mtime' | 'size' | 'none';
export type WindowsShell = 'wt' | 'powershell' | 'cmd';
export type EnhancementModelKey =
  | 'denoise'
  | 'deblur'
  | 'decompression'
  | 'upscale'
  | 'dehalo'
  | 'dedither'
  | 'dehalftone'
  | 'colorize'
  | 'antialias';

export interface EnhancementModelOption {
  key: EnhancementModelKey;
  label: string;
  scale: 1 | 2;
  openModelDbId: string;
  architecture: string;
}

export const ENHANCEMENT_MODEL_OPTIONS: readonly EnhancementModelOption[] = [
  { key: 'denoise', label: 'Denoise (1x)', scale: 1, openModelDbId: '1x-DeNoise-realplksr-otf', architecture: 'realplksr' },
  { key: 'deblur', label: 'DeBlur (1x)', scale: 1, openModelDbId: '1x-HurrDeblur-SuperUltraCompact', architecture: 'compact' },
  { key: 'decompression', label: 'Remove Compression (1x)', scale: 1, openModelDbId: '1x-DeH264-realplksr', architecture: 'realplksr' },
  { key: 'upscale', label: 'x2 Upscale (2x)', scale: 2, openModelDbId: '2x-LiveActionV1-SPAN', architecture: 'span' },
  { key: 'dehalo', label: 'DeHalo (1x)', scale: 1, openModelDbId: '1x-Epsilon-one-compact', architecture: 'compact' },
  { key: 'dedither', label: 'DeDither (1x)', scale: 1, openModelDbId: '1x-DitherDeleterV3-Smooth', architecture: 'esrgan' },
  { key: 'dehalftone', label: 'DeHalftone (1x)', scale: 1, openModelDbId: '1x-wtp-descreentone-compact', architecture: 'compact' },
  { key: 'colorize', label: 'Colorize (1x)', scale: 1, openModelDbId: '1x-SpongeColor-Lite', architecture: 'esrgan' },
  { key: 'antialias', label: 'Anti-Aliasing (1x)', scale: 1, openModelDbId: '1x-SuperScale', architecture: 'span' },
] as const;

export interface ChromaProfile {
  index: ChromaIndex;
  ratio: ChromaSubsampling;
  label: string;
}

export const CHROMA_PROFILES: Record<ChromaIndex, ChromaProfile> = {
  2: {
    index: 2,
    ratio: '4:4:4',
    label: '2 — 4:4:4 (Highest Color Fidelity)',
  },
  1: {
    index: 1,
    ratio: '4:2:2',
    label: '1 — 4:2:2 (Studio Broadcast)',
  },
  0: {
    index: 0,
    ratio: '4:2:0',
    label: '0 — 4:2:0 (Compact Standard)',
  },
};

export function chromaIndexToRatio(idx: ChromaIndex): ChromaSubsampling {
  return CHROMA_PROFILES[idx]?.ratio ?? '4:4:4';
}

export function getMaxAvailableThreads(): number {
  if (typeof navigator !== 'undefined' && typeof navigator.hardwareConcurrency === 'number') {
    return Math.max(1, navigator.hardwareConcurrency);
  }
  return 8;
}

export function getRecommendedMaxWorkers(totalThreads = getMaxAvailableThreads()): number {
  return Math.max(4, Math.floor(totalThreads) - 4);
}

export function stripCommentKeys<T>(value: T): T {
  if (Array.isArray(value)) {
    return value.map((item) => stripCommentKeys(item)) as T;
  }
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (k.startsWith('#')) continue;
      out[k] = stripCommentKeys(v);
    }
    return out as T;
  }
  return value;
}

export function formatConfigJson(
  cfg: FrameSieveConfig,
  maxWorkers = getRecommendedMaxWorkers(),
): string {
  const safeMax = Math.max(4, Math.floor(maxWorkers));
  const clean = stripCommentKeys(cfg);
  const lines = JSON.stringify(clean, null, 2).split('\n');
  const out: string[] = [];
  let inBatch = false;
  let inserted = false;

  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith('"batch":')) {
      inBatch = true;
    } else if (inBatch && trimmed.startsWith('}')) {
      inBatch = false;
    }

    if (inBatch && !inserted && trimmed.startsWith('"workers":')) {
      const indent = line.slice(0, line.length - line.trimStart().length);
      out.push(
        `${indent}"#max-workers": "${safeMax} max CPU threads available for your PC (Your CPU's total threads - 4) [4 minimum]",`,
      );
      out.push(
        `${indent}"#max-workers": "DO NOT GO ABOVE THIS UNLESS YOU KNOW WHAT YOU'RE DOING",`,
      );
      inserted = true;
    }
    out.push(line);
  }

  return out.join('\n') + '\n';
}

export interface FrameSieveConfig {
  extractor: {
    'base-directory': string;
    directory: string[];
    filename: string;
    extension: 'jpg' | 'jpeg';
    fps: number | 'native';
    'frame-interval': number | null;
    'jpeg-quality': number;
    chroma: ChromaIndex;
    'chroma-subsampling': ChromaSubsampling;
    cpu: CpuTarget;
    scale: string | null;
    'start-time': string | null;
    'end-time': string | null;
    backend: BackendType;
    'skip-existing': boolean;
    overwrite: boolean;
    recursive: boolean;
    'get-metadata': boolean;
    exif: string | null;
    enhance: string[];
    'models-directory': string;
    'enhance-tile-size': number;
    'enhance-tile-pad': number;
    extensions: string[];
    progress: {
      mode: ProgressMode;
      'batch-single-bar': boolean;
      'bar-width': number;
      ascii: boolean;
    };
  };
  output: {
    mode: 'auto' | 'tty' | 'plain';
    progress: boolean;
    color: boolean;
    log: {
      level: LogLevel;
      format: string;
      file: string | null;
      'warnings-as-flags': boolean;
    };
  };
  batch: {
    'continue-on-error': boolean;
    workers: number;
    sort: SortMode;
    summary: boolean;
  };
  windows: {
    'context-menu-label': string;
    shell: WindowsShell;
    'keep-open': boolean;
    'debounce-ms': number;
  };
}

export const DEFAULT_CONFIG: FrameSieveConfig = {
  extractor: {
    'base-directory': 'active',
    directory: ['{stem}'],
    filename: '{filename}-frame-{index:04d}.{extension}',
    extension: 'jpg',
    fps: 5,
    'frame-interval': null,
    'jpeg-quality': 90,
    chroma: 2,
    'chroma-subsampling': '4:4:4',
    cpu: 0,
    scale: null,
    'start-time': null,
    'end-time': null,
    backend: 'auto',
    'skip-existing': false,
    overwrite: true,
    recursive: true,
    'get-metadata': false,
    exif: null,
    enhance: [],
    'models-directory': 'models',
    'enhance-tile-size': 512,
    'enhance-tile-pad': 16,
    extensions: ['mp4', 'mkv', 'mov', 'avi', 'webm', 'm4v', 'wmv', 'flv', 'ts'],
    progress: {
      mode: 'batch',
      'batch-single-bar': true,
      'bar-width': 32,
      ascii: false,
    },
  },
  output: {
    mode: 'auto',
    progress: true,
    color: true,
    log: {
      level: 'info',
      format: '[{asctime}] [{levelname}] {message}',
      file: null,
      'warnings-as-flags': true,
    },
  },
  batch: {
    'continue-on-error': true,
    workers: 4,
    sort: 'name',
    summary: true,
  },
  windows: {
    'context-menu-label': 'Process with Frame by Frame',
    shell: 'wt',
    'keep-open': true,
    'debounce-ms': 350,
  },
};

export interface ValidationIssue {
  path: string;
  message: string;
}

export function validateConfig(
  cfg: FrameSieveConfig,
  maxThreads = getMaxAvailableThreads(),
): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const q = cfg.extractor['jpeg-quality'];
  if (!Number.isFinite(q) || q < 1 || q > 100) {
    issues.push({
      path: 'extractor.jpeg-quality',
      message: 'JPEG quality (-q) must be an integer between 1 and 100.',
    });
  }

  const fps = cfg.extractor.fps;
  if (fps !== 'native' && (!Number.isFinite(fps) || fps <= 0)) {
    issues.push({
      path: 'extractor.fps',
      message: 'FPS (-f) must be a positive number or "native".',
    });
  }

  const chroma = cfg.extractor.chroma;
  if (chroma !== 0 && chroma !== 1 && chroma !== 2) {
    issues.push({
      path: 'extractor.chroma',
      message: 'Chroma (-k) must be 0 (4:2:0 Compact), 1 (4:2:2 Studio), or 2 (4:4:4 Highest).',
    });
  }

  const cpu = cfg.extractor.cpu;
  const validCpu =
    cpu === 'cpu' ||
    cpu === 'gpu' ||
    (typeof cpu === 'number' && Number.isInteger(cpu) && cpu >= 0);
  if (!validCpu) {
    issues.push({
      path: 'extractor.cpu',
      message: 'CPU/GPU (-C) must be 0, a positive integer, "cpu", or "gpu".',
    });
  }

  const interval = cfg.extractor['frame-interval'];
  if (interval !== null && (!Number.isInteger(interval) || interval < 1)) {
    issues.push({
      path: 'extractor.frame-interval',
      message: 'Frame interval must be null or an integer >= 1.',
    });
  }

  if (!cfg.extractor.filename || !cfg.extractor.filename.includes('{index')) {
    issues.push({
      path: 'extractor.filename',
      message: 'Filename template (-n) must include an {index} placeholder to avoid overwriting frames.',
    });
  }

  if (
    !Number.isInteger(cfg.batch.workers) ||
    cfg.batch.workers < 1 ||
    cfg.batch.workers > maxThreads
  ) {
    issues.push({
      path: 'batch.workers',
      message: `Threads (-t / batch.workers) must be an integer between 1 and ${maxThreads} available CPU threads.`,
    });
  }

  if (!Number.isInteger(cfg.windows['debounce-ms']) || cfg.windows['debounce-ms'] < 50) {
    issues.push({
      path: 'windows.debounce-ms',
      message: 'Windows multi-select debounce must be >= 50 ms.',
    });
  }

  return issues;
}

export function splitStemAndExt(filename: string): { stem: string; ext: string } {
  const lastDot = filename.lastIndexOf('.');
  if (lastDot <= 0) {
    return { stem: filename, ext: '' };
  }
  return {
    stem: filename.slice(0, lastDot),
    ext: filename.slice(lastDot + 1),
  };
}

export function formatFrameFilename(
  videoFilename: string,
  frameIndex: number,
  cfg: FrameSieveConfig,
): string {
  const { stem } = splitStemAndExt(videoFilename);
  const ext = cfg.extractor.extension || 'jpg';
  return cfg.extractor.filename
    .replace(/\{filename\}/g, stem)
    .replace(/\{stem\}/g, stem)
    .replace(/\{extension\}/g, ext)
    .replace(/\{index(?::0?(\d+)d)?\}/g, (_match, widthStr) => {
      const width = widthStr ? Number.parseInt(widthStr, 10) : 4;
      return String(frameIndex).padStart(width, '0');
    });
}

export function resolveOutputFolderDisplay(
  videoFilename: string,
  activeDir: string,
  cfg: FrameSieveConfig,
): string {
  const { stem, ext } = splitStemAndExt(videoFilename);
  const baseRaw = cfg.extractor['base-directory'].trim();
  const useWindowsSep = activeDir.includes('\\');
  const sep = useWindowsSep ? '\\' : '/';
  const cleanActive = activeDir.replace(/[\\/]+$/, '');
  const base =
    baseRaw === '' || baseRaw.toLowerCase() === 'active'
      ? cleanActive
      : baseRaw.replace(/[\\/]+$/, '');

  const parentName = cleanActive.split(/[\\/]/).filter(Boolean).pop() || 'videos';
  const segments = (cfg.extractor.directory || ['{stem}'])
    .map((seg) =>
      seg
        .replace(/\{filename\}/g, stem)
        .replace(/\{stem\}/g, stem)
        .replace(/\{name\}/g, videoFilename)
        .replace(/\{parent\}/g, parentName)
        .replace(/\{ext\}/g, ext)
        .replace(/[<>:"/\\|?*]/g, '_')
        .trim(),
    )
    .filter(Boolean);

  return [base, ...segments].filter(Boolean).join(sep);
}
