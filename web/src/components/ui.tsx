// Small shared building blocks: status pills, score bars, headers, empty states, keyboard hints.
import { CircleHelp, type LucideIcon } from 'lucide-react';
import { useId, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { Tone } from '../lib/format';

const tones: Record<Tone, string> = {
  emerald: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  amber: 'bg-amber-50 text-amber-900 ring-amber-200',
  rose: 'bg-rose-50 text-rose-800 ring-rose-200',
  zinc: 'bg-stone-100 text-stone-700 ring-stone-200',
  indigo: 'bg-accent-soft text-accent ring-accent/25',
};

export function Pill({ tone = 'zinc', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex h-5 shrink-0 items-center gap-1 rounded px-1.5 text-[11px] font-medium whitespace-nowrap ring-1 ring-inset ${tones[tone]}`}>
      {children}
    </span>
  );
}

/** A small "?" that shows a plain-language explanation on hover, focus or tap (on phones, as a note above the tab bar). */
export function Info({ children, label = 'What does this mean?' }: { children: ReactNode; label?: string }) {
  const id = useId();
  return (
    <span className="group relative inline-flex align-middle">
      <button type="button" aria-label={label} aria-describedby={id} className="interactive -m-1 grid size-6 place-items-center rounded-full text-faint hover:text-accent focus-visible:text-accent">
        <CircleHelp className="size-3.5" strokeWidth={1.75} aria-hidden="true" />
      </button>
      <span
        id={id}
        role="tooltip"
        className="pointer-events-none invisible fixed inset-x-4 bottom-20 z-50 rounded-lg bg-ink px-3 py-2 lg:absolute lg:inset-x-auto lg:bottom-auto lg:top-full lg:left-1/2 lg:mt-1.5 lg:w-64 lg:-translate-x-1/2 text-[12px] leading-5 font-normal text-white opacity-0 shadow-lg transition-opacity group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100"
      >
        {children}
      </span>
    </span>
  );
}

export function ScoreBar({ score, compact = false }: { score: number; compact?: boolean }) {
  const tone = score >= 70 ? 'bg-emerald-500' : score >= 40 ? 'bg-amber-400' : 'bg-rose-400';
  return (
    <span className="inline-flex items-center gap-2">
      <span className="num w-7 text-right text-ink">{score}</span>
      {!compact && (
        <span className="relative h-1 w-16 overflow-hidden rounded-full bg-ink/8" aria-hidden="true">
          <span className={`absolute inset-y-0 left-0 rounded-full ${tone}`} style={{ width: `${Math.max(0, Math.min(100, score))}%` }} />
        </span>
      )}
    </span>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3 border-b border-line px-4 py-4 sm:px-5 lg:px-8">
      <div className="min-w-0">
        <h1 className="text-[20px] font-semibold text-ink lg:text-[17px]">{title}</h1>
        {description && <p className="mt-0.5 text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Section({ title, aside, children, className = '' }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      <div className="flex min-h-10 flex-wrap items-center justify-between gap-x-3 gap-y-0.5 border-b border-line px-4 py-2">
        <h2 className="font-medium text-ink lg:text-[13px]">{title}</h2>
        {aside && <div className="flex items-center gap-2 text-[12px] text-faint">{aside}</div>}
      </div>
      {children}
    </section>
  );
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      <Icon className="size-5 text-faint" strokeWidth={1.5} aria-hidden="true" />
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="max-w-md text-muted">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="num inline-flex h-[18px] min-w-[18px] items-center justify-center rounded border border-line bg-surface-2 px-1 text-[10px] text-muted">{children}</kbd>;
}

export function StatusDot({ on, label }: { on: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`size-1.5 rounded-full ${on ? 'bg-emerald-500' : 'bg-zinc-600'}`} aria-hidden="true" />
      <span className="sr-only">{label}: </span>
    </span>
  );
}

export function ExternalLink({ href, children, className = '' }: { href?: string; children: ReactNode; className?: string }) {
  if (!href || !/^https:\/\//i.test(href)) return <span className={className}>{children}</span>;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className={`interactive break-all text-muted underline decoration-line-strong underline-offset-2 hover:text-ink ${className}`}>
      {children}
    </a>
  );
}

export function TextLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <Link to={to} className="interactive text-[12px] text-muted hover:text-ink">
      {children}
    </Link>
  );
}

export function Stat({ label, value, hint, children }: { label: string; value: ReactNode; hint?: ReactNode; children?: ReactNode }) {
  return (
    <div className="min-w-0 px-4 py-3">
      <div className="text-[12px] text-muted">{label}</div>
      <div className="mt-1 flex items-end justify-between gap-3">
        <div className="num text-[22px] leading-7 font-medium text-ink">{value}</div>
        {children}
      </div>
      {hint && <div className="mt-0.5 truncate text-[11px] text-faint">{hint}</div>}
    </div>
  );
}

/** Tiny trend line (no chart library): values 0–100, oldest first. */
export function Sparkline({ values, width = 96, height = 28 }: { values: number[]; width?: number; height?: number }) {
  if (values.length < 2) return null;
  const step = width / (values.length - 1);
  const points = values.map((v, i) => `${(i * step).toFixed(1)},${(height - 2 - (v / 100) * (height - 4)).toFixed(1)}`).join(' ');
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" className="shrink-0 overflow-visible">
      <polyline points={points} fill="none" stroke="var(--color-accent)" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}
