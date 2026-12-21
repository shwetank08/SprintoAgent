import { CalendarDays, ChevronsLeft, ChevronsRight, Mail, Menu, Search, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { CommandPalette } from '../components/CommandPalette';
import { NAV } from '../components/nav';
import { Kbd } from '../components/ui';
import { useSettings } from '../lib/api';
import { useWorkspace } from '../lib/store';

const COLLAPSE_KEY = 'sprinto-sidebar-collapsed';

export function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === '1');
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const location = useLocation();

  useEffect(() => localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0'), [collapsed]);
  useEffect(() => setMobileOpen(false), [location.pathname]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <div className="flex min-h-dvh bg-base">
      <a href="#main" className="sr-only z-50 rounded-md bg-accent px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        Skip to Main Content
      </a>

      {/* Mobile top bar */}
      <div className="fixed inset-x-0 top-0 z-30 flex h-12 items-center justify-between border-b border-line bg-base/95 px-3 lg:hidden">
        <button type="button" className="btn btn-ghost h-8 px-2" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
          <Menu className="size-4" strokeWidth={1.5} aria-hidden="true" />
        </button>
        <Brand />
        <button type="button" className="btn btn-ghost h-8 px-2" onClick={() => setPaletteOpen(true)} aria-label="Search">
          <Search className="size-4" strokeWidth={1.5} aria-hidden="true" />
        </button>
      </div>
      {mobileOpen && <div className="fixed inset-0 z-40 bg-black/60 lg:hidden" onClick={() => setMobileOpen(false)} aria-hidden="true" />}

      <aside
        aria-label="Sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex flex-col border-r border-line bg-surface lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0 ${
          collapsed ? 'lg:w-14' : 'lg:w-60'
        } w-60 ${mobileOpen ? 'translate-x-0' : '-translate-x-full'}`}
      >
        <div className={`flex h-12 items-center border-b border-line ${collapsed ? 'lg:justify-center' : 'justify-between px-3'}`}>
          <span className={collapsed ? 'lg:hidden' : ''}>
            <Brand />
          </span>
          {collapsed && <BrandMark />}
          <button type="button" className="btn btn-ghost h-7 px-1.5 lg:hidden" onClick={() => setMobileOpen(false)} aria-label="Close navigation">
            <X className="size-4" strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>

        <div className="p-2">
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className={`interactive flex h-8 w-full items-center gap-2 rounded-md border border-line bg-base px-2 text-[13px] text-faint hover:border-line-strong hover:text-muted ${
              collapsed ? 'lg:justify-center' : ''
            }`}
            aria-label="Search or jump (Ctrl K)"
          >
            <Search className="size-3.5 shrink-0" strokeWidth={1.5} aria-hidden="true" />
            <span className={`flex-1 text-left ${collapsed ? 'lg:hidden' : ''}`}>Search or jump…</span>
            <span className={`flex gap-0.5 ${collapsed ? 'lg:hidden' : ''}`}>
              <Kbd>Ctrl</Kbd>
              <Kbd>K</Kbd>
            </span>
          </button>
        </div>

        <Nav collapsed={collapsed} />

        <div className="mt-auto border-t border-line p-2">
          <Integrations collapsed={collapsed} />
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            className={`interactive mt-1 hidden h-8 w-full items-center gap-2 rounded-md px-2 text-[12px] text-faint hover:bg-white/5 hover:text-muted lg:flex ${collapsed ? 'justify-center' : ''}`}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronsRight className="size-4" strokeWidth={1.5} aria-hidden="true" /> : <ChevronsLeft className="size-4" strokeWidth={1.5} aria-hidden="true" />}
            {!collapsed && 'Collapse'}
          </button>
        </div>
      </aside>

      <main id="main" tabIndex={-1} className="min-w-0 flex-1 pt-12 outline-none lg:pt-0">
        <Outlet />
      </main>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}

function BrandMark() {
  return (
    <span className="grid size-6 place-items-center rounded-md bg-accent text-white" aria-hidden="true">
      <svg viewBox="0 0 32 32" className="size-4" fill="currentColor">
        <path d="M9 18 15.5 8h5.5l-5.5 7.5H23L16 24H10.5l6-7.5z" />
      </svg>
    </span>
  );
}

function Brand() {
  return (
    <span className="flex items-center gap-2" translate="no">
      <BrandMark />
      <span className="text-[13px] font-semibold tracking-tight text-ink">Sprinto</span>
      <span className="text-[12px] text-faint">Outbound Agent</span>
    </span>
  );
}

function Nav({ collapsed }: { collapsed: boolean }) {
  const { ws } = useWorkspace();
  const pending = ws.companies.filter((c) => c.status === 'pending').length;
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5 px-2">
      {NAV.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === '/'}
          title={collapsed ? label : undefined}
          className={({ isActive }) =>
            `interactive flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px] ${collapsed ? 'lg:justify-center' : ''} ${
              isActive ? 'bg-white/6 text-ink' : 'text-muted hover:bg-white/4 hover:text-ink'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <Icon className={`size-4 shrink-0 ${isActive ? 'text-accent' : ''}`} strokeWidth={1.5} aria-hidden="true" />
              <span className={`flex-1 truncate ${collapsed ? 'lg:sr-only' : ''}`}>{label}</span>
              {to === '/review' && pending > 0 && (
                <span className={`num rounded bg-accent-soft px-1.5 text-[11px] text-indigo-200 ${collapsed ? 'lg:hidden' : ''}`}>{pending}</span>
              )}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

function Integrations({ collapsed }: { collapsed: boolean }) {
  const { data } = useSettings();
  const p = data?.providers;
  const rows = [
    { icon: Mail, label: 'Gmail', on: Boolean(p?.gmail), state: p?.gmail ? 'Connected' : 'Not connected' },
    { icon: CalendarDays, label: 'Calendar', on: Boolean(p?.calendar), state: p?.calendar ? 'Connected' : 'Not connected' },
  ];
  return (
    <div className="flex flex-col gap-0.5">
      {rows.map(({ icon: Icon, label, on, state }) => (
        <NavLink
          to="/settings?tab=integrations"
          key={label}
          title={`${label}: ${state}`}
          className={`interactive flex h-8 items-center gap-2 rounded-md px-2 text-[12px] text-muted hover:bg-white/4 ${collapsed ? 'lg:justify-center' : ''}`}
        >
          <span className="relative">
            <Icon className="size-4" strokeWidth={1.5} aria-hidden="true" />
            <span className={`absolute -right-0.5 -bottom-0.5 size-1.5 rounded-full ring-2 ring-surface ${on ? 'bg-emerald-400' : 'bg-zinc-500'}`} aria-hidden="true" />
          </span>
          <span className={`flex-1 ${collapsed ? 'lg:sr-only' : ''}`}>{label}</span>
          <span className={`text-faint ${collapsed ? 'lg:hidden' : ''}`}>{state}</span>
        </NavLink>
      ))}
      {p && (
        <div className={`flex items-center gap-3 px-2 pt-1.5 text-[11px] text-faint ${collapsed ? 'lg:hidden' : ''}`}>
          {(['gemini', 'hunter', 'firecrawl'] as const).map((k) => (
            <span key={k} className="inline-flex items-center gap-1 capitalize" title={`${k}: ${p[k] ? 'key set' : 'no key'}`}>
              <span className={`size-1.5 rounded-full ${p[k] ? 'bg-emerald-400' : 'bg-zinc-600'}`} aria-hidden="true" />
              {k}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
