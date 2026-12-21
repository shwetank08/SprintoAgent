// Display helpers for the review workspace. Decisions, imports and drafting run on the server (store.py),
// which keeps the workspace in SQLite; these only read it.
import type { Lead, ReviewLog, Stage, Workspace } from './types';

export const SIGNALS: [string, number][] = [
  ['Enterprise buyer pressure', 25],
  ['Active compliance intent', 25],
  ['Growth momentum', 15],
  ['Certification gap', 15],
  ['Security-sensitive buyers', 10],
  ['Cloud-native stack', 10],
];

/** Where earlier versions kept the workspace in the browser. Read once, to copy it to the server. */
export const STORAGE_KEY = 'sprinto-growth-workspace-v3';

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

// ---------------------------------------------------------------- workspace membership

export const inWorkspace = (ws: Workspace, l: Pick<Lead, 'domain' | 'name'>) =>
  ws.companies.some((c) => (l.domain && c.domain === l.domain) || c.name.toLowerCase() === l.name.toLowerCase());
