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
  return 'Stage unknown';
}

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
  qualified: { label: 'Qualified', tone: 'emerald' },
  needs_contact: { label: 'Needs Contact', tone: 'amber' },
  fit_review: { label: 'Flagged for Human', tone: 'amber' },
  dropped: { label: 'Disqualified', tone: 'rose' },
};

export const companyStatus: Record<CompanyStatus, { label: string; tone: Tone }> = {
  pending: { label: 'Awaiting Review', tone: 'amber' },
  flagged: { label: 'Fit Review', tone: 'amber' },
  dropped: { label: 'Dropped', tone: 'rose' },
  sent: { label: 'Approved', tone: 'emerald' },
  rejected: { label: 'Rejected', tone: 'rose' },
};

export const fetchLabels: Record<FetchMethod, string> = {
  plain: 'Direct fetch',
  firecrawl: 'Rendered (earlier run)',
  empty: 'No text without JavaScript',
  api: 'Job board API',
  missing: 'Not found',
  blocked: 'Blocked by site',
  robots: 'Disallowed by robots.txt',
  error: 'Network error',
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
