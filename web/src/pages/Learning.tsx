import { GraduationCap, Search } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Area, AreaChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { EmptyState, PageHeader, Pill, Section } from '../components/ui';
import { diffStats, diffWords } from '../lib/diff';
import { count, formatDate, formatShortDate, stageText, weekLabel } from '../lib/format';
import { useWorkspace } from '../lib/store';
import type { ReviewLog } from '../lib/types';
import { averageDisagreement, disagreement, disagreementSeries, MIN_REVIEWS, weeklyScores } from '../lib/workspace';

const decisionTone = { approved: 'emerald', edited: 'amber', rejected: 'rose' } as const;
const decisionLabel = { approved: 'Approved untouched', edited: 'Edited', rejected: 'Rejected' } as const;

export function Learning() {
  const { ws } = useWorkspace();
  const [params, setParams] = useSearchParams();
  const [query, setQuery] = useState('');
  const series = disagreementSeries(ws.logs);
  const enough = ws.logs.length >= MIN_REVIEWS;
  const pairs = useMemo(() => {
    const q = query.trim().toLowerCase();
    return [...ws.logs]
      .reverse()
      .filter((l) => !q || [l.company, l.reason, l.role, l.final, l.original].some((v) => v?.toLowerCase().includes(q)));
  }, [ws.logs, query]);
  const selected = ws.logs.find((l) => String(l.id) === params.get('pair')) ?? pairs.find((l) => l.decision === 'edited') ?? pairs[0];

  if (ws.logs.length === 0)
    return (
      <>
        <PageHeader title="What it learned" description="Every time you approve, edit or reject an email, the AI learns how you like them written." />
        <EmptyState icon={GraduationCap} title="No review decisions yet">
          Approve, edit or reject drafts in the Review Queue. Edits are saved here as correction pairs: the AI draft, your final text and your reason.
        </EmptyState>
      </>
    );

  return (
    <>
      <PageHeader
        title="What it learned"
        description="This number should fall over time: it means the AI needs fewer of your changes. 0 = sent as written, 100 = rejected."
        actions={
          <span className="num text-[12px] text-faint">
            {count(ws.logs.length, 'decision')} · avg {enough ? averageDisagreement(ws.logs) : '—'}
          </span>
        }
      />
      <div className="space-y-5 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        <Section title="How much you changed the emails" aside={enough ? 'Each email, with the running average' : `Trend shows after ${MIN_REVIEWS} emails`}>
          <div className="h-56 px-2 pt-3 pb-1">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={series} margin={{ top: 4, right: 12, left: -16, bottom: 0 }}>
                <defs>
                  <linearGradient id="avgFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#8F6212" stopOpacity={0.22} />
                    <stop offset="100%" stopColor="#8F6212" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#ECE3D3" vertical={false} />
                <XAxis dataKey="index" tick={{ fill: '#736B63', fontSize: 11 }} tickLine={false} axisLine={false} />
                <YAxis domain={[0, 100]} ticks={[0, 50, 100]} tick={{ fill: '#736B63', fontSize: 11 }} tickLine={false} axisLine={false} />
                <Tooltip
                  cursor={{ stroke: 'rgba(255,255,255,0.12)' }}
                  contentStyle={{ background: '#FFFFFF', border: '1px solid #D3C4A8', borderRadius: 6, fontSize: 12 }}
                  labelStyle={{ color: '#57534E' }}
                  labelFormatter={(_, p) => (p?.[0] ? `${p[0].payload.company} · ${formatShortDate(p[0].payload.date)}` : '')}
                />
                {enough && <Area type="monotone" dataKey="average" name="Running average" stroke="#8F6212" strokeWidth={1.5} fill="url(#avgFill)" isAnimationActive={false} />}
                <Line type="monotone" dataKey="score" name="Review" stroke="#736B63" strokeWidth={0} dot={{ r: 2.5, fill: '#57534E', strokeWidth: 0 }} isAnimationActive={false} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <WeeklyTable />
        </Section>

        <div className="grid gap-5 xl:grid-cols-[minmax(0,420px)_1fr]">
          <Section
            title="Your edits (the AI’s draft next to your version)"
            aside={
              <div className="relative">
                <Search className="pointer-events-none absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-faint" strokeWidth={1.5} aria-hidden="true" />
                <input
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search pairs…"
                  aria-label="Search correction pairs"
                  autoComplete="off"
                  className="field h-10 w-full py-0 pl-8 sm:w-48 lg:h-7 lg:w-40 lg:pl-7 lg:text-[12px]"
                />
              </div>
            }
          >
            <ul className="max-h-[560px] divide-y divide-line overflow-y-auto">
              {pairs.map((l) => (
                <li key={l.id}>
                  <button
                    type="button"
                    onClick={() => setParams({ pair: String(l.id) }, { replace: true })}
                    aria-current={l.id === selected?.id ? 'true' : undefined}
                    className={`interactive block w-full px-4 py-2.5 text-left ${l.id === selected?.id ? 'bg-ink/5 shadow-[inset_2px_0_0_var(--color-accent)]' : 'hover:bg-ink/3'}`}
                  >
                    <span className="flex items-center gap-2">
                      <span className="truncate font-medium text-ink">{l.company}</span>
                      <Pill tone={decisionTone[l.decision]}>{decisionLabel[l.decision]}</Pill>
                      <span className="num ml-auto text-[12px] text-muted">{disagreement(l)}</span>
                    </span>
                    <span className="mt-1 block truncate text-[12px] text-faint">{l.reason}</span>
                  </button>
                </li>
              ))}
              {pairs.length === 0 && <li className="px-4 py-6 text-center text-[12px] text-faint">No pairs match.</li>}
            </ul>
          </Section>
          {selected && <DiffView log={selected} />}
        </div>
      </div>
    </>
  );
}

function WeeklyTable() {
  const { ws } = useWorkspace();
  const weeks = weeklyScores(ws.logs);
  return (
    <div className="overflow-x-auto border-t border-line">
      <table className="w-full text-left text-[12px]">
        <thead className="text-faint">
          <tr>
            <th scope="col" className="px-4 py-2 font-medium">Week</th>
            <th scope="col" className="hidden px-3 py-2 font-medium sm:table-cell">Role</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Reviews</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">How much changed</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {weeks.map((w) => (
            <tr key={w.week + w.role}>
              <td className="px-4 py-1.5 text-muted">{weekLabel(w.week)}</td>
              <td className="hidden px-3 py-1.5 text-muted sm:table-cell">{w.role || '—'}</td>
              <td className="num px-3 py-1.5 text-right text-muted">{w.n}</td>
              <td className="num px-4 py-1.5 text-right text-ink">{w.n >= MIN_REVIEWS ? w.score : <span className="text-faint">needs {MIN_REVIEWS}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DiffView({ log }: { log: ReviewLog }) {
  const [mode, setMode] = useState<'unified' | 'split'>('unified');
  const parts = useMemo(() => diffWords(log.original, log.final), [log.original, log.final]);
  const stats = diffStats(parts);
  const rejected = log.decision === 'rejected';
  return (
    <Section
      title={
        <span className="flex items-center gap-2">
          {log.company}
          <Pill tone={decisionTone[log.decision]}>{decisionLabel[log.decision]}</Pill>
        </span>
      }
      aside={
        !rejected && (
          <div className="flex rounded-md border border-line p-0.5" role="group" aria-label="Diff layout">
            {(['unified', 'split'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                aria-pressed={mode === m}
                className={`interactive h-9 rounded px-3 text-[13px] capitalize lg:h-6 lg:px-2 lg:text-[12px] ${mode === m ? 'bg-ink/8 text-ink' : 'text-faint hover:text-muted'}`}
              >
                {m}
              </button>
            ))}
          </div>
        )
      }
    >
      <dl className="grid grid-cols-2 gap-px border-b border-line bg-line text-[12px] sm:grid-cols-4">
        {[
          ['How much changed', String(disagreement(log))],
          ['Words', rejected ? '—' : `+${stats.added} / −${stats.removed}`],
          ['Context', `${stageText(log.stage)} · ${log.role || 'role unknown'}`],
          ['Date', formatDate(log.date)],
        ].map(([k, v]) => (
          <div key={k} className="bg-surface px-4 py-2">
            <dt className="text-faint">{k}</dt>
            <dd className="num truncate text-ink">{v}</dd>
          </div>
        ))}
      </dl>
      <div className="border-b border-line px-4 py-2.5 text-[12px]">
        <span className="text-faint">Reason · </span>
        <span className="text-ink">{log.reason}</span>
      </div>
      {rejected ? (
        <div className="p-4">
          <div className="label mb-1.5">AI draft (rejected)</div>
          <pre className="num rounded-md border border-line bg-base p-3 text-[12.5px] leading-relaxed whitespace-pre-wrap text-muted line-through decoration-rose-400/40">{log.original}</pre>
        </div>
      ) : mode === 'unified' ? (
        <pre className="num m-4 rounded-md border border-line bg-base p-3 text-[12.5px] leading-relaxed whitespace-pre-wrap text-muted">
          {parts.map((p, i) =>
            p.type === 'same' ? (
              <span key={i}>{p.text}</span>
            ) : p.type === 'del' ? (
              <del key={i} className="bg-rose-500/15 text-rose-700 decoration-rose-400/60">
                {p.text}
              </del>
            ) : (
              <ins key={i} className="bg-emerald-500/15 text-emerald-800 no-underline">
                {p.text}
              </ins>
            ),
          )}
        </pre>
      ) : (
        <div className="grid gap-3 p-4 lg:grid-cols-2">
          {(['del', 'add'] as const).map((side) => (
            <div key={side}>
              <div className="label mb-1.5">{side === 'del' ? 'AI draft' : 'Human final'}</div>
              <pre className="num rounded-md border border-line bg-base p-3 text-[12.5px] leading-relaxed whitespace-pre-wrap text-muted">
                {parts
                  .filter((p) => p.type === 'same' || p.type === side)
                  .map((p, i) =>
                    p.type === 'same' ? (
                      <span key={i}>{p.text}</span>
                    ) : (
                      <mark key={i} className={side === 'del' ? 'bg-rose-500/15 text-rose-700' : 'bg-emerald-500/15 text-emerald-800'}>
                        {p.text}
                      </mark>
                    ),
                  )}
              </pre>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}
