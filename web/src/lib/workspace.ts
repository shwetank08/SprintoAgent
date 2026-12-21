// Review workspace logic, ported unchanged from the previous dashboard so stored data and scores match.
import type { Company, CompanyStatus, Decision, Lead, ReviewLog, Stage, Workspace } from './types';

export const SIGNALS: [string, number][] = [
  ['Enterprise buyer pressure', 25],
  ['Active compliance intent', 25],
  ['Growth momentum', 15],
  ['Certification gap', 15],
  ['Security-sensitive buyers', 10],
  ['Cloud-native stack', 10],
];

export const STORAGE_KEY = 'sprinto-growth-workspace-v3'; // v3: real leads only, no sample companies

export const total = (c: { points: number[] }) => (c.points ?? []).reduce((a, b) => a + b, 0);

export const emptyWorkspace = (): Workspace => ({ companies: [], logs: [] });

export function loadWorkspace(storage: Pick<Storage, 'getItem'> | undefined = globalThis.localStorage): Workspace {
  try {
    const parsed = JSON.parse(storage?.getItem(STORAGE_KEY) ?? 'null');
    if (parsed && Array.isArray(parsed.companies) && Array.isArray(parsed.logs)) return parsed;
  } catch {
    /* unreadable storage: start empty */
  }
  return emptyWorkspace();
}

export function saveWorkspace(ws: Workspace, storage: Pick<Storage, 'setItem'> | undefined = globalThis.localStorage) {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(ws));
  } catch {
    /* storage full or blocked: keep working in memory */
  }
}

// ---------------------------------------------------------------- disagreement (0 untouched … 100 rejected)

/** Character edit distance as a percentage of the longer text. Common prefix/suffix trimmed first. */
export function changePercent(a: string, b: string): number {
  if (a === b) return 0;
  let start = 0;
  let endA = a.length;
  let endB = b.length;
  while (start < endA && start < endB && a[start] === b[start]) start++;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
    endA--;
    endB--;
  }
  const x = a.slice(start, endA);
  const y = b.slice(start, endB);
  let prev = new Uint32Array(y.length + 1).map((_, i) => i);
  let row = new Uint32Array(y.length + 1);
  for (let i = 1; i <= x.length; i++) {
    row[0] = i;
    for (let j = 1; j <= y.length; j++) {
      row[j] = Math.min(row[j - 1] + 1, prev[j] + 1, prev[j - 1] + (x[i - 1] === y[j - 1] ? 0 : 1));
    }
    [prev, row] = [row, prev];
  }
  return Math.round((100 * prev[y.length]) / Math.max(a.length, b.length, 1));
}

export function disagreement(log: ReviewLog): number {
  if (log.decision === 'approved') return 0;
  if (log.decision === 'rejected') return 100;
  if (typeof log.score !== 'number') log.score = changePercent(log.original, log.final);
  return log.score;
}

export const MIN_REVIEWS = 5; // averages are hidden below this, so one review can't look like a trend

export function averageDisagreement(logs: ReviewLog[]): number {
  return logs.length ? Math.round(logs.reduce((s, l) => s + disagreement(l), 0) / logs.length) : 0;
}

/** Monday of the log's local week, as YYYY-MM-DD (local, not UTC: UTC+ zones would shift a day). */
export function weekKey(date: string): string {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-');
}

export function weeklyScores(logs: ReviewLog[]) {
  const groups = new Map<string, number[]>();
  for (const l of logs) {
    const key = weekKey(l.date) + '|' + l.role;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(disagreement(l));
  }
  return [...groups]
    .map(([key, values]) => {
      const [week, role] = key.split('|');
      return { week, role, n: values.length, score: Math.round(values.reduce((a, b) => a + b, 0) / values.length) };
    })
    .sort((a, b) => b.week.localeCompare(a.week) || a.role.localeCompare(b.role));
}

/** One point per review, with the running average, oldest first: the learning curve. */
export function disagreementSeries(logs: ReviewLog[]) {
  const sorted = [...logs].sort((a, b) => a.date.localeCompare(b.date));
  let sum = 0;
  return sorted.map((l, i) => {
    const score = disagreement(l);
    sum += score;
    return { index: i + 1, date: l.date, company: l.company, score, average: Math.round(sum / (i + 1)) };
  });
}

// ---------------------------------------------------------------- drafting from past corrections

/** Up to 5 edited drafts for the same segment and stage whose evidence shares words with this one. */
export function relatedCorrections(c: { evidence: string; segment?: string; stage: Stage }, logs: ReviewLog[]) {
  const words = (s: string) => new Set(s.toLowerCase().match(/[a-z]{4,}/g) ?? []);
  const context = words(c.evidence);
  return logs
    .filter((l) => l.decision === 'edited' && l.segment === c.segment && l.stage === c.stage)
    .map((l) => {
      const w = words(l.evidence);
      const overlap = [...w].filter((x) => context.has(x)).length;
      return { log: l, score: overlap / Math.max(1, Math.sqrt(w.size * context.size)) };
    })
    .filter((x) => x.score >= 0.15)
    .sort((a, b) => b.score - a.score || +new Date(b.log.date) - +new Date(a.log.date))
    .slice(0, 5)
    .map((x) => x.log);
}

export function draftFor(c: { evidence: string; contact?: string; segment?: string; stage: Stage }, logs: ReviewLog[] = []) {
  const guidance = relatedCorrections(c, logs).map((l) => l.reason.toLowerCase()).join(' ');
  const fact = c.evidence.replace(/\.$/, '');
  const opening =
    guidance.includes('opening') || guidance.includes('hook')
      ? `Your team’s recent signal stood out: ${fact}.`
      : `I noticed this about your team: ${fact}.`;
  const ask =
    guidance.includes('short') || guidance.includes('cta')
      ? 'Open to a 15-minute conversation?'
      : 'Would a short conversation about your current approach be useful?';
  const name = (c.contact || '').split(' ')[0] || 'there';
  return `Hi ${name},\n\n${opening} That can make gathering audit evidence a time-consuming process.\n\nSprinto helps SaaS teams organize compliance workflows. ${ask}\n\nBest,\nSprinto Growth`;
}

// ---------------------------------------------------------------- routing and import

export function roleFits(c: { role: string; size?: number }) {
  const r = c.role.toLowerCase();
  return (c.size ?? 0) < 50
    ? /\bcto\b|chief technology officer|founder|\bceo\b|chief executive officer/.test(r)
    : /head of security|\bciso\b|head of compliance|head of it|director of infrastructure|\bcto\b|chief technology officer|vp engineering|vp of engineering|founder|\bceo\b|chief executive officer/.test(
        r,
      );
}

export function route(c: Pick<Company, 'b2b' | 'points' | 'role' | 'size'>): CompanyStatus {
  if (c.b2b === false) return 'dropped';
  const score = total(c);
  if (score >= 70) return roleFits(c) ? 'pending' : 'flagged';
  return score >= 40 ? 'flagged' : 'dropped';
}

export const inWorkspace = (ws: Workspace, l: Pick<Lead, 'domain' | 'name'>) =>
  ws.companies.some((c) => (l.domain && c.domain === l.domain) || c.name.toLowerCase() === l.name.toLowerCase());

const nextId = (ws: Workspace) => Math.max(0, ...ws.companies.map((x) => x.id)) + 1;

/** Copy a discovery lead into the workspace. Qualified leads become drafts awaiting review. */
export function addLead(ws: Workspace, l: Lead): Workspace {
  const status: CompanyStatus = l.status === 'qualified' ? 'pending' : l.status === 'dropped' ? 'dropped' : 'flagged';
  const { id: _leadId, status: _leadStatus, ...rest } = l;
  void _leadId;
  void _leadStatus;
  const c: Company = {
    ...rest,
    id: nextId(ws),
    contact: l.contact || '',
    role: l.role || '',
    email: l.email || '',
    status,
    sentText: '',
    draft: '',
  };
  c.draft = draftFor(c, ws.logs);
  return { ...ws, companies: [...ws.companies, c] };
}

export type DecisionResult = { ok: true; ws: Workspace; kind: Decision } | { ok: false; error: string; field: 'draft' | 'reason' };

/** Record a review decision. An "approve" of changed text counts as an edit, and edits/rejections need a reason. */
export function decide(ws: Workspace, id: number, requested: Decision, text: string, reason: string, now = new Date()): DecisionResult {
  const c = ws.companies.find((x) => x.id === id);
  if (!c || c.status !== 'pending') return { ok: false, error: 'This draft is no longer awaiting review.', field: 'draft' };
  const body = text.trim();
  const why = reason.trim();
  let kind = requested;
  if (kind !== 'rejected' && !body) return { ok: false, error: 'Enter a draft before approving.', field: 'draft' };
  if (kind === 'approved' && body !== c.draft.trim()) kind = 'edited';
  if (kind === 'edited' && body === c.draft.trim()) kind = 'approved';
  if (kind !== 'approved' && !why) return { ok: false, error: 'Add a reason for the correction record.', field: 'reason' };
  const log: ReviewLog = {
    id: now.getTime(),
    company: c.name,
    segment: c.segment,
    stage: c.stage,
    role: c.role,
    evidence: c.evidence,
    decision: kind,
    original: c.draft,
    final: kind === 'rejected' ? '' : body,
    reason: why || 'Approved as written.',
    date: now.toISOString(),
  };
  disagreement(log);
  const companies = ws.companies.map((x) =>
    x.id === id ? { ...x, status: (kind === 'rejected' ? 'rejected' : 'sent') as CompanyStatus, sentText: kind === 'rejected' ? '' : body } : x,
  );
  return { ok: true, kind, ws: { companies, logs: [...ws.logs, log] } };
}
