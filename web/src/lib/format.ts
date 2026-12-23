import type { CompanyStatus, FetchMethod, LeadStatus, Stage } from './types';

// Dates follow the reader's locale.
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
const dateTimeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const shortDate = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' });
const numberFormat = new Intl.NumberFormat();

export function formatDateTime(value?: string | null): string {
  const d = new Date(value ?? '');
  return Number.isNaN(d.getTime()) ? String(value ?? '') : dateTimeFormat.format(d);
}

export function formatDate(value?: string | null): string {
  const d = new Date(value ?? '');
  return Number.isNaN(d.getTime()) ? String(value ?? '') : dateFormat.format(d);
}

export function formatShortDate(value: string | Date): string {
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? '' : shortDate.format(d);
}

export const formatNumber = (n: number) => numberFormat.format(n);

/** "2026-12-21" week key → "Week of Dec 21, 2026". */
export function weekLabel(key: string): string {
  const [y, m, d] = String(key).split('-').map(Number);
  return y && m && d ? 'Week of ' + dateFormat.format(new Date(y, m - 1, d)) : String(key);
}

export function stageText(stage: Stage): string {
  if (stage === 'A' || stage === 'B' || stage === 'C') return 'Series ' + stage;
  if (stage === 'seed') return 'Seed';
  if (stage === 'later') return 'Series D+';
  if (stage === 'public') return 'Public';
  return 'Funding unknown';
}

/** The six scoring signals in everyday words (the server keeps the deck's names). */
const SIGNAL_NAMES: Record<string, string> = {
  'Enterprise buyer pressure': 'Sells to big companies',
  'Active compliance intent': 'Working on security now',
  'Growth momentum': 'Growing fast',
  'Certification gap': 'No security certificate yet',
  'Security-sensitive buyers': 'Handles sensitive data',
  'Cloud-native stack': 'Is online software (SaaS)',
};
export const signalName = (name: string) => SIGNAL_NAMES[name] ?? name;

/** Plain words for funding stages and other terms, shown in the "?" tips. */
export const GLOSSARY = {
  fit: 'How closely a company matches who Sprinto sells to, out of 100. 70 or more is a good fit; 40 to 69 needs your check; under 40 is not a fit.',
  stage:
    'How far a startup has grown, by its funding round. Seed is the earliest; Series A, B and C are growing companies, which is who Sprinto sells to.',
  certificate:
    'SOC 2 and ISO 27001 are security certificates. Big customers ask for them before they buy, and Sprinto helps companies get one. A company that already has one is pitched on keeping it: yearly re-audits and adding the next framework.',
  contact: 'The person the email is written for: the most senior person likely to own security, found with Hunter.io.',
  disagreement: 'How much you changed the AI’s draft before sending: 0 means sent as written, 1 means rejected. It should go down as the AI learns from you.',
} as const;

/** Count distinct websites the way the server cleans them (scheme, www, path, port, case). */
export function cleanDomains(text: string): string[] {
  return [
    ...new Set(
      String(text || '')
        .toLowerCase()
        .split(/[\s,;]+/)
        .filter(Boolean)
        .map((e) =>
          e.replace(/^[a-z][a-z0-9+.-]*:\/\//, '').split(/[/?#:]/)[0].replace(/^www\./, '').replace(/\.$/, ''),
        )
        .filter(Boolean),
    ),
  ];
}

export const listSize = (text: string) => cleanDomains(text).length;

export type Tone = 'emerald' | 'amber' | 'rose' | 'zinc' | 'indigo';

export const leadStatus: Record<LeadStatus, { label: string; tone: Tone }> = {
  qualified: { label: 'Good fit', tone: 'emerald' },
  needs_contact: { label: 'No contact yet', tone: 'amber' },
  fit_review: { label: 'Needs your check', tone: 'amber' },
  dropped: { label: 'Not a fit', tone: 'rose' },
};

export const companyStatus: Record<CompanyStatus, { label: string; tone: Tone }> = {
  pending: { label: 'Waiting for you', tone: 'amber' },
  flagged: { label: 'Needs your check', tone: 'amber' },
  dropped: { label: 'Not a fit', tone: 'rose' },
  sent: { label: 'Sent', tone: 'emerald' },
  rejected: { label: 'Rejected', tone: 'rose' },
};

export const fetchLabels: Record<FetchMethod, string> = {
  plain: 'Read',
  firecrawl: 'Read (earlier run)',
  empty: 'Page was empty',
  api: 'Read job board',
  missing: 'No such page',
  blocked: 'Site blocked us',
  robots: 'Site asks bots not to read',
  error: 'Could not load',
};

/** Pages that produced text the scorer could use. */
export const READ_METHODS = new Set(['plain', 'firecrawl', 'api']);

/** The last path segment of a URL, for compact trace labels ("/trust"). */
export function pathOf(url: string): string {
  try {
    const u = new URL(url);
    return u.pathname === '/' ? u.hostname.replace(/^www\./, '') : u.pathname.replace(/\/$/, '');
  } catch {
    return url;
  }
}

export const isHttps = (url?: string) => /^https:\/\//i.test(url ?? '');

const plurals = new Intl.PluralRules('en');
/** "1 company", "3 companies": plural is the word to use for counts other than one. */
export const count = (n: number, one: string, plural = one + 's') => `${formatNumber(n)} ${plurals.select(n) === 'one' ? one : plural}`;
