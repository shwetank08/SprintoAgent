// GSAP motion layer. It only adds movement on top of what app.js renders: it never
// changes text or data, and if GSAP fails to load or reduced motion is requested,
// the page stays exactly as rendered (with the simpler CSS fallbacks in styles.css).
(() => {
  const gsap = window.gsap;
  const root = document.documentElement;
  const content = document.getElementById('content');
  const dialog = document.getElementById('review-dialog');
  const toast = document.getElementById('toast');
  if (!gsap || !content) return;

  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const on = () => !reduced.matches;
  const sync = () => root.classList.toggle('gsap', on());   // .gsap turns the CSS keyframe fallbacks off
  sync();
  reduced.addEventListener('change', () => { sync(); if (!on()) gsap.globalTimeline.clear(); });

  gsap.defaults({ ease: 'power3.out', duration: 0.6 });
  const seenLeads = new Set();   // discovery rows already shown, so refreshes only animate new ones
  let lastView = '';

  // ------------------------------------------------------------------ page entrance
  function enter() {
    const blocks = gsap.utils.toArray(content.children);
    const cards = content.querySelectorAll('.metrics > *, .metric-grid-3 > *');
    const tl = gsap.timeline({ defaults: { clearProps: 'transform,opacity' } });
    tl.from(blocks, { y: 18, opacity: 0, stagger: 0.07 })     // transform and opacity only: no blur on glass
      .from(cards, { y: 22, opacity: 0, scale: 0.96, stagger: 0.06, ease: 'back.out(1.6)' }, 0.08);
    rows(content.querySelectorAll('tbody tr'), tl, 0.25);
    counters(tl);
    donuts(tl);
  }

  function rows(list, tl = gsap.timeline(), at = 0) {
    const items = gsap.utils.toArray(list).slice(0, 30);      // long tables: animate the visible top only
    if (!items.length) return tl;
    tl.from(items, { x: -14, opacity: 0, duration: 0.45, stagger: 0.035, clearProps: 'transform,opacity' }, at);
    items.forEach(row => {
      const bar = row.querySelector('.score-track i');
      if (bar) tl.from(bar, { scaleX: 0, duration: 0.9, ease: 'power2.out', clearProps: false }, at + 0.1);   // keeps app.js's scaleX
    });
    return tl;
  }

  // Count numbers up from 0 ("12", "87/100", "40%"); dashes and text are left alone.
  function counters(tl) {
    content.querySelectorAll('.metric-value, .donut strong').forEach(el => {
      const match = el.textContent.trim().match(/^(\d+)(\D*)$/);
      if (!match) return;
      const value = { n: 0 };
      const end = Number(match[1]);
      el.textContent = '0' + match[2];          // start from 0 now, not after the delay
      tl.to(value, { n: end, duration: 1.1, ease: 'power2.out',
                     onUpdate: () => { el.textContent = Math.round(value.n) + match[2]; } }, 0.15);
    });
  }

  function donuts(tl) {
    content.querySelectorAll('.donut').forEach(d => {
      tl.from(d, { rotate: -120, scale: 0.8, opacity: 0, duration: 1, ease: 'expo.out', clearProps: 'all' }, 0.1);
    });
  }

  // ------------------------------------------------------------------ discovery refreshes
  function newLeadRows() {
    const fresh = [];
    content.querySelectorAll('[data-lead]').forEach(button => {
      const id = button.dataset.lead;
      if (!seenLeads.has(id)) { seenLeads.add(id); fresh.push(button.closest('tr')); }
    });
    return fresh.filter(Boolean);
  }

  function running() {
    const bar = content.querySelector('.run-progress i');
    if (bar) gsap.fromTo(bar, { xPercent: -100 }, { xPercent: 260, duration: 1.4, ease: 'sine.inOut', repeat: -1 });
  }

  // app.js replaces #content on every render; .enter marks a navigation rather than a data refresh.
  new MutationObserver(() => {
    if (!on()) return;
    const view = location.hash.slice(1) || 'overview';
    const navigated = content.classList.contains('enter') || view !== lastView;
    if (view !== lastView) seenLeads.clear();
    lastView = view;
    if (navigated) {
      newLeadRows();               // rows shown on entry count as seen
      enter();
    } else if (view === 'discovery') {
      rows(newLeadRows());         // a run in progress: only rows that just arrived slide in
    }
    running();
  }).observe(content, { childList: true });

  // ------------------------------------------------------------------ dialogs and toast
  if (dialog) {
    new MutationObserver(() => {
      if (!on() || !dialog.open) return;
      const inner = dialog.querySelector('.dialog-inner');
      const tl = gsap.timeline();
      tl.fromTo(dialog, { y: 24, scale: 0.96, opacity: 0 },
                { y: 0, scale: 1, opacity: 1, duration: 0.45, ease: 'back.out(1.4)', clearProps: 'transform,opacity' });
      if (inner) {
        const parts = inner.querySelectorAll('.form-row, .detail-box, .signal, .record, .dialog-footer');
        tl.from(gsap.utils.toArray(parts).slice(0, 24),
                { y: 10, opacity: 0, duration: 0.35, stagger: 0.025, clearProps: 'transform,opacity' }, 0.12);
      }
    }).observe(dialog, { attributes: true, attributeFilter: ['open'] });
  }

  if (toast) {
    new MutationObserver(() => {
      if (!on() || toast.style.display !== 'block') return;
      gsap.fromTo(toast, { y: 30, opacity: 0, scale: 0.94 },
                  { y: 0, opacity: 1, scale: 1, duration: 0.5, ease: 'back.out(1.8)', overwrite: true,
                    clearProps: 'transform,opacity' });
    }).observe(toast, { attributes: true, attributeFilter: ['style'], characterData: true, childList: true });
  }

  // ------------------------------------------------------------------ cursor (mouse only)
  // Springy follow for the glow and ring; fx.js still owns the lighting and tilt.
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  const glow = document.querySelector('.cursor-glow');
  const ring = document.querySelector('.cursor-ring');
  if (glow && ring) {
    // Tween plain numbers and write pixel values: CSS variables have no unit GSAP can infer.
    const pos = { gx: innerWidth / 2, gy: innerHeight / 3, rx: innerWidth / 2, ry: innerHeight / 3 };
    const follow = (key, el, name, duration) => gsap.quickTo(pos, key, {
      duration, ease: 'power3.out', onUpdate: () => el.style.setProperty(name, pos[key] + 'px') });
    const glowX = follow('gx', glow, '--gx', 0.9);
    const glowY = follow('gy', glow, '--gy', 0.9);
    const ringX = follow('rx', ring, '--rx', 0.28);
    const ringY = follow('ry', ring, '--ry', 0.28);
    window.motionCursor = e => {          // fx.js hands pointer positions over when GSAP is active
      if (!on() || !fine.matches) return false;
      glowX(e.clientX); glowY(e.clientY); ringX(e.clientX); ringY(e.clientY);
      return true;
    };
  }

  // Primary buttons spring back with a little overshoot when the pointer leaves (called by fx.js).
  window.motionRelease = button => {
    if (!on()) return false;
    gsap.to(button, { '--mx': '0px', '--my': '0px', duration: 0.8, ease: 'elastic.out(1, 0.35)',
                      onComplete: () => { button.style.removeProperty('--mx'); button.style.removeProperty('--my'); } });
    return true;
  };
})();
