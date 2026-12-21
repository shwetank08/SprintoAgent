import { describe, expect, it } from 'vitest';
import { diffStats, diffWords } from './diff';
import { cleanDomains, listSize, stageText, weekLabel } from './format';
import type { Lead, ReviewLog, Workspace } from './types';
import {
  addLead,
  averageDisagreement,
  changePercent,
  decide,
  disagreement,
  disagreementSeries,
  draftFor,
  emptyWorkspace,
  inWorkspace,
  loadWorkspace,
  relatedCorrections,
  route,
  STORAGE_KEY,
  weekKey,
  weeklyScores,
} from './workspace';

const lead = (over: Partial<Lead> = {}): Lead => ({
  id: 101,
  name: 'InvoiceQ',
  domain: 'invoiceq.com',
  stage: 'B',
  segment: 'B2B SaaS',
  size: 120,
  points: [25, 25, 15, 7, 10, 10],
  score: 92,
  status: 'qualified',
  evidence: 'Hiring a GRC analyst on its careers page.',
  contact: 'Muhannad Tobal',
  role: 'CEO',
  email: 'm@invoiceq.com',
  ...over,
});

const log = (over: Partial<ReviewLog> = {}): ReviewLog => ({
  id: 1,
  company: 'X',
  segment: 'B2B SaaS',
  stage: 'B',
  role: 'CTO',
  evidence: 'Hiring a GRC analyst on its careers page.',
  decision: 'edited',
  original: 'abc',
  final: 'abd',
  reason: 'Make the opening more specific',
  date: new Date(2026, 11, 21, 10).toISOString(),
  ...over,
});

describe('disagreement', () => {
  it('is 0 for approved, 100 for rejected, and edit distance otherwise', () => {
    expect(disagreement(log({ decision: 'approved' }))).toBe(0);
    expect(disagreement(log({ decision: 'rejected' }))).toBe(100);
    expect(changePercent('abcd', 'abcd')).toBe(0);
    expect(changePercent('abcd', 'abed')).toBe(25);
    expect(disagreement(log({ original: 'hello world', final: 'hello there' }))).toBe(45);
  });

  it('averages, groups by local week and builds a running series', () => {
    const logs = [
      log({ id: 1, role: 'Week test', decision: 'approved', date: new Date(2026, 11, 21, 10, 0).toISOString() }),
      log({ id: 2, role: 'Week test', decision: 'rejected', date: new Date(2026, 11, 27, 23, 0).toISOString() }),
    ];
    expect(averageDisagreement(logs)).toBe(50);
    expect(weekKey(logs[1].date)).toBe('2026-12-21');
    expect(weeklyScores(logs).map((w) => [w.week, w.n, w.score])).toEqual([['2026-12-21', 2, 50]]);
    expect(disagreementSeries(logs).map((p) => p.average)).toEqual([0, 50]);
  });
});

describe('drafting', () => {
  it('greets the contact, or "there" when none is known', () => {
    expect(draftFor(lead())).toMatch(/^Hi Muhannad,/);
    expect(draftFor(lead({ contact: '' }))).toMatch(/^Hi there,/);
  });

  it('uses related corrections from the same segment and stage', () => {
    const logs = [log({ reason: 'Use a sharper opening hook and a short CTA' })];
    expect(relatedCorrections(lead(), logs)).toHaveLength(1);
    expect(relatedCorrections(lead({ stage: 'A' }), logs)).toHaveLength(0);
    const draft = draftFor(lead(), logs);
    expect(draft).toContain('recent signal stood out');
    expect(draft).toContain('15-minute');
  });
});

describe('workspace flow', () => {
  it('imports qualified leads as drafts and blocks duplicates', () => {
    const ws = addLead(emptyWorkspace(), lead());
    expect(ws.companies[0]).toMatchObject({ id: 1, status: 'pending', contact: 'Muhannad Tobal' });
    expect(ws.companies[0].draft).toMatch(/^Hi Muhannad/);
    expect(inWorkspace(ws, { name: 'invoiceq', domain: 'other.com' })).toBe(true);
    expect(addLead(ws, lead({ name: 'Fit', domain: 'fit.io', status: 'fit_review' })).companies[1].status).toBe('flagged');
  });

  it('records approvals, turns changed approvals into edits and requires reasons', () => {
    let ws: Workspace = addLead(emptyWorkspace(), lead());
    const draft = ws.companies[0].draft;
    const missing = decide(ws, 1, 'approved', draft + ' Thanks!', '');
    expect(missing).toMatchObject({ ok: false, field: 'reason' });
    const edited = decide(ws, 1, 'approved', draft + ' Thanks!', 'Warmer sign-off');
    expect(edited.ok && edited.kind).toBe('edited');
    if (!edited.ok) throw new Error('expected edit');
    ws = edited.ws;
    expect(ws.companies[0].status).toBe('sent');
    expect(ws.logs[0].score).toBeGreaterThan(0);
    expect(decide(ws, 1, 'approved', draft, '')).toMatchObject({ ok: false });   // already decided
  });

  it('rejects with a reason and routes by score and role', () => {
    const ws = addLead(emptyWorkspace(), lead());
    const rejected = decide(ws, 1, 'rejected', '', 'Already a customer');
    expect(rejected.ok && rejected.ws.companies[0].status).toBe('rejected');
    expect(route({ b2b: true, points: [25, 25, 15, 15, 0, 0], role: 'CTO', size: 120 })).toBe('pending');
    expect(route({ b2b: true, points: [25, 25, 15, 15, 0, 0], role: 'Sales lead', size: 120 })).toBe('flagged');
    expect(route({ b2b: true, points: [10, 10, 7, 7, 5, 0], role: 'CTO', size: 120 })).toBe('dropped');
    expect(route({ b2b: false, points: [25, 25, 15, 15, 10, 10], role: 'CTO', size: 120 })).toBe('dropped');
  });

  it('loads the same storage key as before and survives bad data', () => {
    const store = { [STORAGE_KEY]: JSON.stringify({ companies: [{ id: 3 }], logs: [] }) } as Record<string, string>;
    expect(loadWorkspace({ getItem: (k) => store[k] ?? null }).companies).toHaveLength(1);
    expect(loadWorkspace({ getItem: () => '{broken' })).toEqual(emptyWorkspace());
  });
});

describe('format and diff', () => {
  it('cleans pasted websites like the server', () => {
    expect(listSize('acme.com\nbeta.io, acme.com')).toBe(2);
    expect(cleanDomains('https://www.acme.com/pricing\nacme.com\nACME.com.')).toEqual(['acme.com']);
    expect(stageText('later')).toBe('Series D+');
    expect(weekLabel('2026-12-21')).toMatch(/^Week of .*2026/);
    expect(weekLabel('bad')).toBe('bad');
  });

  it('diffs words and counts changes', () => {
    const parts = diffWords('Hi Sam, I noticed your team is hiring.', 'Hi Sam, your team is hiring a GRC analyst.');
    expect(parts.map((p) => p.type)).toContain('del');
    expect(parts.filter((p) => p.type !== 'del').map((p) => p.text).join('')).toBe('Hi Sam, your team is hiring a GRC analyst.');
    expect(parts.filter((p) => p.type !== 'add').map((p) => p.text).join('')).toBe('Hi Sam, I noticed your team is hiring.');
    expect(diffStats(parts)).toEqual({ added: 3, removed: 2 });
  });
});
