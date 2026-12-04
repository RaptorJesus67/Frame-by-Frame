import { useMemo, useState } from 'react';
import { Check, Copy, Download } from 'lucide-react';
import { FrameSieveConfig, WindowsShell } from '../utils/configSchema';
import {
  ContextMenuSettings,
  generateWindowsInstallReg,
  generateWindowsUninstallReg,
  getThirdPartyFileManagerPresets,
} from '../utils/regGenerator';

interface ContextMenuPanelProps {
  config: FrameSieveConfig;
  onChangeConfig: (next: FrameSieveConfig) => void;
}

export function ContextMenuPanel({
  config,
  onChangeConfig,
}: ContextMenuPanelProps) {
  const [scope, setScope] = useState<'hkcu' | 'hklm'>('hkcu');
  const [executablePath, setExecutablePath] = useState('fbf-context');
  const [activeRegTab, setActiveRegTab] = useState<'install' | 'uninstall'>('install');
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const settings: ContextMenuSettings = useMemo(
    () => ({
      label: config.windows['context-menu-label'],
      scope,
      shell: config.windows.shell,
      keepOpen: config.windows['keep-open'],
      debounceMs: config.windows['debounce-ms'],
      extensions: config.extractor.extensions,
      executablePath,
    }),
    [config, scope, executablePath],
  );

  const installRegText = useMemo(() => generateWindowsInstallReg(settings), [settings]);
  const uninstallRegText = useMemo(() => generateWindowsUninstallReg(settings), [settings]);
  const presets = useMemo(() => getThirdPartyFileManagerPresets(settings), [settings]);

  const activeRegContent = activeRegTab === 'install' ? installRegText : uninstallRegText;

  const triggerDownload = (filename: string, content: string) => {
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleCopy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // ignore if clipboard blocked
    }
    setCopiedKey(key);
    setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 1800);
  };

  return (
    <section
      id="context-menu-workspace"
      className="max-w-[1400px] mx-auto px-4 sm:px-6 py-6 space-y-6"
    >
      {/* Top Grid: Settings Form + Live Registry Script */}
      <div id="context-menu-grid" className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <aside
          id="context-menu-settings-panel"
          className="lg:col-span-5 bg-white border border-slate-200 rounded-lg p-5 space-y-5"
        >
          <div id="context-menu-header" className="pb-4 border-b border-slate-200">
            <h1 id="context-menu-heading" className="text-lg font-semibold text-slate-900">
              Windows Explorer Context Menu
            </h1>
            <p id="context-menu-desc" className="mt-1 text-sm text-slate-600">
              Adds right-click multi-file batch processing to Windows Explorer, Files App, OneCommander, Directory Opus, and Total Commander.
            </p>
          </div>

          <div id="context-menu-fields" className="space-y-4">
            <div id="ctx-label-field" className="space-y-1">
              <label htmlFor="ctx-menu-label" className="block text-xs font-semibold text-slate-700">
                Context Menu Label
              </label>
              <input
                id="ctx-menu-label"
                type="text"
                value={config.windows['context-menu-label']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    windows: { ...config.windows, 'context-menu-label': e.target.value },
                  })
                }
                className="w-full px-3 py-2 text-sm bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
              />
            </div>

            <div id="ctx-scope-shell-row" className="grid grid-cols-2 gap-3">
              <div id="ctx-scope-field" className="space-y-1">
                <label htmlFor="ctx-scope-select" className="block text-xs font-semibold text-slate-700">
                  Registry Scope
                </label>
                <select
                  id="ctx-scope-select"
                  value={scope}
                  onChange={(e) => setScope(e.target.value as 'hkcu' | 'hklm')}
                  className="w-full px-3 py-2 text-xs bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
                >
                  <option value="hkcu">Current User (HKCU · No UAC)</option>
                  <option value="hklm">All Users (HKLM · Admin)</option>
                </select>
              </div>

              <div id="ctx-shell-field" className="space-y-1">
                <label htmlFor="ctx-shell-select" className="block text-xs font-semibold text-slate-700">
                  Target Terminal
                </label>
                <select
                  id="ctx-shell-select"
                  value={config.windows.shell}
                  onChange={(e) =>
                    onChangeConfig({
                      ...config,
                      windows: { ...config.windows, shell: e.target.value as WindowsShell },
                    })
                  }
                  className="w-full px-3 py-2 text-xs bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
                >
                  <option value="wt">Windows Terminal (wt.exe)</option>
                  <option value="powershell">PowerShell (pwsh / powershell)</option>
                  <option value="cmd">Command Prompt (cmd.exe)</option>
                </select>
              </div>
            </div>

            <div id="ctx-debounce-exe-row" className="grid grid-cols-2 gap-3">
              <div id="ctx-debounce-field" className="space-y-1">
                <label htmlFor="ctx-debounce-input" className="block text-xs font-semibold text-slate-700">
                  Multi-Select Debounce (ms)
                </label>
                <input
                  id="ctx-debounce-input"
                  type="number"
                  min={100}
                  max={2000}
                  step={50}
                  value={config.windows['debounce-ms']}
                  onChange={(e) =>
                    onChangeConfig({
                      ...config,
                      windows: {
                        ...config.windows,
                        'debounce-ms': Math.max(100, Number.parseInt(e.target.value, 10) || 350),
                      },
                    })
                  }
                  className="w-full px-3 py-2 text-xs font-mono tabular-nums bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
                />
              </div>

              <div id="ctx-exe-field" className="space-y-1">
                <label htmlFor="ctx-exe-input" className="block text-xs font-semibold text-slate-700">
                  Launcher Command
                </label>
                <input
                  id="ctx-exe-input"
                  type="text"
                  value={executablePath}
                  onChange={(e) => setExecutablePath(e.target.value)}
                  className="w-full px-3 py-2 text-xs font-mono bg-white border border-slate-300 rounded-md focus:outline-none focus:border-blue-700"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
              <input
                id="ctx-keep-open-chk"
                type="checkbox"
                checked={config.windows['keep-open']}
                onChange={(e) =>
                  onChangeConfig({
                    ...config,
                    windows: { ...config.windows, 'keep-open': e.target.checked },
                  })
                }
                className="accent-blue-700"
              />
              <span id="ctx-keep-open-label">Keep terminal open after extraction summary finishes</span>
            </label>
          </div>

          {/* Multi-file IPC Explanation */}
          <div
            id="multiselect-architecture-box"
            className="pt-4 border-t border-slate-200 space-y-2"
          >
            <h2 id="multiselect-arch-heading" className="text-xs font-semibold text-slate-900">
              How Simultaneous Multi-File Selection Works
            </h2>
            <p id="multiselect-arch-step1" className="text-xs text-slate-600 leading-relaxed">
              01. Selecting N videos in Explorer invokes <code className="font-mono">fbf-context "%1"</code> per file.
            </p>
            <p id="multiselect-arch-step2" className="text-xs text-slate-600 leading-relaxed">
              02. Each process atomically appends its path to <code className="font-mono">%TEMP%\fbf_batch_queue</code>; one elected leader waits{' '}
              <span id="multiselect-debounce-readout" className="font-mono tabular-nums">
                {config.windows['debounce-ms']}ms
              </span>.
            </p>
            <p id="multiselect-arch-step3" className="text-xs text-slate-600 leading-relaxed">
              03. The leader launches one {config.windows.shell.toUpperCase()} terminal window running{' '}
              <code className="font-mono">fbf --batch-file &lt;manifest&gt;</code> for all N files together.
            </p>
          </div>

          <div id="context-menu-downloads" className="pt-4 border-t border-slate-200 flex flex-wrap gap-2">
            <button
              id="download-install-reg-btn"
              type="button"
              onClick={() =>
                triggerDownload('fbf_install_context_menu.reg', installRegText)
              }
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-md whitespace-nowrap cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              <span id="download-install-reg-label">Download Install .reg</span>
            </button>
            <button
              id="download-uninstall-reg-btn"
              type="button"
              onClick={() =>
                triggerDownload('fbf_uninstall_context_menu.reg', uninstallRegText)
              }
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md whitespace-nowrap cursor-pointer"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              <span id="download-uninstall-reg-label">Download Uninstall .reg</span>
            </button>
          </div>
        </aside>

        {/* Live Registry Preview */}
        <div
          id="reg-preview-panel"
          className="lg:col-span-7 bg-white border border-slate-200 rounded-lg overflow-hidden"
        >
          <div
            id="reg-preview-header"
            className="px-5 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3"
          >
            <div
              id="reg-tab-group"
              role="group"
              aria-label="Registry script view"
              className="flex items-center gap-1 p-1 bg-slate-100 rounded-md"
            >
              <button
                id="reg-tab-install"
                type="button"
                onClick={() => setActiveRegTab('install')}
                className={`px-3 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                  activeRegTab === 'install'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Install Registry (.reg)
              </button>
              <button
                id="reg-tab-uninstall"
                type="button"
                onClick={() => setActiveRegTab('uninstall')}
                className={`px-3 py-1.5 text-xs font-medium rounded transition-colors whitespace-nowrap cursor-pointer ${
                  activeRegTab === 'uninstall'
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                Uninstall Registry (.reg)
              </button>
            </div>

            <button
              id="copy-reg-btn"
              type="button"
              onClick={() => void handleCopy('reg', activeRegContent)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md cursor-pointer"
            >
              {copiedKey === 'reg' ? (
                <Check className="w-3.5 h-3.5 text-green-700" aria-hidden="true" />
              ) : (
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              <span id="copy-reg-label">{copiedKey === 'reg' ? 'Copied' : 'Copy .reg'}</span>
            </button>
          </div>

          <pre
            id="reg-preview-code"
            data-testid="reg-preview-code"
            className="p-4 text-xs font-mono leading-relaxed bg-slate-950 text-slate-100 overflow-x-auto max-h-[460px] overflow-y-auto"
          >
            {activeRegContent}
          </pre>
        </div>
      </div>

      {/* Third-Party File Manager Integrations Table */}
      <div
        id="third-party-managers-panel"
        className="bg-white border border-slate-200 rounded-lg overflow-hidden"
      >
        <div
          id="third-party-managers-header"
          className="px-5 py-3.5 border-b border-slate-200"
        >
          <h2 id="third-party-managers-heading" className="text-sm font-semibold text-slate-900">
            Windows Explorer & Third-Party File Manager Commands
          </h2>
          <p id="third-party-managers-desc" className="mt-0.5 text-xs text-slate-500">
            Ready-to-paste multi-file selection commands for alternative Windows file explorers.
          </p>
        </div>

        <div id="third-party-table-wrap" className="overflow-x-auto">
          <table id="third-party-managers-table" className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-xs font-medium text-slate-500">
                <th className="py-2.5 px-5">File Manager</th>
                <th className="py-2.5 px-4">Integration Method</th>
                <th className="py-2.5 px-4">Multi-File Command</th>
                <th className="py-2.5 px-4 text-right">Copy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 text-xs">
              {presets.map((preset) => (
                <tr key={preset.name} className="hover:bg-slate-50/70">
                  <td className="py-3 px-5 font-medium text-slate-900 whitespace-nowrap">
                    {preset.name}
                  </td>
                  <td className="py-3 px-4 text-slate-600">{preset.integrationType}</td>
                  <td className="py-3 px-4">
                    <code className="font-mono text-slate-900 break-all">{preset.command}</code>
                    <p id={`preset-note-${preset.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`} className="mt-1 text-slate-500">
                      {preset.notes}
                    </p>
                  </td>
                  <td className="py-3 px-4 text-right whitespace-nowrap">
                    <button
                      id={`copy-preset-${preset.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                      type="button"
                      onClick={() => void handleCopy(preset.name, preset.command)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded cursor-pointer"
                    >
                      {copiedKey === preset.name ? 'Copied' : 'Copy'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
