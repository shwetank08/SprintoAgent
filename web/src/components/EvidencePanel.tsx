import { Link2 } from 'lucide-react';
import { fetchLabels, formatNumber, pathOf, READ_METHODS, stageText, signalName } from '../lib/format';
import { pagesRead, pagesTried, wordsRead } from '../lib/signals';
import type { Lead } from '../lib/types';
import { ExternalLink, Pill } from './ui';

type Evidence = Pick<Lead, 'research_log' | 'signal_evidence' | 'sources' | 'stage' | 'stage_quote' | 'stage_url' | 'evidence' | 'site_unread'>;

export function methodTone(method: string) {
  return READ_METHODS.has(method) ? 'emerald' : method === 'empty' || method === 'missing' ? 'zinc' : 'amber';
}

/** Who read the fact a point rests on: our code, or Gemini (whose quote code then checked). */
export function ReadBy({ by }: { by: string }) {
  return by === 'model' ? (
    <Pill tone="zinc" title="The AI (Gemini) spotted this; our code then checked the exact words are on the page">Found by AI, checked</Pill>
  ) : (
    <Pill tone="indigo" title="Found by our own rules, with no AI involved">Found by our rules</Pill>
  );
}

export function EvidencePanel({ lead, maxPages = 6 }: { lead: Evidence; maxPages?: number }) {
  const log = lead.research_log ?? [];
  // Older runs stored evidence without points: keep those; drop only entries that scored 0.
  const signals = (lead.signal_evidence ?? []).filter((e) => e.points === undefined || e.points > 0 || e.computed);
  return (
    <div className="divide-y divide-line text-[14px]">
      <div className="px-4 py-3">
        <div className="label mb-1">Summary</div>
        <p className="text-muted">{lead.evidence}</p>
      </div>

      <div className="px-4 py-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="label">Web pages read</span>
          <span className="num text-[13px] text-muted">
            {pagesRead(lead)} read · {pagesTried(lead)}/{maxPages} tried · {formatNumber(wordsRead(lead))} words kept
          </span>
        </div>
        {log.length === 0 ? (
          <p className="text-[13px] text-faint">No page log for this company.</p>
        ) : (
          <ol className="space-y-1">
            {log.map((e, i) => (
              <li key={e.url + i} className="flex items-center gap-2">
                <span className="num w-4 text-[12px] text-faint">{i + 1}</span>
                <ExternalLink href={e.url} className="num min-w-0 flex-1 truncate text-[13px] no-underline">
                  {pathOf(e.url)}
                </ExternalLink>
                <Pill tone={methodTone(e.method)}>{fetchLabels[e.method as keyof typeof fetchLabels] ?? e.method}</Pill>
                <span className="num w-14 text-right text-[12px] text-faint">{e.words ? formatNumber(e.words) + 'w' : '—'}</span>
              </li>
            ))}
          </ol>
        )}
        {lead.site_unread && <p className="mt-2 text-[13px] text-amber-800">Website could not be read: {lead.site_unread}.</p>}
      </div>

      {lead.stage_quote && (
        <div className="px-4 py-3">
          <div className="label mb-1">Funding · {stageText(lead.stage)}</div>
          <blockquote className="border-l-2 border-line-strong pl-2.5 text-muted">“{lead.stage_quote}”</blockquote>
          <ExternalLink href={lead.stage_url} className="mt-1 inline-block text-[13px]">
            Source
          </ExternalLink>
        </div>
      )}

      <div className="px-4 py-3">
        <div className="label mb-2">Why it scored what it did</div>
        {signals.length === 0 ? (
          <p className="text-[13px] text-faint">Nothing recorded.</p>
        ) : (
          <ul className="space-y-3">
            {signals.map((e, i) => (
              <li key={e.signal + i}>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-ink">{signalName(e.signal)}</span>
                  <span className="flex items-center gap-1.5">
                    {e.by && <ReadBy by={e.by} />}
                    {e.points !== undefined && <span className="num text-[13px] text-muted">+{e.points}</span>}
                  </span>
                </div>
                {(e.rule || e.reason) && <p className="mt-1 text-[13px] text-faint">{e.rule || e.reason}</p>}
                {e.quote && (e.by || !e.computed) && <blockquote className="mt-1 border-l-2 border-line-strong pl-2.5 text-[13.5px] text-muted">“{e.quote}”</blockquote>}
                {e.url && (
                  <ExternalLink href={e.url} className="num mt-0.5 inline-block text-[12px]">
                    {pathOf(e.url)}
                  </ExternalLink>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      {(lead.sources?.length ?? 0) > 0 && (
        <div className="px-4 py-3">
          <div className="label mb-1.5">Sources</div>
          <ul className="space-y-1">
            {lead.sources!.map((s, i) => (
              <li key={s.url + i} className="flex items-center gap-1.5 text-[13px]">
                <Link2 className="size-3 shrink-0 text-faint" strokeWidth={1.5} aria-hidden="true" />
                <ExternalLink href={s.url} className="truncate">
                  {s.label}
                </ExternalLink>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
