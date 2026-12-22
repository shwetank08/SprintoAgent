import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, fetchJson, postJson } from './api';
import type { Decision, Lead, Workspace } from './types';
import { emptyWorkspace, inWorkspace, loadWorkspace, STORAGE_KEY } from './workspace';

export interface DecisionThread {
  id: number;
  status: 'waiting' | 'escalated' | 'booked' | 'closed';
  provider: 'gmail' | 'zoho' | 'email' | 'local';
  escalation: string;
}

export type DecisionResult =
  | { ok: true; kind: Decision; thread: DecisionThread | null }
  | { ok: false; error: string; field: 'draft' | 'reason' };

interface WorkspaceApi {
  ws: Workspace;
  ready: boolean;
  error: string;
  reload: () => Promise<void>;
  /** How many were added, and why the CRM wasn't updated ("" when it was, or none is connected). */
  importLeads: (leads: Lead[]) => Promise<{ added: number; crmWarning: string }>;
  decideDraft: (id: number, kind: Decision, text: string, reason: string) => Promise<DecisionResult>;
  isImported: (lead: Pick<Lead, 'name' | 'domain'>) => boolean;
}

const WorkspaceContext = createContext<WorkspaceApi | null>(null);

/** Copy a workspace kept in this browser by earlier versions to the server, once. The browser copy is kept as a backup. */
async function migrateBrowserWorkspace(server: Workspace) {
  const local = loadWorkspace();
  if (server.companies.length || server.logs.length || (!local.companies.length && !local.logs.length)) return false;
  const result = await postJson<{ imported: boolean }>('/api/workspace/legacy', local);
  if (result.imported) {
    localStorage.setItem(`${STORAGE_KEY}-copied-to-server`, localStorage.getItem(STORAGE_KEY) ?? '');
    localStorage.removeItem(STORAGE_KEY);
  }
  return result.imported;
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [ws, setWs] = useState<Workspace>(emptyWorkspace);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');

  const reload = useCallback(async () => {
    try {
      let next = await fetchJson<Workspace>('/api/workspace');
      if (await migrateBrowserWorkspace(next)) next = await fetchJson<Workspace>('/api/workspace');
      setWs(next);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The local server is not reachable.');
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    reload();
    // Another tab, or the agent, may have changed things: refresh when this tab comes back into view.
    const onFocus = () => document.visibilityState === 'visible' && reload();
    document.addEventListener('visibilitychange', onFocus);
    return () => document.removeEventListener('visibilitychange', onFocus);
  }, [reload]);

  const importLeads = useCallback(async (leads: Lead[]) => {
    const fresh = leads.filter((l) => typeof l.id === 'number');
    if (!fresh.length) return { added: 0, crmWarning: '' };
    const result = await postJson<{ added: number; workspace: Workspace; crm_warning?: string }>('/api/workspace/import', {
      lead_ids: fresh.map((l) => l.id),
    });
    setWs(result.workspace);
    return { added: result.added, crmWarning: result.crm_warning ?? '' };
  }, []);

  const decideDraft = useCallback(async (id: number, kind: Decision, text: string, reason: string): Promise<DecisionResult> => {
    try {
      const result = await postJson<{ kind: Decision; workspace: Workspace; thread: DecisionThread | null }>('/api/workspace/decide', {
        id,
        kind,
        text,
        reason,
      });
      setWs(result.workspace);
      return { ok: true, kind: result.kind, thread: result.thread };
    } catch (e) {
      const field = e instanceof ApiError && e.field === 'reason' ? 'reason' : 'draft';
      return { ok: false, error: e instanceof Error ? e.message : 'The decision could not be saved.', field };
    }
  }, []);

  const isImported = useCallback((lead: Pick<Lead, 'name' | 'domain'>) => inWorkspace(ws, lead), [ws]);

  const value = useMemo(
    () => ({ ws, ready, error, reload, importLeads, decideDraft, isImported }),
    [ws, ready, error, reload, importLeads, decideDraft, isImported],
  );
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const api = useContext(WorkspaceContext);
  if (!api) throw new Error('useWorkspace must be used inside WorkspaceProvider');
  return api;
}

// ---------------------------------------------------------------- toast

interface Toast {
  id: number;
  message: string;
}
const ToastContext = createContext<(message: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<Toast | null>(null);
  const show = useCallback((message: string) => setToast({ id: Date.now(), message }), []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3200);
    return () => clearTimeout(timer);
  }, [toast]);
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed inset-x-3 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-50 lg:inset-x-auto lg:right-4 lg:bottom-4 lg:max-w-sm"
      >
        {toast && (
          <div key={toast.id} className="pointer-events-auto rounded-md border border-line-strong bg-surface-2 px-3.5 py-2.5 text-[13px] text-ink shadow-lg shadow-black/40">
            {toast.message}
          </div>
        )}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
