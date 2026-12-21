// Derived, read-only views of a lead's real research: what to flag, certification state, pages read.
import { READ_METHODS } from './format';
import type { Lead } from './types';

export const pagesRead = (l: Pick<Lead, 'research_log'>) =>
  (l.research_log ?? []).filter((e) => READ_METHODS.has(e.method) && e.words > 0).length;

export const pagesTried = (l: Pick<Lead, 'research_log'>) => (l.research_log ?? []).length;

export const wordsRead = (l: Pick<Lead, 'research_log'>) =>
  (l.research_log ?? []).filter((e) => READ_METHODS.has(e.method)).reduce((n, e) => n + (e.words || 0), 0);

/** Certification status from real evidence only. GDPR is not checked by the pipeline, so it is never shown. */
export function certification(l: Lead): { label: string; tone: 'emerald' | 'amber' | 'rose' | 'zinc'; detail: string } {
  if (l.certified_quote || /^Already certified/i.test(l.evidence)) {
    return { label: 'Already certified', tone: 'rose', detail: l.certified_quote || l.evidence };
  }
  const gap = l.points?.[3] ?? 0;
  if (gap >= 15) return { label: 'No SOC 2 / ISO claim', tone: 'emerald', detail: 'A trust or security page was read and claims no certification.' };
  if (gap >= 7) return { label: 'No trust page', tone: 'amber', detail: 'Other pages were read, but no trust or security page exists.' };
  return { label: 'Unverified', tone: 'zinc', detail: "Nothing from the company's own site could be read." };
}

export function stageConfirmed(l: Lead) {
  return !/^Funding stage not confirmed/i.test(l.evidence) && ['A', 'B', 'C'].includes(String(l.stage));
}

/** Why a lead needs a person, in short phrases. Empty when it doesn't. */
export function attentionReasons(l: Lead, maxPages = 6): string[] {
  const reasons: string[] = [];
  if (l.status === 'dropped') return reasons;
  if (l.site_unread) reasons.push('Website unreadable');
  if (/Funding stage not confirmed/i.test(l.evidence)) reasons.push('Stage unconfirmed');
  if (l.status === 'needs_contact') reasons.push('No contact found');
  if (l.status === 'qualified' && typeof l.contact_confidence === 'number' && l.contact_confidence < 70) {
    reasons.push(`Low-confidence contact (${l.contact_confidence}%)`);
  }
  if (pagesTried(l) >= maxPages) reasons.push(`Hit ${maxPages}-page cap`);
  if (l.status === 'fit_review' && reasons.length === 0) reasons.push(`Borderline score (${l.score})`);
  return reasons;
}

/** Position of a role on the decision-maker ladder (0 = first choice), or -1 when it isn't on it. */
export function ladderRank(role: string | undefined, ladder: string[]): number {
  const r = (role ?? '').toLowerCase();
  return ladder.findIndex((p) => new RegExp(`\\b${p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`).test(r));
}
