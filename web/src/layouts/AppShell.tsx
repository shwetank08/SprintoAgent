import {
  CalendarDays,
  ChevronsLeft,
  ChevronsRight,
  Mail,
  Search,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { CommandPalette } from "../components/CommandPalette";
import { NAV } from "../components/nav";
import { Kbd } from "../components/ui";
import { useSettings } from "../lib/api";
import { useWorkspace } from "../lib/store";

const COLLAPSE_KEY = "sprinto-sidebar-collapsed";

export function AppShell() {
  const [collapsed, setCollapsed] = useState(
    () => localStorage.getItem(COLLAPSE_KEY) === "1",
  );
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(
    () => localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0"),
    [collapsed],
  );
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="flex min-h-dvh bg-base">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-accent px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to Main Content
      </a>

      {/* Phones and tablets (the default): a slim top bar and a bottom tab bar. */}
      <header className="fixed inset-x-0 top-0 z-30 flex h-12 items-center justify-between border-b border-line bg-base/95 pr-1 pl-4 backdrop-blur-sm lg:hidden">
        <Brand />
        <div className="flex items-center">
          <MailDot />
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => setPaletteOpen(true)}
            aria-label="Search"
          >
            <Search className="size-4" strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>
      </header>
      <TabBar />

      <aside
        aria-label="Sidebar"
        className={`sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-surface lg:flex ${collapsed ? "w-14" : "w-60"}`}
      >
        <div
          className={`flex h-12 items-center border-b border-line ${collapsed ? "justify-center" : "px-3"}`}
        >
          {collapsed ? (
            <Link
              to="/"
              title="Back to the Live page"
              aria-label="Live page"
              className="rounded-md"
            >
              <BrandMark />
            </Link>
          ) : (
            <Brand />
          )}
        </div>

        <div className="p-2">
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className={`interactive flex h-8 w-full items-center gap-2 rounded-md border border-line bg-base px-2 text-[13px] text-faint hover:border-line-strong hover:text-muted ${
              collapsed ? "justify-center" : ""
            }`}
            aria-label="Search or jump (Ctrl K)"
          >
            <Search
              className="size-3.5 shrink-0"
              strokeWidth={1.5}
              aria-hidden="true"
            />
            <span className={`flex-1 text-left ${collapsed ? "hidden" : ""}`}>
              Search or jump…
            </span>
            <span className={`flex gap-0.5 ${collapsed ? "hidden" : ""}`}>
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
            className={`interactive mt-1 flex h-8 w-full items-center gap-2 rounded-md px-2 text-[12px] text-faint hover:bg-ink/5 hover:text-muted ${collapsed ? "justify-center" : ""}`}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? (
              <ChevronsRight
                className="size-4"
                strokeWidth={1.5}
                aria-hidden="true"
              />
            ) : (
              <ChevronsLeft
                className="size-4"
                strokeWidth={1.5}
                aria-hidden="true"
              />
            )}
            {!collapsed && "Collapse"}
          </button>
        </div>
      </aside>

      <main
        id="main"
        tabIndex={-1}
        className="min-w-0 flex-1 pt-12 pb-[calc(3.5rem+env(safe-area-inset-bottom))] outline-none lg:pt-0 lg:pb-0"
      >
        <Outlet />
      </main>
      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
      />
    </div>
  );
}

function BrandMark() {
  return (
    <span
      className="grid size-6 place-items-center rounded-md bg-accent text-white"
      aria-hidden="true"
    >
      <svg viewBox="0 0 32 32" className="size-4" fill="currentColor">
        <path d="M9 18 15.5 8h5.5l-5.5 7.5H23L16 24H10.5l6-7.5z" />
      </svg>
    </span>
  );
}

/** The logo goes back to the Live page, the Demo Day home screen. */
function Brand() {
  return (
    <Link
      to="/"
      className="flex items-center gap-2 rounded-md"
      translate="no"
      title="Back to the Live page"
    >
      <BrandMark />
      <span className="text-[14px] font-semibold tracking-tight text-ink lg:text-[13px]">
        Sprinto
      </span>
      <span className="text-[12px] text-faint">Outbound Agent</span>
    </Link>
  );
}

/** Bottom tab bar for phones and tablets: every page one thumb-tap away. */
function TabBar() {
  const { ws } = useWorkspace();
  const pending = ws.companies.filter((c) => c.status === "pending").length;
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-6 border-t border-line bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-sm lg:hidden"
    >
      {NAV.map(({ to, label, short, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === "/"}
          aria-label={label}
          className={({ isActive }) =>
            `interactive relative flex h-14 flex-col items-center justify-center gap-1 text-[10px] font-medium ${isActive ? "text-ink" : "text-faint hover:text-muted"}`
          }
        >
          {({ isActive }) => (
            <>
              <Icon
                className={`size-5 ${isActive ? "text-accent" : ""}`}
                strokeWidth={1.5}
                aria-hidden="true"
              />
              <span className="max-w-full truncate px-0.5">{short}</span>
              {to === "/review" && pending > 0 && (
                <span className="num absolute top-1.5 left-1/2 ml-1.5 min-w-4 rounded-full bg-accent px-1 text-center text-[10px] leading-4 text-white">
                  {pending}
                </span>
              )}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

/** Mailbox connection at a glance in the phone header (the sidebar shows it on desktop). */
function MailDot() {
  const { data } = useSettings();
  const on = Boolean(data?.providers?.mail);
  const text = `${data?.providers?.mail || "Email"}: ${on ? "Connected" : "Not connected"}`;
  return (
    <NavLink
      to="/settings?tab=integrations"
      className="btn btn-ghost"
      aria-label={text}
      title={text}
    >
      <span className="relative">
        <Mail className="size-4" strokeWidth={1.5} aria-hidden="true" />
        <span
          className={`absolute -right-0.5 -bottom-0.5 size-1.5 rounded-full ring-2 ring-base ${on ? "bg-emerald-500" : "bg-zinc-500"}`}
          aria-hidden="true"
        />
      </span>
    </NavLink>
  );
}

function Nav({ collapsed }: { collapsed: boolean }) {
  const { ws } = useWorkspace();
  const pending = ws.companies.filter((c) => c.status === "pending").length;
  return (
    <nav aria-label="Main" className="flex flex-col gap-0.5 px-2">
      {NAV.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === "/"}
          title={collapsed ? label : undefined}
          className={({ isActive }) =>
            `interactive flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px] ${collapsed ? "justify-center" : ""} ${
              isActive
                ? "bg-ink/6 text-ink"
                : "text-muted hover:bg-ink/4 hover:text-ink"
            }`
          }
        >
          {({ isActive }) => (
            <>
              <Icon
                className={`size-4 shrink-0 ${isActive ? "text-accent" : ""}`}
                strokeWidth={1.5}
                aria-hidden="true"
              />
              <span className={`flex-1 truncate ${collapsed ? "sr-only" : ""}`}>
                {label}
              </span>
              {to === "/review" && pending > 0 && (
                <span
                  className={`num rounded bg-accent-soft px-1.5 text-[11px] text-accent ${collapsed ? "hidden" : ""}`}
                >
                  {pending}
                </span>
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
    {
      icon: Mail,
      label: p?.mail || "Email",
      on: Boolean(p?.mail),
      state: p?.mail ? "Connected" : "Not connected",
    },
    {
      icon: CalendarDays,
      label: "Calendar",
      on: Boolean(p?.calendar || p?.mail),
      state: p?.calendar
        ? "Connected"
        : p?.mail
          ? "Invites by email"
          : "Not connected",
    },
  ];
  return (
    <div className="flex flex-col gap-0.5">
      {rows.map(({ icon: Icon, label, on, state }) => (
        <NavLink
          to="/settings?tab=integrations"
          key={label}
          title={`${label}: ${state}`}
          className={`interactive flex h-8 items-center gap-2 rounded-md px-2 text-[12px] text-muted hover:bg-ink/4 ${collapsed ? "justify-center" : ""}`}
        >
          <span className="relative">
            <Icon className="size-4" strokeWidth={1.5} aria-hidden="true" />
            <span
              className={`absolute -right-0.5 -bottom-0.5 size-1.5 rounded-full ring-2 ring-surface ${on ? "bg-emerald-500" : "bg-zinc-500"}`}
              aria-hidden="true"
            />
          </span>
          <span className={`flex-1 ${collapsed ? "sr-only" : ""}`}>
            {label}
          </span>
          <span className={`text-faint ${collapsed ? "hidden" : ""}`}>
            {state}
          </span>
        </NavLink>
      ))}
      {p && (
        <div
          className={`flex items-center gap-3 px-2 pt-1.5 text-[11px] text-faint ${collapsed ? "hidden" : ""}`}
        >
          {(["gemini", "hunter", "firecrawl"] as const).map((k) => (
            <span
              key={k}
              className="inline-flex items-center gap-1 capitalize"
              title={`${k}: ${p[k] ? "key set" : "no key"}`}
            >
              <span
                className={`size-1.5 rounded-full ${p[k] ? "bg-emerald-500" : "bg-zinc-600"}`}
                aria-hidden="true"
              />
              {k}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
