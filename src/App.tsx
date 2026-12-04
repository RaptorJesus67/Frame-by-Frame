import { useState } from 'react';
import { TopBar, WorkspaceTab } from './components/TopBar';
import { ExtractorWorkspace } from './components/ExtractorWorkspace';
import { ConfigCliStudio } from './components/ConfigCliStudio';
import { ContextMenuPanel } from './components/ContextMenuPanel';
import { PackageExplorer } from './components/PackageExplorer';
import { DEFAULT_CONFIG, FrameSieveConfig, formatConfigJson } from './utils/configSchema';
import { downloadCliPackageZip } from './data/packageFiles';

export default function App() {
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('extractor');
  const [config, setConfig] = useState<FrameSieveConfig>(() => structuredClone(DEFAULT_CONFIG));
  const [isDownloadingPackage, setIsDownloadingPackage] = useState(false);

  const handleDownloadCliPackage = async () => {
    if (isDownloadingPackage) return;
    setIsDownloadingPackage(true);
    try {
      await downloadCliPackageZip(formatConfigJson(config));
    } finally {
      setIsDownloadingPackage(false);
    }
  };

  return (
    <div id="app-shell" className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <TopBar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        onDownloadPackage={() => void handleDownloadCliPackage()}
        isDownloading={isDownloadingPackage}
      />

      <main id="app-main-viewport" className="flex-1">
        {activeTab === 'extractor' && (
          <ExtractorWorkspace config={config} onChangeConfig={setConfig} />
        )}
        {activeTab === 'config' && (
          <ConfigCliStudio config={config} onChangeConfig={setConfig} />
        )}
        {activeTab === 'context-menu' && (
          <ContextMenuPanel config={config} onChangeConfig={setConfig} />
        )}
        {activeTab === 'package' && (
          <PackageExplorer
            onDownloadPackage={() => void handleDownloadCliPackage()}
            isDownloading={isDownloadingPackage}
          />
        )}
      </main>

      <footer
        id="app-footer"
        className="border-t border-slate-200 bg-white mt-8"
      >
        <div
          id="app-footer-inner"
          className="max-w-[1400px] mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-500"
        >
          <p id="footer-brand-copy">
            Frame by Frame (fbf) · High-resolution JPEG video frame extractor for CMD, PowerShell, and POSIX terminals.
          </p>
          <div id="footer-links" className="flex items-center gap-4">
            <button
              id="footer-open-agents-btn"
              type="button"
              onClick={() => setActiveTab('package')}
              className="text-slate-600 hover:text-slate-900 cursor-pointer"
            >
              AGENTS.md & Source
            </button>
            <span id="footer-sep-1" aria-hidden="true">·</span>
            <button
              id="footer-open-config-btn"
              type="button"
              onClick={() => setActiveTab('config')}
              className="text-slate-600 hover:text-slate-900 cursor-pointer"
            >
              config.json Schema
            </button>
            <span id="footer-sep-2" aria-hidden="true">·</span>
            <button
              id="footer-open-context-btn"
              type="button"
              onClick={() => setActiveTab('context-menu')}
              className="text-slate-600 hover:text-slate-900 cursor-pointer"
            >
              Windows Explorer Menu
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}
