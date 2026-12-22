import { ArrowLeft, Check, Download, FileText, Loader2, Minus, SearchX, UserCheck } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { methodTone, ReadBy } from '../components/EvidencePanel';
import { EmptyState, ExternalLink, Pill, ScoreBar, Section } from '../components/ui';
import { approveFit, useLeads, usePage, useSettings } from '../lib/api';
import { fetchLabels, formatDateTime, formatNumber, leadStatus, pathOf, READ_METHODS, stageText } from '../lib/format';
import { certification, ladderRank, pagesRead, pagesTried, stageConfirmed, wordsRead } from '../lib/signals';
import { useToast, useWorkspace } from '../lib/store';
import type { Lead, Settings } from '../lib/types';

export function ProspectDetail() {
  const { id } = useParams();
  const { leads, loading, error, reload } = useLeads();
  const [approving, setApproving] = useState(false);
  const { data: settings } = useSettings();
  const lead = leads.find((l) => l.id === Number(id));
  const { importLeads, isImported } = useWorkspace();
  const toast = useToast();
  const navigate = useNavigate();

  if (loading && !lead)
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-muted">
        <Loader2 className="size-4 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" /> Loading…
      </div>
    );
  if (!lead)
    return (
      <EmptyState icon={SearchX} title="Prospect not found" action={<Link className="btn" to="/prospects">Back to Prospects</Link>}>
        {error || 'This record may belong to a run that was removed.'}
      </EmptyState>
    );

  const status = leadStatus[lead.status];
  const imported = isImported(lead);
  const maxPages = settings?.scraper.max_pages ?? 6;

  return (
    <>
      <header className="border-b border-line px-4 py-4 sm:px-5 lg:px-8">
        <Link to="/prospects" className="interactive -ml-1 inline-flex min-h-10 items-center gap-1 px-1 text-[13px] text-faint hover:text-muted lg:min-h-0 lg:text-[12px]">
          <ArrowLeft className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> Prospects
        </Link>
        <div className="mt-2 flex flex-wrap items-center gap-2.5">
          <h1 className="text-[20px] font-semibold text-ink lg:text-[17px]">{lead.name}</h1>
          {lead.domain && (
            <ExternalLink href={`https://${lead.domain}`} className="num inline-flex min-h-10 items-center text-[12px] lg:min-h-0">
              {lead.domain}
            </ExternalLink>
          )}
          <Pill tone={status?.tone}>{status?.label ?? lead.status}</Pill>
          <Pill>{stageText(lead.stage)}</Pill>
          {lead.saas === false && <Pill tone="rose">Not SaaS</Pill>}
          <span className="flex w-full flex-wrap items-center gap-2 sm:ml-auto sm:w-auto">
            <span className="text-[12px] text-faint">ICP</span>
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
              {imported ? 'In Workspace' : 'Import to Workspace'}
            </button>
          </span>
        </div>
        <p className="mt-2 max-w-3xl text-[13px] text-muted">{lead.evidence}</p>
        {lead.status === 'fit_review' && (
          <p className="mt-1 max-w-3xl text-[12px] text-amber-800">
            Fit review (score {lead.score}): the rules found some evidence but not enough to qualify on their own. Check the facts below; Approve fit
            looks up the contact and makes it qualified.
          </p>
        )}
        {lead.approved_by && (
          <p className="mt-1 text-[12px] text-faint">
            Approved by the {lead.approved_by} after review · score unchanged at {lead.score}
          </p>
        )}
        <p className="num mt-1 text-[11px] text-faint">
          Run #{lead.run_id} · {formatDateTime(lead.run_started)} · {lead.run_mode === 'list' ? 'Monday list' : 'Funding news'}
        </p>
      </header>

      <div className="space-y-5 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        <div className="grid gap-4 xl:grid-cols-3">
          <StageRubric lead={lead} settings={settings} />
          <ScoreRubric lead={lead} settings={settings} />
          <LadderRubric lead={lead} settings={settings} />
        </div>
        <Trace lead={lead} maxPages={maxPages} />
      </div>
    </>
  );
}

function Verdict({ ok, children }: { ok: boolean | null; children: React.ReactNode }) {
  const Icon = ok ? Check : Minus;
  return (
    <div className={`flex items-center gap-1.5 text-[12px] ${ok ? 'text-emerald-700' : ok === false ? 'text-rose-700' : 'text-amber-800'}`}>
      <Icon className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
      {children}
    </div>
  );
}

function StageRubric({ lead, settings }: { lead: Lead; settings: Settings | null }) {
  const allowed = ['A', 'B', 'C'].includes(String(lead.stage));
  const confirmed = stageConfirmed(lead);
  const cert = certification(lead);
  return (
    <Section title="1 · Stage & Eligibility" aside="Rubric">
      <dl className="divide-y divide-line text-[13px]">
        <Row term="Funding stage">{stageText(lead.stage)}</Row>
        <Row term="Rule">{settings ? `Series ${settings.stages.allowed.join('–')} only; unconfirmed → fit review` : 'Series A–C only'}</Row>
        <Row term="Certification">
          <Pill tone={cert.tone} title={cert.detail}>
            {cert.label}
          </Pill>
        </Row>
        <Row term="B2B SaaS">{lead.saas === false ? 'No' : lead.b2b === false ? 'Not B2B' : 'Yes'}</Row>
      </dl>
      <div className="space-y-2 border-t border-line px-4 py-3">
        {lead.stage_quote ? (
          <>
            <blockquote className="border-l-2 border-line-strong pl-2.5 text-[12.5px] text-muted">“{lead.stage_quote}”</blockquote>
            <ExternalLink href={lead.stage_url} className="text-[12px]">
              Funding source
            </ExternalLink>
          </>
        ) : (
          <p className="text-[12px] text-faint">No quoted funding source.</p>
        )}
        <Verdict ok={allowed && confirmed ? true : allowed || lead.stage === 'unknown' ? null : false}>
          {allowed && confirmed ? 'Eligible stage, confirmed by a source' : lead.stage === 'unknown' || !confirmed ? 'Stage not confirmed: check before outreach' : 'Outside Series A–C'}
        </Verdict>
      </div>
    </Section>
  );
}

function ScoreRubric({ lead, settings }: { lead: Lead; settings: Settings | null }) {
  const signals = settings?.signals ?? [];
  return (
    <Section title="2 · ICP Score" aside={<span className="num">{lead.score}/100</span>}>
      <ul className="divide-y divide-line">
        {(signals.length ? signals : lead.points.map((_, i) => ({ name: `Signal ${i + 1}`, max: 0, computed: false, tiers: [] }))).map((s, i) => {
          const points = lead.points[i] ?? 0;
          const rows = (lead.signal_evidence ?? []).filter((e) => e.signal === s.name && e.rule);
          const ev = lead.signal_evidence?.find((e) => e.signal === s.name);
          const tier = rows.length ? undefined : s.tiers.find((t) => t.points === points);   // runs before the rules table
          return (
            <li key={s.name} className="px-4 py-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] text-ink">{s.name}</span>
                <span className="num text-[12px] text-muted">
                  {points}
                  <span className="text-faint">/{s.max}</span>
                </span>
              </div>
              <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-ink/8" aria-hidden="true">
                <div className="h-full rounded-full bg-accent" style={{ width: `${s.max ? (points / s.max) * 100 : 0}%` }} />
              </div>
              {rows.map((row) => (
                <div key={row.fact} className="mt-2">
                  <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
                    <span className="num text-ink">+{row.points}</span>
                    <span className="min-w-0 text-muted">{row.rule}</span>
                    <ReadBy by={row.by ?? 'code'} />
                  </div>
                  {row.quote && <blockquote className="mt-1 border-l-2 border-line-strong pl-2.5 text-[12px] text-muted">“{row.quote}”</blockquote>}
                </div>
              ))}
              {tier && <p className="mt-1.5 text-[12px] text-faint">{tier.rule}</p>}
              {!rows.length && ev?.quote && !ev.computed && <blockquote className="mt-1 border-l-2 border-line-strong pl-2.5 text-[12px] text-muted">“{ev.quote}”</blockquote>}
            </li>
          );
        })}
      </ul>
      {settings && (
        <p className="border-t border-line px-4 py-2.5 text-[12px] text-faint">
          {settings.thresholds.qualified}+ qualifies · {settings.thresholds.review}–{settings.thresholds.qualified - 1} fit review · below {settings.thresholds.review} dropped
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
    <Section title="3 · Decision-Maker Ladder" aside={small ? 'Under 50 people' : '50+ people'}>
      <dl className="divide-y divide-line text-[13px]">
        <Row term="Contact">{lead.contact || <span className="text-faint">None found</span>}</Row>
        <Row term="Role">{lead.role || <span className="text-faint">—</span>}</Row>
        <Row term="Email">
          <span className="num truncate text-[12px]">{lead.email || '—'}</span>
        </Row>
        <Row term="Source">
          {lead.contact_source ? `${lead.contact_source}${typeof lead.contact_confidence === 'number' ? ` · ${lead.contact_confidence}%` : ''}` : '—'}
        </Row>
      </dl>
      <ol className="border-t border-line px-4 py-3">
        {ladder.map((role, i) => (
          <li key={role} className={`flex items-center gap-2 py-0.5 text-[12px] capitalize ${i === rank ? 'text-ink' : 'text-faint'}`}>
            <span className="num w-5 text-[11px]">#{i + 1}</span>
            {role}
            {i === rank && <Pill tone="emerald">Matched</Pill>}
          </li>
        ))}
        {!ladder.length && <li className="text-[12px] text-faint">Loading ladder…</li>}
      </ol>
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
    <Section
      title="Agentic Research Trace"
      aside={
        <span className="num">
          {pagesRead(lead)} read · {pagesTried(lead)}/{maxPages} tried · {formatNumber(wordsRead(lead))} words kept
        </span>
      }
    >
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
                  <span className="num w-4 text-[11px] text-faint">{i + 1}</span>
                  <span className="num min-w-0 flex-1 truncate text-[12px] text-ink">{pathOf(e.url)}</span>
                  <Pill tone={methodTone(e.method)}>{fetchLabels[e.method as keyof typeof fetchLabels] ?? e.method}</Pill>
                  <span className="num w-12 text-right text-[11px] text-faint">{e.words ? formatNumber(e.words) : '—'}</span>
                </button>
              </li>
            ))}
          </ol>
          <div className="min-w-0 p-4">
            {!selected ? (
              <p className="text-[12px] text-faint">Select a page to see the text the scorer read.</p>
            ) : loading ? (
              <p className="text-[12px] text-faint">Loading cleaned text…</p>
            ) : error || !page ? (
              <p className="text-[12px] text-faint">{error || 'Not cached.'} Cached pages are kept for 7 days.</p>
            ) : (
              <>
                <div className="mb-2 flex flex-wrap items-center gap-2 text-[12px] text-muted">
                  <ExternalLink href={page.url} className="num truncate">
                    {page.url}
                  </ExternalLink>
                  <span className="num ml-auto text-faint">{formatNumber(page.words)} words kept</span>
                </div>
                <pre className="num max-h-[420px] overflow-auto rounded-md border border-line bg-base p-3 text-[12px] leading-relaxed whitespace-pre-wrap text-muted">
                  {page.text || '(empty)'}
                </pre>
                <p className="mt-2 text-[12px] text-faint">
                  Cleaned text after removing scripts, menus and footers, capped at 5,000 characters per page. Raw HTML is not stored.
                </p>
              </>
            )}
          </div>
        </div>
      )}
    </Section>
  );
}

function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-2">
      <dt className="text-[12px] text-faint">{term}</dt>
      <dd className="min-w-0 text-right text-ink">{children}</dd>
    </div>
  );
}
