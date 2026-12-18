/* ==========================================================================
   SLIDE 3 — Animated Infographic Counters
   ========================================================================== */

(function () {
  const section = document.getElementById('slide-3');
  const counters = document.querySelectorAll('.s3p-stat-num');
  let hasAnimated = false;

  function animateCounters() {
    if (hasAnimated) return;
    hasAnimated = true;
    if (section) section.classList.add('is-active');

    counters.forEach((el) => {
      const target = parseInt(el.dataset.target || '0', 10);
      const suffix = el.dataset.suffix || '';
      const duration = 950;
      const start = performance.now();

      function tick(now) {
        const progress = Math.min(1, (now - start) / duration);
        const eased = 1 - Math.pow(1 - progress, 3);
        const val = Math.round(target * eased);
        el.textContent = `${val}${suffix}`;
        if (progress < 1) requestAnimationFrame(tick);
      }

      requestAnimationFrame(tick);
    });
  }

  window.addEventListener('slideChanged', (e) => {
    if (e.detail && e.detail.index === 2) {
      animateCounters();
    }
  });
})();
