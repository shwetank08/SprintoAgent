// The home page: the Demo Day Live dashboard (Session 5 deck, slides 32 and 35). One screen with the 8 things the
// judges look for, refreshed every 2 seconds without a refresh button, and written so a first-time visitor can
// tell what the agent does and what to do next.
import { ArrowRight, Check, CircleCheck, Loader2, Paperclip, PencilLine, Search, Send, Bot, X, type LucideIcon } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { fetchJson } from '../lib/api';
import { GLOSSARY, stageText } from '../lib/format';
import { FindCompanies } from '../components/FindCompanies';
import { Info } from '../components/ui';
import { useWorkspace } from '../lib/store';
import type { Company, LiveData, ReplyIntent, Thread, ThreadMessage } from '../lib/types';
import { disagreement } from '../lib/workspace';
import { HomeSkeleton, Loading } from '../components/Skeleton';

const POLL_MS = 2000;
const MIN_FITS = 3;

type Tone = 'green' | 'amber' | 'blue' | 'gray' | 'rose';
const TONES: Record<Tone, string> = {
  green: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  amber: 'bg-amber-50 text-amber-900 ring-amber-200',
  blue: 'bg-sky-50 text-sky-800 ring-sky-200',
  gray: 'bg-stone-100 text-stone-700 ring-stone-200',
  rose: 'bg-rose-50 text-rose-800 ring-rose-200',
};

const INTENT: Record<Exclude<ReplyIntent, 'none'>, { label: string; tone: Tone }> = {
  interested: { label: 'Interested', tone: 'green' },
  accepted: { label: 'Accepted a time', tone: 'green' },
  counter_proposed: { label: 'Asked for other times', tone: 'amber' },
  unclear: { label: 'Unclear', tone: 'amber' },
  not_interested: { label: 'Not interested', tone: 'gray' },
  out_of_office: { label: 'Out of office', tone: 'gray' },
  wrong_person: { label: 'Wrong person', tone: 'gray' },
};

const clock = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
const slot = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata',
  weekday: 'short',
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});
const timeIST = (iso: string) => clock.format(new Date(iso));
const slotIST = (iso: string) => slot.format(new Date(iso));
const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`;

function useLive() {
  const [data, setData] = useState<LiveData | null>(null);
  const [offline, setOffline] = useState(false);
  const reload = useCallback(async () => {
    try {
      setData(await fetchJson<LiveData>('/api/live'));
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);
  useEffect(() => {
    reload();
    const timer = setInterval(() => {
      if (!document.hidden) reload();
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [reload]);
  return { data, offline, reload };
}

// ---------------------------------------------------------------- small pieces

function Tag({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex h-6 shrink-0 items-center rounded-md px-2 text-[13px] font-semibold whitespace-nowrap ring-1 ring-inset ${TONES[tone]}`}>
      {children}
    </span>
  );
}

function Num({ n, done = false }: { n: number; done?: boolean }) {
  return (
    <span className={`grid size-7 shrink-0 place-items-center rounded-full text-[14px] font-semibold ${done ? 'bg-emerald-600 text-white' : 'bg-accent text-white'}`} aria-hidden="true">
      {done ? <Check className="size-4" strokeWidth={2.5} /> : n}
    </span>
  );
}

/** A panel with a short title; its explanation sits behind a "?" so the page stays quiet. */
function Card({ n, title, hint, id, children, className = '' }: { n: number; title: ReactNode; hint: ReactNode; id?: string; children: ReactNode; className?: string }) {
  const labelId = `panel-${n}-${id ?? 'x'}`;
  return (
    <section id={id} aria-labelledby={labelId} className={`min-w-0 scroll-mt-16 rounded-xl border border-line bg-surface p-4 sm:p-5 lg:scroll-mt-20 ${className}`}>
      <h2 id={labelId} className="mb-4 flex items-center gap-1.5 text-[16px] font-semibold text-ink">
        <span className="min-w-0">{title}</span>
        <Info>{hint}</Info>
      </h2>
      {children}
    </section>
  );
}

function Label({ children }: { children: ReactNode }) {
  return <p className="text-[13px] font-medium text-faint">{children}</p>;
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed border-line-strong bg-surface-2 px-4 py-6 text-center text-[14px] text-muted">{children}</p>;
}

function threadTag(t: Thread): { label: string; tone: Tone } {
  if (t.status === 'booked') return { label: 'Meeting booked', tone: 'green' };
  if (t.status === 'escalated') return { label: 'Needs you', tone: 'rose' };
  if (t.reply_status !== 'none') return INTENT[t.reply_status];
  return { label: 'Awaiting reply', tone: 'blue' };
}

const lastReply = (t: Thread | undefined): ThreadMessage | undefined => [...(t?.messages ?? [])].reverse().find((m) => m.direction === 'in');

// ---------------------------------------------------------------- the page

export function Live() {
  const { data, offline, reload } = useLive();
  const [companyId, setCompanyId] = useState<number | null>(null);
  const [threadId, setThreadId] = useState<number | null>(null); // null: follow the latest activity

  const fits = useMemo(() => (data?.workspace.companies ?? []).filter((c) => c.status !== 'dropped' && c.status !== 'flagged'), [data]);
  const threads = data?.threads ?? [];
  const pending = fits.filter((c) => c.status === 'pending');
  const toReview = pending.find((c) => c.id === companyId) ?? pending[0];
  const thread = threads.find((t) => t.id === threadId) ?? threads[0];

  const select = (id: number) => {
    setCompanyId(id);
    document.getElementById('review')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  // Links such as /#meetings (the calendar icon) land on their section once the live data has loaded.
  const { hash } = useLocation();
  const loaded = Boolean(data);
  useEffect(() => {
    if (loaded && hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [loaded, hash]);

  return (
    <div className="mx-auto flex max-w-[1440px] flex-col gap-4 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
      <header className="relative overflow-hidden rounded-2xl border border-line bg-gradient-to-br from-surface via-surface to-accent-soft px-5 py-6 sm:px-7 sm:py-7">
        {/* A soft gold glow in the corner: decoration only. */}
        <div className="pointer-events-none absolute -top-24 -right-20 size-72 rounded-full bg-accent/10 blur-3xl" aria-hidden="true" />
        <div className="relative flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
          <div className="min-w-0 max-w-3xl">
            <p className="flex items-center gap-2 text-[12px] font-semibold tracking-[0.08em] text-accent uppercase">
              <span className="grid size-6 place-items-center rounded-md bg-accent text-white">
                <Bot className="size-3.5" strokeWidth={2} aria-hidden="true" />
              </span>
              AI sales agent for Sprinto
            </p>
            <h1 className="mt-3 text-[28px] leading-[1.15] font-semibold tracking-[-0.02em] text-ink sm:text-[34px]">
              Sprinto Outbound Agent
            </h1>
            <p className="mt-3 max-w-2xl text-[16px] leading-relaxed text-muted sm:text-[17px]">
              Finds software companies that will soon need a security certificate, shows the proof from their own
              websites, and books a meeting with them. You approve every first email.
              <Info>{GLOSSARY.certificate}</Info>
            </p>
          </div>
          <span
            role="status"
            className="inline-flex h-9 items-center gap-2 rounded-full border border-line bg-surface px-3.5 text-[14px] font-medium text-muted shadow-sm"
            title="This page refreshes itself every 2 seconds"
          >
            <span className="relative flex size-2.5" aria-hidden="true">
              {!offline && <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-60 motion-reduce:hidden" />}
              <span className={`relative inline-flex size-2.5 rounded-full ${offline ? 'bg-amber-500' : 'bg-emerald-500'}`} />
            </span>
            {offline ? 'Reconnecting…' : 'Live'}
          </span>
        </div>
        <ul className="relative mt-5 flex flex-wrap gap-2 text-[13px] text-muted">
          {[
            ['Find', 'Reads websites, job boards and funding news'],
            ['Prove', 'Every point backed by a quote'],
            ['Book', 'Replies and books calls by itself'],
          ].map(([k, v]) => (
            <li key={k} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface/80 px-3 py-1">
              <span className="font-semibold text-ink">{k}</span>
              <span aria-hidden="true" className="text-faint">·</span>
              {v}
            </li>
          ))}
        </ul>
        <p className="relative mt-4 text-[13px] text-faint">
          All emails go to the Demo Day test inbox: <strong className="font-semibold text-muted">{data?.recipient ?? 'info@dayoneconsulting.in'}</strong>
        </p>
      </header>

      {!data ? (
        offline ? (
          <p className="py-16 text-muted">The local server is not reachable. Start it with python server.py.</p>
        ) : (
          <Loading label="Loading live results">
            <HomeSkeleton />
          </Loading>
        )
      ) : (
        <>
          <Steps data={data} fits={fits.length} pending={pending.length} />
          <NextStep data={data} fits={fits.length} next={toReview} threads={threads} />
          <div id="find" className="scroll-mt-16 lg:scroll-mt-20">
            <FindCompanies fromHome defaultOpen={fits.length < MIN_FITS} />
          </div>

          <div className="grid gap-4 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
            <Companies fits={fits} threads={threads} selected={toReview?.id} onSelect={select} recipient={data.recipient} />
            <ReviewAndSend key={toReview?.id ?? 0} company={toReview} recipient={data.recipient} onSent={reload} />
          </div>

          <Card n={3} title="Results so far" id="live" hint="Running totals for this demo. They update on their own.">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Counter value={data.counters.emails_sent} label="Emails sent" />
              <Counter value={data.counters.replies} label="Replies received" />
              <Counter value={data.counters.meetings} label="Meetings booked" />
              <Counter value={seconds(data.counters.reply_seconds)} label="Average reply time" />
            </div>
          </Card>

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.5fr)_minmax(0,1.2fr)]">
            <Conversations threads={threads} selected={thread?.id} onSelect={setThreadId} />
            <Chain thread={thread} />
            <Reading thread={thread} />
          </div>

          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1.1fr)]">
            <ActionLog data={data} />
            <Meetings data={data} />
            <Disagreement data={data} />
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- how it works, and what to do next

function Steps({ data, fits, pending }: { data: LiveData; fits: number; pending: number }) {
  const steps: { icon: LucideIcon; href: string; title: string; text: string; status: string; done: boolean }[] = [
    {
      icon: Search,
      href: '#icp',
      title: 'Find companies that fit',
      text: 'Reads websites, job posts and funding news, and scores each company.',
      status: fits >= MIN_FITS ? `${fits} found` : `${fits} of ${MIN_FITS} found`,
      done: fits >= MIN_FITS,
    },
    {
      icon: Send,
      href: '#review',
      title: 'You approve the emails',
      text: 'Nothing is sent until you say so.',
      status: pending ? `${plural(pending, 'draft')} waiting for you` : data.counters.emails_sent ? 'All drafts decided' : 'No drafts yet',
      done: pending === 0 && data.counters.emails_sent > 0,
    },
    {
      icon: Bot,
      href: '#live',
      title: 'It handles the replies',
      text: 'Answers in seconds and books a 30-minute call.',
      status: `${plural(data.threads.length, 'conversation')} · ${plural(data.counters.meetings, 'meeting')} booked`,
      done: data.counters.meetings > 0,
    },
  ];
  return (
    <nav aria-label="How it works" className="grid gap-3 md:grid-cols-3">
      {steps.map((s, i) => (
        <a key={s.href} href={s.href} className="interactive group flex gap-3 rounded-xl border border-line bg-surface p-4 hover:border-line-strong">
          <Num n={i + 1} done={s.done} />
          <span className="min-w-0">
            <span className="flex items-center gap-1.5 font-semibold text-ink">
              <s.icon className="size-4 text-accent" strokeWidth={1.75} aria-hidden="true" /> {s.title}
            </span>
            <span className="mt-1 block text-[14px] leading-5 text-muted">{s.text}</span>
            <span className={`mt-2 block text-[13px] font-semibold ${s.done ? 'text-emerald-700' : 'text-accent'}`}>{s.status}</span>
          </span>
        </a>
      ))}
    </nav>
  );
}

/** One plain sentence saying what needs doing now, with the button that does it. */
function NextStep({ data, fits, next, threads }: { data: LiveData; fits: number; next?: Company; threads: Thread[] }) {
  const needsYou = threads.filter((t) => t.status === 'escalated');
  const waiting = threads.filter((t) => t.status === 'waiting');
  let text: ReactNode;
  let action: ReactNode = null;
  if (needsYou.length) {
    text = `The agent handed ${needsYou.map((t) => t.company).join(', ')} to you: ${needsYou[0].escalation}`;
    action = <Link to="/replies" className="btn btn-primary">Answer it <ArrowRight className="size-3.5" strokeWidth={1.5} aria-hidden="true" /></Link>;
  } else if (next) {
    text = (
      <>
        Read the draft email to <strong className="font-semibold">{next.name}</strong> below, then click <strong className="font-semibold">Approve and send</strong>.
      </>
    );
    action = <a href="#review" className="btn btn-primary">Review the draft <ArrowRight className="size-3.5" strokeWidth={1.5} aria-hidden="true" /></a>;
  } else if (fits < MIN_FITS) {
    text = `You need at least ${MIN_FITS} companies that fit and have ${fits}. Run a search on Prospects and import the fits it finds.`;
    action = <Link to="/prospects" className="btn btn-primary">Find companies <ArrowRight className="size-3.5" strokeWidth={1.5} aria-hidden="true" /></Link>;
  } else if (waiting.length) {
    text = `Waiting for ${plural(waiting.length, 'reply', 'replies')}. When one arrives, the agent reads and answers it within seconds. Watch the conversations below.`;
  } else {
    text = data.counters.meetings ? 'Every conversation is finished. The booked meetings are listed below.' : 'Every conversation is finished.';
  }
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl border border-accent/30 bg-accent-soft px-4 py-3">
      <CircleCheck className="size-5 shrink-0 text-accent" strokeWidth={1.75} aria-hidden="true" />
      <p className="min-w-0 flex-1 text-[14px] text-ink">
        <span className="font-semibold text-accent">Next: </span>
        {text}
      </p>
      {action}
    </div>
  );
}

const seconds = (s: number | null) => (s === null ? '—' : s < 120 ? `${Math.round(s)} s` : `${(s / 60).toFixed(1)} min`);

function Counter({ value, label }: { value: ReactNode; label: string }) {
  return (
    <div className="rounded-lg bg-surface-3 px-4 py-3.5">
      <p className="num text-[28px] leading-8 font-semibold text-ink">{value}</p>
      <p className="mt-1 text-[14px] text-muted">{label}</p>
    </div>
  );
}

// ---------------------------------------------------------------- 1. ICP-fit companies

function sourcesOf(c: Company) {
  const list = [...(c.sources ?? [])];
  if (c.stage_url && !list.some((s) => s.url === c.stage_url)) list.push({ label: 'Funding news', url: c.stage_url });
  return list.slice(0, 3).map((s) => ({ ...s, label: s.label.replace(/\s*\(.*\)\s*$/, '') }));
}

/** The company's research page: score per signal, the quote behind each point, and the pages read. */
const whyChosen = (c: Company) =>
  c.leadId ? `/prospects/${c.leadId}?from=home` : `/prospects/find?site=${encodeURIComponent(c.domain || c.name)}&from=home`;

function Companies({ fits, threads, selected, onSelect, recipient }: { fits: Company[]; threads: Thread[]; selected?: number; onSelect: (id: number) => void; recipient: string }) {
  return (
    <Card
      n={1}
      id="icp"
      title={`Companies that fit (${fits.length} of at least ${MIN_FITS})`}
      hint="Growing software companies that sell to businesses and don’t have a security certificate yet: the companies Sprinto sells to. Contact emails are shown for reference only; every email actually goes to the Demo Day test inbox."
    >
      {fits.length === 0 ? (
        <Empty>
          No companies yet. <Link to="/prospects" className="font-semibold text-accent underline underline-offset-2">Run a search on Prospects</Link> and import the ones that fit.
        </Empty>
      ) : (
        <>
          <div role="table" aria-label="Companies that fit" className="text-[14px]">
            <div role="row" className="hidden gap-4 border-b border-line pb-2 text-[13px] font-medium text-faint md:grid md:grid-cols-[140px_minmax(0,1fr)_190px]">
              <span role="columnheader">Company</span>
              <span role="columnheader">Why it fits</span>
              <span role="columnheader">Contact</span>
            </div>
            {fits.map((c) => {
              const sent = c.status === 'sent' || threads.some((t) => t.company === c.name);
              const active = c.id === selected;
              return (
                <div
                  role="row"
                  key={c.id}
                  className={`grid gap-2 border-b border-line py-3 last:border-b-0 md:grid-cols-[140px_minmax(0,1fr)_190px] md:gap-4 ${active ? '-mx-2 rounded-lg bg-accent-soft px-2' : ''}`}
                >
                  <div role="cell" className="flex flex-wrap items-center gap-x-2 gap-y-1 md:block">
                    <Link
                      to={whyChosen(c)}
                      className="font-semibold text-ink underline decoration-line-strong underline-offset-2 hover:decoration-accent"
                      title={`Why ${c.name} was chosen: score breakdown, quotes and pages read`}
                    >
                      {c.name}
                    </Link>
                    <span className="num block text-[13px] text-faint" title="Fit score out of 100 and funding stage">
                      Fit {c.score}/100 · {stageText(c.stage)}
                    </span>
                    <span className="md:mt-1.5 md:block">
                      {sent ? <Tag tone="green">Email sent</Tag> : c.status === 'rejected' ? <Tag tone="rose">Rejected</Tag> : <Tag tone="amber">Waiting for review</Tag>}
                    </span>
                    {c.status === 'pending' && (
                      <button type="button" onClick={() => onSelect(c.id)} aria-pressed={active} className="text-[13px] font-medium text-accent hover:underline md:mt-1.5 md:block">
                        Review email
                      </button>
                    )}
                  </div>
                  <div role="cell" className="text-muted">
                    <span className="line-clamp-2 text-ink">{c.evidence}</span>{' '}
                    <Link to={whyChosen(c)} className="mr-1 inline-flex items-center gap-0.5 font-medium text-accent hover:underline">
                      Why it was chosen <ArrowRight className="size-3" strokeWidth={1.5} aria-hidden="true" />
                    </Link>
                    {sourcesOf(c).length > 0 && <span className="text-faint">· Sources: </span>}
                    {sourcesOf(c).map((s, i) => (
                      <span key={`${s.url}-${i}`}>
                        {i > 0 && ', '}
                        <a href={s.url} target="_blank" rel="noreferrer" className="text-sky-700 underline underline-offset-2 hover:text-sky-900">
                          {s.label}
                        </a>
                      </span>
                    ))}
                  </div>
                  <div role="cell" className="min-w-0 text-ink">
                    <span className="font-medium">{c.contact || 'No contact found'}</span>
                    {c.role && <span className="block text-[13px] text-muted">{c.role}</span>}
                    {c.email && (
                      <span className="mt-1 flex flex-wrap items-center gap-1.5">
                        <span className="break-all text-[13px] text-muted">{c.email}</span>
                        <Tag tone="gray" title={`Shown for reference only. Every email actually goes to ${recipient}.`}>
                          not emailed
                        </Tag>
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- 2. Review and send

function ReviewAndSend({ company, recipient, onSent }: { company?: Company; recipient: string; onSent: () => void }) {
  const { decideDraft } = useWorkspace();
  const [text, setText] = useState(company?.draft ?? '');
  const [editing, setEditing] = useState(false);
  const [reason, setReason] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const dirty = Boolean(company) && text.trim() !== (company?.draft ?? '').trim();
  const hint = 'The email the AI wrote for this company. Read it, change anything you like, then send it, or reject it. Your changes teach the AI.';

  if (!company) {
    return (
      <Card n={2} id="review" title="Approve the email" hint={hint}>
        <Empty>No emails waiting for you.</Empty>
      </Card>
    );
  }

  const decide = async (kind: 'approved' | 'edited' | 'rejected') => {
    setBusy(true);
    setError('');
    const result = await decideDraft(company.id, kind, text, reason);
    setBusy(false);
    if (!result.ok) return setError(result.error);
    onSent();
  };

  return (
    <Card n={2} id="review" title={`Email to ${company.name}`} hint={hint}>
      <dl className="grid grid-cols-[72px_minmax(0,1fr)] gap-x-3 gap-y-2 text-[14px]">
        <dt className="text-faint">To</dt>
        <dd className="break-all text-ink">{recipient}</dd>
        <dt className="text-faint">Subject</dt>
        <dd className="font-semibold text-ink">Compliance at {company.name}</dd>
        <dt className="text-faint">Written for</dt>
        <dd className="text-ink">
          {company.contact || 'no contact found'}
          {company.role ? `, ${company.role}` : ''}
        </dd>
      </dl>
      <label htmlFor="draft" className="mt-4 mb-1.5 flex items-center justify-between text-[13px] font-medium text-faint">
        Email
        {editing && <span className="text-accent">Editing</span>}
      </label>
      <textarea
        id="draft"
        name="draft"
        value={text}
        readOnly={!editing}
        onChange={(e) => setText(e.target.value)}
        rows={8}
        className={`field w-full resize-y leading-6 [field-sizing:content] ${editing ? 'border-accent' : 'bg-surface-2'}`}
      />
      {(dirty || rejecting) && (
        <div className="mt-3">
          <label htmlFor="reason" className="text-[13px] font-medium text-faint">
            {rejecting ? 'Why are you rejecting it?' : 'Why did you change it?'} (the AI learns from this)
          </label>
          <input id="reason" name="reason" value={reason} onChange={(e) => setReason(e.target.value)} className="field mt-1 w-full" autoComplete="off" placeholder="e.g. Shorter opener, ask for the call sooner…" />
        </div>
      )}
      {error && (
        <p role="alert" className="mt-3 text-[14px] text-rose-700">
          {error}
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button type="button" className="btn btn-primary" onClick={() => decide(dirty ? 'edited' : 'approved')} disabled={busy || rejecting || !text.trim()}>
          {busy ? <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" /> : <Send className="size-3.5" strokeWidth={1.5} aria-hidden="true" />}
          Approve and send
        </button>
        <button type="button" className="btn" onClick={() => setEditing((v) => !v)} disabled={busy || rejecting} aria-pressed={editing}>
          <PencilLine className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> {editing ? 'Done editing' : 'Edit'}
        </button>
        {rejecting ? (
          <span className="ml-auto flex gap-2">
            <button type="button" className="btn" onClick={() => setRejecting(false)} disabled={busy}>
              Cancel
            </button>
            <button type="button" className="btn btn-danger" onClick={() => decide('rejected')} disabled={busy || !reason.trim()}>
              <X className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> Confirm reject
            </button>
          </span>
        ) : (
          <button type="button" className="btn btn-ghost ml-auto text-rose-700" disabled={busy} onClick={() => setRejecting(true)}>
            <X className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> Reject
          </button>
        )}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- 4. Conversations and the full email chain

function Conversations({ threads, selected, onSelect }: { threads: Thread[]; selected?: number; onSelect: (id: number) => void }) {
  return (
    <Card n={4} title="Conversations" hint="Each email you send starts a conversation. Click one to read it. New replies appear on their own.">
      {threads.length === 0 ? (
        <Empty>None yet. One starts when you send an email.</Empty>
      ) : (
        <ul className="flex flex-col gap-2">
          {threads.map((t) => {
            const tag = threadTag(t);
            const active = t.id === selected;
            return (
              <li key={t.id}>
                <button
                  type="button"
                  onClick={() => onSelect(t.id)}
                  aria-pressed={active}
                  className={`interactive flex w-full items-center justify-between gap-2 rounded-lg border px-3 py-2.5 text-left ${active ? 'border-accent bg-accent-soft' : 'border-line hover:border-line-strong'}`}
                >
                  <span className="min-w-0">
                    <span className="block truncate font-semibold text-ink">{t.company}</span>
                    <span className="block truncate text-[13px] text-faint">
                      {t.contact || 'Prospect'} · {plural(t.messages.length, 'email')}
                    </span>
                  </span>
                  <Tag tone={tag.tone}>{tag.label}</Tag>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function Chain({ thread }: { thread?: Thread }) {
  return (
    <Card n={4} title={thread ? `Emails with ${thread.company}` : 'The emails'} hint="Every email in the conversation, oldest first. Shaded ones are the company’s replies.">
      {!thread ? (
        <Empty>None yet.</Empty>
      ) : (
        <ol className="flex max-h-[520px] flex-col gap-2.5 overflow-y-auto pr-1" aria-live="polite">
          {thread.messages.map((m) => (
            <li key={m.id} className={`rounded-lg border px-3.5 py-3 ${m.direction === 'in' ? 'border-line-strong bg-surface-3' : 'border-line bg-surface'}`}>
              <div className="mb-1 flex items-center justify-between gap-2 text-[13px] text-faint">
                <span className="font-medium">{m.direction === 'in' ? `${thread.contact || 'Prospect'} replied` : 'Agent sent'}</span>
                <span className="num">{timeIST(m.created)} IST</span>
              </div>
              <p className="whitespace-pre-line text-ink">{m.body}</p>
              {m.sent_key?.endsWith(':confirm') && (
                <p className="mt-1.5 flex items-center gap-1 text-[13px] text-faint">
                  <Paperclip className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> Calendar invite attached
                </p>
              )}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- 5. The agent's reading of the last reply

function Reading({ thread }: { thread?: Thread }) {
  const reply = lastReply(thread);
  const intent = reply?.intent && reply.intent !== 'none' ? INTENT[reply.intent] : null;
  return (
    <Card n={5} title="What the last reply means" hint="How the AI understood the latest reply, and the exact words that decided it. This decides what it does next: answer, book a meeting, or hand it to you." className="md:col-span-2 xl:col-span-1">
      {!reply ? (
        <Empty>No reply yet.</Empty>
      ) : (
        <div className="flex flex-col gap-3.5">
          <div>
            <Label>Meaning</Label>
            <div className="mt-1">{intent ? <Tag tone={intent.tone}>{intent.label}</Tag> : <Tag tone="blue">Reading…</Tag>}</div>
          </div>
          <details className="group">
            <summary className="cursor-pointer text-[13px] font-medium text-faint hover:text-muted">Other meanings it considered</summary>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {Object.entries(INTENT)
                .filter(([key]) => key !== reply.intent)
                .map(([key, v]) => (
                  <span key={key} className="opacity-55">
                    <Tag tone={v.tone}>{v.label}</Tag>
                  </span>
                ))}
            </div>
          </details>
          <div>
            <Label>Why</Label>
            <p className="mt-0.5 text-ink">{reply.reason || '—'}</p>
          </div>
          <div>
            <Label>The exact words that decided it</Label>
            {reply.quote ? <blockquote className="mt-1 border-l-2 border-accent bg-surface-3 px-3 py-2 text-ink italic">“{reply.quote}”</blockquote> : <p className="mt-0.5 text-faint">—</p>}
          </div>
          {thread?.status === 'escalated' && (
            <p className="rounded-lg bg-rose-50 px-3 py-2 text-[14px] text-rose-800 ring-1 ring-rose-200 ring-inset">
              Handed to you: {thread.escalation}{' '}
              <Link to="/replies" className="font-semibold underline underline-offset-2">
                Answer it
              </Link>
            </p>
          )}
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- 6–8. Action log, meetings, disagreement score

function ActionLog({ data }: { data: LiveData }) {
  return (
    <Card n={6} title="Activity" hint="Everything the AI did, newest first, including when it chose not to reply." className="md:col-span-2 xl:col-span-1">
      {data.log.length === 0 ? (
        <Empty>Nothing yet.</Empty>
      ) : (
        <ol className="max-h-[340px] overflow-y-auto pr-1" aria-live="polite">
          {data.log.map((e, i) => (
            <li key={`${e.at}-${i}`} className="grid grid-cols-[64px_minmax(0,1fr)] gap-3 border-b border-line py-2 last:border-b-0">
              <span className="num text-[13px] text-faint">{timeIST(e.at)}</span>
              <span className={e.kind === 'silent' ? 'font-semibold text-ink' : e.kind === 'escalated' ? 'text-rose-800' : 'text-ink'}>{e.text}</span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function Meetings({ data }: { data: LiveData }) {
  return (
    <Card n={7} id="meetings" title="Meetings booked" hint="30-minute video calls on weekdays, 10:00–18:00 India time. The calendar invite and video link are emailed automatically.">
      {data.meetings.length === 0 ? (
        <Empty>None yet.</Empty>
      ) : (
        <table className="w-full text-left text-[14px]">
          <thead className="text-[13px] text-faint">
            <tr className="border-b border-line">
              <th className="py-2 font-medium">Company</th>
              <th className="py-2 font-medium">Time (IST)</th>
              <th className="py-2 font-medium">Invite</th>
              <th className="py-2 font-medium">Video call</th>
            </tr>
          </thead>
          <tbody>
            {data.meetings.map((m) => (
              <tr key={`${m.company}-${m.start}`} className="border-b border-line last:border-b-0">
                <td className="py-2.5 pr-2">
                  <span className="font-semibold text-ink">{m.company}</span>
                  {m.contact && <span className="block text-[13px] text-faint">{m.contact}</span>}
                </td>
                <td className="num py-2.5 pr-2 text-ink">{slotIST(m.start)}</td>
                <td className="py-2.5 pr-2">{m.invite === 'sent' ? <Tag tone="green">Sent</Tag> : <Tag tone="blue">In calendar</Tag>}</td>
                <td className="py-2.5">
                  {m.link ? (
                    <a href={m.link} target="_blank" rel="noreferrer" className="font-medium text-accent">
                      Join
                    </a>
                  ) : (
                    <span className="text-faint">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function Disagreement({ data }: { data: LiveData }) {
  const logs = [...data.workspace.logs].sort((a, b) => +new Date(a.date) - +new Date(b.date));
  const scores = logs.map((l) => disagreement(l) / 100);
  const average = scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : null;
  const W = 300;
  const H = 120;
  const x = (i: number) => 24 + (scores.length > 1 ? (i * (W - 36)) / (scores.length - 1) : (W - 36) / 2);
  const y = (v: number) => 10 + (1 - v) * (H - 30);
  return (
    <Card n={8} title="How much you changed the drafts" hint={GLOSSARY.disagreement}>
      {average === null ? (
        <Empty>Shows after your first approval.</Empty>
      ) : (
        <>
          <p className="flex items-baseline gap-2">
            <span className="num text-[28px] font-semibold text-ink">{average.toFixed(2)}</span>
            <span className="text-muted">on average · 0 = no changes, 1 = rejected</span>
          </p>
          <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 w-full" role="img" aria-label={`Disagreement per reviewed draft: ${scores.map((s) => s.toFixed(2)).join(', ')}`}>
            <line x1="24" x2={W - 12} y1={y(0)} y2={y(0)} stroke="currentColor" className="text-line-strong" />
            <line x1="24" x2={W - 12} y1={y(0.5)} y2={y(0.5)} stroke="currentColor" strokeDasharray="4 3" className="text-accent" />
            <text x={W - 12} y={y(0.5) - 4} textAnchor="end" className="fill-accent text-[11px]">
              Heavy rewrite (0.5)
            </text>
            <text x="18" y={y(1) + 3} textAnchor="end" className="fill-faint text-[11px]">
              1
            </text>
            <text x="18" y={y(0) + 3} textAnchor="end" className="fill-faint text-[11px]">
              0
            </text>
            {scores.length > 1 && <polyline points={scores.map((v, i) => `${x(i)},${y(v)}`).join(' ')} fill="none" stroke="currentColor" strokeWidth="1.5" className="text-ink" />}
            {scores.map((v, i) => (
              <circle key={i} cx={x(i)} cy={y(v)} r={v >= 0.5 ? 4 : 3} className={v >= 0.5 ? 'fill-accent' : 'fill-ink'} />
            ))}
          </svg>
        </>
      )}
    </Card>
  );
}
