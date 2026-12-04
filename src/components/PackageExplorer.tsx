import { useMemo, useState } from 'react';
import { Check, Copy, Download, FileCode2 } from 'lucide-react';
import { PACKAGE_FILES, PackageFileEntry } from '../data/packageFiles';

interface PackageExplorerProps {
  onDownloadPackage: () => void;
  isDownloading: boolean;
}

const CATEGORIES: PackageFileEntry['category'][] = [
  'Docs & Anchor',
  'Packaging & Config',
  'Python CLI Package',
  'Setup & Context Menu Scripts',
  'Tests',
];

export function PackageExplorer({
  onDownloadPackage,
  isDownloading,
}: PackageExplorerProps) {
  const [selectedPath, setSelectedPath] = useState<string>('AGENTS.md');
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const selectedFile = useMemo(
    () => PACKAGE_FILES.find((f) => f.path === selectedPath) ?? PACKAGE_FILES[0],
    [selectedPath],
  );

  const handleCopy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // ignore if clipboard blocked
    }
    setCopiedKey(key);
    setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 1800);
  };

  const handleDownloadSingleFile = (entry: PackageFileEntry) => {
    const blob = new Blob([entry.content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = entry.path.split('/').pop() || entry.path;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <section
      id="package-explorer-workspace"
      className="max-w-[1400px] mx-auto px-4 sm:px-6 py-6 space-y-6"
    >
      {/* Quick Setup & Pip Packaging Strip */}
      <div
        id="setup-packaging-strip"
        className="bg-white border border-slate-200 rounded-lg p-5 grid grid-cols-1 md:grid-cols-3 gap-5"
      >
        <div id="setup-windows-col" className="space-y-1.5">
          <h2 id="setup-windows-heading" className="text-xs font-semibold text-slate-900">
            01. Windows Setup & Explorer Menu
          </h2>
          <pre
            id="setup-windows-cmd"
            className="p-2.5 text-xs font-mono bg-slate-950 text-slate-100 rounded whitespace-pre-wrap break-all"
          >
            .\scripts\install.ps1 -WithContextMenu
          </pre>
          <p id="setup-windows-desc" className="text-xs text-slate-500">
            Installs requirements.txt, registers fbf (+ hidden aliases), and adds "Process with Frame by Frame".
          </p>
        </div>

        <div id="setup-posix-col" className="space-y-1.5">
          <h2 id="setup-posix-heading" className="text-xs font-semibold text-slate-900">
            02. macOS / Linux Terminal Setup
          </h2>
          <pre
            id="setup-posix-cmd"
            className="p-2.5 text-xs font-mono bg-slate-950 text-slate-100 rounded whitespace-pre-wrap break-all"
          >
            chmod +x scripts/install.sh && ./scripts/install.sh
          </pre>
          <p id="setup-posix-desc" className="text-xs text-slate-500">
            Installs dependencies via pip and verifies FFmpeg / OpenCV with fbf doctor.
          </p>
        </div>

        <div id="setup-pip-col" className="space-y-1.5">
          <h2 id="setup-pip-heading" className="text-xs font-semibold text-slate-900">
            03. Build Wheel for PyPI / pip
          </h2>
          <pre
            id="setup-pip-cmd"
            className="p-2.5 text-xs font-mono bg-slate-950 text-slate-100 rounded whitespace-pre-wrap break-all"
          >
            python -m build && pip install dist/*.whl
          </pre>
          <p id="setup-pip-desc" className="text-xs text-slate-500">
            PEP 621 pyproject.toml + setup.py ready for wheel packaging and twine distribution.
          </p>
        </div>
      </div>

      {/* File Tree + Live Source Viewer */}
      <div
        id="package-browser-layout"
        className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start"
      >
        <aside
          id="package-file-tree"
          className="lg:col-span-4 bg-white border border-slate-200 rounded-lg p-4 space-y-4"
        >
          <div id="package-tree-header" className="pb-3 border-b border-slate-200 flex items-center justify-between gap-2">
            <div id="package-tree-title-wrap">
              <h1 id="package-tree-heading" className="text-sm font-semibold text-slate-900">
                Python CLI Repository
              </h1>
              <p id="package-tree-count" className="text-xs text-slate-500 tabular-nums">
                {PACKAGE_FILES.length} files synced from workspace
              </p>
            </div>
            <button
              id="package-tree-zip-btn"
              type="button"
              onClick={onDownloadPackage}
              disabled={isDownloading}
              className="px-3 py-1.5 text-xs font-medium text-white bg-blue-700 hover:bg-blue-800 rounded-md whitespace-nowrap cursor-pointer"
            >
              {isDownloading ? 'Zipping...' : 'Export ZIP'}
            </button>
          </div>

          <div id="package-categories-list" className="space-y-4">
            {CATEGORIES.map((category) => {
              const items = PACKAGE_FILES.filter((f) => f.category === category);
              return (
                <div
                  key={category}
                  id={`pkg-cat-${category.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                  className="space-y-1"
                >
                  <p
                    id={`pkg-cat-title-${category.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`}
                    className="px-2 text-xs font-semibold text-slate-500"
                  >
                    {category}
                  </p>
                  {items.map((item) => {
                    const isSelected = item.path === selectedFile.path;
                    return (
                      <button
                        key={item.path}
                        id={`pkg-file-btn-${item.path.replace(/[^a-z0-9]+/gi, '-')}`}
                        type="button"
                        onClick={() => setSelectedPath(item.path)}
                        className={`w-full text-left px-2.5 py-2 rounded-md text-xs font-mono flex items-center gap-2 transition-colors cursor-pointer ${
                          isSelected
                            ? 'bg-blue-50 text-blue-800 font-semibold'
                            : 'text-slate-700 hover:bg-slate-100'
                        }`}
                      >
                        <FileCode2 className="w-3.5 h-3.5 shrink-0 opacity-75" aria-hidden="true" />
                        <span
                          id={`pkg-file-label-${item.path.replace(/[^a-z0-9]+/gi, '-')}`}
                          className="truncate"
                        >
                          {item.path}
                        </span>
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </aside>

        {/* Code Viewer */}
        <div
          id="package-source-viewer"
          className="lg:col-span-8 bg-white border border-slate-200 rounded-lg overflow-hidden"
        >
          <div
            id="source-viewer-header"
            className="px-5 py-3.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3"
          >
            <div id="source-viewer-meta">
              <h2
                id="source-viewer-filename"
                data-testid="active-package-filename"
                className="text-sm font-mono font-semibold text-slate-900"
              >
                {selectedFile.path}
              </h2>
              <p id="source-viewer-desc" className="mt-0.5 text-xs text-slate-500">
                {selectedFile.description} · {selectedFile.content.split('\n').length} lines
              </p>
            </div>
            <div id="source-viewer-actions" className="flex items-center gap-2">
              <button
                id="copy-source-file-btn"
                type="button"
                onClick={() => void handleCopy(selectedFile.path, selectedFile.content)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md cursor-pointer"
              >
                {copiedKey === selectedFile.path ? (
                  <Check className="w-3.5 h-3.5 text-green-700" aria-hidden="true" />
                ) : (
                  <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                )}
                <span id="copy-source-file-label">
                  {copiedKey === selectedFile.path ? 'Copied' : 'Copy File'}
                </span>
              </button>
              <button
                id="download-source-file-btn"
                type="button"
                onClick={() => handleDownloadSingleFile(selectedFile)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-300 hover:bg-slate-50 rounded-md cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" aria-hidden="true" />
                <span id="download-source-file-label">Save</span>
              </button>
            </div>
          </div>

          <pre
            id="source-viewer-code"
            className="p-4 text-xs font-mono leading-relaxed bg-slate-950 text-slate-100 overflow-x-auto max-h-[640px] overflow-y-auto"
          >
            {selectedFile.content}
          </pre>
        </div>
      </div>
    </section>
  );
}
