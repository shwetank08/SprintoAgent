import { ArrowLeft, Check, Download, FileText, Loader2, Minus, SearchX, UserCheck } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { methodTone, ReadBy } from '../components/EvidencePanel';
import { EmptyState, ExternalLink, Info, Pill, ScoreBar, Section } from '../components/ui';
import { approveFit, latestPerCompany, useLeads, usePage, useSettings } from '../lib/api';
import { fetchLabels, formatDateTime, formatNumber, GLOSSARY, leadStatus, pathOf, READ_METHODS, signalName, stageText } from '../lib/format';
import { certification, ladderRank, pagesRead, pagesTried, stageConfirmed, wordsRead } from '../lib/signals';
import { useToast, useWorkspace } from '../lib/store';
import type { Lead, Settings } from '../lib/types';
import { DetailSkeleton, LinesSkeleton, Loading } from '../components/Skeleton';

export function ProspectDetail() {
  const { id } = useParams();
  const { leads, loading, error, reload } = useLeads();
  const [approving, setApproving] = useState(false);
  const { data: settings } = useSettings();
  // An id from the Companies table, or a website from Home when the research record is not known.
  const { ws, importLeads, isImported } = useWorkspace();
  const query = new URLSearchParams(location.search);
  const site = query.get('site');                      // /prospects/find?site=acme.com, from Home
  const fromHome = query.get('from') === 'home';
  const saved = site ? ws.companies.find((c) => (c.domain || c.name) === site) : undefined;
  // The research record by id or website; failing that, the copy saved with the company when it was imported.
  const lead: Lead | undefined =
    leads.find((l) => l.id === Number(id)) ??
    (site ? latestPerCompany(leads).find((l) => (l.domain || l.name) === site) : undefined) ??
    (saved ? ({ ...saved, id: saved.leadId ?? 0, status: 'qualified' } as Lead) : undefined);
  const toast = useToast();
  const navigate = useNavigate();

  if (loading && !lead)
    return (
      <Loading label="Loading company" className="p-4 sm:p-5 lg:p-8">
        <DetailSkeleton />
      </Loading>
    );
  if (!lead)
    return (
      <EmptyState icon={SearchX} title="Company not found" action={<Link className="btn" to="/prospects">Back to Companies</Link>}>
        {error || 'This record may belong to a run that was removed.'}
      </EmptyState>
    );

  const status = leadStatus[lead.status];
  const imported = isImported(lead);
  const maxPages = settings?.scraper.max_pages ?? 6;

  return (
    <>
      <header className="border-b border-line px-4 py-4 sm:px-5 lg:px-8">
        <Link to={fromHome ? '/' : '/prospects'} className="interactive -ml-1 inline-flex min-h-10 items-center gap-1 px-1 text-[14px] text-faint hover:text-muted lg:min-h-0 lg:text-[13px]">
          <ArrowLeft className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> {fromHome ? 'Home' : 'Companies'}
        </Link>
        <div className="mt-2 flex flex-wrap items-center gap-2.5">
          <h1 className="text-[20px] font-semibold text-ink lg:text-[17px]">{lead.name}</h1>
          {lead.domain && (
            <ExternalLink href={`https://${lead.domain}`} className="num inline-flex min-h-10 items-center text-[13px] lg:min-h-0">
              {lead.domain}
            </ExternalLink>
          )}
          <Pill tone={status?.tone}>{status?.label ?? lead.status}</Pill>
          <Pill>{stageText(lead.stage)}</Pill>
          {lead.saas === false && <Pill tone="rose">Not SaaS</Pill>}
          <span className="flex w-full flex-wrap items-center gap-2 sm:ml-auto sm:w-auto">
            <span className="text-[13px] text-faint">Fit score</span>
            <ScoreBar score={lead.score} />
            {lead.status === 'fit_review' && (
              <button
                type="button"
                className="btn btn-primary ml-auto sm:ml-0"
                disabled={approving}
                title="Spot-check done: find the contact (one Hunter credit) and make it qualified"
                onClick={async () => {
                  setApproving(true);
                  try {
                    const approved = await approveFit(lead.id);
                    toast(
                      approved.status === 'qualified'
                        ? `Approved ${lead.name}: contact found (${approved.role || 'decision-maker'}). Import it to draft the email.`
                        : `Approved ${lead.name}, but Hunter found nobody on the ladder: it needs a contact.`,
                    );
                    reload();
                  } catch (e) {
                    toast(e instanceof Error ? e.message : 'The approval failed.');
                  } finally {
                    setApproving(false);
                  }
                }}
              >
                {approving ? (
                  <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />
                ) : (
                  <UserCheck className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
                )}
                Approve fit
              </button>
            )}
            <button
              type="button"
              className="btn ml-auto sm:ml-0"
              disabled={imported || lead.status === 'fit_review'}
              onClick={async () => {
                try {
                  const { crmWarning } = await importLeads([lead]);
                  toast(crmWarning || `Imported ${lead.name} into the workspace.`);
                  if (lead.status === 'qualified') navigate('/review');
                } catch (e) {
                  toast(e instanceof Error ? e.message : 'The import failed.');
                }
              }}
            >
              {imported ? <Check className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> : <Download className="size-3.5" strokeWidth={1.5} aria-hidden="true" />}
              {imported ? 'Email drafted' : 'Write the email'}
            </button>
          </span>
        </div>
        <p className="mt-2 max-w-3xl text-[14px] text-muted">{lead.evidence}</p>
        {lead.status === 'fit_review' && (
          <p className="mt-2 max-w-3xl rounded-lg bg-amber-50 px-3 py-2 text-[14px] text-amber-900 ring-1 ring-amber-200 ring-inset">
            <strong className="font-semibold">Your call:</strong> the AI found some good signs, but not enough to be sure. Read the reasons below. If you agree it fits,
            click <strong className="font-semibold">Approve fit</strong> and it will find the right person to email.
          </p>
        )}
        {lead.approved_by && (
          <p className="mt-1 text-[13px] text-faint">
            You approved this company after checking it.
          </p>
        )}
        <p className="mt-1 text-[12px] text-faint">Researched {formatDateTime(lead.run_started)}</p>
      </header>

      <div className="space-y-5 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <ScoreRubric lead={lead} settings={settings} />
          <div className="flex min-w-0 flex-col gap-4">
            <StageRubric lead={lead} />
            <LadderRubric lead={lead} settings={settings} />
          </div>
        </div>
        <details className="card group">
          <summary className="interactive flex min-h-11 cursor-pointer items-center justify-between gap-2 px-4 py-2 font-medium text-ink">
            See the web pages it read
            <span className="text-[13px] font-normal text-faint">{pagesRead(lead)} pages</span>
          </summary>
          <Trace lead={lead} maxPages={maxPages} />
        </details>
      </div>
    </>
  );
}

function Verdict({ ok, children }: { ok: boolean | null; children: React.ReactNode }) {
  const Icon = ok ? Check : Minus;
  return (
    <div className={`flex items-center gap-1.5 text-[13px] ${ok ? 'text-emerald-700' : ok === false ? 'text-rose-700' : 'text-amber-800'}`}>
      <Icon className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
      {children}
    </div>
  );
}

function StageRubric({ lead }: { lead: Lead }) {
  const allowed = ['A', 'B', 'C'].includes(String(lead.stage));
  const confirmed = stageConfirmed(lead);
  const cert = certification(lead);
  return (
    <Section title="Basic checks">
      <dl className="divide-y divide-line text-[14px]">
        <Row term="Funding" info={GLOSSARY.stage}>{stageText(lead.stage)}</Row>
        <Row term="Security certificate" info={GLOSSARY.certificate}>
          <Pill tone={cert.tone} title={cert.detail}>
            {cert.label}
          </Pill>
        </Row>
        <Row term="Sells software to businesses">{lead.saas === false ? 'No' : lead.b2b === false ? 'No' : 'Yes'}</Row>
      </dl>
      <div className="space-y-2 border-t border-line px-4 py-3">
        {lead.stage_quote ? (
          <>
            <blockquote className="border-l-2 border-accent/40 pl-3 text-[13.5px] italic leading-relaxed text-muted">“{lead.stage_quote}”</blockquote>
            <ExternalLink href={lead.stage_url} className="text-[13px]">
              Where we read this
            </ExternalLink>
          </>
        ) : (
          <p className="text-[13px] text-faint">No news source found for the funding.</p>
        )}
        <Verdict ok={allowed && confirmed ? true : allowed || lead.stage === 'unknown' ? null : false}>
          {allowed && confirmed ? 'Right size of company, confirmed by the news' : lead.stage === 'unknown' || !confirmed ? 'Funding not confirmed: worth a check' : 'Too early or too big for Sprinto'}
        </Verdict>
      </div>
    </Section>
  );
}

function ScoreRubric({ lead, settings }: { lead: Lead; settings: Settings | null }) {
  const signals = settings?.signals ?? [];
  return (
    <Section
      title={
        <span className="inline-flex items-center gap-1.5">
          Why it scored {lead.score} out of 100 <Info>{GLOSSARY.fit}</Info>
        </span>
      }
    >
      <ul className="divide-y divide-line">
        {(signals.length ? signals : lead.points.map((_, i) => ({ name: `Signal ${i + 1}`, max: 0, computed: false, tiers: [] }))).map((s, i) => {
          const points = lead.points[i] ?? 0;
          if (!points) return null;
          const rows = (lead.signal_evidence ?? []).filter((e) => e.signal === s.name && e.rule);
          const ev = lead.signal_evidence?.find((e) => e.signal === s.name);
          const tier = rows.length ? undefined : s.tiers.find((t) => t.points === points);   // runs before the rules table
          return (
            <li key={s.name} className="px-4 py-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[14px] font-medium text-ink">{signalName(s.name)}</span>
                <span className="num text-[13px] text-muted">
                  {points}
                  <span className="text-faint">/{s.max}</span>
                </span>
              </div>
              <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-ink/8" aria-hidden="true">
                <div className="h-full rounded-full bg-accent" style={{ width: `${s.max ? (points / s.max) * 100 : 0}%` }} />
              </div>
              {rows.map((row) => (
                <div key={row.fact} className="mt-2">
                  <div className="flex flex-wrap items-center gap-1.5 text-[13px]">
                    <span className="num text-ink">+{row.points}</span>
                    <span className="min-w-0 text-muted">{row.rule}</span>
                    <ReadBy by={row.by ?? 'code'} />
                  </div>
                  {row.quote && row.quote.replace(/\W/g, "").length > 2 && <blockquote className="mt-1.5 border-l-2 border-accent/40 pl-3 text-[13px] italic leading-relaxed text-muted">“{row.quote}”</blockquote>}
                </div>
              ))}
              {tier && <p className="mt-1.5 text-[13px] text-faint">{tier.rule}</p>}
              {!rows.length && ev?.quote && !ev.computed && <blockquote className="mt-1.5 border-l-2 border-accent/40 pl-3 text-[13px] italic leading-relaxed text-muted">“{ev.quote}”</blockquote>}
            </li>
          );
        })}
      </ul>
      {signals.some((_, i) => !lead.points[i]) && (
        <p className="border-t border-line px-4 py-2.5 text-[13px] text-muted">
          <span className="text-faint">Not found: </span>
          {signals
            .filter((_, i) => !lead.points[i])
            .map((s) => signalName(s.name))
            .join(' · ')}
        </p>
      )}
    </Section>
  );
}

function LadderRubric({ lead, settings }: { lead: Lead; settings: Settings | null }) {
  const small = (lead.size ?? 0) > 0 && (lead.size ?? 0) < (settings?.small_company ?? 50);
  const ladder = (small ? settings?.ladder_small : settings?.ladder) ?? [];
  const rank = ladderRank(lead.role, ladder);
  return (
    <Section
      title={
        <span className="inline-flex items-center gap-1.5">
          Who to email <Info>{GLOSSARY.contact}</Info>
        </span>
      }
    >
      <dl className="divide-y divide-line text-[14px]">
        <Row term="Name">{lead.contact || <span className="text-faint">Not found yet</span>}</Row>
        <Row term="Job title">{lead.role || <span className="text-faint">—</span>}</Row>
        <Row term="Email">
          <span className="num truncate text-[13px]">{lead.email || '—'}</span>
        </Row>
      </dl>
      <details className="border-t border-line">
        <summary className="interactive cursor-pointer px-4 py-2.5 text-[13px] text-muted hover:text-ink">Who it looks for, in order ({small ? 'small company' : '50+ people'})</summary>
      <ol className="px-4 pb-3">
        {ladder.map((role, i) => (
          <li key={role} className={`flex items-center gap-2 py-0.5 text-[13px] capitalize ${i === rank ? 'text-ink' : 'text-faint'}`}>
            <span className="num w-5 text-[12px]">#{i + 1}</span>
            {role}
            {i === rank && <Pill tone="emerald">Matched</Pill>}
          </li>
        ))}
        {!ladder.length && (
          <li>
            <Loading label="Loading">
              <LinesSkeleton lines={3} />
            </Loading>
          </li>
        )}
      </ol>
      </details>
    </Section>
  );
}

function Trace({ lead, maxPages }: { lead: Lead; maxPages: number }) {
  const log = lead.research_log ?? [];
  const firstRead = log.find((e) => READ_METHODS.has(e.method) && e.words > 0)?.url ?? null;
  const [selected, setSelected] = useState<string | null>(firstRead);
  useEffect(() => setSelected(firstRead), [firstRead]);
  const { data: page, error, loading } = usePage(selected);
  return (
    <div className="border-t border-line">
      <p className="num px-4 pt-3 text-[13px] text-faint">
        {pagesRead(lead)} read · {pagesTried(lead)} of {maxPages} tried · {formatNumber(wordsRead(lead))} words kept
      </p>
      {log.length === 0 ? (
        <EmptyState icon={FileText} title="No page log">
          This lead came from funding news without a readable website.
        </EmptyState>
      ) : (
        <div className="grid lg:grid-cols-[minmax(0,340px)_1fr]">
          <ol className="border-b border-line p-2 lg:border-r lg:border-b-0">
            {log.map((e, i) => (
              <li key={e.url + i}>
                <button
                  type="button"
                  onClick={() => setSelected(e.url)}
                  aria-current={selected === e.url ? 'true' : undefined}
                  className={`interactive flex min-h-11 w-full items-center gap-2 rounded-md px-2 py-2 text-left lg:min-h-0 lg:py-1.5 ${selected === e.url ? 'bg-ink/6' : 'hover:bg-ink/3'}`}
                >
                  <span className="num w-4 text-[12px] text-faint">{i + 1}</span>
                  <span className="num min-w-0 flex-1 truncate text-[13px] text-ink">{pathOf(e.url)}</span>
                  <Pill tone={methodTone(e.method)}>{fetchLabels[e.method as keyof typeof fetchLabels] ?? e.method}</Pill>
                  <span className="num w-12 text-right text-[12px] text-faint">{e.words ? formatNumber(e.words) : '—'}</span>
                </button>
              </li>
            ))}
          </ol>
          <div className="min-w-0 p-4">
            {!selected ? (
              <p className="text-[13px] text-faint">Select a page to see the text the scorer read.</p>
            ) : loading ? (
              <Loading label="Loading cleaned text">
                <LinesSkeleton lines={6} />
              </Loading>
            ) : error || !page ? (
              <p className="text-[13px] text-faint">{error || 'Not cached.'} Cached pages are kept for 7 days.</p>
            ) : (
              <>
                <div className="mb-2 flex flex-wrap items-center gap-2 text-[13px] text-muted">
                  <ExternalLink href={page.url} className="num truncate">
                    {page.url}
                  </ExternalLink>
                  <span className="num ml-auto text-faint">{formatNumber(page.words)} words kept</span>
                </div>
                <pre className="num max-h-[420px] overflow-auto rounded-md border border-line bg-base p-3 text-[13px] leading-relaxed whitespace-pre-wrap text-muted">
                  {page.text || '(empty)'}
                </pre>
                <p className="mt-2 text-[13px] text-faint">
                  Cleaned text after removing scripts, menus and footers, capped at 5,000 characters per page. Raw HTML is not stored.
                </p>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function Row({ term, info, children }: { term: string; info?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-2">
      <dt className="flex items-center gap-1 text-[13px] text-faint">
        {term}
        {info && <Info>{info}</Info>}
      </dt>
      <dd className="min-w-0 text-right text-ink">{children}</dd>
    </div>
  );
}
