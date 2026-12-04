import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Archive,
  FolderOpen,
  Play,
  Plus,
  RotateCcw,
  Square,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import {
  CHROMA_PROFILES,
  ChromaIndex,
  FrameSieveConfig,
  chromaIndexToRatio,
  resolveOutputFolderDisplay,
} from '../utils/configSchema';
import { VerboseLevel, formatTerminalProgressLine } from '../utils/cliBuilder';
import {
  ExtractedFrame,
  INITIAL_DEMO_QUEUE,
  LogEntry,
  QueuedVideoItem,
  downloadExtractedFramesZip,
  estimateFramesForItem,
  extractFramesFromQueuedItem,
  probeUploadedVideoFile,
} from '../utils/videoExtractor';

interface ExtractorWorkspaceProps {
  config: FrameSieveConfig;
  onChangeConfig: (next: FrameSieveConfig) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function nowTimeString(): string {
  const d = new Date();
  return d.toTimeString().slice(0, 8);
}

export function ExtractorWorkspace({
  config,
  onChangeConfig,
}: ExtractorWorkspaceProps) {
  const [queue, setQueue] = useState<QueuedVideoItem[]>(() =>
    INITIAL_DEMO_QUEUE.map((item) => ({
      ...item,
      estimatedFrames: estimateFramesForItem(item, config),
      outputDir: resolveOutputFolderDisplay(item.name, item.activeDir, config),
    })),
  );
  const [frames, setFrames] = useState<ExtractedFrame[]>([]);
  const [logs, setLogs] = useState<LogEntry[]>([
    {
      id: 'init-1',
      timestamp: nowTimeString(),
      level: 'INFO',
      message:
        'Ready. 2 sample clips staged in active directory D:\\Media\\Shoots\\Q4_Hardware. Drop local videos or start batch extraction.',
    },
  ]);
  const [verboseLevel, setVerboseLevel] = useState<VerboseLevel>(1);
  const [isRunning, setIsRunning] = useState(false);
  const [activeTerminalLine, setActiveTerminalLine] = useState<string>('');
  const [completedBarLines, setCompletedBarLines] = useState<string[]>([]);
  const [selectedFrame, setSelectedFrame] = useState<ExtractedFrame | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [isExportingZip, setIsExportingZip] = useState(false);

  const cancelRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const logStreamRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (logStreamRef.current) {
      logStreamRef.current.scrollTop = logStreamRef.current.scrollHeight;
    }
  }, [logs, completedBarLines]);

  const syncedQueue = useMemo(
    () =>
      queue.map((item) => ({
        ...item,
        estimatedFrames: estimateFramesForItem(item, config),
        outputDir: resolveOutputFolderDisplay(item.name, item.activeDir, config),
      })),
    [queue, config],
  );

  const totalEstimatedFrames = useMemo(
    () => syncedQueue.reduce((acc, item) => acc + item.estimatedFrames, 0),
    [syncedQueue],
  );

  const appendLog = (level: LogEntry['level'], message: string, flag?: string) => {
    setLogs((prev) => [
      ...prev.slice(-140),
      {
        id: `log-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        timestamp: nowTimeString(),
        level,
        flag,
        message,
      },
    ]);
  };

  const handleFilesAdded = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setUploadError(null);
    const added: QueuedVideoItem[] = [];

    for (const file of Array.from(fileList)) {
      if (!file.type.startsWith('video/') && !/\.(mp4|mkv|mov|avi|webm|m4v|wmv|ts)$/i.test(file.name)) {
        const msg = `Skipped unsupported file '${file.name}' (not a recognized video format).`;
        setUploadError(msg);
        appendLog('WARN', msg, 'UNSUPPORTED-EXT');
        continue;
      }
      try {
        const item = await probeUploadedVideoFile(file, config);
        added.push(item);
        appendLog(
          'INFO',
          `Queued '${item.name}' (${item.width}x${item.height}, ${item.durationSec.toFixed(1)}s) -> ${item.outputDir}`,
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : `Failed to inspect ${file.name}`;
        setUploadError(msg);
        appendLog('ERROR', msg, 'PROBE-FAIL');
      }
    }

    if (added.length > 0) {
      setQueue((prev) => [...prev, ...added]);
    }
  };

  const handleRemoveItem = (id: string) => {
    setQueue((prev) => prev.filter((item) => item.id !== id));
  };

  const handleClearQueue = () => {
    setQueue([]);
    setFrames([]);
    setCompletedBarLines([]);
    setActiveTerminalLine('');
    appendLog('INFO', 'Cleared video batch queue.');
  };

  const handleLoadDemoBatch = () => {
    setUploadError(null);
    setQueue(
      INITIAL_DEMO_QUEUE.map((item) => ({
        ...item,
        status: 'queued',
        extractedCount: 0,
        estimatedFrames: estimateFramesForItem(item, config),
        outputDir: resolveOutputFolderDisplay(item.name, item.activeDir, config),
      })),
    );
    appendLog('INFO', 'Loaded 2 deterministic studio demo clips into the extraction queue.');
  };

  const handleStartExtraction = async () => {
    if (syncedQueue.length === 0 || isRunning) return;
    cancelRef.current = false;
    setIsRunning(true);
    setFrames([]);
    setCompletedBarLines([]);
    setActiveTerminalLine('');

    const batchSingleBar = config.extractor.progress['batch-single-bar'];
    const totalFiles = syncedQueue.length;

    appendLog(
      'INFO',
      `Starting batch extraction for ${totalFiles} file(s) · quality=${config.extractor['jpeg-quality']} · fps=${config.extractor.fps} · progress=${batchSingleBar ? 'single [X/Y] bar' : 'per-file in-place'}`,
    );
    if (verboseLevel >= 2) {
      appendLog(
        'DEBUG',
        `Active config schema: base-directory="${config.extractor['base-directory']}", chroma=${config.extractor.chroma} (${config.extractor['chroma-subsampling']}), cpu=${config.extractor.cpu}, threads=${config.batch.workers}`,
      );
    }
    if (verboseLevel >= 3) {
      appendLog(
        'DEBUG',
        `[VERBOSE-FULL] Mirroring full -v/-vv trace to screen & output log (${config.output.log.file ?? 'output.txt'}).`,
      );
    }

    let totalWritten = 0;
    let succeededFiles = 0;
    let failedFiles = 0;

    for (let i = 0; i < syncedQueue.length; i++) {
      if (cancelRef.current) {
        appendLog('WARN', 'Batch extraction stopped by user request.', 'USER-CANCEL');
        break;
      }

      const item = syncedQueue[i];
      const fileIndex = i + 1;
      const startedAt = performance.now();

      setQueue((prev) =>
        prev.map((q) => (q.id === item.id ? { ...q, status: 'extracting', extractedCount: 0 } : q)),
      );

      appendLog(
        'INFO',
        `[${fileIndex}/${totalFiles}] Processing '${item.name}' -> ${item.outputDir}`,
      );

      setActiveTerminalLine(
        formatTerminalProgressLine({
          fileIndex,
          totalFiles,
          filename: item.name,
          currentFrames: 0,
          totalFrames: item.estimatedFrames,
          fpsSpeed: 0,
          etaSeconds: null,
          batchSingleBar,
          barWidth: config.extractor.progress['bar-width'],
          ascii: config.extractor.progress.ascii,
        }),
      );

      try {
        const produced = await extractFramesFromQueuedItem(item, config, {
          shouldCancel: () => cancelRef.current,
          onLog: (lvl, msg, flag) => appendLog(lvl, msg, flag),
          onFrame: (frame, currentCount, totalExpected) => {
            const elapsedSec = Math.max(0.05, (performance.now() - startedAt) / 1000);
            const speed = currentCount / elapsedSec;
            const remaining = Math.max(0, totalExpected - currentCount);
            const eta = speed > 0 ? remaining / speed : null;

            const line = formatTerminalProgressLine({
              fileIndex,
              totalFiles,
              filename: item.name,
              currentFrames: currentCount,
              totalFrames: totalExpected,
              fpsSpeed: speed,
              etaSeconds: eta,
              batchSingleBar,
              barWidth: config.extractor.progress['bar-width'],
              ascii: config.extractor.progress.ascii,
            });
            setActiveTerminalLine(line);
            setFrames((prev) => [...prev, frame]);
            setQueue((prev) =>
              prev.map((q) =>
                q.id === item.id ? { ...q, extractedCount: currentCount } : q,
              ),
            );
          },
        });

        totalWritten += produced.length;
        succeededFiles += 1;

        const finalLine = formatTerminalProgressLine({
          fileIndex,
          totalFiles,
          filename: item.name,
          currentFrames: produced.length,
          totalFrames: produced.length,
          fpsSpeed: produced.length / Math.max(0.05, (performance.now() - startedAt) / 1000),
          etaSeconds: 0,
          batchSingleBar,
          barWidth: config.extractor.progress['bar-width'],
          ascii: config.extractor.progress.ascii,
        });

        if (!batchSingleBar) {
          setCompletedBarLines((prev) => [...prev, finalLine]);
        } else {
          setActiveTerminalLine(finalLine);
        }

        setQueue((prev) =>
          prev.map((q) =>
            q.id === item.id
              ? { ...q, status: 'completed', extractedCount: produced.length }
              : q,
          ),
        );

        appendLog(
          'INFO',
          `Completed '${item.name}': ${produced.length} JPEG frame(s) saved to ${item.outputDir}`,
        );
      } catch (err) {
        failedFiles += 1;
        const msg = err instanceof Error ? err.message : 'Extraction failed.';
        appendLog('ERROR', `Failed '${item.name}': ${msg}`, 'EXTRACT-FAIL');
        setQueue((prev) =>
          prev.map((q) => (q.id === item.id ? { ...q, status: 'error', error: msg } : q)),
        );
        if (!config.batch['continue-on-error']) break;
      }
    }

    appendLog(
      'INFO',
      `Summary: ${succeededFiles}/${totalFiles} file(s) succeeded, ${totalWritten} high-res JPEG frame(s) extracted, ${failedFiles} failure(s).`,
    );
    setIsRunning(false);
  };

  const handleStopExtraction = () => {
    cancelRef.current = true;
  };

  const handleExportFramesZip = async () => {
    if (frames.length === 0) return;
    setIsExportingZip(true);
    try {
      await downloadExtractedFramesZip(frames);
    } finally {
      setIsExportingZip(false);
    }
  };

  const updateExtractor = <K extends keyof FrameSieveConfig['extractor']>(
    key: K,
    value: FrameSieveConfig['extractor'][K],
  ) => {
    onChangeConfig({
      ...config,
      extractor: {
        ...config.extractor,
        [key]: value,
      },
    });
  };

  const setBatchSingleBar = (singleBar: boolean) => {
    onChangeConfig({
      ...config,
      extractor: {
        ...config.extractor,
        progress: {
          ...config.extractor.progress,
          mode: singleBar ? 'batch' : 'per-file',
          'batch-single-bar': singleBar,
        },
      },
    });
  };

  const visibleLogs = useMemo(() => {
    return logs.filter((entry) => {
      if (verboseLevel === 0) {
        return entry.level === 'WARN' || entry.level === 'ERROR';
      }
      if (verboseLevel === 1) {
        return entry.level !== 'DEBUG';
      }
      return true;
    });
  }, [logs, verboseLevel]);

  return (
    <section
      id="extractor-workspace"
      className="max-w-[1400px] mx-auto px-4 sm:px-6 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start"
    >
      {/* Left Control Rail */}
      <aside
        id="extractor-controls-rail"
        className="lg:col-span-4 bg-white border border-slate-200 rounded-lg p-5 space-y-5"
      >
        <div id="extractor-rail-header" className="pb-4 border-b border-slate-200">
          <h1 id="extractor-title" className="text-lg font-semibold text-slate-900">
            Batch Frame Extractor
          </h1>
          <p id="extractor-subtitle" className="mt-1 text-sm text-slate-600">
            Configure frame sampling, JPEG quality, and in-place progress mode. Outputs save to{' '}
            <code className="text-xs font-mono text-slate-800">&lt;video_dir&gt;/&lt;stem&gt;/</code>.
          </p>
        </div>

        {/* Frame Rate & Interval */}
        <div id="sampling-controls-group" className="space-y-4">
          <div id="fps-control-row" className="space-y-1.5">
            <div id="fps-label-row" className="flex items-center justify-between">
              <label htmlFor="input-fps" className="text-xs font-semibold text-slate-700">
                Frame Rate (FPS)
              </label>
              <span id="fps-cli-hint" className="text-xs font-mono text-slate-500">
                -f / --fps / -o extractor.fps
              </span>
            </div>
            <div id="fps-input-group" className="flex items-center gap-2">
              <input
                id="input-fps"
                type="number"
                min="0.1"
                max="60"
                step="0.5"
                disabled={config.extractor.fps === 'native' || config.extractor['frame-interval'] !== null}
                value={config.extractor.fps === 'native' ? '' : config.extractor.fps}
                placeholder="native"
                onChange={(e) => {
                  const val = Number.parseFloat(e.target.value);
                  if (Number.isFinite(val) && val > 0) {
                    updateExtractor('fps', val);
                  }
                }}
                className="w-full px-3 py-2 text-sm font-mono tabular-nums bg-white border border-slate-300 rounded-md text-slate-900 disabled:bg-slate-100 disabled:text-slate-400 focus:outline-none focus:border-blue-700"
              />
              <button
                id="toggle-native-fps-btn"
                type="button"
                onClick={() =>
                  updateExtractor('fps', config.extractor.fps === 'native' ? 5 : 'native')
                }
                className={`px-3 py-2 text-xs font-medium rounded-md border whitespace-nowrap shrink-0 cursor-pointer transition-colors ${
                  config.extractor.fps === 'native'
                    ? 'bg-blue-700 text-white border-blue-700'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                }`}
              >
                All Frames
              </button>
            </div>
          </div>

          <div id="quality-control-row" className="space-y-1.5">
            <div id="quality-label-row" className="flex items-center justify-between">
              <label htmlFor="input-jpeg-quality" className="text-xs font-semibold text-slate-700">
                High-Res JPEG Quality
              </label>
              <span
                id="jpeg-quality-value"
                className="text-xs font-mono tabular-nums font-semibold text-slate-900"
              >
                {config.extractor['jpeg-quality']} / 100
              </span>
            </div>
            <input
              id="input-jpeg-quality"
              type="range"
              min={1}
              max={100}
              step={1}
              value={config.extractor['jpeg-quality']}
              onChange={(e) => updateExtractor('jpeg-quality', Number(e.target.value))}
              className="w-full accent-blue-700 cursor-pointer"
            />
            <div id="quality-meta-row" className="flex items-center justify-between text-xs text-slate-500">
              <span id="chroma-label">Chroma: {config.extractor.chroma} ({config.extractor['chroma-subsampling']})</span>
              <span id="quality-flag-label" className="font-mono">
                -q {config.extractor['jpeg-quality']}
              </span>
            </div>
          </div>

          <div id="chroma-control-row" className="space-y-1.5">
            <div id="chroma-label-row" className="flex items-center justify-between">
              <label htmlFor="input-chroma-select" className="text-xs font-semibold text-slate-700">
                Chroma Subsampling
              </label>
              <span id="chroma-cli-hint" className="text-xs font-mono text-slate-500">
                -k / --chroma
              </span>
            </div>
            <select
              id="input-chroma-select"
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
              className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md text-slate-900 focus:outline-none focus:border-blue-700"
            >
              <option value={2}>{CHROMA_PROFILES[2].label}</option>
              <option value={1}>{CHROMA_PROFILES[1].label}</option>
              <option value={0}>{CHROMA_PROFILES[0].label}</option>
            </select>
          </div>

          <div id="output-folder-row" className="space-y-1.5">
            <label htmlFor="input-directory-template" className="block text-xs font-semibold text-slate-700">
              Subfolder Template (inside active directory)
            </label>
            <input
              id="input-directory-template"
              type="text"
              value={config.extractor.directory.join('/')}
              onChange={(e) => {
                const segs = e.target.value
                  .split('/')
                  .map((s) => s.trim())
                  .filter(Boolean);
                updateExtractor('directory', segs.length > 0 ? segs : ['{stem}']);
              }}
              className="w-full px-3 py-2 text-sm font-mono bg-white border border-slate-300 rounded-md text-slate-900 focus:outline-none focus:border-blue-700"
            />
          </div>
        </div>

        {/* Progress Bar Mode Switch */}
        <div id="progress-mode-section" className="pt-4 border-t border-slate-200 space-y-2.5">
          <div id="progress-mode-header" className="flex items-center justify-between">
            <span id="progress-mode-label" className="text-xs font-semibold text-slate-700">
              In-Place Progress Bar Mode
            </span>
            <span id="progress-mode-flag" className="text-xs font-mono text-slate-500">
              {config.extractor.progress['batch-single-bar'] ? '--batch-single-bar' : 'per-file'}
            </span>
          </div>
          <div
            id="progress-mode-segmented"
            role="group"
            aria-label="Progress bar display mode"
            className="grid grid-cols-2 gap-1 p-1 bg-slate-100 rounded-md"
          >
            <button
              id="mode-per-file-btn"
              type="button"
              onClick={() => setBatchSingleBar(false)}
              className={`px-3 py-2 text-xs font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                !config.extractor.progress['batch-single-bar']
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Per-File Bar
            </button>
            <button
              id="mode-batch-single-btn"
              type="button"
              onClick={() => setBatchSingleBar(true)}
              className={`px-3 py-2 text-xs font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                config.extractor.progress['batch-single-bar']
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              Single Batch [X/Y]
            </button>
          </div>
        </div>

        {/* Verbosity Control */}
        <div id="verbosity-section" className="pt-4 border-t border-slate-200 space-y-2.5">
          <div id="verbosity-header" className="flex items-center justify-between">
            <span id="verbosity-label" className="text-xs font-semibold text-slate-700">
              Log Verbosity & Warning Flags
            </span>
            <span id="verbosity-flag-readout" className="text-xs font-mono text-slate-500">
              {verboseLevel === 0
                ? 'warnings only'
                : verboseLevel === 1
                  ? '-v (verbose)'
                  : verboseLevel === 2
                    ? '-vv (debug)'
                    : '-vvv (full)'}
            </span>
          </div>
          <div
            id="verbosity-segmented"
            role="group"
            aria-label="Log verbosity level"
            className="grid grid-cols-4 gap-1 p-1 bg-slate-100 rounded-md"
          >
            {[
              { level: 0 as const, label: 'Std' },
              { level: 1 as const, label: '-v' },
              { level: 2 as const, label: '-vv' },
              { level: 3 as const, label: '-vvv' },
            ].map((opt) => (
              <button
                key={opt.level}
                id={`verbosity-btn-${opt.level}`}
                type="button"
                onClick={() => setVerboseLevel(opt.level)}
                className={`px-2 py-1.5 text-xs font-mono font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                  verboseLevel === opt.level
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* Action Buttons */}
        <div id="extractor-actions" className="pt-4 border-t border-slate-200 flex items-center gap-2.5">
          {!isRunning ? (
            <button
              id="start-extraction-btn"
              type="button"
              onClick={handleStartExtraction}
              disabled={syncedQueue.length === 0}
              className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium text-white bg-blue-700 hover:bg-blue-800 disabled:bg-slate-300 disabled:text-slate-500 rounded-md transition-colors whitespace-nowrap cursor-pointer"
            >
              <Play className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span id="start-extraction-label">Start Extraction</span>
            </button>
          ) : (
            <button
              id="stop-extraction-btn"
              type="button"
              onClick={handleStopExtraction}
              className="flex-1 inline-flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-medium text-white bg-red-700 hover:bg-red-800 rounded-md transition-colors whitespace-nowrap cursor-pointer"
            >
              <Square className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span id="stop-extraction-label">Stop Batch</span>
            </button>
          )}
          <button
            id="add-video-files-btn"
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2.5 text-sm font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            <Plus className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span id="add-video-files-label">Add Videos</span>
          </button>
          <input
            ref={fileInputRef}
            id="hidden-video-file-input"
            type="file"
            accept="video/*,.mp4,.mkv,.mov,.avi,.webm"
            multiple
            className="hidden"
            onChange={(e) => {
              void handleFilesAdded(e.target.files);
              e.target.value = '';
            }}
          />
        </div>
      </aside>

      {/* Right Main Viewport: Queue, Terminal Progress, and JPEG Output */}
      <div id="extractor-main-column" className="lg:col-span-8 space-y-6">
        {/* Batch Queue Panel */}
        <div
          id="batch-queue-panel"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            void handleFilesAdded(e.dataTransfer.files);
          }}
          className="bg-white border border-slate-200 rounded-lg overflow-hidden"
        >
          <div
            id="batch-queue-header"
            className="px-5 py-3.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3"
          >
            <div id="batch-queue-title-group" className="flex items-center gap-3">
              <h2 id="batch-queue-heading" className="text-sm font-semibold text-slate-900">
                Video Batch Queue
              </h2>
              <span id="batch-queue-metrics" className="text-xs text-slate-500 tabular-nums">
                {syncedQueue.length} file{syncedQueue.length === 1 ? '' : 's'} · est. {totalEstimatedFrames} JPEG frames
              </span>
            </div>
            <div id="batch-queue-toolbar" className="flex items-center gap-3">
              <button
                id="load-demo-batch-btn"
                type="button"
                onClick={handleLoadDemoBatch}
                disabled={isRunning}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 disabled:opacity-50 cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
                <span id="load-demo-batch-label">Load Demo Clips</span>
              </button>
              <button
                id="clear-queue-btn"
                type="button"
                onClick={handleClearQueue}
                disabled={isRunning || syncedQueue.length === 0}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-red-700 disabled:opacity-40 cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                <span id="clear-queue-label">Clear</span>
              </button>
            </div>
          </div>

          {uploadError && (
            <div
              id="upload-error-banner"
              role="alert"
              className="px-5 py-2.5 bg-red-50 border-b border-red-200 text-xs text-red-800 flex items-center justify-between gap-3"
            >
              <span id="upload-error-text">[WARN !] {uploadError}</span>
              <button
                id="dismiss-upload-error-btn"
                type="button"
                aria-label="Dismiss upload warning"
                onClick={() => setUploadError(null)}
                className="text-red-700 hover:text-red-900 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {syncedQueue.length === 0 ? (
            <div id="empty-queue-state" className="px-6 py-12 text-center space-y-3">
              <Upload className="w-7 h-7 text-slate-400 mx-auto" aria-hidden="true" />
              <p id="empty-queue-title" className="text-sm font-medium text-slate-900">
                No video files in queue
              </p>
              <p id="empty-queue-desc" className="text-xs text-slate-500 max-w-md mx-auto">
                Drop local MP4, MOV, MKV, or WebM files here to extract real high-resolution JPEGs in your browser, or load the studio demo batch.
              </p>
              <div id="empty-queue-actions" className="pt-2 flex items-center justify-center gap-3">
                <button
                  id="empty-add-videos-btn"
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="px-4 py-2 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-md cursor-pointer"
                >
                  Select Local Videos
                </button>
                <button
                  id="empty-load-demo-btn"
                  type="button"
                  onClick={handleLoadDemoBatch}
                  className="px-4 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md cursor-pointer"
                >
                  Load Demo Batch
                </button>
              </div>
            </div>
          ) : (
            <div id="queue-table-wrapper" className="overflow-x-auto">
              <table id="queue-table" className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70 text-xs font-medium text-slate-500">
                    <th className="py-2.5 px-5">Video File & Output Folder</th>
                    <th className="py-2.5 px-3 text-right">Resolution</th>
                    <th className="py-2.5 px-3 text-right">Frames</th>
                    <th className="py-2.5 px-3 text-right">Status</th>
                    <th className="py-2.5 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 text-sm">
                  {syncedQueue.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50/70 transition-colors">
                      <td className="py-3 px-5">
                        <div id={`queue-name-${item.id}`} className="font-medium text-slate-900">
                          {item.name}
                        </div>
                        <div
                          id={`queue-outdir-${item.id}`}
                          className="mt-0.5 flex items-center gap-1.5 text-xs font-mono text-slate-500"
                        >
                          <FolderOpen className="w-3.5 h-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                          <span id={`queue-outdir-text-${item.id}`} className="truncate max-w-[360px]">
                            {item.outputDir}
                          </span>
                        </div>
                      </td>
                      <td className="py-3 px-3 text-right font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
                        {item.width}x{item.height} · {item.durationSec.toFixed(1)}s
                      </td>
                      <td className="py-3 px-3 text-right font-mono text-xs text-slate-700 tabular-nums whitespace-nowrap">
                        {item.extractedCount}/{item.estimatedFrames}
                      </td>
                      <td className="py-3 px-3 text-right text-xs font-medium whitespace-nowrap">
                        <span
                          id={`queue-status-${item.id}`}
                          className={
                            item.status === 'completed'
                              ? 'text-green-700'
                              : item.status === 'extracting'
                                ? 'text-blue-700'
                                : item.status === 'error'
                                  ? 'text-red-700'
                                  : 'text-slate-500'
                          }
                        >
                          {item.status === 'completed'
                            ? 'Completed'
                            : item.status === 'extracting'
                              ? 'Extracting'
                              : item.status === 'error'
                                ? 'Error'
                                : 'Queued'}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right">
                        <button
                          id={`remove-item-${item.id}`}
                          type="button"
                          disabled={isRunning}
                          aria-label={`Remove ${item.name} from queue`}
                          onClick={() => handleRemoveItem(item.id)}
                          className="p-1.5 text-slate-400 hover:text-red-700 disabled:opacity-40 cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Live In-Place Terminal & Verbose Log Console */}
        <div
          id="terminal-output-panel"
          className="bg-slate-950 border border-slate-800 rounded-lg overflow-hidden text-slate-100"
        >
          <div
            id="terminal-panel-header"
            className="px-4 py-2.5 bg-slate-900 border-b border-slate-800 flex items-center justify-between gap-4"
          >
            <span id="terminal-panel-title" className="text-xs font-mono font-medium text-slate-200">
              Terminal Stream · {config.extractor.progress['batch-single-bar'] ? 'Single Batch Bar [X/Y]' : 'Per-File In-Place Bar'}
            </span>
            <span id="terminal-log-count" className="text-xs font-mono text-slate-400 tabular-nums">
              {visibleLogs.length} log entries
            </span>
          </div>

          <div
            ref={logStreamRef}
            id="terminal-stream-body"
            className="p-4 font-mono text-xs leading-relaxed space-y-1.5 max-h-52 overflow-y-auto"
          >
            {visibleLogs.map((entry) => (
              <div key={entry.id} id={`log-row-${entry.id}`} className="flex gap-2">
                <span id={`log-time-${entry.id}`} className="text-slate-500 shrink-0 tabular-nums">
                  [{entry.timestamp}]
                </span>
                <span
                  id={`log-level-${entry.id}`}
                  className={`shrink-0 font-semibold ${
                    entry.level === 'ERROR'
                      ? 'text-red-400'
                      : entry.level === 'WARN'
                        ? 'text-amber-400'
                        : entry.level === 'DEBUG'
                          ? 'text-slate-400'
                          : 'text-sky-400'
                  }`}
                >
                  [{entry.level === 'WARN' ? 'WARN !' : entry.level === 'ERROR' ? 'ERROR !!' : entry.level}]
                </span>
                <span id={`log-msg-${entry.id}`} className="text-slate-200 break-words">
                  {entry.flag ? `[${entry.flag}] ` : ''}
                  {entry.message}
                </span>
              </div>
            ))}

            {completedBarLines.map((barLine, idx) => (
              <div
                key={`done-bar-${idx}`}
                id={`completed-bar-line-${idx}`}
                className="text-emerald-400 whitespace-pre overflow-x-auto tabular-nums"
              >
                {barLine}
              </div>
            ))}
          </div>

          {activeTerminalLine && (
            <div
              id="active-inplace-progress-bar"
              data-testid="active-progress-line"
              className="px-4 py-2.5 bg-slate-900/90 border-t border-slate-800 font-mono text-xs text-sky-300 font-medium whitespace-pre overflow-x-auto tabular-nums"
            >
              {activeTerminalLine}
            </div>
          )}
        </div>

        {/* Extracted High-Resolution JPEG Contact Sheet */}
        <div
          id="extracted-frames-panel"
          className="bg-white border border-slate-200 rounded-lg overflow-hidden"
        >
          <div
            id="extracted-frames-header"
            className="px-5 py-3.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3"
          >
            <div id="extracted-frames-title-group" className="flex items-center gap-3">
              <h2 id="extracted-frames-heading" className="text-sm font-semibold text-slate-900">
                Extracted High-Resolution JPEGs
              </h2>
              <span id="extracted-frames-count" className="text-xs text-slate-500 tabular-nums">
                {frames.length} frame{frames.length === 1 ? '' : 's'}
                {frames.length > 0
                  ? ` · ${formatBytes(frames.reduce((sum, f) => sum + f.sizeBytes, 0))}`
                  : ''}
              </span>
            </div>

            <button
              id="download-frames-zip-btn"
              type="button"
              onClick={handleExportFramesZip}
              disabled={frames.length === 0 || isExportingZip}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-medium text-slate-800 bg-white border border-slate-300 hover:bg-slate-50 disabled:opacity-40 rounded-md whitespace-nowrap cursor-pointer"
            >
              <Archive className="w-3.5 h-3.5" aria-hidden="true" />
              <span id="download-frames-zip-label">
                {isExportingZip ? 'Building ZIP...' : 'Export JPEGs (.zip)'}
              </span>
            </button>
          </div>

          {frames.length === 0 ? (
            <div id="empty-frames-state" className="px-6 py-10 text-center">
              <p id="empty-frames-text" className="text-sm text-slate-500">
                Run Start Extraction to decode video frames into full-resolution JPEG images organized by video filename.
              </p>
            </div>
          ) : (
            <div
              id="extracted-frames-grid"
              data-testid="extracted-frames-grid"
              className="p-5 grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4"
            >
              {frames.map((frame) => (
                <button
                  key={frame.id}
                  id={`frame-card-${frame.id}`}
                  type="button"
                  onClick={() => setSelectedFrame(frame)}
                  className="group text-left border border-slate-200 rounded-md overflow-hidden hover:border-blue-600 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-blue-700"
                >
                  <div
                    id={`frame-thumb-wrap-${frame.id}`}
                    className="aspect-video bg-slate-900 overflow-hidden"
                  >
                    <img
                      src={frame.dataUrl}
                      alt={`${frame.filename} extracted at ${frame.timestampSec.toFixed(2)}s`}
                      className="w-full h-full object-cover group-hover:scale-[1.02] transition-transform duration-150"
                    />
                  </div>
                  <div id={`frame-meta-${frame.id}`} className="p-2.5 bg-white">
                    <p
                      id={`frame-filename-${frame.id}`}
                      className="text-xs font-mono font-medium text-slate-900 truncate"
                    >
                      {frame.folderName}/{frame.filename}
                    </p>
                    <p
                      id={`frame-specs-${frame.id}`}
                      className="mt-1 text-xs text-slate-500 font-mono tabular-nums"
                    >
                      {frame.width}x{frame.height} · {formatBytes(frame.sizeBytes)} · Q{frame.quality}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* High-Resolution Frame Inspection Lightbox */}
      {selectedFrame && (
        <div
          id="frame-lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={`Preview ${selectedFrame.filename}`}
          className="fixed inset-0 z-50 bg-slate-950/75 flex items-center justify-center p-4 sm:p-8"
          onClick={() => setSelectedFrame(null)}
        >
          <div
            id="frame-lightbox-content"
            className="bg-white rounded-lg max-w-4xl w-full overflow-hidden border border-slate-200"
            onClick={(e) => e.stopPropagation()}
          >
            <div
              id="frame-lightbox-header"
              className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between gap-4"
            >
              <div id="frame-lightbox-title-wrap">
                <h3 id="frame-lightbox-title" className="text-sm font-mono font-semibold text-slate-900">
                  {selectedFrame.folderName}/{selectedFrame.filename}
                </h3>
                <p id="frame-lightbox-meta" className="text-xs text-slate-500 font-mono tabular-nums">
                  {selectedFrame.width}x{selectedFrame.height} · {formatBytes(selectedFrame.sizeBytes)} · JPEG Quality {selectedFrame.quality} · Timestamp {selectedFrame.timestampSec.toFixed(2)}s
                </p>
              </div>
              <div id="frame-lightbox-actions" className="flex items-center gap-3">
                <a
                  id="download-single-jpeg-link"
                  href={selectedFrame.dataUrl}
                  download={selectedFrame.filename}
                  className="px-3 py-1.5 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-md"
                >
                  Save JPEG
                </a>
                <button
                  id="close-lightbox-btn"
                  type="button"
                  aria-label="Close frame preview"
                  onClick={() => setSelectedFrame(null)}
                  className="p-1.5 text-slate-500 hover:text-slate-900 cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>
            <div id="frame-lightbox-image-wrap" className="bg-slate-950 p-4 flex justify-center">
              <img
                src={selectedFrame.dataUrl}
                alt={selectedFrame.filename}
                className="max-h-[70vh] w-auto object-contain"
              />
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
