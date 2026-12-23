import { ArrowDownUp, Building2, Download, Radar, Search, Sparkles } from 'lucide-react';
import { FindCompanies } from '../components/FindCompanies';
import { useMemo } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { EmptyState, PageHeader, Pill, ScoreBar } from '../components/ui';
import { latestPerCompany, useLeads, useSettings } from '../lib/api';
import { count, formatDate, formatDateTime, leadStatus, stageText } from '../lib/format';
import { certification, ladderRank, pagesRead, pagesTried } from '../lib/signals';
import { useToast, useWorkspace } from '../lib/store';
import type { Lead, LeadStatus } from '../lib/types';
import { Loading, TableSkeleton } from '../components/Skeleton';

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
  const onlyNew = params.get('new') === '1';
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

  // The newest search: its companies go first with a "New" badge, and can be shown on their own.
  const latestRun = leads.reduce((max, l) => Math.max(max, l.run_id ?? 0), 0);
  const isNew = (l: Lead) => latestRun > 0 && l.run_id === latestRun;
  const latestStarted = leads.find((l) => l.run_id === latestRun)?.run_started;
  const newCount = latestPerCompany(leads).filter(isNew).length;

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = latestPerCompany(leads).filter(
      (l) =>
        (status === 'all' || l.status === status) &&
        (!onlyNew || l.run_id === latestRun) &&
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
      const fresh = Number(b.run_id === latestRun) - Number(a.run_id === latestRun);
      if (fresh) return fresh;                          // the latest search first, whatever the sort
      const x = value(a);
      const y = value(b);
      const order = x < y ? -1 : x > y ? 1 : 0;
      return desc ? -order : order;
    });
  }, [leads, query, status, sort, desc, onlyNew, latestRun]);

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
            {loading && leads.length === 0 ? 'Write emails for good fits' : `Write emails for ${importable.length} good fits`}
          </button>
        }
      />
      <div className="space-y-4 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        <FindCompanies onFinished={reload} defaultOpen={params.get('find') === '1'} />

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
          {newCount > 0 && (
            <button
              type="button"
              aria-pressed={onlyNew}
              onClick={() => setParam('new', onlyNew ? '' : '1', '')}
              title={latestStarted ? `Companies from the latest search, ${formatDateTime(latestStarted)}` : undefined}
              className={`interactive inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[12px] font-medium ${
                onlyNew ? 'border-accent bg-accent text-white' : 'border-line bg-surface text-muted hover:border-line-strong hover:text-ink'
              }`}
            >
              <Sparkles className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
              Just researched ({newCount})
            </button>
          )}
          <span className="num ml-auto text-[12px] text-faint">{loading && leads.length === 0 ? '' : count(rows.length, 'company', 'companies')}</span>
        </div>

        <div className="card overflow-hidden">
          {error ? (
            <EmptyState icon={Building2} title="The discovery service is not reachable">
              {error} Start it with <code className="num">python server.py</code>.
            </EmptyState>
          ) : loading && leads.length === 0 ? (
            <Loading label="Loading companies">
              <TableSkeleton />
            </Loading>
          ) : rows.length === 0 ? (
            <EmptyState icon={Radar} title={leads.length ? 'No companies match these filters' : 'No companies researched yet'}>
              {leads.length ? 'Clear the search, the status filter or "Just researched".' : 'Paste a Monday list above, or find companies in funding news.'}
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
                          <div className="flex items-center gap-1.5">
                            <span className="truncate font-medium text-ink">{l.name}</span>
                            {isNew(l) && <NewBadge when={l.run_started} />}
                          </div>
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
                          {isNew(l) && <NewBadge when={l.run_started} />}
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

/** Marks a company from the latest search. */
function NewBadge({ when }: { when?: string }) {
  return (
    <span
      className="ml-1.5 inline-flex shrink-0 items-center rounded-full bg-accent-soft px-1.5 text-[10px] leading-4 font-semibold tracking-wide text-accent uppercase"
      title={when ? `Researched in the latest search, ${formatDateTime(when)}` : 'Researched in the latest search'}
    >
      New
    </span>
  );
}
