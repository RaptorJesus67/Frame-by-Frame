import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_CONFIG,
  formatConfigJson,
  formatFrameFilename,
  getRecommendedMaxWorkers,
  resolveOutputFolderDisplay,
  validateConfig,
} from './configSchema';
import {
  CLI_HELP_EXTENDED_TEXT,
  CLI_HELP_SIMPLE_TEXT,
  CLI_HIDDEN_ALIASES,
  CLI_PRIMARY_COMMAND,
  buildCliCommand,
  buildOpenConfigCommand,
  formatTerminalProgressLine,
} from './cliBuilder';
import { generateWindowsInstallReg, generateWindowsUninstallReg } from './regGenerator';

test('exposes fbf as primary CLI command with hidden aliases and required defaults', () => {
  assert.equal(CLI_PRIMARY_COMMAND, 'fbf');
  assert.deepEqual([...CLI_HIDDEN_ALIASES], ['framebyframe', 'frame-by-frame', 'frame-bf']);
  assert.equal(DEFAULT_CONFIG.extractor.recursive, true);
  assert.equal(DEFAULT_CONFIG.extractor.progress['batch-single-bar'], true);
  assert.equal(DEFAULT_CONFIG.extractor.overwrite, true);
  assert.equal(DEFAULT_CONFIG.extractor.fps, 5);
  assert.equal(DEFAULT_CONFIG.extractor['jpeg-quality'], 90);
  assert.equal(DEFAULT_CONFIG.extractor.chroma, 2);
  assert.equal(DEFAULT_CONFIG.extractor.cpu, 0);
  assert.equal(DEFAULT_CONFIG.extractor.filename, '{filename}-frame-{index:04d}.{extension}');
  assert.equal(DEFAULT_CONFIG.batch.workers, 4);
});

test('computes recommended #max-workers (total - 4, min 4) and formats both comment lines above batch.workers', () => {
  assert.equal(getRecommendedMaxWorkers(4), 4);
  assert.equal(getRecommendedMaxWorkers(8), 4);
  assert.equal(getRecommendedMaxWorkers(16), 12);
  assert.equal(getRecommendedMaxWorkers(32), 28);

  const jsonText = formatConfigJson(DEFAULT_CONFIG, 12);
  const expectedBlock =
    '    "#max-workers": "12 max CPU threads available for your PC (Your CPU\'s total threads - 4) [4 minimum]",\n' +
    '    "#max-workers": "DO NOT GO ABOVE THIS UNLESS YOU KNOW WHAT YOU\'RE DOING",\n' +
    '    "workers": 4,';
  assert.ok(jsonText.includes(expectedBlock));
  const parsed = JSON.parse(jsonText);
  assert.equal(parsed.batch.workers, 4);
});

test('builds -c and --config commands for opening config in OS default editor', () => {
  assert.equal(buildOpenConfigCommand('powershell', false), 'fbf --config');
  assert.equal(buildOpenConfigCommand('cmd', true), 'fbf -c');
  assert.equal(
    buildOpenConfigCommand('bash', true, 'my config.json', 'frame-bf'),
    "frame-bf -c 'my config.json'",
  );
});

test('resolves active-directory output folder to <video_dir>/<stem>', () => {
  const out = resolveOutputFolderDisplay('interview_take04.mp4', 'D:\\Footage\\Day2', DEFAULT_CONFIG);
  assert.equal(out, 'D:\\Footage\\Day2\\interview_take04');
});

test('formats frame filenames with default {filename}-frame-{index:04d}.{extension}', () => {
  const name = formatFrameFilename('drone_pass.mov', 42, DEFAULT_CONFIG);
  assert.equal(name, 'drone_pass-frame-0042.jpg');
});

test('validates jpeg quality, fps, chroma, cpu, and threads constraints', () => {
  const valid = validateConfig(DEFAULT_CONFIG, 8);
  assert.equal(valid.length, 0);

  const bad = structuredClone(DEFAULT_CONFIG);
  bad.extractor['jpeg-quality'] = 120;
  bad.extractor.fps = 0;
  bad.batch.workers = 32;
  const issues = validateConfig(bad, 8);
  assert.equal(issues.length, 3);
});

test('builds CLI commands across all 3 styles (-o, --, single-letter) and -v/-vv/-vvv', () => {
  const cfg = structuredClone(DEFAULT_CONFIG);
  cfg.extractor.fps = 10;
  cfg.extractor['jpeg-quality'] = 95;
  cfg.extractor.chroma = 1;
  cfg.extractor['chroma-subsampling'] = '4:2:2';
  cfg.extractor.cpu = 'gpu';
  cfg.extractor['get-metadata'] = true;
  cfg.extractor.exif = 'exif.example.json';
  cfg.output.log.file = 'output.txt';
  cfg.batch.workers = 2;

  const dashO = buildCliCommand(cfg, {
    shell: 'powershell',
    overrideStyle: 'dash-o',
    inputTargets: ['clip 01.mp4'],
    configFilePath: 'config.json',
    verboseLevel: 1,
  });
  assert.match(dashO, /^fbf -c config\.json/);
  assert.match(dashO, /-o extractor\.cpu gpu/);
  assert.match(dashO, /-o extractor\.fps 10/);
  assert.match(dashO, /-o extractor\.jpeg-quality 95/);
  assert.match(dashO, /-o extractor\.chroma 1/);
  assert.match(dashO, /-o extractor\.get-metadata true/);
  assert.match(dashO, /-o extractor\.exif exif\.example\.json/);
  assert.match(dashO, /-o output\.log\.file output\.txt/);
  assert.match(dashO, /-o batch\.workers 2/);
  assert.match(dashO, /-v "clip 01\.mp4"/);

  const doubleDash = buildCliCommand(cfg, {
    shell: 'cmd',
    overrideStyle: 'double-dash',
    inputTargets: ['*.mp4'],
    configFilePath: '',
    verboseLevel: 2,
  });
  assert.match(doubleDash, /--cpu gpu/);
  assert.match(doubleDash, /--fps 10/);
  assert.match(doubleDash, /--jpeg-quality 95/);
  assert.match(doubleDash, /--chroma 1/);
  assert.match(doubleDash, /--get-metadata/);
  assert.match(doubleDash, /--exif exif\.example\.json/);
  assert.match(doubleDash, /--output-log output\.txt/);
  assert.match(doubleDash, /--threads 2/);
  assert.match(doubleDash, /--debug \*\.mp4/);

  const singleLetter = buildCliCommand(cfg, {
    shell: 'bash',
    overrideStyle: 'single-letter',
    inputTargets: ['clip.mp4'],
    configFilePath: 'config.json',
    verboseLevel: 3,
  });
  assert.match(singleLetter, /^fbf -c config\.json/);
  assert.match(singleLetter, /-C gpu/);
  assert.match(singleLetter, /-f 10/);
  assert.match(singleLetter, /-q 95/);
  assert.match(singleLetter, /-k 1/);
  assert.match(singleLetter, /-K/);
  assert.match(singleLetter, /-E exif\.example\.json/);
  assert.match(singleLetter, /-l/);
  assert.match(singleLetter, /-t 2/);
  assert.match(singleLetter, /-vvv clip\.mp4/);
});

test('exposes both simplistic (-h) and vivid detailed (-H / --help-ext) reference texts', () => {
  assert.match(CLI_HELP_SIMPLE_TEXT, /v1\.0\.2/);
  assert.match(CLI_HELP_SIMPLE_TEXT, /-m, --enhance MODELS/);
  assert.match(CLI_HELP_SIMPLE_TEXT, /-H, --help-ext/);
  assert.match(CLI_HELP_EXTENDED_TEXT, /Detailed Reference \(-H \/ --help-ext\)/);
  assert.match(CLI_HELP_EXTENDED_TEXT, /decompression,denoise,upscale/);
  assert.ok(CLI_HELP_EXTENDED_TEXT.length > CLI_HELP_SIMPLE_TEXT.length);
});

test('emits ordered OpenModelDB enhancement models across -o, --enhance, and -m', () => {
  const cfg = structuredClone(DEFAULT_CONFIG);
  cfg.extractor.enhance = ['dehalftone', 'colorize', 'upscale'];

  const single = buildCliCommand(cfg, {
    shell: 'bash',
    overrideStyle: 'single-letter',
    inputTargets: ['reel.mp4'],
    configFilePath: '',
    verboseLevel: 0,
  });
  assert.match(single, /-m dehalftone,colorize,upscale reel\.mp4$/);

  const longCmd = buildCliCommand(cfg, {
    shell: 'powershell',
    overrideStyle: 'double-dash',
    inputTargets: ['reel.mp4'],
    configFilePath: '',
    verboseLevel: 0,
  });
  assert.match(longCmd, /--enhance dehalftone,colorize,upscale reel\.mp4$/);

  const dashO = buildCliCommand(cfg, {
    shell: 'cmd',
    overrideStyle: 'dash-o',
    inputTargets: ['reel.mp4'],
    configFilePath: '',
    verboseLevel: 0,
  });
  assert.match(dashO, /-o extractor\.enhance dehalftone,colorize,upscale reel\.mp4$/);
});

test('formats in-place batch [X/Y] and per-file progress lines accurately', () => {
  const batchLine = formatTerminalProgressLine({
    fileIndex: 2,
    totalFiles: 4,
    filename: 'broll_city.mp4',
    currentFrames: 5,
    totalFrames: 10,
    fpsSpeed: 42.3,
    etaSeconds: 12,
    batchSingleBar: true,
    barWidth: 20,
    ascii: true,
  });
  assert.match(batchLine, /^\[2\/4\] broll_city\.mp4/);
  assert.match(batchLine, /37\.5%/);
  assert.match(batchLine, /\(5\/10 frames\)/);
  assert.match(batchLine, /ETA 00:12/);
});

test('generates valid Windows Explorer install and uninstall .reg files for Frame by Frame', () => {
  const settings = {
    label: 'Process with Frame by Frame',
    scope: 'hkcu' as const,
    shell: 'wt' as const,
    keepOpen: true,
    debounceMs: 350,
    extensions: ['mp4', 'mkv'],
    executablePath: 'fbf-context',
  };
  const reg = generateWindowsInstallReg(settings);
  assert.match(reg, /Windows Registry Editor Version 5\.00/);
  assert.match(reg, /@="Process with Frame by Frame"/);
  assert.match(reg, /"MultiSelectModel"="Player"/);
  assert.match(reg, /SystemFileAssociations\\\.mp4\\shell\\FrameByFrame/);

  const uninst = generateWindowsUninstallReg(settings);
  assert.match(uninst, /\[-HKEY_CURRENT_USER\\Software\\Classes\\SystemFileAssociations\\\.mkv\\shell\\FrameByFrame\]/);
});
