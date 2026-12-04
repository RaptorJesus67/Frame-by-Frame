import JSZip from 'jszip';
import {
  FrameSieveConfig,
  formatFrameFilename,
  resolveOutputFolderDisplay,
  splitStemAndExt,
} from './configSchema';

export interface QueuedVideoItem {
  id: string;
  name: string;
  activeDir: string;
  sizeBytes: number;
  durationSec: number;
  sourceFps: number;
  width: number;
  height: number;
  sourceType: 'file' | 'demo';
  file?: File;
  demoScene?: 'architectural' | 'telemetry' | 'coastal';
  status: 'queued' | 'extracting' | 'completed' | 'error';
  extractedCount: number;
  estimatedFrames: number;
  outputDir: string;
  error?: string;
}

export interface ExtractedFrame {
  id: string;
  videoId: string;
  videoName: string;
  folderName: string;
  filename: string;
  timestampSec: number;
  width: number;
  height: number;
  sizeBytes: number;
  quality: number;
  dataUrl: string;
  blob: Blob;
}

export interface LogEntry {
  id: string;
  timestamp: string;
  level: 'DEBUG' | 'INFO' | 'WARN' | 'ERROR';
  flag?: string;
  message: string;
}

export const INITIAL_DEMO_QUEUE: QueuedVideoItem[] = [
  {
    id: 'demo-clip-1',
    name: 'studio_product_orbit_4k.mp4',
    activeDir: 'D:\\Media\\Shoots\\Q4_Hardware',
    sizeBytes: 48_420_112,
    durationSec: 4.0,
    sourceFps: 24,
    width: 1920,
    height: 1080,
    sourceType: 'demo',
    demoScene: 'architectural',
    status: 'queued',
    extractedCount: 0,
    estimatedFrames: 4,
    outputDir: 'D:\\Media\\Shoots\\Q4_Hardware\\studio_product_orbit_4k',
  },
  {
    id: 'demo-clip-2',
    name: 'coastal_drone_survey.mov',
    activeDir: 'D:\\Media\\Shoots\\Q4_Hardware',
    sizeBytes: 71_904_832,
    durationSec: 5.0,
    sourceFps: 30,
    width: 1920,
    height: 1080,
    sourceType: 'demo',
    demoScene: 'coastal',
    status: 'queued',
    extractedCount: 0,
    estimatedFrames: 5,
    outputDir: 'D:\\Media\\Shoots\\Q4_Hardware\\coastal_drone_survey',
  },
];

export function estimateFramesForItem(item: QueuedVideoItem, config: FrameSieveConfig): number {
  const interval = config.extractor['frame-interval'];
  const totalSource = Math.max(1, Math.round(item.durationSec * item.sourceFps));
  if (interval !== null && interval >= 1) {
    return Math.max(1, Math.ceil(totalSource / interval));
  }
  if (config.extractor.fps === 'native') {
    // Cap browser demo extraction safely to 24 frames to avoid memory exhaustion in browser tab
    return item.sourceType === 'demo' ? Math.min(18, totalSource) : Math.min(120, totalSource);
  }
  const targetFps = Math.max(0.1, Number(config.extractor.fps) || 1);
  const rawCount = Math.max(1, Math.ceil(item.durationSec * targetFps));
  return Math.min(item.sourceType === 'demo' ? 20 : 180, rawCount);
}

export async function probeUploadedVideoFile(file: File, config: FrameSieveConfig): Promise<QueuedVideoItem> {
  const activeDir = 'C:\\Users\\ActiveDirectory';
  const url = URL.createObjectURL(file);
  try {
    const metadata = await new Promise<{ duration: number; width: number; height: number }>(
      (resolve, reject) => {
        const video = document.createElement('video');
        video.preload = 'metadata';
        video.muted = true;
        video.onloadedmetadata = () => {
          resolve({
            duration: Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 3.0,
            width: video.videoWidth || 1280,
            height: video.videoHeight || 720,
          });
        };
        video.onerror = () => reject(new Error(`Unable to read video metadata for ${file.name}`));
        video.src = url;
      },
    );

    const item: QueuedVideoItem = {
      id: `upload-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      name: file.name,
      activeDir,
      sizeBytes: file.size,
      durationSec: metadata.duration,
      sourceFps: 30,
      width: metadata.width,
      height: metadata.height,
      sourceType: 'file',
      file,
      status: 'queued',
      extractedCount: 0,
      estimatedFrames: 1,
      outputDir: resolveOutputFolderDisplay(file.name, activeDir, config),
    };
    item.estimatedFrames = estimateFramesForItem(item, config);
    return item;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function renderDemoFrameCanvas(
  canvas: HTMLCanvasElement,
  scene: 'architectural' | 'telemetry' | 'coastal',
  frameIdx: number,
  totalFrames: number,
  timestampSec: number,
  videoName: string,
): void {
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const w = canvas.width;
  const h = canvas.height;
  const t = totalFrames > 1 ? (frameIdx - 1) / (totalFrames - 1) : 0;

  if (scene === 'architectural') {
    // Crisp high-res architectural light-study still frame
    const grad = ctx.createLinearGradient(0, 0, w, h);
    grad.addColorStop(0, '#0f172a');
    grad.addColorStop(0.55, '#1e293b');
    grad.addColorStop(1, '#334155');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    // Sweeping sunlit architectural louvers that advance cleanly each frame
    ctx.strokeStyle = 'rgba(226, 232, 240, 0.14)';
    ctx.lineWidth = 2;
    for (let i = -4; i < 16; i++) {
      const x = i * 95 + t * 140;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x + 260, h);
      ctx.stroke();
    }

    // Center brushed aluminum optical lens / hardware geometry
    const cx = w * (0.42 + t * 0.16);
    const cy = h * 0.5;
    const rad = Math.min(w, h) * 0.24;

    const ringGrad = ctx.createRadialGradient(cx - 40, cy - 40, 12, cx, cy, rad);
    ringGrad.addColorStop(0, '#f8fafc');
    ringGrad.addColorStop(0.5, '#94a3b8');
    ringGrad.addColorStop(0.85, '#1e3a8a');
    ringGrad.addColorStop(1, '#0f172a');
    ctx.fillStyle = ringGrad;
    ctx.beginPath();
    ctx.arc(cx, cy, rad, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = '#60a5fa';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(cx, cy, rad * 0.68, t * Math.PI, t * Math.PI + Math.PI * 1.35);
    ctx.stroke();

    // Precision grid crosshair
    ctx.strokeStyle = 'rgba(248, 250, 252, 0.22)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(cx - rad * 1.4, cy);
    ctx.lineTo(cx + rad * 1.4, cy);
    ctx.moveTo(cx, cy - rad * 1.3);
    ctx.lineTo(cx, cy + rad * 1.3);
    ctx.stroke();
  } else {
    // High-res coastal aerial drone horizon sweep
    const sky = ctx.createLinearGradient(0, 0, 0, h * 0.56);
    sky.addColorStop(0, '#1e3a8a');
    sky.addColorStop(0.65, '#3b82f6');
    sky.addColorStop(1, '#bae6fd');
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, w, h * 0.56);

    const sea = ctx.createLinearGradient(0, h * 0.56, 0, h);
    sea.addColorStop(0, '#0c4a6e');
    sea.addColorStop(1, '#0f172a');
    ctx.fillStyle = sea;
    ctx.fillRect(0, h * 0.56, w, h * 0.44);

    // Moving headland ridge silhouettes across the frame sequence
    ctx.fillStyle = '#1e293b';
    ctx.beginPath();
    ctx.moveTo(0, h * 0.56);
    const shift = t * 180;
    ctx.lineTo(w * 0.18 - shift * 0.3, h * 0.42);
    ctx.lineTo(w * 0.38 - shift * 0.4, h * 0.49);
    ctx.lineTo(w * 0.62 - shift * 0.25, h * 0.37);
    ctx.lineTo(w * 0.85 - shift * 0.2, h * 0.46);
    ctx.lineTo(w, h * 0.43);
    ctx.lineTo(w, h * 0.56);
    ctx.closePath();
    ctx.fill();

    // Water shimmer lines
    ctx.fillStyle = 'rgba(224, 242, 254, 0.26)';
    for (let row = 0; row < 14; row++) {
      const y = h * 0.59 + row * 18;
      const barW = 140 + row * 24;
      const barX = w * 0.5 - barW / 2 + Math.sin(row + t * 5) * 32;
      ctx.fillRect(barX, y, barW, 3);
    }
  }

  // Clean subtle camera timecode burn-in bottom-left so frames are visibly distinct
  ctx.fillStyle = 'rgba(15, 23, 42, 0.72)';
  ctx.fillRect(28, h - 68, 430, 40);
  ctx.fillStyle = '#f8fafc';
  ctx.font = '600 18px "JetBrains Mono", monospace';
  ctx.fillText(
    `${videoName}  TC 00:00:${timestampSec.toFixed(2).padStart(5, '0')}  F#${String(frameIdx).padStart(3, '0')}`,
    42,
    h - 42,
  );
}

async function canvasToJpegBlob(canvas: HTMLCanvasElement, quality100: number): Promise<Blob> {
  const q = Math.max(0.05, Math.min(1, quality100 / 100));
  return new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error('Browser failed to encode JPEG frame.'));
          return;
        }
        resolve(blob);
      },
      'image/jpeg',
      q,
    );
  });
}

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('Failed to read JPEG blob.'));
    reader.readAsDataURL(blob);
  });
}

export interface ExtractVideoCallbacks {
  onFrame: (frame: ExtractedFrame, currentCount: number, totalExpected: number) => void;
  onLog: (level: LogEntry['level'], message: string, flag?: string) => void;
  shouldCancel: () => boolean;
}

export async function extractFramesFromQueuedItem(
  item: QueuedVideoItem,
  config: FrameSieveConfig,
  callbacks: ExtractVideoCallbacks,
): Promise<ExtractedFrame[]> {
  const expected = estimateFramesForItem(item, config);
  const quality = Math.max(1, Math.min(100, Math.round(config.extractor['jpeg-quality'])));
  const { stem } = splitStemAndExt(item.name);
  const folderName = (config.extractor.directory?.[0] || '{stem}').replace(/\{stem\}/g, stem);
  const frames: ExtractedFrame[] = [];

  if (config.extractor.fps !== 'native' && Number(config.extractor.fps) > item.sourceFps) {
    callbacks.onLog(
      'WARN',
      `Requested FPS (${config.extractor.fps}) exceeds source rate (${item.sourceFps} fps) for ${item.name}; duplicate frames may occur.`,
      'UPSAMPLE-FPS',
    );
  }

  // Real HTML5 <video> extraction path when user uploaded an actual file
  if (item.sourceType === 'file' && item.file) {
    const url = URL.createObjectURL(item.file);
    try {
      const video = document.createElement('video');
      video.muted = true;
      video.playsInline = true;
      video.crossOrigin = 'anonymous';
      video.src = url;

      await new Promise<void>((resolve, reject) => {
        video.onloadeddata = () => resolve();
        video.onerror = () => reject(new Error(`Codec decode failed for ${item.name}`));
      });

      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth || item.width;
      canvas.height = video.videoHeight || item.height;
      const ctx = canvas.getContext('2d');
      if (!ctx) throw new Error('Could not acquire 2D canvas context.');

      const stepSec = expected > 1 ? item.durationSec / expected : 0;

      for (let idx = 1; idx <= expected; idx++) {
        if (callbacks.shouldCancel()) break;
        const ts = Math.min(Math.max(0, item.durationSec - 0.05), (idx - 1) * stepSec);
        await new Promise<void>((resolve) => {
          const onSeeked = () => {
            video.removeEventListener('seeked', onSeeked);
            resolve();
          };
          video.addEventListener('seeked', onSeeked);
          video.currentTime = ts;
        });

        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        const blob = await canvasToJpegBlob(canvas, quality);
        const dataUrl = await blobToDataUrl(blob);
        const filename = formatFrameFilename(item.name, idx, config);

        const extracted: ExtractedFrame = {
          id: `${item.id}-f-${idx}`,
          videoId: item.id,
          videoName: item.name,
          folderName,
          filename,
          timestampSec: ts,
          width: canvas.width,
          height: canvas.height,
          sizeBytes: blob.size,
          quality,
          dataUrl,
          blob,
        };
        frames.push(extracted);
        callbacks.onFrame(extracted, idx, expected);
      }
      return frames;
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  // Deterministic high-resolution Canvas JPEG generation for built-in demo batch
  const canvas = document.createElement('canvas');
  canvas.width = 1280;
  canvas.height = 720;
  const stepSec = expected > 1 ? item.durationSec / expected : 0;

  for (let idx = 1; idx <= expected; idx++) {
    if (callbacks.shouldCancel()) break;
    const ts = (idx - 1) * stepSec;
    renderDemoFrameCanvas(
      canvas,
      item.demoScene || 'architectural',
      idx,
      expected,
      ts,
      item.name,
    );
    const blob = await canvasToJpegBlob(canvas, quality);
    const dataUrl = await blobToDataUrl(blob);
    const filename = formatFrameFilename(item.name, idx, config);

    const extracted: ExtractedFrame = {
      id: `${item.id}-f-${idx}`,
      videoId: item.id,
      videoName: item.name,
      folderName,
      filename,
      timestampSec: ts,
      width: canvas.width,
      height: canvas.height,
      sizeBytes: blob.size,
      quality,
      dataUrl,
      blob,
    };
    frames.push(extracted);
    callbacks.onFrame(extracted, idx, expected);
    // Subtle real-time pacing so user sees the in-place terminal progress bar updating live
    await new Promise((r) => setTimeout(r, 90));
  }

  return frames;
}

export async function downloadExtractedFramesZip(frames: ExtractedFrame[]): Promise<void> {
  const zip = new JSZip();
  for (const frame of frames) {
    zip.file(`${frame.folderName}/${frame.filename}`, frame.blob);
  }
  const archive = await zip.generateAsync({ type: 'blob' });
  const url = URL.createObjectURL(archive);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `fbf-extracted-${frames.length}-jpegs.zip`;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
