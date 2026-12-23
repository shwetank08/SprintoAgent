import { ChevronDown, Loader2, Play } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { startRun, useDiscovery } from '../lib/api';
import { count, formatDateTime, listSize } from '../lib/format';
import { useToast } from '../lib/store';

/** Find new companies: research a pasted Monday list, or search funding news. Used on Home and Companies. */
export function FindCompanies({ onFinished = () => {}, defaultOpen = false, fromHome = false }: {
  onFinished?: () => void;
  defaultOpen?: boolean;
  fromHome?: boolean;
}) {
  const [selectedRun, setSelectedRun] = useState<number | null>(null);
  const { data, reload } = useDiscovery(selectedRun);
  const [open, setOpen] = useState(defaultOpen);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const toast = useToast();
  const latest = data?.runs[0];
  const running = Boolean(data?.runs.some((r) => r.status === 'running'));
  const wasRunning = useRef(false);

  useEffect(() => {
    if (wasRunning.current && !running) {
      onFinished();
      toast(fromHome ? 'Search finished. See the new companies on the Companies page.' : 'Discovery run finished.');
    }
    wasRunning.current = running;
  }, [running, onFinished, toast]);

  const run = async (mode: 'list' | 'live') => {
    setError('');
    if (mode === 'list' && !listSize(text)) {
      setError('Paste at least one company website.');
      return;
    }
    const message =
      mode === 'list'
        ? `Research ${listSize(text)} websites? This uses Gemini and Hunter credits.`
        : 'Find companies in funding news? This uses Gemini and Hunter credits.';
    if (!window.confirm(message)) return;
    setBusy(true);
    try {
      await startRun(mode, text);
      setSelectedRun(null);
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not start discovery.');
    } finally {
      setBusy(false);
    }
  };

  const current = data?.runs.find((r) => r.id === data.selected_run);
  const canRun = Boolean(data?.config.gemini) && !running && !busy;

  return (
    <section className="card">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="interactive flex min-h-12 w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-ink/3"
      >
        {running ? (
          <Loader2 className="size-4 animate-spin text-accent motion-reduce:animate-none" strokeWidth={1.5} aria-hidden="true" />
        ) : (
          <Play className="size-4 text-faint" strokeWidth={1.5} aria-hidden="true" />
        )}
        <span className="flex min-w-0 flex-col lg:flex-row lg:items-center lg:gap-3">
        <span className="font-medium text-ink">Find new companies</span>
        <span className="truncate text-[13px] text-faint">
          {running ? 'A run is in progress…' : latest ? `Last run #${latest.id} · ${formatDateTime(latest.started)} · ${latest.status}` : data ? 'No runs yet' : ''}
        </span>
        </span>
        <ChevronDown className={`ml-auto size-4 text-faint ${open ? 'rotate-180' : ''}`} strokeWidth={1.5} aria-hidden="true" />
      </button>
      {open && (
        <div className="grid gap-4 border-t border-line p-4 lg:grid-cols-[1fr_320px]">
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <label htmlFor="monday-list" className="label">
                Monday list
              </label>
              <span className="num text-[13px] text-faint">{count(listSize(text), 'website')}</span>
            </div>
            <textarea
              id="monday-list"
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={5}
              spellCheck={false}
              autoComplete="off"
              placeholder={'acme.com\nhttps://www.example.io\n…'}
              className="field num resize-y lg:text-[13.5px]"
            />
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button type="button" className="btn btn-primary" disabled={!canRun} onClick={() => run('list')}>
                Research List
              </button>
              <button type="button" className="btn" disabled={!canRun} onClick={() => run('live')}>
                Find From Funding News
              </button>
              <span className="text-[13px] text-faint">Up to {25} websites. Hunter is used only for confirmed Series A–C fits.</span>
            </div>
            {fromHome && (
              <p className="mt-2 text-[13px] text-muted">
                New companies appear on the{' '}
                <Link to="/prospects" className="font-medium text-accent underline-offset-2 hover:underline">
                  Companies page
                </Link>
                , where you approve close fits (40–69) and write their emails.
              </p>
            )}
            {!data?.config.gemini && data && <p className="mt-2 text-[13px] text-amber-800">Add GEMINI_API_KEY to .env and restart the server to run discovery.</p>}
            {error && (
              <p role="alert" className="mt-2 text-[13px] text-rose-700">
                {error}
              </p>
            )}
          </div>
          <div className="min-w-0">
            <label htmlFor="run-select" className="label mb-1.5 block">
              Run history
            </label>
            <select
              id="run-select"
              className="field"
              value={data?.selected_run ?? ''}
              onChange={(e) => setSelectedRun(Number(e.target.value) || null)}
              disabled={!data?.runs.length}
            >
              {data?.runs.map((r) => (
                <option key={r.id} value={r.id}>
                  #{r.id} · {formatDateTime(r.started)} · {r.mode === 'list' ? 'Monday list' : 'Funding news'} · {r.lead_count}
                </option>
              ))}
            </select>
            {current && (
              <div className="mt-2 rounded-md border border-line bg-base px-3 py-2 text-[13px] text-muted">
                <div>
                  Run #{current.id} · {current.status} · {current.trigger}
                </div>
                {current.status === 'running' && (
                  <div className="mt-2 h-0.5 overflow-hidden rounded bg-ink/8">
                    <div className="h-full w-1/3 animate-pulse bg-accent motion-reduce:animate-none" />
                  </div>
                )}
                {current.warnings.length > 0 && (
                  <ul className="mt-1.5 max-h-28 space-y-1 overflow-y-auto text-faint">
                    {current.warnings.map((w) => (
                      <li key={w} className="break-words">
                        {w}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
