import JSZip from 'jszip';

import agentsMd from '../../AGENTS.md?raw';
import versionsMd from '../../VERSIONS.md?raw';
import readmeMd from '../../README.md?raw';
import requirementsTxt from '../../requirements.txt?raw';
import requirementsEnhanceTxt from '../../requirements-enhance.txt?raw';
import pyprojectToml from '../../pyproject.toml?raw';
import setupPy from '../../setup.py?raw';
import configExampleJson from '../../config.example.json?raw';
import exifExampleJson from '../../exif.example.json?raw';
import modelsManifestJson from '../../models/manifest.json?raw';

import fbfInitPy from '../../fbf/__init__.py?raw';
import fbfMainPy from '../../fbf/__main__.py?raw';

import initPy from '../../framesieve/__init__.py?raw';
import mainPy from '../../framesieve/__main__.py?raw';
import configPy from '../../framesieve/config.py?raw';
import checkpointPy from '../../framesieve/checkpoint.py?raw';
import metadataPy from '../../framesieve/metadata.py?raw';
import downloaderPy from '../../framesieve/downloader.py?raw';
import enhancerPy from '../../framesieve/enhancer.py?raw';
import loggerPy from '../../framesieve/logger.py?raw';
import progressPy from '../../framesieve/progress.py?raw';
import extractorPy from '../../framesieve/extractor.py?raw';
import winContextPy from '../../framesieve/win_context.py?raw';
import cliPy from '../../framesieve/cli.py?raw';

import installPs1 from '../../scripts/install.ps1?raw';
import installSh from '../../scripts/install.sh?raw';
import installContextMenuPs1 from '../../scripts/install_context_menu.ps1?raw';
import uninstallContextMenuPs1 from '../../scripts/uninstall_context_menu.ps1?raw';
import testFrameSievePy from '../../tests/test_framesieve.py?raw';

export interface PackageFileEntry {
  path: string;
  category: 'Docs & Anchor' | 'Packaging & Config' | 'Python CLI Package' | 'Setup & Context Menu Scripts' | 'Tests';
  language: string;
  description: string;
  content: string;
}

export const PACKAGE_FILES: PackageFileEntry[] = [
  {
    path: 'AGENTS.md',
    category: 'Docs & Anchor',
    language: 'markdown',
    description: 'Master project anchor guide, architecture overview, and repository map.',
    content: agentsMd,
  },
  {
    path: 'VERSIONS.md',
    category: 'Docs & Anchor',
    language: 'markdown',
    description: 'Version history and changelog (+0.0.1 patch increment log).',
    content: versionsMd,
  },
  {
    path: 'README.md',
    category: 'Docs & Anchor',
    language: 'markdown',
    description: 'Complete CLI documentation, gallery-dl config schema, and Windows Explorer instructions.',
    content: readmeMd,
  },
  {
    path: 'requirements.txt',
    category: 'Packaging & Config',
    language: 'text',
    description: 'Python runtime dependencies (Pillow, opencv-python, colorama, yt-dlp).',
    content: requirementsTxt,
  },
  {
    path: 'requirements-enhance.txt',
    category: 'Packaging & Config',
    language: 'text',
    description: 'Optional AI restoration/upscaling extras (PyTorch, Spandrel, Safetensors, NumPy) for -m/--enhance.',
    content: requirementsEnhanceTxt,
  },
  {
    path: 'models/manifest.json',
    category: 'Packaging & Config',
    language: 'json',
    description: 'SHA-256 verified OpenModelDB model catalog (9 models: 8x 1x restoration + 2x upscale).',
    content: modelsManifestJson,
  },
  {
    path: 'pyproject.toml',
    category: 'Packaging & Config',
    language: 'toml',
    description: 'PEP 621 pip packaging metadata with framesieve and framesieve-context console scripts.',
    content: pyprojectToml,
  },
  {
    path: 'setup.py',
    category: 'Packaging & Config',
    language: 'python',
    description: 'Backwards-compatible setuptools shim for legacy pip environments.',
    content: setupPy,
  },
  {
    path: 'config.example.json',
    category: 'Packaging & Config',
    language: 'json',
    description: 'Default gallery-dl-inspired configuration template.',
    content: configExampleJson,
  },
  {
    path: 'exif.example.json',
    category: 'Packaging & Config',
    language: 'json',
    description: 'Sample EXIF metadata schema file using native {tags} for -E / --exif.',
    content: exifExampleJson,
  },
  {
    path: 'fbf/__init__.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Frame by Frame (`fbf`) namespace exposing app name, primary CLI name, and hidden aliases.',
    content: fbfInitPy,
  },
  {
    path: 'fbf/__main__.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Enables `python -m fbf` direct module execution.',
    content: fbfMainPy,
  },
  {
    path: 'framesieve/__init__.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Package version, app identity, and hidden CLI alias constants.',
    content: initPy,
  },
  {
    path: 'framesieve/__main__.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Enables `python -m framesieve` execution.',
    content: mainPy,
  },
  {
    path: 'framesieve/cli.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'CLI parser with -h/--help, -v/--verbose, subcommands, and dual -o/-- override parser.',
    content: cliPy,
  },
  {
    path: 'framesieve/config.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Gallery-dl config discovery, deep merging, alias resolution, and output folder templating.',
    content: configPy,
  },
  {
    path: 'framesieve/checkpoint.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'OS-temp queue manager (%TEMP%/fbf), structured v2 auto-save checkpoint (argv Object + vids Array), and YouTube [id] prefix helpers.',
    content: checkpointPy,
  },
  {
    path: 'framesieve/metadata.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'FFprobe metadata extractor (-K / --get-metadata) and lossless JPEG EXIF APP1 writer (-E / --exif).',
    content: metadataPy,
  },
  {
    path: 'framesieve/downloader.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'YouTube URL parser, server redirect verifier (http://, www., bare domain.tld / yt.be), and yt-dlp downloader with 10 Hz bitrate progress bar.',
    content: downloaderPy,
  },
  {
    path: 'framesieve/enhancer.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Optional OpenModelDB neural-network restoration & 2x upscaling pipeline (Spandrel + PyTorch) with strict ordered execution.',
    content: enhancerPy,
  },
  {
    path: 'framesieve/extractor.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'High-resolution JPEG extraction engine (FFmpeg primary + OpenCV/Pillow fallback).',
    content: extractorPy,
  },
  {
    path: 'framesieve/progress.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'In-place single-line progress bar supporting per-file and unified [X/Y] batch modes.',
    content: progressPy,
  },
  {
    path: 'framesieve/logger.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Progress-safe structured logger with warning flags ([WARN !], [ERROR !!]) and file logging.',
    content: loggerPy,
  },
  {
    path: 'framesieve/win_context.py',
    category: 'Python CLI Package',
    language: 'python',
    description: 'Windows Explorer registry installer, .reg generator, and multi-file IPC batch coordinator.',
    content: winContextPy,
  },
  {
    path: 'scripts/install.ps1',
    category: 'Setup & Context Menu Scripts',
    language: 'powershell',
    description: 'One-click Windows PowerShell installer (venv/pip + optional context menu).',
    content: installPs1,
  },
  {
    path: 'scripts/install.sh',
    category: 'Setup & Context Menu Scripts',
    language: 'bash',
    description: 'macOS & Linux setup script for requirements.txt and editable pip installation.',
    content: installSh,
  },
  {
    path: 'scripts/install_context_menu.ps1',
    category: 'Setup & Context Menu Scripts',
    language: 'powershell',
    description: 'Standalone Windows Explorer context menu registry installer.',
    content: installContextMenuPs1,
  },
  {
    path: 'scripts/uninstall_context_menu.ps1',
    category: 'Setup & Context Menu Scripts',
    language: 'powershell',
    description: 'Standalone Windows Explorer context menu registry remover.',
    content: uninstallContextMenuPs1,
  },
  {
    path: 'tests/test_framesieve.py',
    category: 'Tests',
    language: 'python',
    description: 'Unit & live FFmpeg end-to-end integration test suite.',
    content: testFrameSievePy,
  },
];

export async function downloadCliPackageZip(customConfigJson?: string): Promise<void> {
  const zip = new JSZip();
  const root = zip.folder('frame-by-frame-cli');
  if (!root) return;

  for (const file of PACKAGE_FILES) {
    root.file(file.path, file.content);
  }
  if (customConfigJson) {
    root.file('config.json', customConfigJson);
  }

  const blob = await zip.generateAsync({ type: 'blob' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = 'fbf-frame-by-frame-cli.zip';
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
