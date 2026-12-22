import { AlertTriangle, ArrowRight, CircleCheck, CircleDashed, Inbox, Loader2, PlugZap, Radar } from 'lucide-react';
import { Link } from 'react-router-dom';
import { EmptyState, PageHeader, Pill, Section, Sparkline, Stat } from '../components/ui';
import { useDiscovery, useSettings, useThreads } from '../lib/api';
import { count, formatDateTime, leadStatus } from '../lib/format';
import { attentionReasons } from '../lib/signals';
import { useWorkspace } from '../lib/store';
import { averageDisagreement, disagreementSeries, MIN_REVIEWS, total } from '../lib/workspace';

export function Overview() {
  const { ws } = useWorkspace();
  const { data, error } = useDiscovery();
  const { data: settings } = useSettings();
  const latest = data?.runs[0];
  const leads = data?.leads ?? [];
  const qualified = leads.filter((l) => l.status === 'qualified').length;
  const pending = ws.companies.filter((c) => c.status === 'pending');
  const series = disagreementSeries(ws.logs);
  const enough = ws.logs.length >= MIN_REVIEWS;
  const edits = ws.logs.filter((l) => l.decision === 'edited').length;
  const maxPages = settings?.scraper.max_pages ?? 6;
  const threads = useThreads().data?.threads ?? [];
  const replies = threads.reduce((n, t) => n + t.messages.filter((m) => m.direction === 'in').length, 0);
  const booked = threads.filter((t) => t.status === 'booked').length;
  const escalated = threads.filter((t) => t.status === 'escalated');

  const attention = [
    ...escalated.map((t) => ({
      key: 'thread-' + t.id,
      to: `/replies?thread=${t.id}`,
      name: t.company,
      reasons: ['Reply agent handed over'],
      tone: 'amber' as const,
      meta: t.escalation.slice(0, 48),
    })),
    ...pending.map((c) => ({
      key: 'draft-' + c.id,
      to: `/review?id=${c.id}`,
      name: c.name,
      reasons: ['Draft awaiting your review'],
      tone: 'indigo' as const,
      meta: `ICP ${total(c)}/100`,
    })),
    ...leads
      .map((l) => ({ l, reasons: attentionReasons(l, maxPages) }))
      .filter((x) => x.reasons.length)
      .map(({ l, reasons }) => ({
        key: 'lead-' + l.id,
        to: `/prospects/${l.id}`,
        name: l.name,
        reasons,
        tone: leadStatus[l.status]?.tone ?? 'zinc',
        meta: `ICP ${l.score}/100`,
      })),
  ];

  return (
    <>
      <PageHeader
        title="Overview"
        description="Mission control for research, the human gate and the feedback loop."
        actions={
          <Link to="/review" className="btn btn-primary">
            Open Review Queue
            <ArrowRight className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
          </Link>
        }
      />
      <div className="space-y-5 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        {error && (
          <div role="alert" className="rounded-md border border-rose-400/20 bg-rose-500/10 px-3 py-2 text-[13px] text-rose-200">
            {error} Start it with <code className="num">python server.py</code>.
          </div>
        )}

        <div className="card grid grid-cols-2 divide-line lg:grid-cols-4 lg:divide-x [&>*:nth-child(n+3)]:border-t [&>*:nth-child(n+3)]:border-line lg:[&>*:nth-child(n+3)]:border-t-0">
          <Stat label="Qualified · Latest Run" value={latest ? qualified : '—'} hint={latest ? `Run #${latest.id} · ${formatDateTime(latest.started)}` : 'No runs yet'} />
          <Stat label="Drafts Pending Review" value={pending.length} hint={`${count(ws.companies.length, 'company', 'companies')} in the workspace`} />
          <Stat
            label="Avg. Disagreement"
            value={enough ? averageDisagreement(ws.logs) : '—'}
            hint={enough ? '0 untouched · 100 rejected' : `Shown after ${MIN_REVIEWS} reviews (${ws.logs.length} so far)`}
          >
            {enough && <Sparkline values={series.map((p) => p.average)} />}
          </Stat>
          <Stat
            label="Replies & Calls Booked"
            value={threads.length ? `${replies} · ${booked}` : '—'}
            hint={threads.length ? `${count(threads.length, 'conversation')} · ${settings?.providers.gmail ? 'Gmail' : 'test outbox'}` : 'Starts when you approve a draft'}
          />
        </div>

        <Section title="Daily Pipeline" aside={settings?.schedule}>
          <ol className="grid divide-y divide-line md:grid-cols-4 md:divide-x md:divide-y-0">
            <Stage
              n={1}
              title="Research & Qualification"
              state={latest?.status === 'running' ? 'running' : latest ? 'done' : 'idle'}
              lines={latest ? [`Run #${latest.id} · ${latest.mode === 'list' ? 'Monday list' : 'Funding news'}`, `${latest.lead_count} researched · ${qualified} qualified`] : ['No runs yet']}
              to="/prospects"
            />
            <Stage n={2} title="Human Gate" state={pending.length ? 'waiting' : ws.companies.length ? 'done' : 'idle'} lines={[`${count(pending.length, 'draft')} awaiting review`, `${count(ws.logs.length, 'decision')} recorded`]} to="/review" />
            <Stage n={3} title="Feedback Loop" state={ws.logs.length ? 'done' : 'idle'} lines={[`${count(edits, 'correction pair')} saved`, enough ? `Avg. disagreement ${averageDisagreement(ws.logs)}` : `Trend after ${MIN_REVIEWS} reviews`]} to="/learning" />
            <Stage
              n={4}
              title="Replies & Booking"
              state={escalated.length ? 'waiting' : threads.length ? 'done' : 'idle'}
              lines={
                threads.length
                  ? [`${count(threads.length, 'conversation')} · ${booked} booked`, escalated.length ? `${escalated.length} need you` : 'Agent handling replies']
                  : ['No conversations yet', settings?.providers.gmail ? 'Gmail connected' : 'Test outbox until Gmail is connected']
              }
              to="/replies"
            />
          </ol>
        </Section>

        <Section title="Priority Attention" aside={attention.length ? <span className="num">{attention.length}</span> : undefined}>
          {attention.length === 0 ? (
            <EmptyState icon={CircleCheck} title="Nothing needs you right now">
              Flagged companies and drafts awaiting review from the latest run appear here.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {attention.slice(0, 12).map((item) => (
                <li key={item.key}>
                  <Link to={item.to} className="interactive flex items-center gap-3 px-4 py-2.5 hover:bg-white/3">
                    {item.tone === 'indigo' ? (
                      <Inbox className="size-4 shrink-0 text-accent" strokeWidth={1.5} aria-hidden="true" />
                    ) : (
                      <AlertTriangle className="size-4 shrink-0 text-amber-300" strokeWidth={1.5} aria-hidden="true" />
                    )}
                    <span className="w-40 shrink-0 truncate font-medium text-ink">{item.name}</span>
                    <span className="flex min-w-0 flex-1 flex-wrap gap-1.5">
                      {item.reasons.map((r) => (
                        <Pill key={r} tone={item.tone === 'indigo' ? 'indigo' : 'amber'}>
                          {r}
                        </Pill>
                      ))}
                    </span>
                    <span className="num hidden text-[12px] text-faint sm:inline">{item.meta}</span>
                    <ArrowRight className="size-3.5 text-faint" strokeWidth={1.5} aria-hidden="true" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
          {latest && latest.warnings.length > 0 && (
            <div className="border-t border-line px-4 py-3">
              <div className="label mb-1.5">Run #{latest.id} warnings</div>
              <ul className="space-y-1 text-[12px] text-muted">
                {latest.warnings.slice(0, 5).map((w) => (
                  <li key={w} className="break-words">
                    {w}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Section>
      </div>
    </>
  );
}

function Stage({ n, title, state, lines, to }: { n: number; title: string; state: 'done' | 'running' | 'waiting' | 'idle' | 'off'; lines: string[]; to: string }) {
  const icon = {
    done: <CircleCheck className="size-4 text-emerald-300" strokeWidth={1.5} aria-hidden="true" />,
    running: <Loader2 className="size-4 animate-spin text-accent motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />,
    waiting: <Radar className="size-4 text-amber-300" strokeWidth={1.5} aria-hidden="true" />,
    idle: <CircleDashed className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />,
    off: <PlugZap className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />,
  }[state];
  const label = { done: 'Up to date', running: 'Running', waiting: 'Waiting on you', idle: 'Idle', off: 'Not connected' }[state];
  return (
    <li>
      <Link to={to} className="interactive flex h-full flex-col gap-1 px-4 py-3 hover:bg-white/3">
        <span className="flex items-center gap-2">
          <span className="num text-[11px] text-faint">0{n}</span>
          <span className="font-medium text-ink">{title}</span>
        </span>
        <span className="flex items-center gap-1.5 text-[12px] text-muted">
          {icon}
          {label}
        </span>
        {lines.map((line) => (
          <span key={line} className="truncate text-[12px] text-faint">
            {line}
          </span>
        ))}
      </Link>
    </li>
  );
}
