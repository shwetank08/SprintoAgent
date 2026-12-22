import { ArrowDownUp, Building2, ChevronDown, Download, Loader2, Play, Radar, Search } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { EmptyState, PageHeader, Pill, ScoreBar } from '../components/ui';
import { latestPerCompany, startRun, useDiscovery, useLeads, useSettings } from '../lib/api';
import { count, formatDate, formatDateTime, leadStatus, listSize, stageText } from '../lib/format';
import { certification, ladderRank, pagesRead, pagesTried } from '../lib/signals';
import { useToast, useWorkspace } from '../lib/store';
import type { Lead, LeadStatus } from '../lib/types';

type SortKey = 'name' | 'stage' | 'score' | 'pages' | 'status' | 'date';
const STAGE_ORDER: Record<string, number> = { A: 1, B: 2, C: 3, seed: 0, later: 4, public: 5, unknown: 6 };
const STATUS_ORDER: Record<LeadStatus, number> = { qualified: 0, needs_contact: 1, fit_review: 2, dropped: 3 };

export function Prospects() {
  const { leads, error, loading, reload } = useLeads();
  const { data: settings } = useSettings();
  const { importLeads, isImported } = useWorkspace();
  const toast = useToast();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const query = params.get('q') ?? '';
  const status = params.get('status') ?? 'all';
  const sort = (params.get('sort') as SortKey) ?? 'score';
  const desc = params.get('dir') !== 'asc';
  const maxPages = settings?.scraper.max_pages ?? 6;
  const ladder = settings?.ladder ?? [];

  const setParam = (key: string, value: string, fallback: string) => {
    const next = new URLSearchParams(params);
    if (value === fallback) next.delete(key);
    else next.set(key, value);
    setParams(next, { replace: true });
  };

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = latestPerCompany(leads).filter(
      (l) =>
        (status === 'all' || l.status === status) &&
        (!q || [l.name, l.domain, l.contact, l.role, l.evidence].some((v) => v?.toLowerCase().includes(q))),
    );
    const value = (l: Lead): string | number =>
      sort === 'name' ? l.name.toLowerCase()
      : sort === 'stage' ? (STAGE_ORDER[l.stage] ?? 9)
      : sort === 'pages' ? pagesRead(l)
      : sort === 'status' ? STATUS_ORDER[l.status]
      : sort === 'date' ? (l.run_started ?? '')
      : l.score;
    return list.sort((a, b) => {
      const x = value(a);
      const y = value(b);
      const order = x < y ? -1 : x > y ? 1 : 0;
      return desc ? -order : order;
    });
  }, [leads, query, status, sort, desc]);

  const importable = latestPerCompany(leads).filter((l) => l.status === 'qualified' && !isImported(l));

  const header = (key: SortKey, label: string, className = '') => (
    <th scope="col" className={`px-3 py-2 font-medium ${className}`} aria-sort={sort === key ? (desc ? 'descending' : 'ascending') : 'none'}>
      <button
        type="button"
        className="interactive inline-flex items-center gap-1 hover:text-ink"
        onClick={() => {
          const next = new URLSearchParams(params);
          next.set('sort', key);
          next.set('dir', sort === key && desc ? 'asc' : 'desc');
          setParams(next, { replace: true });
        }}
      >
        {label}
        <ArrowDownUp className={`size-3 ${sort === key ? 'text-ink' : 'text-faint/60'}`} strokeWidth={1.5} aria-hidden="true" />
      </button>
    </th>
  );

  return (
    <>
      <PageHeader
        title="Companies"
        description="Every company the AI has looked at. Click one to see why it scored what it did."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            disabled={importable.length === 0}
            onClick={async () => {
              try {
                const { added, crmWarning } = await importLeads(importable);
                toast(
                  crmWarning ||
                    (added ? `Wrote emails for ${added} compan${added > 1 ? 'ies' : 'y'}: they are waiting for your approval.` : 'No new good-fit companies.'),
                );
                if (added) navigate('/review');
              } catch (e) {
                toast(e instanceof Error ? e.message : 'The import failed.');
              }
            }}
          >
            <Download className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
            Write emails for {importable.length} good fits
          </button>
        }
      />
      <div className="space-y-4 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        <RunPanel onFinished={reload} />

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-auto sm:min-w-56 sm:flex-1 lg:max-w-xs">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint" strokeWidth={1.5} aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setParam('q', e.target.value, '')}
              placeholder="Search companies, contacts…"
              aria-label="Search prospects"
              autoComplete="off"
              className="field pl-8"
            />
          </div>
          <select value={status} onChange={(e) => setParam('status', e.target.value, 'all')} aria-label="Filter by status" className="field w-auto">
            <option value="all">All statuses</option>
            {(Object.keys(leadStatus) as LeadStatus[]).map((s) => (
              <option key={s} value={s}>
                {leadStatus[s].label}
              </option>
            ))}
          </select>
          <span className="num ml-auto text-[12px] text-faint">{count(rows.length, 'company', 'companies')}</span>
        </div>

        <div className="card overflow-hidden">
          {error ? (
            <EmptyState icon={Building2} title="The discovery service is not reachable">
              {error} Start it with <code className="num">python server.py</code>.
            </EmptyState>
          ) : loading && leads.length === 0 ? (
            <div className="flex items-center justify-center gap-2 py-12 text-muted">
              <Loader2 className="size-4 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" /> Loading prospects…
            </div>
          ) : rows.length === 0 ? (
            <EmptyState icon={Radar} title={leads.length ? 'No companies match these filters' : 'No companies researched yet'}>
              {leads.length ? 'Clear the search or status filter.' : 'Paste a Monday list above, or find companies in funding news.'}
            </EmptyState>
          ) : (
            <>
            <ul className="divide-y divide-line xl:hidden" aria-label="Prospects">
              {rows.map((l) => {
                const cert = certification(l);
                return (
                  <li key={l.id} className="[content-visibility:auto]">
                    <Link to={`/prospects/${l.id}`} className="interactive block px-4 py-3 active:bg-ink/4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="truncate font-medium text-ink">{l.name}</div>
                          <div className="num truncate text-[12px] text-faint">{l.domain || 'domain unknown'}</div>
                        </div>
                        <ScoreBar score={l.score} compact />
                      </div>
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        <Pill tone={leadStatus[l.status]?.tone ?? 'zinc'}>{leadStatus[l.status]?.label ?? l.status}</Pill>
                        <Pill>{stageText(l.stage)}</Pill>
                        <Pill tone={cert.tone} title={cert.detail}>
                          {cert.label}
                        </Pill>
                      </div>
                      <div className="mt-2 flex items-center justify-between gap-3 text-[12px] text-faint">
                        <span className="truncate">{l.role || 'No decision-maker yet'}</span>
                        <span className="num shrink-0">
                          {pagesRead(l)}/{maxPages} pages · {formatDate(l.run_started)}
                        </span>
                      </div>
                    </Link>
                  </li>
                );
              })}
            </ul>
            <div className="hidden overflow-x-auto xl:block">
              <table className="w-full text-left text-[13px]">
                <thead className="border-b border-line text-[12px] text-faint">
                  <tr>
                    {header('name', 'Company', 'pl-4')}
                    {header('stage', 'Funding')}
                    {header('score', 'Fit score')}
                    <th scope="col" className="px-3 py-2 font-medium">
                      Security certificate
                    </th>
                    <th scope="col" className="px-3 py-2 font-medium">
                      Who to email
                    </th>
                    {header('pages', 'Pages', 'hidden 2xl:table-cell')}
                    {header('status', 'Status')}
                    {header('date', 'Researched', 'hidden pr-4 2xl:table-cell')}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((l) => {
                    const cert = certification(l);
                    const rank = ladderRank(l.role, ladder);
                    return (
                      <tr key={l.id} onClick={() => navigate(`/prospects/${l.id}`)} className="interactive cursor-pointer [content-visibility:auto] hover:bg-ink/3">
                        <td className="py-2 pr-3 pl-4">
                          <Link to={`/prospects/${l.id}`} onClick={(e) => e.stopPropagation()} className="font-medium text-ink hover:text-accent">
                            {l.name}
                          </Link>
                          <div className="num truncate text-[11px] text-faint">{l.domain || 'domain unknown'}</div>
                        </td>
                        <td className="px-3 py-2 whitespace-nowrap text-muted">{stageText(l.stage)}</td>
                        <td className="px-3 py-2">
                          <ScoreBar score={l.score} />
                        </td>
                        <td className="px-3 py-2">
                          <Pill tone={cert.tone} title={cert.detail}>
                            {cert.label}
                          </Pill>
                        </td>
                        <td className="max-w-48 px-3 py-2">
                          {l.role ? (
                            <div className="flex items-center gap-1.5">
                              <span className="truncate text-muted">{l.role}</span>
                              {rank >= 0 && <span className="num shrink-0 text-[11px] text-faint">#{rank + 1}</span>}
                            </div>
                          ) : (
                            <span className="text-faint">—</span>
                          )}
                        </td>
                        <td className="num hidden px-3 py-2 whitespace-nowrap text-muted 2xl:table-cell">
                          {pagesRead(l)}
                          <span className="text-faint">
                            {' '}
                            / {pagesTried(l)} of {maxPages}
                          </span>
                        </td>
                        <td className="px-3 py-2">
                          <Pill tone={leadStatus[l.status]?.tone ?? 'zinc'}>{leadStatus[l.status]?.label ?? l.status}</Pill>
                        </td>
                        <td className="num hidden py-2 pr-4 pl-3 whitespace-nowrap text-[12px] text-faint 2xl:table-cell">{formatDate(l.run_started)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            </>
          )}
        </div>
        <p className="text-[12px] text-faint">
          Pages: read with text / tried, of the {maxPages}-page cap. Certification comes from the company's own pages; GDPR is not checked by the pipeline. Decision-maker
          # is the role's position on the ladder.
        </p>
      </div>
    </>
  );
}

function RunPanel({ onFinished }: { onFinished: () => void }) {
  const [selectedRun, setSelectedRun] = useState<number | null>(null);
  const { data, reload } = useDiscovery(selectedRun);
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const toast = useToast();
  const latest = data?.runs[0];
  const running = Boolean(data?.runs.some((r) => r.status === 'running'));
  const wasRunning = useRef(false);

  useEffect(() => {
    if (wasRunning.current && !running) {
      onFinished();
      toast('Discovery run finished.');
    }
    wasRunning.current = running;
  }, [running, onFinished, toast]);

  const run = async (mode: 'list' | 'live') => {
    setError('');
    if (mode === 'list' && !listSize(text)) {
      setError('Paste at least one company website.');
      return;
    }
    const message =
      mode === 'list'
        ? `Research ${listSize(text)} websites? This uses Gemini and Hunter credits.`
        : 'Find companies in funding news? This uses Gemini and Hunter credits.';
    if (!window.confirm(message)) return;
    setBusy(true);
    try {
      await startRun(mode, text);
      setSelectedRun(null);
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not start discovery.');
    } finally {
      setBusy(false);
    }
  };

  const current = data?.runs.find((r) => r.id === data.selected_run);
  const canRun = Boolean(data?.config.gemini) && !running && !busy;

  return (
    <section className="card">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="interactive flex min-h-12 w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-ink/3"
      >
        {running ? (
          <Loader2 className="size-4 animate-spin text-accent motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />
        ) : (
          <Play className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
        )}
        <span className="flex min-w-0 flex-col lg:flex-row lg:items-center lg:gap-3">
        <span className="font-medium text-ink">Find new companies</span>
        <span className="truncate text-[12px] text-faint">
          {running ? 'A run is in progress…' : latest ? `Last run #${latest.id} · ${formatDateTime(latest.started)} · ${latest.status}` : 'No runs yet'}
        </span>
        </span>
        <ChevronDown className={`ml-auto size-4 text-faint ${open ? 'rotate-180' : ''}`} strokeWidth={1.5} aria-hidden="true" />
      </button>
      {open && (
        <div className="grid gap-4 border-t border-line p-4 lg:grid-cols-[1fr_320px]">
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="monday-list" className="label">
                Monday list
              </label>
              <span className="num text-[12px] text-faint">{count(listSize(text), 'website')}</span>
            </div>
            <textarea
              id="monday-list"
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={5}
              spellCheck={false}
              autoComplete="off"
              placeholder={'acme.com\nhttps://www.example.io\n…'}
              className="field num resize-y lg:text-[12.5px]"
            />
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button type="button" className="btn btn-primary" disabled={!canRun} onClick={() => run('list')}>
                Research List
              </button>
              <button type="button" className="btn" disabled={!canRun} onClick={() => run('live')}>
                Find From Funding News
              </button>
              <span className="text-[12px] text-faint">Up to {25} websites. Hunter is used only for confirmed Series A–C fits.</span>
            </div>
            {!data?.config.gemini && data && <p className="mt-2 text-[12px] text-amber-800">Add GEMINI_API_KEY to .env and restart the server to run discovery.</p>}
            {error && (
              <p role="alert" className="mt-2 text-[12px] text-rose-700">
                {error}
              </p>
            )}
          </div>
          <div className="min-w-0">
            <label htmlFor="run-select" className="label mb-1.5 block">
              Run history
            </label>
            <select
              id="run-select"
              className="field"
              value={data?.selected_run ?? ''}
              onChange={(e) => setSelectedRun(Number(e.target.value) || null)}
              disabled={!data?.runs.length}
            >
              {data?.runs.map((r) => (
                <option key={r.id} value={r.id}>
                  #{r.id} · {formatDateTime(r.started)} · {r.mode === 'list' ? 'Monday list' : 'Funding news'} · {r.lead_count}
                </option>
              ))}
            </select>
            {current && (
              <div className="mt-2 rounded-md border border-line bg-base px-3 py-2 text-[12px] text-muted">
                <div>
                  Run #{current.id} · {current.status} · {current.trigger}
                </div>
                {current.status === 'running' && (
                  <div className="mt-2 h-0.5 overflow-hidden rounded bg-ink/8">
                    <div className="h-full w-1/3 animate-pulse bg-accent motion-reduce:animate-none" />
                  </div>
                )}
                {current.warnings.length > 0 && (
                  <ul className="mt-1.5 max-h-28 space-y-1 overflow-y-auto text-faint">
                    {current.warnings.map((w) => (
                      <li key={w} className="break-words">
                        {w}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
