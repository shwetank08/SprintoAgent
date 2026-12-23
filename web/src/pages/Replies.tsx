import { AlertTriangle, CalendarCheck, CalendarClock, Clock3, Database, Inbox, Loader2, MailCheck, RefreshCw, Send, Sparkles, Wrench } from 'lucide-react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { EmptyState, PageHeader, Pill, Section } from '../components/ui';
import { postJson, useThreads } from '../lib/api';
import { formatDateTime } from '../lib/format';
import { useToast } from '../lib/store';
import type { ReplyIntent, Thread, ThreadStatus } from '../lib/types';
import { ListSkeleton, Loading } from '../components/Skeleton';

type Tone = 'emerald' | 'amber' | 'rose' | 'zinc' | 'indigo';

const STATUS: Record<ThreadStatus, { label: string; tone: Tone }> = {
  waiting: { label: 'Waiting for reply', tone: 'zinc' },
  escalated: { label: 'Needs you', tone: 'amber' },
  booked: { label: 'Booked', tone: 'emerald' },
  closed: { label: 'Closed', tone: 'rose' },
};

const INTENT: Record<ReplyIntent, { label: string; tone: Tone }> = {
  none: { label: 'No reply yet', tone: 'zinc' },
  interested: { label: 'Interested', tone: 'emerald' },
  counter_proposed: { label: 'Asked for other times', tone: 'amber' },
  accepted: { label: 'Accepted a time', tone: 'emerald' },
  not_interested: { label: 'Not interested', tone: 'rose' },
  out_of_office: { label: 'Out of office', tone: 'zinc' },
  wrong_person: { label: 'Wrong person', tone: 'amber' },
  unclear: { label: 'Unclear', tone: 'amber' },
};

const TOOL_LABEL: Record<string, string> = {
  send_outreach: 'Send outreach',
  read_reply: 'Read reply (Gemini)',
  check_calendar: 'check_calendar',
  propose_time: 'propose_time',
  book_meeting: 'book_meeting',
  update_crm: 'update_crm',
};

const ist = (iso: string) =>
  new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' }).format(
    new Date(iso),
  ) + ' IST';

export function Replies() {
  const { data, error, loading, reload } = useThreads();
  const [params, setParams] = useSearchParams();
  const threads = data?.threads ?? [];
  const selected = threads.find((t) => String(t.id) === params.get('thread')) ?? threads[0];
  const providers = data?.providers;

  return (
    <>
      <PageHeader
        title="Replies & meetings"
        description="The AI reads each reply, offers times and books the call. If it is unsure, it hands the conversation to you."
        actions={
          <span className="flex flex-wrap items-center gap-1.5">
            <Pill tone={providers?.mail ? 'emerald' : 'zinc'}>{providers?.mail ? `${providers.mail} connected` : 'Test outbox'}</Pill>
            <Pill tone={providers?.calendar ? 'emerald' : 'zinc'}>
              {providers?.calendar ? 'Google Calendar' : providers?.mail ? 'Invites by email' : 'Local calendar'}
            </Pill>
          </span>
        }
      />
      {error && <p className="px-4 pt-4 text-rose-700 sm:px-5 lg:px-8 lg:text-[13px]">{error}</p>}
      {loading && !data ? (
        <Loading label="Loading conversations" className="px-4 py-6 sm:px-5 lg:px-8">
          <ListSkeleton />
        </Loading>
      ) : threads.length === 0 ? (
        <div className="grid gap-4 px-4 py-4 sm:gap-5 sm:px-5 sm:py-5 lg:grid-cols-[1fr_300px] lg:px-8 xl:grid-cols-[1fr_320px]">
          <Section title="Conversations">
            <EmptyState icon={Inbox} title="No conversations yet" action={<Link to="/review" className="btn">Go to emails to approve</Link>}>
              Approving a draft sends it ({providers?.mail ? `from ${providers.mail}` : 'to the test outbox'}) and starts a conversation here.
            </EmptyState>
          </Section>
          <Rules data={data} />
        </div>
      ) : (
        <div className="grid gap-4 px-4 py-4 sm:gap-5 sm:px-5 sm:py-5 lg:grid-cols-[260px_minmax(0,1fr)] lg:px-8 xl:grid-cols-[280px_minmax(0,1fr)_300px]">
          <Section title="Conversations" aside={<span className="num">{threads.length}</span>}>
            <ul className="max-h-60 divide-y divide-line overflow-y-auto lg:max-h-[70vh]">
              {threads.map((t) => (
                <li key={t.id}>
                  <button
                    type="button"
                    onClick={() => setParams({ thread: String(t.id) }, { replace: true })}
                    aria-current={t.id === selected?.id ? 'true' : undefined}
                    className={`interactive block min-h-12 w-full px-4 py-2.5 text-left ${t.id === selected?.id ? 'bg-ink/5 shadow-[inset_2px_0_0_var(--color-accent)]' : 'hover:bg-ink/3'}`}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium text-ink">{t.company}</span>
                      <Pill tone={STATUS[t.status].tone}>{STATUS[t.status].label}</Pill>
                    </span>
                    <span className="mt-0.5 block truncate text-[12px] text-faint">
                      {t.contact || 'No contact'} · {INTENT[t.reply_status]?.label ?? t.reply_status}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Section>
          {selected && <ThreadView key={selected.id} thread={selected} mail={providers?.mail ?? ''} recipient={data?.recipient ?? ''} onChange={reload} />}
          <div className="lg:col-span-2 xl:col-span-1">
            <Rules data={data} />
          </div>
        </div>
      )}
    </>
  );
}

const PROVIDER: Record<Thread['provider'], string> = { gmail: 'Gmail', zoho: 'Zoho Mail', email: 'email', local: 'test outbox' };

function ThreadView({ thread, mail, recipient, onChange }: { thread: Thread; mail: string; recipient: string; onChange: () => void }) {
  const toast = useToast();
  const [working, setWorking] = useState(false);
  const meeting = thread.meetings.find((m) => m.status === 'booked');

  const act = async (path: string, body: unknown, done: string) => {
    setWorking(true);
    try {
      await postJson(path, body);
      toast(done);
      onChange();
    } catch (e) {
      toast(e instanceof Error ? e.message : 'That did not work.');
    } finally {
      setWorking(false);
    }
  };

  return (
    <div className="min-w-0 space-y-5">
      {thread.status === 'escalated' && (
        <div role="alert" className="flex flex-wrap items-start gap-3 rounded-lg border border-amber-400/25 bg-amber-500/10 px-4 py-3">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-800" strokeWidth={1.5} aria-hidden="true" />
          <div className="min-w-0 flex-1 text-[13px]">
            <p className="font-medium text-amber-900">Handed to you</p>
            <p className="text-amber-900/80">{thread.escalation}</p>
          </div>
          <button
            type="button"
            className="btn"
            disabled={working}
            onClick={() => act(`/api/threads/${thread.id}/resume`, {}, 'The agent will handle the next reply again.')}
          >
            Mark Handled
          </button>
        </div>
      )}

      <Section
        title={
          <span className="flex items-center gap-2">
            {thread.company}
            <Pill tone={STATUS[thread.status].tone}>{STATUS[thread.status].label}</Pill>
          </span>
        }
        aside={
          <span className="num" title="Every email goes to the fixed Demo Day address; the contact is who the research found.">
            to {recipient} · contact {thread.contact || 'unknown'}
          </span>
        }
      >
        <dl className="grid grid-cols-2 gap-px border-b border-line bg-line text-[12px] md:grid-cols-3">
          {[
            ['reply_status', INTENT[thread.reply_status]?.label ?? thread.reply_status],
            ['calendar_checked', thread.calendar_checked ? 'Yes, fresh' : 'No (re-check before proposing)'],
            ['times_proposed', thread.times_proposed.length ? `${thread.times_proposed.length} times` : 'None yet'],
            ['reply_round', `${thread.reply_round} of 3`],
            ['meeting_status', thread.meeting_status],
            ['crm_logged', thread.crm_logged ? 'Up to date' : 'Behind: retried next run'],
          ].map(([k, v]) => (
            <div key={k} className="bg-surface px-4 py-2">
              <dt className="num text-[11px] text-faint">{k}</dt>
              <dd className="truncate text-ink">{v}</dd>
            </div>
          ))}
        </dl>

        {meeting && (
          <div className="flex items-center gap-2 border-b border-line bg-emerald-500/8 px-4 py-2.5 text-[13px] text-emerald-800">
            <CalendarCheck className="size-4" strokeWidth={1.5} aria-hidden="true" />
            Call booked for {ist(meeting.start)}
            <span className="num ml-auto text-[11px] text-emerald-800/70">{meeting.event_id}</span>
          </div>
        )}

        <ol className="space-y-3 p-4">
          {thread.messages.map((m) => (
            <li key={m.id} className={`flex ${m.direction === 'in' ? 'justify-start' : 'justify-end'}`}>
              <div className={`max-w-[85%] rounded-lg border px-3.5 py-2.5 ${m.direction === 'in' ? 'border-line bg-surface-2' : 'border-accent/25 bg-accent-soft'}`}>
                <div className="mb-1 flex flex-wrap items-center gap-2 text-[11px] text-faint">
                  <span className="font-medium text-muted">{m.direction === 'in' ? thread.contact || 'Prospect' : 'Growth Lead'}</span>
                  {m.direction === 'in' && m.intent && <Pill tone={INTENT[m.intent]?.tone}>{INTENT[m.intent]?.label ?? m.intent}</Pill>}
                  {m.direction === 'out' && <span>{thread.provider === 'local' ? 'test outbox' : `via ${PROVIDER[thread.provider]}`}</span>}
                  <span className="num ml-auto">{formatDateTime(m.created)}</span>
                </div>
                <p className="text-[13px] leading-relaxed whitespace-pre-wrap text-ink">{m.body}</p>
              </div>
            </li>
          ))}
        </ol>

        {(thread.status === 'waiting' || thread.status === 'escalated') && (
          <FollowUp key={thread.id} thread={thread} recipient={recipient} mail={mail} onSent={onChange} onCheck={() => act('/api/agent/poll', {}, `Checked ${mail} for new replies.`)} checking={working} />
        )}
      </Section>

      {thread.proposals.length > 0 && (
        <Section title="Times offered">
          <ul className="divide-y divide-line">
            {thread.proposals.map((p) => (
              <li key={p.id} className="flex items-center gap-3 px-4 py-2 text-[13px]">
                <span className="num w-16 text-[11px] text-faint">Round {p.round}</span>
                <span className={p.status === 'superseded' ? 'text-faint line-through' : 'text-ink'}>{ist(p.start)}</span>
                <Pill tone={p.status === 'accepted' ? 'emerald' : p.status === 'offered' ? 'indigo' : 'zinc'}>{p.status}</Pill>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <details className="card">
        <summary className="interactive flex min-h-11 cursor-pointer items-center px-4 py-2 font-medium text-ink">Technical log (tool calls, retries, CRM)</summary>
      <div className="grid gap-5 border-t border-line p-4 lg:grid-cols-2">
        <Section title="Tool calls and retries">
          <ul className="max-h-72 divide-y divide-line overflow-y-auto">
            {thread.tool_attempts.map((a) => (
              <li key={a.id} className="flex items-start gap-2 px-4 py-2 text-[12px]">
                <Wrench className="mt-0.5 size-3.5 shrink-0 text-faint" strokeWidth={1.5} aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="num text-ink">{TOOL_LABEL[a.tool] ?? a.tool}</span>
                  <span className="text-faint"> · try {a.attempt}</span>
                  {a.error && <span className="block truncate text-faint">{a.error}</span>}
                </span>
                <Pill tone={a.outcome === 'ok' ? 'emerald' : a.outcome === 'transient' ? 'amber' : 'rose'}>{a.outcome}</Pill>
              </li>
            ))}
          </ul>
        </Section>
        <Section title="Saved to the CRM" aside={<Database className="size-3.5" strokeWidth={1.5} aria-hidden="true" />}>
          <ul className="max-h-72 divide-y divide-line overflow-y-auto">
            {thread.crm_log.map((c) => (
              <li key={c.id} className="flex items-center gap-2 px-4 py-2 text-[12px]">
                <span className="min-w-0 flex-1 truncate text-ink">{c.event}</span>
                <Pill tone={c.status === 'logged' ? 'emerald' : 'amber'}>{c.status}</Pill>
              </li>
            ))}
            {thread.crm_log.length === 0 && <li className="px-4 py-3 text-[12px] text-faint">Nothing recorded yet.</li>}
          </ul>
        </Section>
      </div>
      </details>
    </div>
  );
}

function Rules({ data }: { data: ReturnType<typeof useThreads>['data'] }) {
  const rules = data?.rules;
  return (
    <aside className="space-y-5">
      <Section title="How it books">
        <ul className="space-y-2 px-4 py-3">
          {[
            { icon: Clock3, label: `${rules?.meeting_minutes ?? 30}-minute calls` },
            { icon: CalendarClock, label: `${rules?.days ?? 'Monday–Friday'}, ${rules?.hours ?? '10:00–18:00 IST'}` },
            { icon: CalendarClock, label: `Never back to back (${rules?.gap_minutes ?? 30} min gap)` },
            { icon: MailCheck, label: `Hands it to you after ${rules?.max_rounds ?? 3} back-and-forths` },
          ].map(({ icon: Icon, label }) => (
            <li key={label} className="flex items-center gap-2 text-[13px] text-muted">
              <Icon className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
              {label}
            </li>
          ))}
        </ul>
      </Section>
      {rules && (
        <details className="card">
          <summary className="interactive flex min-h-11 cursor-pointer items-center px-4 py-2 font-medium text-ink">If a tool fails, how often it retries</summary>
          <div className="border-t border-line">
          <ul className="divide-y divide-line">
            {Object.entries(rules.retries).map(([tool, n]) => (
              <li key={tool} className="flex items-center justify-between px-4 py-1.5 text-[12px]">
                <span className="num text-muted">{TOOL_LABEL[tool] ?? tool}</span>
                <span className="num text-ink">{n}</span>
              </li>
            ))}
          </ul>
          <p className="border-t border-line px-4 py-2.5 text-[12px] text-faint">
            Time-outs and rate limits are retried; refused access is not. A failed calendar check stops the agent; a failed CRM write is retried later.
          </p>
          </div>
        </details>
      )}
    </aside>
  );
}

/** For a conversation handed to a person: Gemini drafts a follow-up, the person edits it and sends it. */
function FollowUp({ thread, recipient, mail, onSent, onCheck, checking }: { thread: Thread; recipient: string; mail: string; onSent: () => void; onCheck: () => void; checking: boolean }) {
  const toast = useToast();
  const [text, setText] = useState('');
  const [busy, setBusy] = useState<'' | 'draft' | 'send'>('');
  const [error, setError] = useState('');

  const draft = async () => {
    setBusy('draft');
    setError('');
    try {
      const { draft } = await postJson<{ draft: string }>(`/api/threads/${thread.id}/followup-draft`, {});
      setText(draft);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Gemini could not draft a reply. Try again, or write one yourself.');
    } finally {
      setBusy('');
    }
  };

  const send = async () => {
    if (!window.confirm(`Send this reply to ${recipient}?`)) return;
    setBusy('send');
    setError('');
    try {
      await postJson(`/api/threads/${thread.id}/followup`, { text });
      setText('');
      toast('Reply sent. The AI will handle their next answer.');
      onSent();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The reply was not sent.');
    } finally {
      setBusy('');
    }
  };

  return (
    <div className="space-y-2 border-t border-line bg-accent-soft/40 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor="followup" className="label">
          Your reply to {thread.contact || thread.company}
        </label>
        <button type="button" className="btn" disabled={busy !== ''} onClick={draft}>
          {busy === 'draft' ? (
            <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />
          ) : (
            <Sparkles className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
          )}
          {text ? 'Draft Again with Gemini' : 'Draft with Gemini'}
        </button>
      </div>
      <textarea
        id="followup"
        name="followup"
        rows={7}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Write your reply, or click Draft with Gemini to get one written from the conversation."
        className="field w-full resize-y"
        autoComplete="off"
      />
      {error && (
        <p role="alert" className="text-[12px] text-rose-700">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn btn-primary" disabled={busy !== '' || !text.trim()} onClick={send}>
          {busy === 'send' ? (
            <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />
          ) : (
            <Send className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
          )}
          Send Reply
        </button>
        {mail && (
          <button type="button" className="btn" disabled={checking || busy !== ''} onClick={onCheck}>
            <RefreshCw className="size-3.5" strokeWidth={1.5} aria-hidden="true" /> Check {mail} Now
          </button>
        )}
        <span className="text-[12px] text-faint">
          Nothing is sent until you click Send Reply. Their answers arrive by themselves{mail ? ` from ${mail} within about 10 seconds` : ''}, and the AI replies to them.
        </span>
      </div>
    </div>
  );
}
