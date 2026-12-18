/* ==========================================================================
   SLIDE 2 — Editorial Entrance Animation
   ========================================================================== */

(function () {
  const pillars = document.querySelectorAll('.slide-2 .s2-pillar');
  pillars.forEach((p, idx) => {
    p.style.opacity = '0';
    p.style.transform = 'translateX(-18px)';
    p.style.transition = `opacity 0.5s ease ${idx * 0.12}s, transform 0.5s ease ${idx * 0.12}s`;
  });

  window.addEventListener('slideChanged', (e) => {
    if (e.detail && e.detail.index === 1) {
      pillars.forEach((p) => {
        p.style.opacity = '1';
        p.style.transform = 'translateX(0)';
      });
    }
  });
})();
