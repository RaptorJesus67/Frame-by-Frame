import { DEFAULT_CONFIG, FrameSieveConfig } from './configSchema';

export type ShellKind = 'cmd' | 'powershell' | 'bash';
export type OverrideStyle = 'dash-o' | 'double-dash' | 'single-letter';
export type VerboseLevel = 0 | 1 | 2 | 3;
export type CliCommandAlias = 'fbf' | 'framebyframe' | 'frame-by-frame' | 'frame-bf';

export const CLI_PRIMARY_COMMAND: CliCommandAlias = 'fbf';
export const CLI_HIDDEN_ALIASES: readonly CliCommandAlias[] = [
  'framebyframe',
  'frame-by-frame',
  'frame-bf',
] as const;

export interface CliCommandOptions {
  shell: ShellKind;
  overrideStyle: OverrideStyle;
  inputTargets: string[];
  configFilePath: string;
  verboseLevel: VerboseLevel;
  includeAllOverrides?: boolean;
  commandName?: CliCommandAlias;
}

function quoteArg(value: string, shell: ShellKind): string {
  if (!/[\s"'&|<>^$(){}]/.test(value)) {
    return value;
  }
  if (shell === 'bash') {
    return `'${value.replace(/'/g, `'\\''`)}'`;
  }
  return `"${value.replace(/"/g, '\\"')}"`;
}

export function buildOpenConfigCommand(
  shell: ShellKind,
  shortFlag = false,
  configFilePath = '',
  commandName: CliCommandAlias = CLI_PRIMARY_COMMAND,
): string {
  const tokens: string[] = [commandName, shortFlag ? '-c' : '--config'];
  const trimmed = configFilePath.trim();
  if (trimmed && trimmed !== 'config.json') {
    tokens.push(quoteArg(trimmed, shell));
  }
  return tokens.join(' ');
}

interface OverrideItem {
  dotted: string;
  longFlag: string;
  singleFlag?: string;
  value: string;
  isBool?: boolean;
  optionalDefault?: string;
}

export function buildCliCommand(
  config: FrameSieveConfig,
  opts: CliCommandOptions,
): string {
  const tokens: string[] = [opts.commandName ?? CLI_PRIMARY_COMMAND];

  const trimmedCfg = opts.configFilePath.trim();
  if (trimmedCfg) {
    const cfgFlag = opts.overrideStyle === 'double-dash' ? '--config' : '-c';
    tokens.push(cfgFlag, quoteArg(trimmedCfg, opts.shell));
  }

  const overrides: OverrideItem[] = [];

  const pushIfChanged = (
    dotted: string,
    longFlag: string,
    current: unknown,
    def: unknown,
    options?: {
      singleFlag?: string;
      isBool?: boolean;
      optionalDefault?: string;
      arraySeparator?: string;
    },
  ) => {
    const changed = opts.includeAllOverrides || JSON.stringify(current) !== JSON.stringify(def);
    if (!changed) return;
    const sep = options?.arraySeparator ?? '/';
    const strVal = Array.isArray(current) ? current.join(sep) : String(current);
    overrides.push({
      dotted,
      longFlag,
      singleFlag: options?.singleFlag,
      value: strVal,
      isBool: options?.isBool,
      optionalDefault: options?.optionalDefault,
    });
  };

  pushIfChanged('extractor.cpu', 'cpu', config.extractor.cpu, DEFAULT_CONFIG.extractor.cpu, {
    singleFlag: '-C',
  });
  pushIfChanged('extractor.fps', 'fps', config.extractor.fps, DEFAULT_CONFIG.extractor.fps, {
    singleFlag: '-f',
  });
  if (config.extractor['frame-interval'] !== null) {
    pushIfChanged(
      'extractor.frame-interval',
      'frame-interval',
      config.extractor['frame-interval'],
      DEFAULT_CONFIG.extractor['frame-interval'],
    );
  }
  pushIfChanged(
    'extractor.jpeg-quality',
    'jpeg-quality',
    config.extractor['jpeg-quality'],
    DEFAULT_CONFIG.extractor['jpeg-quality'],
    { singleFlag: '-q' },
  );
  pushIfChanged(
    'extractor.chroma',
    'chroma',
    config.extractor.chroma,
    DEFAULT_CONFIG.extractor.chroma,
    { singleFlag: '-k' },
  );
  pushIfChanged(
    'extractor.base-directory',
    'base-directory',
    config.extractor['base-directory'],
    DEFAULT_CONFIG.extractor['base-directory'],
  );
  pushIfChanged(
    'extractor.directory',
    'directory',
    config.extractor.directory,
    DEFAULT_CONFIG.extractor.directory,
  );
  pushIfChanged(
    'extractor.filename',
    'filename',
    config.extractor.filename,
    DEFAULT_CONFIG.extractor.filename,
    { singleFlag: '-n' },
  );
  pushIfChanged(
    'extractor.get-metadata',
    'get-metadata',
    config.extractor['get-metadata'],
    DEFAULT_CONFIG.extractor['get-metadata'],
    { singleFlag: '-K', isBool: true },
  );
  if (config.extractor.exif) {
    pushIfChanged(
      'extractor.exif',
      'exif',
      config.extractor.exif,
      DEFAULT_CONFIG.extractor.exif,
      { singleFlag: '-E' },
    );
  }
  if (config.extractor.enhance && config.extractor.enhance.length > 0) {
    pushIfChanged(
      'extractor.enhance',
      'enhance',
      config.extractor.enhance,
      DEFAULT_CONFIG.extractor.enhance,
      { singleFlag: '-m', arraySeparator: ',' },
    );
  }
  if (config.extractor.scale) {
    pushIfChanged('extractor.scale', 'scale', config.extractor.scale, DEFAULT_CONFIG.extractor.scale);
  }
  if (config.extractor['start-time']) {
    pushIfChanged(
      'extractor.start-time',
      'start-time',
      config.extractor['start-time'],
      DEFAULT_CONFIG.extractor['start-time'],
    );
  }
  if (config.extractor['end-time']) {
    pushIfChanged(
      'extractor.end-time',
      'end-time',
      config.extractor['end-time'],
      DEFAULT_CONFIG.extractor['end-time'],
    );
  }
  pushIfChanged(
    'extractor.backend',
    'backend',
    config.extractor.backend,
    DEFAULT_CONFIG.extractor.backend,
  );
  pushIfChanged(
    'extractor.overwrite',
    'overwrite',
    config.extractor.overwrite,
    DEFAULT_CONFIG.extractor.overwrite,
    { isBool: true },
  );
  pushIfChanged(
    'extractor.recursive',
    'recursive',
    config.extractor.recursive,
    DEFAULT_CONFIG.extractor.recursive,
    { isBool: true },
  );
  pushIfChanged(
    'extractor.progress.batch-single-bar',
    'batch-single-bar',
    config.extractor.progress['batch-single-bar'],
    DEFAULT_CONFIG.extractor.progress['batch-single-bar'],
    { isBool: true },
  );
  if (config.output.log.file) {
    pushIfChanged(
      'output.log.file',
      'output-log',
      config.output.log.file,
      DEFAULT_CONFIG.output.log.file,
      { singleFlag: '-l', optionalDefault: 'output.txt' },
    );
  }
  pushIfChanged('batch.workers', 'threads', config.batch.workers, DEFAULT_CONFIG.batch.workers, {
    singleFlag: '-t',
  });

  for (const ov of overrides) {
    if (opts.overrideStyle === 'dash-o') {
      tokens.push('-o', ov.dotted, quoteArg(ov.value, opts.shell));
    } else if (opts.overrideStyle === 'single-letter' && ov.singleFlag) {
      if (ov.isBool && ov.value === 'true') {
        tokens.push(ov.singleFlag);
      } else if (ov.isBool && ov.value === 'false') {
        tokens.push(`--no-${ov.longFlag}`);
      } else if (ov.optionalDefault && ov.value === ov.optionalDefault) {
        tokens.push(ov.singleFlag);
      } else {
        tokens.push(ov.singleFlag, quoteArg(ov.value, opts.shell));
      }
    } else if (ov.isBool && ov.value === 'true') {
      tokens.push(`--${ov.longFlag}`);
    } else if (ov.isBool && ov.value === 'false') {
      tokens.push(`--no-${ov.longFlag}`);
    } else {
      tokens.push(`--${ov.longFlag}`, quoteArg(ov.value, opts.shell));
    }
  }

  if (opts.verboseLevel === 1) {
    tokens.push(opts.overrideStyle === 'double-dash' ? '--verbose' : '-v');
  } else if (opts.verboseLevel === 2) {
    tokens.push(opts.overrideStyle === 'double-dash' ? '--debug' : '-vv');
  } else if (opts.verboseLevel === 3) {
    tokens.push(opts.overrideStyle === 'double-dash' ? '--verbose-full' : '-vvv');
  }

  const targets = opts.inputTargets.length > 0 ? opts.inputTargets : ['*.mp4'];
  for (const target of targets) {
    tokens.push(quoteArg(target, opts.shell));
  }

  return tokens.join(' ');
}

export interface ProgressLineParams {
  fileIndex: number;
  totalFiles: number;
  filename: string;
  currentFrames: number;
  totalFrames: number;
  fpsSpeed: number;
  etaSeconds: number | null;
  batchSingleBar: boolean;
  barWidth?: number;
  ascii?: boolean;
}

export function formatTerminalProgressLine(params: ProgressLineParams): string {
  const width = Math.max(10, params.barWidth ?? 28);
  const fileRatio =
    params.totalFrames > 0
      ? Math.min(1, params.currentFrames / params.totalFrames)
      : 0;
  const ratio = params.batchSingleBar
    ? Math.min(1, (Math.max(0, params.fileIndex - 1) + fileRatio) / Math.max(1, params.totalFiles))
    : fileRatio;

  const filled = Math.round(ratio * width);
  const empty = width - filled;
  const fillChar = params.ascii ? '#' : '█';
  const emptyChar = params.ascii ? '-' : '░';
  const bar = `|${fillChar.repeat(filled)}${emptyChar.repeat(empty)}|`;

  const maxName = params.batchSingleBar ? 20 : 24;
  const label =
    params.filename.length > maxName
      ? `${params.filename.slice(0, maxName - 3)}...`
      : params.filename.padEnd(maxName, ' ');

  const prefix = params.batchSingleBar
    ? `[${params.fileIndex}/${params.totalFiles}] ${label}`
    : label;

  const pct = (ratio * 100).toFixed(1).padStart(5, ' ');
  const speedStr = params.fpsSpeed.toFixed(1).padStart(5, ' ');
  const etaStr =
    params.etaSeconds === null || !Number.isFinite(params.etaSeconds)
      ? '--:--'
      : `${String(Math.floor(params.etaSeconds / 60)).padStart(2, '0')}:${String(
          Math.max(0, Math.round(params.etaSeconds % 60)),
        ).padStart(2, '0')}`;

  return `${prefix} ${bar} ${pct}% (${params.currentFrames}/${params.totalFrames} frames) ${speedStr} fps ETA ${etaStr}`;
}

export const CLI_HELP_SIMPLE_TEXT = `Frame by Frame (fbf) v1.0.2 — High-resolution JPEG video frame extractor

Usage:
  fbf [OPTIONS] <video_files_dirs_or_youtube_urls...>

Common Options (also supported via --long-option or -o extractor.<option> value):
  -c, --config [PATH]        Config file in active dir (default: config.json; opens editor if no inputs)
  -C, --cpu VAL              Compute target: 0/'cpu' or int>0/'gpu' (default: 0)
  -f, --fps N                Frames per second (default: 5)
  -q, --jpeg-quality 1-100   JPEG quality (default: 90)
  -n, --filename TPL         Output name (default: '{filename}-frame-{index:04d}.{extension}')
  -k, --chroma 0|1|2         Chroma subsampling: 2=4:4:4, 1=4:2:2, 0=4:2:0 (default: 2)
  -K, --get-metadata         Extract and print/save video metadata tags
  -E, --exif FILE            Embed EXIF metadata using a schema file with native {tags}
  -m, --enhance MODELS       Ordered OpenModelDB AI models (extra: pip install -e ".[enhance]")
                             (denoise,deblur,decompression,upscale,dehalo,dedither,dehalftone,colorize,antialias)
  -t, --threads 1..max       Worker threads (default: 4, max: host CPU threads)
  -l, --output-log [FILE]    Write log file in active dir (default: output.txt)
  -s, --skip-vid-errors      Skip videos/URLs with errors cleanly before fatal errors
  --continue                 Resume the last interrupted/failed command from its saved checkpoint
  -v / -vv / -vvv            Verbose / Debug (FFmpeg args) / Verbose-full (screen + log)
  -o KEY VALUE               Override any config.json option (e.g. -o extractor.base-directory ./out)
  -h, --help                 Show this concise help
  -H, --help-ext             Show detailed reference with vivid descriptions & examples

Subcommands: extract | models | config | context-menu | doctor`;

export const CLI_HELP_EXTENDED_TEXT = `Frame by Frame (fbf) v1.0.2 — Detailed Reference (-H / --help-ext)
================================================================================

ARGUMENT EQUIVALENCE
  Every option can be supplied in any of three interchangeable forms:
    1. Gallery-dl key override :  fbf -o extractor.base-directory ./out clip.mp4
    2. Long CLI flag           :  fbf --base-directory ./out clip.mp4
    3. Case-sensitive 1-letter :  fbf -f 5 -q 90 -k 2 -t 4 clip.mp4

CASE-SENSITIVE SINGLE-LETTER & LONG ARGUMENTS
  -c, --config [PATH]
      Type/Default : string (active directory) | Default: "config.json"
      Behavior     : Loads config.json when video inputs are given. When run WITHOUT video
                     inputs (\`fbf --config\` or \`fbf -c\`), opens the config in the OS
                     built-in Notepad / default text editor (auto-creating if missing).

  -C, --cpu VALUE
      Type/Default : int (0 or x > 0) or string ("cpu" | "gpu") | Default: 0 ('cpu')
      Behavior     : Selects processing hardware (0/'cpu' vs device index/'gpu' hwaccel).
      Config Key   : -o extractor.cpu <value>

  -f, --fps RATE
      Type/Default : int (>1, or numeric >0 / 'native') | Default: 5
      Behavior     : Frames extracted per second of video.
      Config Key   : -o extractor.fps <rate>

  -q, --jpeg-quality SCORE
      Type/Default : int (1-100) | Default: 90
      Behavior     : High-resolution JPEG output quality.
      Config Key   : -o extractor.jpeg-quality <1-100>

  -n, --filename TEMPLATE
      Type/Default : string | Default: "{filename}-frame-{index:04d}.{extension}"
      Behavior     : Output filename template inside <active_dir>/<video_stem>/.
      Config Key   : -o extractor.filename <template>

  -k, --chroma INDEX
      Type/Default : int array index (0, 1, 2) | Default: 2
      Mapping      : 2 -> 4:4:4 (Highest Color Fidelity)
                     1 -> 4:2:2 (Studio Broadcast)
                     0 -> 4:2:0 (Compact Standard)
      Config Key   : -o extractor.chroma <0|1|2>

  -K, --get-metadata
      Type/Default : boolean flag | Default: false
      Behavior     : Probes container/stream metadata & saves <stem>_metadata.json.
      Config Key   : -o extractor.get-metadata true

  -E, --exif FILE
      Type/Default : string path (JSON or Key=Value schema) | Default: null
      Behavior     : Losslessly embeds EXIF metadata into each JPEG using native {tags}:
                     {filename}, {stem}, {index:04d}, {timestamp}, {width}, {height},
                     {codec}, {fps}, {duration}, {creation_time}, {quality}, {chroma},
                     {tag.<container_tag>}.
      Config Key   : -o extractor.exif <path>

  -m, --enhance MODELS  (alias: --models)
      Type/Default : ordered comma-separated list (repeatable) | Default: [] (off)
      Behavior     : Optional OpenModelDB neural-network frame post-processing executed
                     STRICTLY in the order supplied. All restoration models are 1x;
                     only 'upscale' performs 2x scaling.
                     Models: denoise (1x), deblur/deblue (1x), decompression (1x),
                     upscale/x2 (2x), dehalo (1x), dedither (1x), dehalftone (1x),
                     colorize (1x), antialias (1x).
                     Requires optional extras: pip install -e ".[enhance]"
      Example      : fbf -m decompression,denoise,upscale clip.mp4
      Manage       : fbf models list | fbf models download all | fbf models verify
      Config Key   : -o extractor.enhance decompression,denoise,upscale

  -t, --threads COUNT
      Type/Default : int (0 < x <= max CPU threads) | Default: 4
      Behavior     : Concurrent batch workers (batch.workers) & FFmpeg thread count.
      Config Key   : -o batch.workers <count>

  -l, --output-log [PATH]
      Type/Default : string (active directory) | Default: "output.txt"
      Behavior     : Persistent log file with timestamped entries and warning flags.
      Config Key   : -o output.log.file <path>

  -s, --skip-vid-errors
      Type/Default : boolean flag | Default: false
      Behavior     : Universal error-skipping flag (works across all runs and --continue).
                     Skips missing/corrupt local videos, unreachable YouTube links, or
                     download/extract/rename failures cleanly with [WARN !] [SKIP-VID].
      Config Key   : -o batch.skip-vid-errors true

  --continue
      Behavior     : Resumes the most recent interrupted or partially failed run from
                     its auto-saved OS temp checkpoint (%TEMP%/fbf/fbf_checkpoint.json).
                     Re-running the exact same command also auto-resumes seamlessly.

  -v / --verbose       : Logs and Warnings ([INFO], [WARN !], [ERROR !!])
  -vv / --debug        : Trace messages and exact FFmpeg arguments
  -vvv / --verbose-full: Dumps full -v and -vv output to BOTH screen and output log

DEFAULTS OUTSIDE THE COMMAND LINE
  extractor.recursive                  = true
  extractor.progress.batch-single-bar  = true
  extractor.overwrite                  = true
  batch.auto-save                      = true

YOUTUBE LINKS & STAGED PIPELINE (via yt-dlp)
  Pass any YouTube URL or short link with http://, https://, www., or bare
  domain.something (e.g. yt.be/<id>, youtu.be/<id>, www.youtube.com/watch?v=...).
  1. Scan queues full URLs & ordered video list into %TEMP%/fbf/*.tmp.
  2. Download stage fetches YouTube videos first as [<video_id>](<username>) <title>.mp4.
  3. Extract stage processes all local + downloaded videos in exact user order.
  4. Rename stage strips only initial [<video_id>] (with (1), (2)... collision warnings).
  5. Cleanup removes temp queue files & checkpoint upon clean completion.`;

export const CLI_HELP_TEXT = CLI_HELP_SIMPLE_TEXT;
