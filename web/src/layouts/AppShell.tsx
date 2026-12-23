import { CalendarDays, Mail, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { CommandPalette } from "../components/CommandPalette";
import { NAV } from "../components/nav";
import { Kbd } from "../components/ui";
import { useSettings } from "../lib/api";
import { useWorkspace } from "../lib/store";

export function AppShell() {
  const [paletteOpen, setPaletteOpen] = useState(false);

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
    <div className="min-h-dvh overflow-x-clip bg-base">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-accent px-3 py-2 text-white focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to Main Content
      </a>

      {/* One bar across the top on every screen. From 1024px it holds the page links too,
          so pages get the full width; phones and tablets keep the bottom tab bar. */}
      <header className="fixed inset-x-0 top-0 z-30 border-b border-line bg-surface/95 backdrop-blur-sm">
        <div className="flex h-12 items-center gap-3 pr-1 pl-4 lg:h-14 lg:gap-6 lg:px-6">
          <Brand />
          <TopNav />
          <div className="ml-auto flex items-center gap-1">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="btn btn-ghost lg:interactive lg:flex lg:h-8 lg:items-center lg:gap-2 lg:rounded-md lg:border lg:border-line lg:bg-base lg:px-2 lg:text-[14px] lg:text-faint lg:hover:border-line-strong lg:hover:text-muted"
              aria-label="Search or jump (Ctrl K)"
            >
              <Search className="size-4 lg:size-3.5" strokeWidth={1.5} aria-hidden="true" />
              <span className="hidden 2xl:inline">Search or jump…</span>
              <span className="hidden gap-0.5 xl:flex">
                <Kbd>Ctrl</Kbd>
                <Kbd>K</Kbd>
              </span>
            </button>
            <Connections />
          </div>
        </div>
      </header>
      <TabBar />

      <main
        id="main"
        tabIndex={-1}
        className="min-w-0 pt-12 pb-[calc(3.5rem+env(safe-area-inset-bottom))] outline-none lg:pt-14 lg:pb-0"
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
      <span className="text-[14px] font-semibold tracking-tight text-ink lg:text-[14px]">
        Sprinto
      </span>
      <span className="text-[13px] text-faint lg:hidden 2xl:inline">Outbound Agent</span>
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
            `interactive relative flex h-14 flex-col items-center justify-center gap-1 text-[10.5px] font-medium tracking-tight ${isActive ? "text-ink" : "text-faint hover:text-muted"}`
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

/** Page links in the top bar from 1024px: short names first, full names once there is room. */
function TopNav() {
  const { ws } = useWorkspace();
  const pending = ws.companies.filter((c) => c.status === "pending").length;
  return (
    <nav aria-label="Main" className="hidden h-full items-stretch gap-1 lg:flex">
      {NAV.map(({ to, label, short, icon: Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === "/"}
          title={label}
          className={({ isActive }) =>
            `interactive relative flex items-center gap-2 px-2 text-[14px] whitespace-nowrap ${
              isActive ? "text-ink" : "text-muted hover:text-ink"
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
              <span className="xl:hidden">{short}</span>
              <span className="hidden xl:inline">{label}</span>
              {to === "/review" && pending > 0 && (
                <span className="num rounded bg-accent-soft px-1.5 text-[12px] text-accent">
                  {pending}
                </span>
              )}
              {isActive && (
                <span className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-accent" aria-hidden="true" />
              )}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

/** Email opens the conversations, calendar opens the booked meetings; the dot shows each connection. */
function Connections() {
  const { data } = useSettings();
  const p = data?.providers;
  const mail = p?.mail || "Email";
  const rows = [
    {
      icon: Mail,
      to: "/replies",
      on: Boolean(p?.mail),
      label: `${mail}: ${p?.mail ? "connected" : "not connected"}. Open replies and conversations`,
      always: true,
    },
    {
      icon: CalendarDays,
      to: "/#meetings",
      on: Boolean(p?.calendar || p?.mail),
      label: `Calendar: ${p?.calendar ? "connected" : p?.mail ? "invites sent by email" : "not connected"}. Open booked meetings`,
      always: false,
    },
  ];
  return (
    <>
      {rows.map(({ icon: Icon, to, on, label, always }) => (
        <Link
          key={to}
          to={to}
          className={`btn btn-ghost ${always ? "" : "hidden lg:inline-flex"}`}
          aria-label={label}
          title={label}
        >
          <span className="relative">
            <Icon className="size-4" strokeWidth={1.5} aria-hidden="true" />
            <span
              className={`absolute -right-0.5 -bottom-0.5 size-1.5 rounded-full ring-2 ring-surface ${on ? "bg-emerald-500" : "bg-zinc-500"}`}
              aria-hidden="true"
            />
          </span>
        </Link>
      ))}
    </>
  );
}
