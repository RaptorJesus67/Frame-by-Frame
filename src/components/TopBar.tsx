import { Download } from 'lucide-react';

export type WorkspaceTab = 'extractor' | 'config' | 'context-menu' | 'package';

interface TopBarProps {
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
  onDownloadPackage: () => void;
  isDownloading: boolean;
}

const NAV_ITEMS: Array<{ id: WorkspaceTab; label: string }> = [
  { id: 'extractor', label: 'Extractor' },
  { id: 'config', label: 'Config & CLI' },
  { id: 'context-menu', label: 'Context Menu' },
  { id: 'package', label: 'Package' },
];

export function TopBar({
  activeTab,
  onSelectTab,
  onDownloadPackage,
  isDownloading,
}: TopBarProps) {
  return (
    <header
      id="app-header"
      className="sticky top-0 z-30 bg-white border-b border-slate-200"
    >
      <div
        id="app-header-inner"
        className="max-w-[1400px] mx-auto px-4 sm:px-6 h-12 md:h-14 flex items-center justify-between gap-4 md:gap-8"
      >
        {/* Zone 1: Single-line brand wordmark */}
        <a
          id="brand-wordmark"
          href="#extractor"
          onClick={(e) => {
            e.preventDefault();
            onSelectTab('extractor');
          }}
          className="text-lg font-bold tracking-tight text-slate-900 whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-700"
        >
          Frame by Frame
        </a>

        {/* Zone 2 (Desktop): 4 clean single-line text navigation links */}
        <nav
          id="primary-nav"
          aria-label="Primary workspace navigation"
          className="hidden md:flex items-center gap-7"
        >
          {NAV_ITEMS.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                id={`nav-tab-${item.id}`}
                type="button"
                aria-current={isActive ? 'page' : undefined}
                onClick={() => onSelectTab(item.id)}
                className={`relative py-4 text-sm font-medium whitespace-nowrap shrink-0 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700 ${
                  isActive
                    ? 'text-blue-700 after:absolute after:bottom-0 after:left-0 after:right-0 after:h-0.5 after:bg-blue-700'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </nav>

        {/* Zone 3: Single primary action */}
        <div id="header-primary-action" className="shrink-0">
          <button
            id="download-cli-package-btn"
            type="button"
            onClick={onDownloadPackage}
            disabled={isDownloading}
            className="inline-flex items-center gap-2 px-3.5 sm:px-4 py-1.5 md:py-2 text-xs sm:text-sm font-medium text-white bg-blue-700 hover:bg-blue-800 disabled:opacity-60 rounded-md transition-colors whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
          >
            <Download className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span id="download-cli-package-label" className="hidden sm:inline">
              {isDownloading ? 'Packaging...' : 'Download CLI Package'}
            </span>
            <span id="download-cli-package-label-mobile" className="sm:hidden">
              {isDownloading ? 'Zipping...' : 'Download CLI'}
            </span>
          </button>
        </div>
      </div>

      {/* Compact mobile navigation row (zero clipping, total sticky header height = 88px <= 15% of 844px) */}
      <nav
        id="mobile-primary-nav"
        aria-label="Mobile workspace navigation"
        className="md:hidden border-t border-slate-100 px-4 flex items-center justify-between gap-2 overflow-x-auto"
      >
        {NAV_ITEMS.map((item) => {
          const isActive = activeTab === item.id;
          return (
            <button
              key={`mobile-${item.id}`}
              id={`mobile-nav-tab-${item.id}`}
              type="button"
              aria-current={isActive ? 'page' : undefined}
              onClick={() => onSelectTab(item.id)}
              className={`relative py-2.5 px-1 text-xs font-medium whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
                isActive
                  ? 'text-blue-700 after:absolute after:bottom-0 after:left-0 after:right-0 after:h-0.5 after:bg-blue-700'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </nav>
    </header>
  );
}
