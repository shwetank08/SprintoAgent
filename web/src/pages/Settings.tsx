import { signalName } from '../lib/format';
import { Info, Loader2 } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { PageHeader, Pill, Section } from '../components/ui';
import { useSettings } from '../lib/api';
import type { Settings as SettingsData } from '../lib/types';

// `short` is shown on phones, where the tabs wrap as pills instead of scrolling sideways.
const TABS = [
  { id: 'rubrics', label: 'Scoring', short: 'Scoring' },
  { id: 'ladder', label: 'Who to email', short: 'Contacts' },
  { id: 'guardrails', label: 'Website reading', short: 'Reading' },
  { id: 'integrations', label: 'Connections', short: 'Connections' },
  { id: 'schedule', label: 'Schedule', short: 'Schedule' },
] as const;
type TabId = (typeof TABS)[number]['id'];

export function Settings() {
  const { data, error } = useSettings();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.id === params.get('tab'))?.id ?? 'rubrics') as TabId;

  return (
    <>
      <PageHeader title="How it decides" description="The fixed rules the AI follows. Nothing here changes without a code change." />
      <div className="border-b border-line">
        <div role="tablist" aria-label="Settings sections" className="flex flex-wrap gap-2 px-4 py-3 sm:px-5 md:-mb-px md:flex-nowrap md:gap-5 md:py-0 lg:px-8">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              id={`tab-${t.id}`}
              aria-selected={tab === t.id}
              aria-controls={`panel-${t.id}`}
              onClick={() => setParams({ tab: t.id }, { replace: true })}
              className={`interactive h-10 shrink-0 rounded-full border px-4 text-[14px] md:h-11 md:rounded-none md:border-0 md:border-b-2 md:px-0 lg:h-10 lg:text-[13px] ${
                tab === t.id ? 'border-accent bg-accent-soft text-ink md:bg-transparent' : 'border-line text-muted hover:text-ink md:border-transparent'
              }`}
            >
              <span className="md:hidden">{t.short}</span>
              <span className="hidden md:inline">{t.label}</span>
            </button>
          ))}
        </div>
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="space-y-4 px-4 py-4 sm:px-5 sm:py-5 lg:px-8">
        <p className="text-[12px] text-faint">
          <Info className="mr-1.5 inline size-3.5 -translate-y-px" strokeWidth={1.5} aria-hidden="true" />
          These rules are fixed in the code, so every company is judged the same way.
        </p>
        {error && <p className="text-[13px] text-rose-700">{error}</p>}
        {!data ? (
          !error && (
            <p className="flex items-center gap-2 text-muted">
              <Loader2 className="size-4 animate-spin motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" /> Loading…
            </p>
          )
        ) : tab === 'rubrics' ? (
          <Rubrics s={data} />
        ) : tab === 'ladder' ? (
          <Ladder s={data} />
        ) : tab === 'guardrails' ? (
          <Guardrails s={data} />
        ) : tab === 'integrations' ? (
          <Integrations s={data} />
        ) : (
          <Section title="Daily schedule">
            <KeyValues
              rows={[
                ['Discovery', data.schedule],
                ['Email replies', 'Checked every 10 seconds while a mailbox is connected'],
                ['How to enable', 'Set DISCOVERY_MODE=live in .env: one funding-news run each weekday at 08:00'],
                ['Credits', 'Each run uses Gemini and Hunter free-tier quota'],
              ]}
            />
          </Section>
        )}
      </div>
    </>
  );
}

function Rubrics({ s }: { s: SettingsData }) {
  return (
    <>
      <Section title="Which companies count">
        <KeyValues
          rows={[
            ['Who Sprinto sells to', 'Growing startups: ' + s.stages.allowed.map((x) => 'Series ' + x).join(', ')],
            ['Too early or too big', 'Seed, Series D or later, public companies: not a lead'],
            ...(s.size_band
              ? [
                  [
                    'Company size',
                    `${s.size_band.band[0]}–${s.size_band.band[1]} people. ${s.size_band.limits[0]}–${s.size_band.limits[1]} is close enough (noted); further out is not a lead; unknown size is not held against it`,
                  ] as [string, string],
                ]
              : []),
            ['Funding not confirmed', 'You check it first'],
            ['Already has a security certificate', 'Still a lead, pitched on keeping it (yearly re-audits, next framework); scores 0 for the certificate gap'],
            ['Not software sold to businesses', 'Not a lead'],
          ]}
        />
      </Section>
      <Section
        title="How the fit score is added up (100 points)"
        aside={
          <span className="num">
            {s.thresholds.qualified}+ good fit · {s.thresholds.review}–{s.thresholds.qualified - 1} you check
          </span>
        }
      >
        <ul className="divide-y divide-line">
          {s.signals.map((sig) => (
            <li key={sig.name} className="px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="font-medium text-ink">{signalName(sig.name)}</span>
                {sig.computed && <Pill tone="indigo">Our rules only</Pill>}
                <span className="num ml-auto text-muted">{sig.max} pts</span>
              </div>
              <ul className="mt-2 space-y-1">
                {sig.tiers.map((t, i) => (
                  <li key={i} className="flex items-start gap-3 text-[12px]">
                    <span className="num w-6 shrink-0 text-right text-ink">{t.points}</span>
                    <span className="min-w-0 flex-1 text-muted">{t.rule}</span>
                    {t.by && <Pill tone={t.by === 'model' ? 'zinc' : 'indigo'}>{t.by === 'model' ? 'AI, checked' : t.by === 'code' ? 'Our rules' : 'Rules or AI'}</Pill>}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
        <p className="border-t border-line px-4 py-2.5 text-[12px] text-faint">
          Gemini reads, our rules decide. Gemini only reports facts, each with a quote that code finds word for word on the page;
          code reads the rest itself. This table turns facts into points, applied in order up to each signal's maximum,
          so the same pages always give the same score.
        </p>
      </Section>
    </>
  );
}

function Ladder({ s }: { s: SettingsData }) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {[
        { title: `${s.small_company}+ people`, list: s.ladder },
        { title: `Under ${s.small_company} people`, list: s.ladder_small },
      ].map(({ title, list }) => (
        <Section key={title} title={title} aside="Priority order">
          <ol className="divide-y divide-line">
            {list.map((role, i) => (
              <li key={role} className="flex items-center gap-3 px-4 py-2 text-[13px] capitalize">
                <span className="num w-6 text-[12px] text-faint">#{i + 1}</span>
                <span className="text-ink">{role}</span>
              </li>
            ))}
          </ol>
        </Section>
      ))}
    </div>
  );
}

function Guardrails({ s }: { s: SettingsData }) {
  return (
    <Section title="Scraping Guardrails">
      <KeyValues
        rows={[
          ['Max pages per company', `${s.scraper.max_pages} (homepage included)`],
          ['Scraper', 'Our own (fetcher.py): reads the page’s HTML, no JavaScript, no paid service'],
          ['Text kept per page', `${s.scraper.page_chars.toLocaleString()} characters`],
          ['Cache', `${s.scraper.cache_days} days`],
          ['robots.txt', 'Respected'],
          ['Bot protection (401 / 403 / 429)', 'Left alone, never bypassed'],
          ['Internal addresses', 'Refused, including on redirects'],
          ['Monday list limit', `${s.list_limit} websites per run`],
          ['User agent', s.scraper.user_agent],
        ]}
      />
    </Section>
  );
}

function Integrations({ s }: { s: SettingsData }) {
  const mail = s.providers.mail;
  // [name, on, note, is a connection (else an API key)]
  const rows: [string, boolean, string, boolean?][] = [
    ['Gemini', s.providers.gemini, `Model ${s.model} · scoring and stage checks`],
    ['Hunter.io', s.providers.hunter, 'Contact lookup for confirmed Series A–C fits only'],
    [
      mail || 'Email',
      Boolean(mail),
      mail
        ? `Approvals send from ${s.providers.mail_address || `your ${mail}`}; replies are checked every 10 seconds`
        : 'Not connected: approvals go to the test outbox',
      true,
    ],
    [
      s.providers.crm === 'hubspot' ? 'HubSpot CRM' : 'CRM',
      true,
      s.providers.crm === 'hubspot'
        ? 'Imported leads, sent emails, replies, lead status and booked meetings are recorded in HubSpot'
        : 'Our database: leads, contacts, every email and reply, CRM events and booked meetings',
    ],
    [
      'Calendar',
      Boolean(s.providers.calendar || mail || s.providers.crm === 'hubspot'),
      s.providers.calendar
        ? 'Google Calendar: free/busy and bookings use your calendar'
        : s.providers.crm === 'hubspot'
          ? 'HubSpot meetings: busy times come from HubSpot, bookings become HubSpot meetings; invites go by email'
          : mail
          ? 'Booked calls are emailed as calendar invites (.ics); busy times are the meetings booked here'
          : 'Not connected: only meetings booked here count as busy',
      true,
    ],
  ];
  return (
    <Section title="Integrations">
      <ul className="divide-y divide-line">
        {rows.map(([name, on, note, connection]) => (
          <li key={name} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <span className="w-36 font-medium text-ink">{name}</span>
            <Pill tone={on ? 'emerald' : 'zinc'}>{connection ? (on ? 'Connected' : 'Not connected') : on ? 'Key set' : 'No key'}</Pill>
            <span className="text-[12px] text-faint">{note}</span>
          </li>
        ))}
      </ul>
      <p className="border-t border-line px-4 py-2.5 text-[12px] text-faint">
        Keys live in the git-ignored .env file and are read when the server starts. To connect email, set{' '}
        <code className="num text-muted">MAIL_ADDRESS</code> and <code className="num text-muted">MAIL_PASSWORD</code> (an app password) in .env, then restart
        the server.
      </p>
    </Section>
  );
}

function KeyValues({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="divide-y divide-line">
      {rows.map(([k, v]) => (
        <div key={k} className="grid gap-1 px-4 py-2.5 sm:grid-cols-[260px_1fr]">
          <dt className="text-[13px] text-muted">{k}</dt>
          <dd className="text-[13px] text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
