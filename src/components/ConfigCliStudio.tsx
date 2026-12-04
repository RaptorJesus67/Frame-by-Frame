import { useEffect, useMemo, useState } from 'react';
import { Check, Copy, Download, HelpCircle, RotateCcw } from 'lucide-react';
import {
  CHROMA_PROFILES,
  ChromaIndex,
  CpuTarget,
  DEFAULT_CONFIG,
  FrameSieveConfig,
  chromaIndexToRatio,
  formatConfigJson,
  getMaxAvailableThreads,
  getRecommendedMaxWorkers,
  stripCommentKeys,
  validateConfig,
} from '../utils/configSchema';
import {
  CLI_HELP_EXTENDED_TEXT,
  CLI_HELP_SIMPLE_TEXT,
  OverrideStyle,
  ShellKind,
  VerboseLevel,
  buildCliCommand,
  buildOpenConfigCommand,
} from '../utils/cliBuilder';

interface ConfigCliStudioProps {
  config: FrameSieveConfig;
  onChangeConfig: (next: FrameSieveConfig) => void;
}

export function ConfigCliStudio({
  config,
  onChangeConfig,
}: ConfigCliStudioProps) {
  const [shell, setShell] = useState<ShellKind>('powershell');
  const [overrideStyle, setOverrideStyle] = useState<OverrideStyle>('single-letter');
  const [configPath, setConfigPath] = useState('config.json');
  const [inputTargets, setInputTargets] = useState('clip_01.mp4 clip_02.mkv');
  const [verboseLevel, setVerboseLevel] = useState<VerboseLevel>(1);
  const maxThreads = useMemo(() => getMaxAvailableThreads(), []);
  const recommendedMaxWorkers = useMemo(
    () => getRecommendedMaxWorkers(maxThreads),
    [maxThreads],
  );

  const [rawJson, setRawJson] = useState(() =>
    formatConfigJson(config, recommendedMaxWorkers).trimEnd(),
  );
  const [jsonParseError, setJsonParseError] = useState<string | null>(null);
  const [helpDrawerMode, setHelpDrawerMode] = useState<'none' | 'simple' | 'extended'>('none');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    setRawJson(formatConfigJson(config, recommendedMaxWorkers).trimEnd());
    setJsonParseError(null);
  }, [config, recommendedMaxWorkers]);

  const validationIssues = useMemo(
    () => validateConfig(config, maxThreads),
    [config, maxThreads],
  );

  const parsedTargets = useMemo(
    () =>
      inputTargets
        .split(/\s+/)
        .map((s) => s.trim())
        .filter(Boolean),
    [inputTargets],
  );

  const generatedCommand = useMemo(
    () =>
      buildCliCommand(config, {
        shell,
        overrideStyle,
        inputTargets: parsedTargets,
        configFilePath: configPath,
        verboseLevel,
        includeAllOverrides: false,
      }),
    [config, shell, overrideStyle, parsedTargets, configPath, verboseLevel],
  );

  const openConfigCommand = useMemo(
    () => buildOpenConfigCommand(shell, false, ''),
    [shell],
  );

  const openConfigShortCommand = useMemo(
    () => buildOpenConfigCommand(shell, true, ''),
    [shell],
  );

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // Clipboard API may be unavailable in non-HTTPS contexts
    }
    setCopiedId(id);
    setTimeout(() => setCopiedId((prev) => (prev === id ? null : prev)), 1800);
  };

  const handleRawJsonChange = (nextText: string) => {
    setRawJson(nextText);
    try {
      const parsed = stripCommentKeys(JSON.parse(nextText)) as FrameSieveConfig;
      if (!parsed || typeof parsed !== 'object' || !parsed.extractor || !parsed.output) {
        setJsonParseError('JSON must contain top-level "extractor" and "output" sections.');
        return;
      }
      setJsonParseError(null);
      onChangeConfig(parsed);
    } catch (err) {
      setJsonParseError(err instanceof Error ? err.message : 'Invalid JSON syntax');
    }
  };

  const handleDownloadConfigJson = () => {
    const blob = new Blob([formatConfigJson(config, recommendedMaxWorkers)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'config.json';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleCpuChange = (raw: string) => {
    const trimmed = raw.trim().toLowerCase();
    let parsed: CpuTarget = 0;
    if (trimmed === 'cpu' || trimmed === 'gpu') {
      parsed = trimmed;
    } else {
      const n = Number.parseInt(trimmed, 10);
      if (Number.isFinite(n) && n >= 0) {
        parsed = n;
      } else {
        return;
      }
    }
    onChangeConfig({
      ...config,
      extractor: { ...config.extractor, cpu: parsed },
    });
  };

  return (
    <section
      id="config-cli-studio"
      className="max-w-[1400px] mx-auto px-4 sm:px-6 py-6 space-y-6"
    >
      {/* Generated Command Banner */}
      <div
        id="cli-generator-panel"
        className="bg-white border border-slate-200 rounded-lg p-5 space-y-4"
      >
        <div
          id="cli-generator-header"
          className="flex flex-wrap items-center justify-between gap-4"
        >
          <div id="cli-generator-title-wrap">
            <h1 id="config-studio-heading" className="text-lg font-semibold text-slate-900">
              Gallery-dl Style Config &amp; <code className="font-mono text-base">fbf</code> CLI Builder
            </h1>
            <p id="config-studio-desc" className="mt-1 text-sm text-slate-600">
              Every argument works interchangeably as{' '}
              <code className="text-xs font-mono">-o extractor.&lt;opt&gt;</code>,{' '}
              <code className="text-xs font-mono">--&lt;opt&gt;</code>, or case-sensitive 1-letter flags (
              <code className="text-xs font-mono">-f -q -k -C -t -K -E -l</code>).
            </p>
          </div>

          <div id="cli-generator-controls" className="flex flex-wrap items-center gap-2">
            {/* Shell Switcher */}
            <div
              id="shell-selector-group"
              role="group"
              aria-label="Target terminal shell"
              className="flex items-center gap-1 p-1 bg-slate-100 rounded-md"
            >
              {(['cmd', 'powershell', 'bash'] as ShellKind[]).map((kind) => (
                <button
                  key={kind}
                  id={`shell-btn-${kind}`}
                  type="button"
                  onClick={() => setShell(kind)}
                  className={`px-2.5 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                    shell === kind
                      ? 'bg-white text-slate-900 shadow-xs'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {kind === 'cmd' ? 'CMD' : kind === 'powershell' ? 'PowerShell' : 'Bash'}
                </button>
              ))}
            </div>

            {/* 3-Way Override Syntax Switcher */}
            <div
              id="override-style-group"
              role="group"
              aria-label="CLI override syntax"
              className="flex items-center gap-1 p-1 bg-slate-100 rounded-md"
            >
              <button
                id="override-single-letter-btn"
                type="button"
                onClick={() => setOverrideStyle('single-letter')}
                className={`px-2.5 py-1.5 text-xs font-mono font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                  overrideStyle === 'single-letter'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                -f -q (1-char)
              </button>
              <button
                id="override-double-dash-btn"
                type="button"
                onClick={() => setOverrideStyle('double-dash')}
                className={`px-2.5 py-1.5 text-xs font-mono font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                  overrideStyle === 'double-dash'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                --key val
              </button>
              <button
                id="override-dash-o-btn"
                type="button"
                onClick={() => setOverrideStyle('dash-o')}
                className={`px-2.5 py-1.5 text-xs font-mono font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                  overrideStyle === 'dash-o'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                -o key val
              </button>
            </div>
          </div>
        </div>

        {/* Live Command Output Box */}
        <div
          id="generated-cli-command-box"
          className="bg-slate-950 text-slate-100 rounded-md p-4 flex items-start justify-between gap-4 border border-slate-800"
        >
          <pre
            id="generated-cli-command-text"
            data-testid="generated-cli-command"
            className="text-xs sm:text-sm font-mono overflow-x-auto whitespace-pre-wrap break-all leading-relaxed"
          >
            {shell === 'cmd' ? 'C:\\Videos> ' : shell === 'powershell' ? 'PS C:\\Videos> ' : '$ '}
            {generatedCommand}
          </pre>
          <button
            id="copy-cli-command-btn"
            type="button"
            onClick={() => void handleCopy('cmd', generatedCommand)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-100 bg-slate-800 hover:bg-slate-700 rounded whitespace-nowrap shrink-0 cursor-pointer"
          >
            {copiedId === 'cmd' ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
                <span id="copy-cli-done">Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                <span id="copy-cli-label">Copy</span>
              </>
            )}
          </button>
        </div>

        {/* Quick Open-in-Default-Editor Strip (-c / --config with no inputs) */}
        <div
          id="open-config-editor-strip"
          className="px-4 py-2.5 bg-slate-50 border border-slate-200 rounded-md flex flex-wrap items-center justify-between gap-3 text-xs"
        >
          <div id="open-config-editor-copy" className="flex flex-wrap items-center gap-2 text-slate-700">
            <span id="open-config-editor-title" className="font-semibold text-slate-900">
              Open in OS Default Notepad / Editor:
            </span>
            <code
              id="open-config-long-cmd"
              data-testid="open-config-cmd"
              className="px-2 py-0.5 bg-white border border-slate-200 rounded font-mono text-slate-900"
            >
              {openConfigCommand}
            </code>
            <span id="open-config-or-sep" className="text-slate-400">or</span>
            <code
              id="open-config-short-cmd"
              className="px-2 py-0.5 bg-white border border-slate-200 rounded font-mono text-slate-900"
            >
              {openConfigShortCommand}
            </code>
            <span id="open-config-os-note" className="text-slate-500">
              · Windows ShellExecute / Notepad, macOS open -t, Linux xdg-open
            </span>
          </div>
          <button
            id="copy-open-config-cmd-btn"
            type="button"
            onClick={() => void handleCopy('open-cfg', openConfigCommand)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-100 rounded whitespace-nowrap cursor-pointer"
          >
            {copiedId === 'open-cfg' ? (
              <>
                <Check className="w-3.5 h-3.5 text-green-700" aria-hidden="true" />
                <span id="copy-open-config-done">Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                <span id="copy-open-config-label">Copy fbf --config</span>
              </>
            )}
          </button>
        </div>

        {/* Quick Command Context Inputs */}
        <div id="cli-context-inputs" className="grid grid-cols-1 md:grid-cols-12 gap-4">
          <div id="cli-targets-field" className="md:col-span-4 space-y-1">
            <label htmlFor="cli-input-targets" className="block text-xs font-medium text-slate-700">
              Input Videos, Globs, or YouTube URLs
            </label>
            <input
              id="cli-input-targets"
              type="text"
              value={inputTargets}
              onChange={(e) => setInputTargets(e.target.value)}
              className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md text-slate-900 focus:outline-none focus:border-blue-700"
            />
          </div>
          <div id="cli-config-path-field" className="md:col-span-3 space-y-1">
            <label htmlFor="cli-config-path" className="block text-xs font-medium text-slate-700">
              Config Path (-c / --config)
            </label>
            <input
              id="cli-config-path"
              type="text"
              value={configPath}
              placeholder="config.json"
              onChange={(e) => setConfigPath(e.target.value)}
              className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md text-slate-900 focus:outline-none focus:border-blue-700"
            />
          </div>
          <div id="cli-help-toggle-field" className="md:col-span-5 flex flex-wrap items-end gap-2">
            <div id="cli-verbosity-select-wrap" className="flex-1 min-w-[170px] space-y-1">
              <label htmlFor="cli-verbosity-select" className="block text-xs font-medium text-slate-700">
                Verbosity (-v / -vv / -vvv)
              </label>
              <select
                id="cli-verbosity-select"
                value={verboseLevel}
                onChange={(e) => setVerboseLevel(Number(e.target.value) as VerboseLevel)}
                className="w-full px-3 py-2 text-xs bg-white border border-slate-300 rounded-md text-slate-900 focus:outline-none focus:border-blue-700"
              >
                <option value={0}>Default (warnings + progress)</option>
                <option value={1}>-v / --verbose (logs &amp; warnings)</option>
                <option value={2}>-vv / --debug (trace &amp; FFmpeg args)</option>
                <option value={3}>-vvv / --verbose-full (screen + log)</option>
              </select>
            </div>
            <button
              id="toggle-cli-help-simple-btn"
              type="button"
              onClick={() =>
                setHelpDrawerMode((m) => (m === 'simple' ? 'none' : 'simple'))
              }
              className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md border whitespace-nowrap shrink-0 cursor-pointer ${
                helpDrawerMode === 'simple'
                  ? 'bg-blue-700 text-white border-blue-700'
                  : 'text-slate-700 bg-white border-slate-300 hover:bg-slate-50'
              }`}
            >
              <HelpCircle className="w-3.5 h-3.5" aria-hidden="true" />
              <span id="toggle-cli-help-simple-label">-h Help</span>
            </button>
            <button
              id="toggle-cli-help-ext-btn"
              type="button"
              onClick={() =>
                setHelpDrawerMode((m) => (m === 'extended' ? 'none' : 'extended'))
              }
              className={`inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-md border whitespace-nowrap shrink-0 cursor-pointer ${
                helpDrawerMode === 'extended'
                  ? 'bg-blue-700 text-white border-blue-700'
                  : 'text-slate-700 bg-white border-slate-300 hover:bg-slate-50'
              }`}
            >
              <HelpCircle className="w-3.5 h-3.5" aria-hidden="true" />
              <span id="toggle-cli-help-ext-label">-H --help-ext</span>
            </button>
          </div>
        </div>

        {helpDrawerMode !== 'none' && (
          <div
            id="cli-help-output-drawer"
            data-testid="cli-help-drawer"
            className="bg-slate-950 text-slate-200 rounded-md p-4 border border-slate-800 overflow-x-auto max-h-96 overflow-y-auto"
          >
            <pre id="cli-help-pre" className="text-xs font-mono leading-relaxed whitespace-pre">
              {helpDrawerMode === 'extended' ? CLI_HELP_EXTENDED_TEXT : CLI_HELP_SIMPLE_TEXT}
            </pre>
          </div>
        )}
      </div>

      {/* Two-Column Split: Structured Schema Form + Raw config.json */}
      <div id="config-editor-split" className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Structured Editor */}
        <div
          id="structured-config-form"
          className="lg:col-span-6 bg-white border border-slate-200 rounded-lg p-5 space-y-5"
        >
          <div id="structured-form-header" className="pb-3 border-b border-slate-200 flex items-center justify-between">
            <h2 id="structured-form-heading" className="text-sm font-semibold text-slate-900">
              Schema Parameters &amp; Single-Letter Mapping
            </h2>
            <button
              id="reset-config-defaults-btn"
              type="button"
              onClick={() => onChangeConfig(structuredClone(DEFAULT_CONFIG))}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
              <span id="reset-config-label">Reset Defaults</span>
            </button>
          </div>

          <div id="structured-fields-grid" className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div id="field-base-dir" className="space-y-1">
              <label htmlFor="cfg-base-directory" className="block text-xs font-medium text-slate-700">
                extractor.base-directory (--base-directory)
              </label>
              <input
                id="cfg-base-directory"
                type="text"
                value={config.extractor['base-directory']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: { ...config.extractor, 'base-directory': e.target.value },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-filename-tpl" className="space-y-1">
              <label htmlFor="cfg-filename" className="block text-xs font-medium text-slate-700">
                extractor.filename (-n / --filename)
              </label>
              <input
                id="cfg-filename"
                type="text"
                value={config.extractor.filename}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: { ...config.extractor, filename: e.target.value },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-fps" className="space-y-1">
              <label htmlFor="cfg-fps" className="block text-xs font-medium text-slate-700">
                extractor.fps (-f / --fps)
              </label>
              <input
                id="cfg-fps"
                type="text"
                value={String(config.extractor.fps)}
                onChange={(e) => {
                  const raw = e.target.value.trim();
                  if (raw === 'native') {
                    onChangeConfig({
                      ...config,
                      extractor: { ...config.extractor, fps: 'native' },
                    });
                    return;
                  }
                  const num = Number.parseFloat(raw);
                  if (Number.isFinite(num) && num > 0) {
                    onChangeConfig({
                      ...config,
                      extractor: { ...config.extractor, fps: num },
                    });
                  }
                }}
                className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-jpeg-quality" className="space-y-1">
              <label htmlFor="cfg-quality" className="block text-xs font-medium text-slate-700">
                extractor.jpeg-quality (-q, 1-100)
              </label>
              <input
                id="cfg-quality"
                type="number"
                min={1}
                max={100}
                value={config.extractor['jpeg-quality']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: {
                      ...config.extractor,
                      'jpeg-quality': Number.parseInt(e.target.value, 10) || 90,
                    },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-chroma" className="space-y-1">
              <label htmlFor="cfg-chroma" className="block text-xs font-medium text-slate-700">
                extractor.chroma (-k / --chroma)
              </label>
              <select
                id="cfg-chroma"
                value={config.extractor.chroma}
                onChange={(e) => {
                  const idx = Number.parseInt(e.target.value, 10) as ChromaIndex;
                  onChangeConfig({
                    ...config,
                    extractor: {
                      ...config.extractor,
                      chroma: idx,
                      'chroma-subsampling': chromaIndexToRatio(idx),
                    },
                  });
                }}
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              >
                <option value={2}>{CHROMA_PROFILES[2].label}</option>
                <option value={1}>{CHROMA_PROFILES[1].label}</option>
                <option value={0}>{CHROMA_PROFILES[0].label}</option>
              </select>
            </div>

            <div id="field-cpu" className="space-y-1">
              <label htmlFor="cfg-cpu" className="block text-xs font-medium text-slate-700">
                extractor.cpu (-C / --cpu)
              </label>
              <select
                id="cfg-cpu"
                value={String(config.extractor.cpu)}
                onChange={(e) => handleCpuChange(e.target.value)}
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              >
                <option value="0">0 (Default CPU)</option>
                <option value="cpu">&quot;cpu&quot; (Explicit CPU)</option>
                <option value="gpu">&quot;gpu&quot; (FFmpeg HWAccel)</option>
                <option value="1">1 (GPU Device #1)</option>
                <option value="2">2 (GPU Device #2)</option>
              </select>
            </div>

            <div id="field-workers" className="space-y-1">
              <label htmlFor="cfg-workers" className="block text-xs font-medium text-slate-700">
                batch.workers (-t / --threads · max {maxThreads})
              </label>
              <input
                id="cfg-workers"
                type="number"
                min={1}
                max={maxThreads}
                value={config.batch.workers}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    batch: {
                      ...config.batch,
                      workers: Math.min(
                        maxThreads,
                        Math.max(1, Number.parseInt(e.target.value, 10) || 1),
                      ),
                    },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-log-file" className="space-y-1">
              <label htmlFor="cfg-log-file" className="block text-xs font-medium text-slate-700">
                output.log.file (-l / --output-log)
              </label>
              <input
                id="cfg-log-file"
                type="text"
                value={config.output.log.file ?? ''}
                placeholder="output.txt (default when -l used)"
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    output: {
                      ...config.output,
                      log: {
                        ...config.output.log,
                        file: e.target.value.trim() || null,
                      },
                    },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-exif" className="space-y-1">
              <label htmlFor="cfg-exif" className="block text-xs font-medium text-slate-700">
                extractor.exif (-E / --exif schema)
              </label>
              <input
                id="cfg-exif"
                type="text"
                value={config.extractor.exif ?? ''}
                placeholder="exif.example.json (uses native {tags})"
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: {
                      ...config.extractor,
                      exif: e.target.value.trim() || null,
                    },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="field-backend" className="space-y-1">
              <label htmlFor="cfg-backend" className="block text-xs font-medium text-slate-700">
                extractor.backend
              </label>
              <select
                id="cfg-backend"
                value={config.extractor.backend}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: {
                      ...config.extractor,
                      backend: e.target.value as FrameSieveConfig['extractor']['backend'],
                    },
                  })
                }
                className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              >
                <option value="auto">auto (FFmpeg preferred, OpenCV fallback)</option>
                <option value="ffmpeg">ffmpeg</option>
                <option value="opencv">opencv + Pillow</option>
              </select>
            </div>
          </div>

          {/* Boolean Checkboxes */}
          <div id="config-boolean-flags" className="pt-4 border-t border-slate-200 grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                id="chk-batch-single-bar"
                type="checkbox"
                checked={config.extractor.progress['batch-single-bar']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: {
                      ...config.extractor,
                      progress: {
                        ...config.extractor.progress,
                        mode: e.target.checked ? 'batch' : 'per-file',
                        'batch-single-bar': e.target.checked,
                      },
                    },
                  })
                }
                className="accent-blue-700"
              />
              <span id="chk-batch-single-bar-label">Single batch progress bar [X/Y]</span>
            </label>

            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                id="chk-recursive"
                type="checkbox"
                checked={config.extractor.recursive}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: { ...config.extractor, recursive: e.target.checked },
                  })
                }
                className="accent-blue-700"
              />
              <span id="chk-recursive-label">Scan directories recursively</span>
            </label>

            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                id="chk-overwrite"
                type="checkbox"
                checked={config.extractor.overwrite}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: {
                      ...config.extractor,
                      overwrite: e.target.checked,
                      'skip-existing': !e.target.checked,
                    },
                  })
                }
                className="accent-blue-700"
              />
              <span id="chk-overwrite-label">Overwrite existing JPEG frames</span>
            </label>

            <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
              <input
                id="chk-get-metadata"
                type="checkbox"
                checked={config.extractor['get-metadata']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    extractor: { ...config.extractor, 'get-metadata': e.target.checked },
                  })
                }
                className="accent-blue-700"
              />
              <span id="chk-get-metadata-label">Extract metadata tags (-K / --get-metadata)</span>
            </label>

            <label className="flex items-center gap-2 text-slate-700 cursor-pointer sm:col-span-2">
              <input
                id="chk-warnings-flags"
                type="checkbox"
                checked={config.output.log['warnings-as-flags']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    output: {
                      ...config.output,
                      log: { ...config.output.log, 'warnings-as-flags': e.target.checked },
                    },
                  })
                }
                className="accent-blue-700"
              />
              <span id="chk-warnings-flags-label">Format warnings with flags ([WARN !])</span>
            </label>
          </div>
        </div>

        {/* Raw JSON Editor */}
        <div
          id="raw-json-panel"
          className="lg:col-span-6 bg-white border border-slate-200 rounded-lg overflow-hidden"
        >
          <div
            id="raw-json-header"
            className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between gap-3"
          >
            <div id="raw-json-title-wrap">
              <h2 id="raw-json-heading" className="text-sm font-semibold text-slate-900">
                config.json
              </h2>
              <p id="raw-json-subtitle" className="text-xs text-slate-500">
                ./config.json · %APPDATA%\fbf\config.json · ~/.config/fbf/config.json
              </p>
            </div>
            <div id="raw-json-actions" className="flex items-center gap-2">
              <button
                id="copy-json-btn"
                type="button"
                onClick={() => void handleCopy('json', rawJson)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md cursor-pointer"
              >
                {copiedId === 'json' ? (
                  <Check className="w-3.5 h-3.5 text-green-700" aria-hidden="true" />
                ) : (
                  <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                )}
                <span id="copy-json-label">{copiedId === 'json' ? 'Copied' : 'Copy'}</span>
              </button>
              <button
                id="download-json-btn"
                type="button"
                onClick={handleDownloadConfigJson}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-md cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" aria-hidden="true" />
                <span id="download-json-label">Download</span>
              </button>
            </div>
          </div>

          {(jsonParseError || validationIssues.length > 0) && (
            <div
              id="config-validation-banner"
              role="alert"
              className="px-5 py-2.5 bg-amber-50 border-b border-amber-200 text-xs text-amber-900 space-y-1"
            >
              {jsonParseError && (
                <p id="json-parse-error-text">[ERROR !!] JSON Syntax: {jsonParseError}</p>
              )}
              {validationIssues.map((issue) => (
                <p key={issue.path} id={`validation-issue-${issue.path}`}>
                  [WARN !] {issue.path}: {issue.message}
                </p>
              ))}
            </div>
          )}

          <textarea
            id="raw-config-json-textarea"
            aria-label="Raw config.json editor"
            value={rawJson}
            onChange={(e) => handleRawJsonChange(e.target.value)}
            spellCheck={false}
            rows={26}
            className="w-full p-4 text-xs font-mono leading-relaxed bg-slate-950 text-slate-100 focus:outline-none resize-y"
          />
        </div>
      </div>
    </section>
  );
}
