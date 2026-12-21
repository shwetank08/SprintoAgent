// Pointer-driven effects: a glow and ring that trail the cursor, a light that
// tracks the cursor across glass surfaces, gentle tilt on metric cards, a
// magnetic pull on primary buttons, and parallax on the backdrop.
// Only active with a mouse or trackpad and when reduced motion is not requested.
(() => {
  const root = document.documentElement;
  const fine = matchMedia('(hover: hover) and (pointer: fine)');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const glow = document.querySelector('.cursor-glow');
  const ring = document.querySelector('.cursor-ring');
  const aurora = document.querySelector('.aurora');
  const content = document.getElementById('content');
  const SURFACES = '.card, .panel, .nav-item, .btn';
  const INTERACTIVE = 'a, button, select, input, textarea, summary, label[for]';

  let target = { x: innerWidth / 2, y: innerHeight / 3 };
  let glowPos = { ...target };
  let ringPos = { ...target };
  let frame = 0;
  let lit = [];
  let pending = null; // latest pointer event, handled once per animation frame
  let springy = false; // motion.js (GSAP) moves the glow and ring when it is active

  const enabled = () => fine.matches && !reduced.matches;
  const sync = () => root.classList.toggle('fx-on', enabled());
  sync();
  fine.addEventListener('change', sync);
  reduced.addEventListener('change', sync);

  function tick() {
    if (pending) { light(pending); pending = null; }
    glowPos.x += (target.x - glowPos.x) * 0.1;
    glowPos.y += (target.y - glowPos.y) * 0.1;
    ringPos.x += (target.x - ringPos.x) * 0.28;
    ringPos.y += (target.y - ringPos.y) * 0.28;
    if (!springy) {
      glow.style.setProperty('--gx', glowPos.x + 'px');
      glow.style.setProperty('--gy', glowPos.y + 'px');
      ring.style.setProperty('--rx', ringPos.x + 'px');
      ring.style.setProperty('--ry', ringPos.y + 'px');
    }
    aurora.style.setProperty('--px', ((glowPos.x / innerWidth) - 0.5) * -60);
    aurora.style.setProperty('--py', ((glowPos.y / innerHeight) - 0.5) * -60);
    const moving = Math.abs(target.x - glowPos.x) + Math.abs(target.y - glowPos.y) > 0.4;
    frame = moving ? requestAnimationFrame(tick) : 0;
  }

  function reset(el) {
    el.classList.remove('is-lit');
    // With GSAP, a primary button springs back instead of snapping (motion.js).
    const released = el.classList.contains('primary') && window.motionRelease?.(el);
    for (const name of released ? ['--tilt-x', '--tilt-y'] : ['--tilt-x', '--tilt-y', '--mx', '--my']) {
      el.style.removeProperty(name);
    }
  }

  function illuminate(el, e, r) {
    const x = e.clientX - r.left;
    const y = e.clientY - r.top;
    el.style.setProperty('--x', x + 'px');
    el.style.setProperty('--y', y + 'px');
    el.classList.add('is-lit');
    if (el.classList.contains('metric')) {
      el.style.setProperty('--tilt-x', ((y / r.height) - 0.5) * -9 + 'deg');
      el.style.setProperty('--tilt-y', ((x / r.width) - 0.5) * 9 + 'deg');
    }
    if (el.classList.contains('primary') && !el.disabled) {
      window.gsap?.killTweensOf(el);          // stop a spring-back if the pointer returns
      el.style.setProperty('--mx', (x - r.width / 2) * 0.18 + 'px');
      el.style.setProperty('--my', (y - r.height / 2) * 0.3 + 'px');
    }
  }

  function light(e) {
    const now = [];
    for (let el = e.target.closest?.(SURFACES); el; el = el.parentElement?.closest(SURFACES)) now.push(el);
    for (const el of lit) if (!now.includes(el)) reset(el);
    // Measure every element first, then write styles, so the browser lays out once.
    const boxes = now.map(el => el.getBoundingClientRect());
    now.forEach((el, i) => illuminate(el, e, boxes[i]));
    lit = now;
    ring.classList.toggle('is-hover', Boolean(e.target.closest?.(INTERACTIVE)));
  }

  document.addEventListener('pointermove', e => {
    if (!enabled() || e.pointerType !== 'mouse') return;
    root.classList.add('fx-pointer');
    target = { x: e.clientX, y: e.clientY };
    springy = Boolean(window.motionCursor?.(e));
    pending = e;
    if (!frame) frame = requestAnimationFrame(tick);
  }, { passive: true });

  document.addEventListener('pointerdown', () => ring.classList.add('is-down'));
  document.addEventListener('pointerup', () => ring.classList.remove('is-down'));
  root.addEventListener('mouseleave', () => {
    root.classList.remove('fx-pointer');
    lit.forEach(reset);
    lit = [];
  });

  // Count metric numbers up when a page is entered.
  function countUp() {
    if (reduced.matches || root.classList.contains('gsap') || !content.classList.contains('enter')) return;
    content.querySelectorAll('.metric-value, .donut strong').forEach(el => {
      const match = el.textContent.match(/^(\d+)(\D*)$/);
      if (!match || el.dataset.counted) return;
      el.dataset.counted = '1';
      const end = Number(match[1]);
      const suffix = match[2];
      const start = performance.now();
      const step = now => {
        const p = Math.min(1, (now - start) / 750);
        el.textContent = Math.round(end * (1 - Math.pow(1 - p, 3))) + suffix;
        if (p < 1) requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    });
  }
  new MutationObserver(countUp).observe(content, { childList: true });
  countUp();
  setTimeout(() => content.classList.remove('enter'), 900);
})();
