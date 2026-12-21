import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import type { Decision, Lead, Workspace } from './types';
import { addLead, decide, inWorkspace, loadWorkspace, saveWorkspace, STORAGE_KEY, type DecisionResult } from './workspace';

interface WorkspaceApi {
  ws: Workspace;
  importLeads: (leads: Lead[]) => number;
  decideDraft: (id: number, kind: Decision, text: string, reason: string) => DecisionResult;
  isImported: (lead: Pick<Lead, 'name' | 'domain'>) => boolean;
}

const WorkspaceContext = createContext<WorkspaceApi | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [ws, setWs] = useState<Workspace>(() => loadWorkspace());

  // Another tab changed the workspace: pick it up.
  useEffect(() => {
    const sync = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY) setWs(loadWorkspace());
    };
    window.addEventListener('storage', sync);
    return () => window.removeEventListener('storage', sync);
  }, []);

  const commit = useCallback((next: Workspace) => {
    saveWorkspace(next);
    setWs(next);
  }, []);

  const importLeads = useCallback(
    (leads: Lead[]) => {
      let next = ws;
      let added = 0;
      for (const lead of leads) {
        if (inWorkspace(next, lead)) continue;
        next = addLead(next, lead);
        added++;
      }
      if (added) commit(next);
      return added;
    },
    [ws, commit],
  );

  const decideDraft = useCallback(
    (id: number, kind: Decision, text: string, reason: string) => {
      const result = decide(ws, id, kind, text, reason);
      if (result.ok) commit(result.ws);
      return result;
    },
    [ws, commit],
  );

  const isImported = useCallback((lead: Pick<Lead, 'name' | 'domain'>) => inWorkspace(ws, lead), [ws]);

  const value = useMemo(() => ({ ws, importLeads, decideDraft, isImported }), [ws, importLeads, decideDraft, isImported]);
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
        className="pointer-events-none fixed right-4 bottom-[max(1rem,env(safe-area-inset-bottom))] z-50 max-w-sm"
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
