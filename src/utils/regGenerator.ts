import { WindowsShell } from './configSchema';

export interface ContextMenuSettings {
  label: string;
  scope: 'hkcu' | 'hklm';
  shell: WindowsShell;
  keepOpen: boolean;
  debounceMs: number;
  extensions: string[];
  executablePath: string;
}

function escapeReg(value: string): string {
  return value.replace(/\\/g, '\\\\').replace(/"/g, '\\"');
}

export function generateWindowsInstallReg(settings: ContextMenuSettings): string {
  const root =
    settings.scope === 'hklm'
      ? 'HKEY_LOCAL_MACHINE\\SOFTWARE\\Classes'
      : 'HKEY_CURRENT_USER\\Software\\Classes';
  const labelEsc = escapeReg(settings.label.trim() || 'Process with Frame by Frame');
  const exe = settings.executablePath.trim() || 'fbf-context';
  const commandEsc = escapeReg(`"${exe}" "%1"`);

  const lines: string[] = [
    'Windows Registry Editor Version 5.00',
    '',
    `; Frame by Frame (fbf) Windows Explorer Context Menu (${settings.scope.toUpperCase()})`,
    `; Multi-file selection coordinator opens 1 ${settings.shell.toUpperCase()} window (debounce: ${settings.debounceMs}ms)`,
    '',
  ];

  const cleanExts = settings.extensions
    .map((e) => e.trim().replace(/^\./, '').toLowerCase())
    .filter(Boolean);

  const targets = [
    ...cleanExts.map((ext) => `SystemFileAssociations\\.${ext}`),
    'Directory',
  ];

  for (const target of targets) {
    const base = `${root}\\${target}\\shell\\FrameByFrame`;
    lines.push(`[${base}]`);
    lines.push(`@="${labelEsc}"`);
    lines.push(`"Icon"="shell32.dll,115"`);
    lines.push(`"MultiSelectModel"="Player"`);
    lines.push('');
    lines.push(`[${base}\\command]`);
    lines.push(`@="${commandEsc}"`);
    lines.push('');
  }

  return lines.join('\n');
}

export function generateWindowsUninstallReg(settings: ContextMenuSettings): string {
  const root =
    settings.scope === 'hklm'
      ? 'HKEY_LOCAL_MACHINE\\SOFTWARE\\Classes'
      : 'HKEY_CURRENT_USER\\Software\\Classes';

  const cleanExts = settings.extensions
    .map((e) => e.trim().replace(/^\./, '').toLowerCase())
    .filter(Boolean);

  const lines: string[] = [
    'Windows Registry Editor Version 5.00',
    '',
    `; Remove Frame by Frame (fbf) Context Menu (${settings.scope.toUpperCase()})`,
    '',
  ];

  for (const ext of cleanExts) {
    lines.push(`[-${root}\\SystemFileAssociations\\.${ext}\\shell\\FrameByFrame]`);
  }
  lines.push(`[-${root}\\Directory\\shell\\FrameByFrame]`);
  lines.push('');
  return lines.join('\n');
}

export interface FileManagerPreset {
  name: string;
  integrationType: string;
  command: string;
  notes: string;
}

export function getThirdPartyFileManagerPresets(settings: ContextMenuSettings): FileManagerPreset[] {
  const pauseHint = settings.keepOpen ? '' : ' --no-keep-open';
  return [
    {
      name: 'Windows Explorer (10 / 11)',
      integrationType: 'HKCU Registry + MultiSelectModel=Player',
      command: `"${settings.executablePath || 'fbf-context'}" "%1"`,
      notes: `Collects simultaneous file clicks within ${settings.debounceMs}ms into one ${settings.shell.toUpperCase()} window.`,
    },
    {
      name: 'Directory Opus',
      integrationType: 'Custom Context Menu Action',
      command: `fbf --batch-single-bar -v {allfilepath$}${pauseHint}`,
      notes: 'Passes every selected file path in a single invocation without needing IPC debouncing.',
    },
    {
      name: 'Total Commander',
      integrationType: 'Button Bar / Start Menu Command',
      command: `fbf --batch-single-bar -v --batch-file "%L"${pauseHint}`,
      notes: 'Uses %L temporary UTF-8 list file containing all highlighted video files.',
    },
    {
      name: 'XYplorer',
      integrationType: 'User-Defined Command (UDC)',
      command: `run "fbf --batch-single-bar -v <get selecteditemspathnames>"`,
      notes: 'Runs directly against all currently highlighted items in the active pane.',
    },
    {
      name: 'Files App & OneCommander',
      integrationType: 'Native Windows Shell Association',
      command: `fbf context-menu install --scope ${settings.scope} --label "${settings.label}"`,
      notes: 'Automatically inherits HKCU SystemFileAssociations shell entries.',
    },
  ];
}
