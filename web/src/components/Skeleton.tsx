import type { ReactNode } from 'react';

/** A grey placeholder bar with a soft light sweeping across it (stops for people who prefer reduced motion). */
export function Bone({ className = '' }: { className?: string }) {
  return <span className={`shimmer block ${/\brounded-/.test(className) ? '' : 'rounded-md'} ${className}`} />;
}

/** Wraps skeleton shapes: screen readers hear the label once, the shapes themselves are hidden from them. */
export function Loading({ label, children, className = '' }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div role="status" aria-busy="true" aria-live="polite" className={className}>
      <span className="sr-only">{label}</span>
      <div aria-hidden="true">{children}</div>
    </div>
  );
}

function CardBones({ lines = 3 }: { lines?: number }) {
  return (
    <div data-card className="space-y-3 rounded-xl border border-line bg-surface p-4 sm:p-5">
      <Bone className="h-4 w-2/5" />
      {Array.from({ length: lines }, (_, i) => (
        <Bone key={i} className={`h-3 ${i % 3 === 2 ? 'w-3/5' : i % 2 ? 'w-4/5' : 'w-full'}`} />
      ))}
    </div>
  );
}

/** Home: the three steps, then the cards of live results. */
export function HomeSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <div key={i} data-card className="flex items-center gap-3 rounded-xl border border-line bg-surface p-4">
            <Bone className="size-9 shrink-0 rounded-full" />
            <div className="flex-1 space-y-2">
              <Bone className="h-3.5 w-3/5" />
              <Bone className="h-3 w-4/5" />
            </div>
          </div>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <CardBones lines={5} />
        <CardBones lines={5} />
        <CardBones lines={5} />
      </div>
    </div>
  );
}

/** A table of companies: a header bar, then rows. */
export function TableSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <div className="overflow-hidden rounded-xl border border-line bg-surface">
      <div className="flex gap-4 border-b border-line bg-surface-2 px-4 py-3">
        <Bone className="h-3 w-1/4" />
        <Bone className="h-3 w-1/6" />
        <Bone className="ml-auto h-3 w-1/6" />
      </div>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} data-row className="flex items-center gap-4 border-b border-line px-4 py-3.5 last:border-0">
          <Bone className="size-8 shrink-0 rounded-full" />
          <div className="min-w-0 flex-1 space-y-2">
            <Bone className={`h-3.5 ${i % 2 ? 'w-1/3' : 'w-2/5'}`} />
            <Bone className="h-3 w-3/5" />
          </div>
          <Bone className="h-6 w-14 rounded-full" />
        </div>
      ))}
    </div>
  );
}

/** Conversations: a list on the left, the open thread on the right. */
export function ListSkeleton() {
  return (
    <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
      <div className="space-y-2">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="space-y-2 rounded-lg border border-line bg-surface p-3">
            <div className="flex items-center justify-between gap-2">
              <Bone className="h-3.5 w-1/2" />
              <Bone className="h-5 w-16 rounded-full" />
            </div>
            <Bone className="h-3 w-2/3" />
          </div>
        ))}
      </div>
      <div className="space-y-3 rounded-xl border border-line bg-surface p-4">
        <Bone className="h-4 w-1/3" />
        <Bone className="ml-0 h-20 w-4/5 rounded-lg" />
        <Bone className="ml-auto h-24 w-4/5 rounded-lg" />
        <Bone className="h-16 w-3/5 rounded-lg" />
      </div>
    </div>
  );
}

/** One company: its header and score, then the evidence cards. */
export function DetailSkeleton() {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        <Bone className="size-12 shrink-0 rounded-xl" />
        <div className="flex-1 space-y-2">
          <Bone className="h-5 w-1/3" />
          <Bone className="h-3 w-1/2" />
        </div>
        <Bone className="size-14 shrink-0 rounded-full" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <CardBones lines={6} />
        <CardBones lines={6} />
      </div>
    </div>
  );
}

/** Short text blocks, e.g. a page's cleaned text or a list of rules. */
export function LinesSkeleton({ lines = 4 }: { lines?: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: lines }, (_, i) => (
        <Bone key={i} className={`h-3 ${i === lines - 1 ? 'w-1/2' : i % 2 ? 'w-11/12' : 'w-full'}`} />
      ))}
    </div>
  );
}
