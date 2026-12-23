import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { HomeSkeleton, ListSkeleton, Loading, TableSkeleton } from './Skeleton';

describe('loading skeletons', () => {
  it('announce loading to screen readers and hide the placeholder shapes', () => {
    const html = renderToStaticMarkup(createElement(Loading, { label: 'Loading conversations', children: createElement(ListSkeleton) }));
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-busy="true"');
    expect(html).toContain('<span class="sr-only">Loading conversations</span>');
    expect(html).toMatch(/aria-hidden="true"[^>]*>.*shimmer/);
  });

  it('shape each page like the content that is coming', () => {
    expect(renderToStaticMarkup(createElement(TableSkeleton, { rows: 4 })).match(/data-row/g)).toHaveLength(4);
    expect(renderToStaticMarkup(createElement(HomeSkeleton)).match(/data-card/g)?.length).toBeGreaterThanOrEqual(3);
  });
});
