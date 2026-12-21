import { Building2, CornerDownLeft, FileText, Search } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { latestPerCompany, useLeads } from '../lib/api';
import { useWorkspace } from '../lib/store';
import { NAV } from './nav';

type Item = { id: string; label: string; hint: string; to: string; kind: 'page' | 'draft' | 'company' };

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const navigate = useNavigate();
  const { ws } = useWorkspace();
  const { leads } = useLeads();

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) {
      el.showModal();
      setQuery('');
      setActive(0);
      input.current?.focus();
    } else if (!open && el.open) el.close();
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const pages: Item[] = NAV.map((n) => ({ id: 'page:' + n.to, label: n.label, hint: 'Page', to: n.to, kind: 'page' }));
    const drafts: Item[] = ws.companies
      .filter((c) => c.status === 'pending')
      .map((c) => ({ id: 'draft:' + c.id, label: c.name, hint: 'Draft awaiting review', to: `/review?id=${c.id}`, kind: 'draft' }));
    const companies: Item[] = latestPerCompany(leads).map((l) => ({
      id: 'lead:' + l.id,
      label: l.name,
      hint: l.domain || 'Prospect',
      to: `/prospects/${l.id}`,
      kind: 'company',
    }));
    const q = query.trim().toLowerCase();
    const all = [...pages, ...drafts, ...companies];
    return (q ? all.filter((i) => (i.label + ' ' + i.hint).toLowerCase().includes(q)) : all).slice(0, 12);
  }, [ws.companies, leads, query]);

  const go = (item?: Item) => {
    if (!item) return;
    onClose();
    navigate(item.to);
  };

  return (
    <dialog
      ref={dialog}
      aria-label="Search and jump"
      onClose={onClose}
      onClick={(e) => e.target === dialog.current && onClose()}
      className="m-auto mt-[12vh] w-[min(560px,calc(100%-24px))] overflow-hidden rounded-lg border border-line-strong bg-surface-2 p-0 text-ink shadow-2xl shadow-black/60 backdrop:bg-black/60"
    >
      <div className="flex items-center gap-2 border-b border-line px-3">
        <Search className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
        <input
          ref={input}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
          }}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setActive((a) => Math.min(items.length - 1, a + 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setActive((a) => Math.max(0, a - 1));
            } else if (e.key === 'Enter') {
              e.preventDefault();
              go(items[active]);
            }
          }}
          placeholder="Search companies, drafts and pages…"
          aria-label="Search companies, drafts and pages"
          autoComplete="off"
          spellCheck={false}
          className="h-11 flex-1 bg-transparent text-[14px] outline-none placeholder:text-faint"
        />
      </div>
      <ul role="listbox" aria-label="Results" className="max-h-[360px] overflow-y-auto p-1.5">
        {items.length === 0 && <li className="px-3 py-6 text-center text-[13px] text-muted">No matches.</li>}
        {items.map((item, i) => {
          const Icon = item.kind === 'page' ? (NAV.find((n) => n.to === item.to)?.icon ?? FileText) : item.kind === 'draft' ? FileText : Building2;
          return (
            <li key={item.id} role="option" aria-selected={i === active}>
              <button
                type="button"
                onMouseEnter={() => setActive(i)}
                onClick={() => go(item)}
                className={`interactive flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left ${i === active ? 'bg-white/6 text-ink' : 'text-muted'}`}
              >
                <Icon className="size-4 shrink-0" strokeWidth={1.5} aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate text-[13px]">{item.label}</span>
                <span className="truncate text-[12px] text-faint">{item.hint}</span>
                {i === active && <CornerDownLeft className="size-3.5 text-faint" strokeWidth={1.5} aria-hidden="true" />}
              </button>
            </li>
          );
        })}
      </ul>
    </dialog>
  );
}
