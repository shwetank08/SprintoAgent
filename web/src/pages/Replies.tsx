import { CalendarClock, Clock3, Database, Inbox, MailCheck, PlugZap, Send } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { EmptyState, PageHeader, Pill, Section } from '../components/ui';
import { stageText } from '../lib/format';
import { useWorkspace } from '../lib/store';
import { total } from '../lib/workspace';

const INTENTS = [
  { label: 'Interested', tone: 'emerald' },
  { label: 'Suggests a time', tone: 'emerald' },
  { label: 'Not now', tone: 'amber' },
  { label: 'Out of office', tone: 'zinc' },
  { label: 'Wrong person', tone: 'amber' },
  { label: 'Not interested', tone: 'rose' },
  { label: 'No reply', tone: 'zinc' },
] as const;

const RULES = [
  { icon: Clock3, label: '30-minute calls' },
  { icon: CalendarClock, label: 'Weekdays, 10:00–18:00 IST' },
  { icon: CalendarClock, label: 'Never back to back' },
];

export function Replies() {
  const { ws } = useWorkspace();
  const outbox = ws.companies.filter((c) => c.status === 'sent').reverse();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const selected = outbox.find((c) => c.id === selectedId) ?? outbox[0];

  return (
    <>
      <PageHeader title="Replies & Booking" description="Reply handling and meeting booking start once Gmail and Calendar are connected." />
      <div className="grid gap-5 px-5 py-5 lg:px-8 xl:grid-cols-[1fr_320px]">
        <div className="space-y-5">
          <Section title="Inbox" aside={<Pill tone="zinc">Gmail not connected</Pill>}>
            <EmptyState icon={Inbox} title="No replies to show">
              Nothing has been sent to real recipients yet, so there are no replies. Once Gmail is connected, each reply will be labelled with an intent:
              <span className="mt-3 flex flex-wrap justify-center gap-1.5">
                {INTENTS.map((i) => (
                  <Pill key={i.label} tone={i.tone}>
                    {i.label}
                  </Pill>
                ))}
              </span>
            </EmptyState>
          </Section>

          <Section title="Test Outbox" aside={<span className="num">{outbox.length} approved</span>}>
            {outbox.length === 0 ? (
              <EmptyState icon={Send} title="Nothing approved yet" action={<Link to="/review" className="btn">Open Review Queue</Link>}>
                Drafts you approve in the Review Queue land here instead of being emailed.
              </EmptyState>
            ) : (
              <div className="grid md:grid-cols-[260px_1fr]">
                <ul className="divide-y divide-line border-b border-line md:border-r md:border-b-0">
                  {outbox.map((c) => (
                    <li key={c.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(c.id)}
                        aria-current={c.id === selected?.id ? 'true' : undefined}
                        className={`interactive block w-full px-4 py-2.5 text-left ${c.id === selected?.id ? 'bg-white/5' : 'hover:bg-white/3'}`}
                      >
                        <span className="flex items-center justify-between gap-2">
                          <span className="truncate font-medium text-ink">{c.name}</span>
                          <span className="num text-[11px] text-faint">{total(c)}/100</span>
                        </span>
                        <span className="block truncate text-[12px] text-faint">
                          {c.contact || 'No contact'} · {stageText(c.stage)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
                {selected && (
                  <div className="min-w-0 p-4">
                    <div className="mb-3 space-y-1 text-[12px]">
                      <div>
                        <span className="text-faint">To · </span>
                        <span className="text-ink">{selected.contact || '—'}</span> <span className="num text-faint">&lt;{selected.email || 'no email'}&gt;</span>
                      </div>
                      <div className="flex items-center gap-1.5 text-faint">
                        <MailCheck className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
                        Delivered to the local test outbox only
                      </div>
                    </div>
                    <pre className="num rounded-md border border-line bg-base p-3 text-[12.5px] leading-relaxed whitespace-pre-wrap text-muted">{selected.sentText}</pre>
                  </div>
                )}
              </div>
            )}
          </Section>
        </div>

        <aside className="space-y-5">
          <Section title="Calendar Availability Rules">
            <ul className="space-y-2 px-4 py-3">
              {RULES.map(({ icon: Icon, label }) => (
                <li key={label} className="flex items-center gap-2 text-[13px] text-muted">
                  <Icon className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
                  {label}
                </li>
              ))}
            </ul>
            <p className="border-t border-line px-4 py-2.5 text-[12px] text-faint">The booking agent must follow these when it proposes times.</p>
          </Section>
          <Section title="Booking">
            <dl className="divide-y divide-line text-[13px]">
              {[
                { icon: CalendarClock, k: 'Proposed slots', v: 'None — Calendar not connected' },
                { icon: MailCheck, k: 'Confirmations', v: 'None yet' },
                { icon: Database, k: 'CRM sync', v: 'Not connected' },
              ].map(({ icon: Icon, k, v }) => (
                <div key={k} className="flex items-center gap-2 px-4 py-2.5">
                  <Icon className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
                  <dt className="text-muted">{k}</dt>
                  <dd className="ml-auto text-right text-[12px] text-faint">{v}</dd>
                </div>
              ))}
            </dl>
            <Link to="/settings?tab=integrations" className="interactive flex items-center gap-2 border-t border-line px-4 py-2.5 text-[12px] text-muted hover:text-ink">
              <PlugZap className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
              View integrations
            </Link>
          </Section>
        </aside>
      </div>
    </>
  );
}
