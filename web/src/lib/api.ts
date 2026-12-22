import { useCallback, useEffect, useRef, useState } from 'react';
import type { CachedPage, DiscoverySnapshot, Lead, Settings, ThreadsResponse } from './types';

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { headers: { Accept: 'application/json' } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error((data as { error?: string }).error || `Request failed (${response.status}).`);
  return data as T;
}

export class ApiError extends Error {
  constructor(message: string, readonly field?: string) {
    super(message);
  }
}

/** POST JSON; errors carry the server's message and, for review decisions, which field to fix. */
export async function postJson<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const { error, field } = data as { error?: string; field?: string };
    throw new ApiError(error || `Request failed (${response.status}).`, field);
  }
  return data as T;
}

export const fetchJson = getJson;

type Remote<T> = { data: T | null; error: string; loading: boolean; reload: () => void };

/** Fetch JSON, refetching when `url` changes; `pollMs` keeps polling while `shouldPoll(data)` is true. */
function useRemote<T>(url: string | null, pollMs = 0, shouldPoll?: (d: T) => boolean): Remote<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(Boolean(url));
  const [tick, setTick] = useState(0);
  const poll = useRef(shouldPoll);
  poll.current = shouldPoll;

  useEffect(() => {
    if (!url) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const next = await getJson<T>(url);
        if (!alive) return;
        setData(next);
        setError('');
        if (pollMs && poll.current?.(next)) timer = setTimeout(load, pollMs);
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : 'The local server is not reachable.');
      } finally {
        if (alive) setLoading(false);
      }
    };
    setLoading(true);
    load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [url, tick, pollMs]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}

const running = (d: DiscoverySnapshot) => d.runs.some((r) => r.status === 'running');

export const useDiscovery = (runId: number | null = null) =>
  useRemote<DiscoverySnapshot>('/api/discovery' + (runId ? `?run=${runId}` : ''), 2000, running);

export function useLeads() {
  const remote = useRemote<{ leads: Lead[] }>('/api/leads');
  return { ...remote, leads: remote.data?.leads ?? [] };
}

export const useSettings = () => useRemote<Settings>('/api/settings');

export const usePage = (url: string | null) => useRemote<CachedPage>(url ? '/api/page?url=' + encodeURIComponent(url) : null);

/** The Growth Lead approves a fit-review company: the server looks up its contact (one Hunter credit). */
export async function approveFit(id: number): Promise<Lead> {
  return (await postJson<{ lead: Lead }>('/api/leads/approve', { id })).lead;
}

/** Start a discovery run. Runs spend Gemini and Hunter credits. */
export async function startRun(mode: 'list' | 'live', listText = ''): Promise<number> {
  const response = await fetch('/api/discovery/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(mode === 'list' ? { mode, domains: [listText] } : { mode }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || 'Could not start discovery.');
  return data.run_id;
}

/** Newest lead per company across all runs: what the prospects table shows. */
export function latestPerCompany(leads: Lead[]): Lead[] {
  const seen = new Set<string>();
  return leads.filter((l) => {
    const key = (l.domain || l.name).toLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Conversations the reply agent is handling, refreshed every 15 s so emailed replies show up. */
export const useThreads = () => useRemote<ThreadsResponse>('/api/threads', 15000, () => true);
