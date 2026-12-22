import { ArrowLeft, BookOpenCheck, Check, ChevronDown, FileSearch, History, Inbox, PanelRightClose, PanelRightOpen, PencilLine, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { EvidencePanel } from '../components/EvidencePanel';
import { EmptyState, Kbd, PageHeader, Pill, ScoreBar } from '../components/ui';
import { useSettings } from '../lib/api';
import { companyStatus, stageText } from '../lib/format';
import { useToast, useWorkspace } from '../lib/store';
import type { Company, Decision } from '../lib/types';
import { relatedCorrections, total } from '../lib/workspace';

const REJECT_REASONS = [
  'Not an ICP fit',
  'Already SOC 2 / ISO 27001 certified',
  'Wrong decision-maker',
  'Existing Sprinto customer',
  'Evidence too weak or outdated',
  'Bad timing',
  'Other',
];

const isTyping = (el: EventTarget | null) => el instanceof HTMLElement && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName));

export function Review() {
  const { ws, decideDraft } = useWorkspace();
  const { data: settings } = useSettings();
  const mail = settings?.providers.mail ?? '';
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const queue = useMemo(() => ws.companies.filter((c) => c.status === 'pending').sort((a, b) => total(b) - total(a)), [ws.companies]);
  const decided = useMemo(() => ws.companies.filter((c) => c.status === 'sent' || c.status === 'rejected').reverse(), [ws.companies]);
  const requested = Number(params.get('id'));
  const selected = queue.find((c) => c.id === requested) ?? (requested ? ws.companies.find((c) => c.id === requested) : undefined) ?? queue[0];

  const [draft, setDraft] = useState('');
  const [reason, setReason] = useState('');
  const [rejectReason, setRejectReason] = useState('');
  const [error, setError] = useState<{ message: string; field: string } | null>(null);
  const [showEvidence, setShowEvidence] = useState(true);
  const [detailOpenOnMobile, setDetailOpenOnMobile] = useState(Boolean(requested));
  const editor = useRef<HTMLTextAreaElement>(null);
  const reasonInput = useRef<HTMLInputElement>(null);
  const rejectSelect = useRef<HTMLSelectElement>(null);

  useEffect(() => {
    setDraft(selected?.status === 'pending' ? selected.draft : selected?.sentText || selected?.draft || '');
    setReason('');
    setRejectReason('');
    setError(null);
  }, [selected?.id, selected?.status, selected?.draft, selected?.sentText]);

  const dirty = Boolean(selected && selected.status === 'pending' && draft.trim() !== selected.draft.trim());
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const select = useCallback(
    (c: Company | undefined) => {
      if (!c) return;
      // On a phone the queue and the editor are separate screens: tapping the selected draft opens it.
      setDetailOpenOnMobile(true);
      if (c.id === selected?.id) return;
      if (dirty && !window.confirm('Discard your unsaved edit to this draft?')) return;
      setParams({ id: String(c.id) }, { replace: true });
    },
    [dirty, selected?.id, setParams],
  );

  const submit = useCallback(
    async (kind: Decision) => {
      if (!selected || selected.status !== 'pending') return;
      const why = kind === 'rejected' ? [rejectReason, reason].filter(Boolean).join(' — ') : reason;
      if (kind === 'rejected' && !rejectReason) {
        setError({ message: 'Choose a rejection reason.', field: 'reject' });
        rejectSelect.current?.focus();
        return;
      }
      if (busy) return;
      setBusy(true);
      const result = await decideDraft(selected.id, kind, draft, why);
      setBusy(false);
      if (!result.ok) {
        setError({ message: result.error, field: result.field });
        (result.field === 'reason' ? reasonInput : editor).current?.focus();
        return;
      }
      const next = queue.filter((c) => c.id !== selected.id)[0];
      setParams(next ? { id: String(next.id) } : {}, { replace: true });
      const where = result.thread && result.thread.provider !== 'local' ? `sent it from ${mail || 'your mailbox'}` : 'put it in the test outbox';
      toast(
        result.kind === 'rejected'
          ? `Rejected ${selected.name}. Recorded for the feedback loop.`
          : result.thread?.status === 'escalated'
            ? `Approved ${selected.name}, but the email was not sent: ${result.thread.escalation}`
            : result.kind === 'edited'
              ? `Saved your edit to ${selected.name} as a correction pair and ${where}. The reply agent takes it from here.`
              : `Approved ${selected.name} and ${where}. The reply agent takes it from here.`,
      );
    },
    [selected, rejectReason, reason, decideDraft, draft, queue, setParams, toast, busy],
  );

  // Keyboard: J/K or arrows move, A approves, E edits. Ignored while typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === 'Escape' && isTyping(e.target)) {
        (e.target as HTMLElement).blur();
        return;
      }
      if (isTyping(e.target) || document.querySelector('dialog[open]')) return;
      const index = queue.findIndex((c) => c.id === selected?.id);
      const key = e.key.toLowerCase();
      if (key === 'j' || e.key === 'ArrowDown') {
        e.preventDefault();
        select(queue[Math.min(queue.length - 1, index + 1)]);
      } else if (key === 'k' || e.key === 'ArrowUp') {
        e.preventDefault();
        select(queue[Math.max(0, index - 1)]);
      } else if (key === 'a') {
        e.preventDefault();
        submit('approved');
      } else if (key === 'e') {
        e.preventDefault();
        editor.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [queue, selected?.id, select, submit]);

  // Corrections recorded when the draft was written; older drafts fall back to matching them now.
  const related = !selected
    ? []
    : selected.guidedBy?.length
      ? ws.logs.filter((l) => selected.guidedBy!.includes(l.id))
      : relatedCorrections(selected, ws.logs);
  const locked = selected?.status !== 'pending';

  return (
    <div className="flex h-[calc(100dvh-6.5rem-env(safe-area-inset-bottom))] flex-col lg:h-dvh">
      <div className={detailOpenOnMobile && selected ? 'hidden md:block' : ''}>
      <PageHeader
        title="Review Queue"
        description="The human gate: nothing is sent without your decision."
        actions={
          <span className="hidden items-center gap-3 text-[12px] text-faint md:flex">
            <span className="flex items-center gap-1">
              <Kbd>J</Kbd>
              <Kbd>K</Kbd> move
            </span>
            <span className="flex items-center gap-1">
              <Kbd>A</Kbd> approve
            </span>
            <span className="flex items-center gap-1">
              <Kbd>E</Kbd> edit
            </span>
          </span>
        }
      />
      </div>

      {queue.length === 0 && !selected ? (
        <EmptyState
          icon={Inbox}
          title="No drafts awaiting review"
          action={
            <Link to="/prospects" className="btn">
              Go to Prospects
            </Link>
          }
        >
          Qualified companies become drafts when you import them from a discovery run.
        </EmptyState>
      ) : (
        <div className="flex min-h-0 flex-1">
          {/* Queue */}
          <div className={`w-full shrink-0 flex-col border-r border-line md:flex md:w-80 ${detailOpenOnMobile ? 'hidden' : 'flex'}`}>
            <div className="flex h-9 items-center justify-between border-b border-line px-4 text-[12px] text-faint">
              <span>Awaiting review</span>
              <span className="num">{queue.length}</span>
            </div>
            <ul className="min-h-0 flex-1 overflow-y-auto" aria-label="Drafts awaiting review">
              {queue.map((c) => (
                <QueueRow key={c.id} c={c} active={c.id === selected?.id} onSelect={() => select(c)} />
              ))}
              {decided.length > 0 && (
                <li>
                  <details className="group border-t border-line">
                    <summary className="interactive flex h-9 cursor-pointer list-none items-center gap-1.5 px-4 text-[12px] text-faint hover:text-muted">
                      <ChevronDown className="size-3.5 -rotate-90 group-open:rotate-0" strokeWidth={1.5} aria-hidden="true" />
                      Decided <span className="num ml-auto">{decided.length}</span>
                    </summary>
                    <ul>
                      {decided.map((c) => (
                        <QueueRow key={c.id} c={c} active={c.id === selected?.id} onSelect={() => select(c)} />
                      ))}
                    </ul>
                  </details>
                </li>
              )}
            </ul>
          </div>

          {/* Detail */}
          {selected && (
            <div className={`min-w-0 flex-1 md:flex ${detailOpenOnMobile ? 'flex' : 'hidden'}`}>
              <div className="flex min-w-0 flex-1 flex-col overflow-y-auto">
                <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3 sm:px-5">
                  <button type="button" className="btn btn-ghost px-1.5 md:hidden" onClick={() => setDetailOpenOnMobile(false)} aria-label="Back to queue">
                    <ArrowLeft className="size-4" strokeWidth={1.5} aria-hidden="true" />
                  </button>
                  <h2 className="text-[15px] font-semibold text-ink">{selected.name}</h2>
                  <Pill tone={companyStatus[selected.status].tone}>{companyStatus[selected.status].label}</Pill>
                  <Pill>{stageText(selected.stage)}</Pill>
                  <span className="text-[12px] text-faint">ICP</span>
                  <ScoreBar score={total(selected)} />
                  <button
                    type="button"
                    className="btn btn-ghost ml-auto hidden px-2 xl:inline-flex"
                    onClick={() => setShowEvidence((s) => !s)}
                    aria-pressed={showEvidence}
                  >
                    {showEvidence ? <PanelRightClose className="size-4" strokeWidth={1.5} aria-hidden="true" /> : <PanelRightOpen className="size-4" strokeWidth={1.5} aria-hidden="true" />}
                    Evidence
                  </button>
                </div>

                <div className="space-y-4 px-4 py-4 sm:px-5">
                  <div className="card divide-y divide-line text-[13px]">
                    <Field label="From">
                      Growth Lead{' '}
                      <span className="text-faint">
                        {mail
                          ? `· sent from ${settings?.providers.mail_address || `your ${mail}`}`
                          : '· No mailbox connected: approval delivers to the test outbox'}
                      </span>
                    </Field>
                    <Field label="To">
                      <span className="num text-ink">{settings?.recipient ?? 'info@dayoneconsulting.in'}</span>
                      <Pill tone="amber" title="Demo Day rule: every email goes to this address, never to the real contact.">
                        Fixed demo recipient
                      </Pill>
                    </Field>
                    <Field label="Contact">
                      {selected.contact ? (
                        <>
                          <span className="text-ink">{selected.contact}</span> <span className="text-faint">&lt;{selected.email || 'no email'}&gt;</span>
                          {selected.role && <Pill tone="indigo">{selected.role}</Pill>}
                          <Pill tone={selected.contact_source ? 'zinc' : 'amber'} title="Hunter finds addresses; it does not verify that they deliver.">
                            {selected.contact_source ? `Found by Hunter${typeof selected.contact_confidence === 'number' ? ` · ${selected.contact_confidence}%` : ''}` : 'Source unknown'}
                          </Pill>
                        </>
                      ) : (
                        <span className="text-amber-800">No contact yet</span>
                      )}
                    </Field>
                  </div>

                  <div>
                    <label htmlFor="draft" className="label mb-1.5 flex items-center justify-between">
                      <span>{locked ? 'Sent text' : 'Draft · edit before approving'}</span>
                      <span className="num normal-case">{draft.trim().split(/\s+/).filter(Boolean).length} words</span>
                    </label>
                    <textarea
                      id="draft"
                      ref={editor}
                      value={draft}
                      readOnly={locked}
                      onChange={(e) => setDraft(e.target.value)}
                      rows={12}
                      spellCheck
                      aria-invalid={error?.field === 'draft'}
                      className="field min-h-64 resize-y font-mono leading-[1.65] [field-sizing:content] lg:text-[12.5px] lg:[field-sizing:fixed]"
                    />
                  </div>

                  {related.length > 0 && (
                    <div className="rounded-md border border-line bg-surface px-3 py-2.5">
                      <div className="flex items-center gap-1.5 text-[12px] text-muted">
                        <History className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
                        Shaped by {related.length} past correction{related.length > 1 ? 's' : ''} (same segment and stage, matching evidence words)
                      </div>
                      <ul className="mt-1.5 space-y-1">
                        {related.map((l) => (
                          <li key={l.id} className="flex gap-2 text-[12px]">
                            <Link to={`/learning?pair=${l.id}`} className="interactive shrink-0 text-ink hover:text-accent">
                              {l.company}
                            </Link>
                            <span className="truncate text-faint">{l.reason}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {!locked && (
                    <>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div>
                          <label htmlFor="reason" className="label mb-1.5 block">
                            Reason for edit
                          </label>
                          <input
                            id="reason"
                            ref={reasonInput}
                            value={reason}
                            onChange={(e) => setReason(e.target.value)}
                            placeholder="Stripped the generic opener…"
                            autoComplete="off"
                            aria-invalid={error?.field === 'reason'}
                            className="field"
                          />
                        </div>
                        <div>
                          <label htmlFor="reject-reason" className="label mb-1.5 block">
                            Rejection reason
                          </label>
                          <select
                            id="reject-reason"
                            ref={rejectSelect}
                            value={rejectReason}
                            onChange={(e) => setRejectReason(e.target.value)}
                            aria-invalid={error?.field === 'reject'}
                            className="field"
                          >
                            <option value="">Choose a reason…</option>
                            {REJECT_REASONS.map((r) => (
                              <option key={r}>{r}</option>
                            ))}
                          </select>
                        </div>
                      </div>
                      {error && (
                        <p role="alert" className="text-[12px] text-rose-700">
                          {error.message}
                        </p>
                      )}
                      <div className="flex flex-col gap-2 border-t border-line pt-4 sm:flex-row sm:flex-wrap sm:items-center">
                        <button type="button" className="btn btn-primary" onClick={() => submit('approved')} disabled={dirty || busy}>
                          <Check className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
                          {mail ? `Approve & Send via ${mail}` : 'Approve to Test Outbox'}
                        </button>
                        <button type="button" className="btn" onClick={() => submit('edited')} disabled={!dirty || busy}>
                          <PencilLine className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
                          Save Edit & Train AI
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger sm:ml-auto"
                          onClick={() => {
                            if (window.confirm(`Reject the draft for ${selected.name}? The decision is recorded.`)) submit('rejected');
                          }}
                        >
                          <X className="size-3.5" strokeWidth={1.5} aria-hidden="true" />
                          Reject
                        </button>
                      </div>
                      <p className="text-[12px] text-faint">
                        {dirty
                          ? 'You changed the draft: saving stores the AI draft, your final text and the reason as a correction pair.'
                          : `Approving unchanged text records a disagreement score of 0${mail ? ` and sends it from ${mail}.` : '. It goes to the test outbox until a mailbox is connected.'}`}
                      </p>
                    </>
                  )}

                  <details className="card xl:hidden">
                    <summary className="interactive flex h-10 cursor-pointer list-none items-center gap-2 px-4 text-[13px] text-muted hover:text-ink">
                      <FileSearch className="size-4" strokeWidth={1.5} aria-hidden="true" />
                      Evidence used for this draft
                    </summary>
                    <EvidencePanel lead={selected} />
                  </details>
                </div>
              </div>

              {showEvidence && (
                <aside aria-label="Evidence" className="hidden w-96 shrink-0 overflow-y-auto border-l border-line bg-surface xl:block">
                  <div className="flex h-11 items-center gap-2 border-b border-line px-4 text-[13px] font-medium text-ink">
                    <BookOpenCheck className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
                    Evidence Drawer
                  </div>
                  <EvidencePanel lead={selected} />
                </aside>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function QueueRow({ c, active, onSelect }: { c: Company; active: boolean; onSelect: () => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-current={active ? 'true' : undefined}
        className={`interactive block w-full border-b border-line px-4 py-2.5 text-left ${active ? 'bg-ink/5 shadow-[inset_2px_0_0_var(--color-accent)]' : 'hover:bg-ink/3'}`}
      >
        <span className="flex items-center justify-between gap-2">
          <span className="truncate font-medium text-ink">{c.name}</span>
          <span className="num text-[12px] text-muted">{total(c)}/100</span>
        </span>
        <span className="mt-1 flex flex-wrap items-center gap-1.5">
          <span className="text-[12px] text-faint">{stageText(c.stage)}</span>
          {c.role && <Pill tone="indigo">{c.role}</Pill>}
          {c.status !== 'pending' && <Pill tone={companyStatus[c.status].tone}>{companyStatus[c.status].label}</Pill>}
          {typeof c.contact_confidence === 'number' && <span className="num text-[11px] text-faint">{c.contact_confidence}% contact</span>}
        </span>
      </button>
    </li>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2">
      <span className="w-10 shrink-0 text-[12px] text-faint">{label}</span>
      {children}
    </div>
  );
}
