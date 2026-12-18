/* ==========================================================================
   NEXORA AI — 6-Slide Presentation Navigation Engine
   Supports: Previous/Next buttons, 01/06 indicator, progress bar,
             keyboard arrows, mobile swipe, and restart
   ========================================================================== */

(function () {
  const TOTAL_SLIDES = 6;
  let currentSlide = 0;

  const track = document.getElementById('slides-track');
  const viewport = document.getElementById('presentation-viewport');
  const counter = document.getElementById('slide-counter');
  const progressFill = document.getElementById('pres-progress-fill');
  const dots = document.querySelectorAll('.ind-dot');
  const prevBtn = document.getElementById('global-prev-btn');
  const nextBtn = document.getElementById('global-next-btn');

  function pad2(n) {
    return n < 10 ? `0${n}` : `${n}`;
  }

  function goToSlide(index) {
    const target = Math.max(0, Math.min(TOTAL_SLIDES - 1, index));
    currentSlide = target;

    if (track) {
      track.style.transform = `translate3d(-${currentSlide * 100}vw, 0, 0)`;
    }

    if (counter) {
      counter.textContent = `${pad2(currentSlide + 1)}/${pad2(TOTAL_SLIDES)}`;
    }

    if (progressFill) {
      progressFill.style.width = `${((currentSlide + 1) / TOTAL_SLIDES) * 100}%`;
    }

    dots.forEach((dot, i) => {
      dot.classList.toggle('active', i === currentSlide);
    });

    if (prevBtn) prevBtn.disabled = currentSlide === 0;
    if (nextBtn) {
      nextBtn.disabled = currentSlide === TOTAL_SLIDES - 1;
      const label = nextBtn.querySelector('span');
      if (label) {
        label.textContent = currentSlide === TOTAL_SLIDES - 1 ? 'Done' : 'Next';
      }
    }

    document.body.dataset.slide = String(currentSlide + 1);
    window.dispatchEvent(new CustomEvent('slideChanged', { detail: { index: currentSlide } }));
  }

  document.addEventListener('click', (e) => {
    const nextEl = e.target.closest('[data-action="next-slide"]');
    if (nextEl) {
      goToSlide(currentSlide + 1);
      return;
    }

    const prevEl = e.target.closest('[data-action="prev-slide"]');
    if (prevEl) {
      goToSlide(currentSlide - 1);
      return;
    }

    const restartEl = e.target.closest('[data-action="restart-presentation"]');
    if (restartEl) {
      goToSlide(0);
      return;
    }

    const dotEl = e.target.closest('[data-goto]');
    if (dotEl) {
      const idx = parseInt(dotEl.dataset.goto, 10);
      if (!Number.isNaN(idx)) goToSlide(idx);
    }
  });

  document.addEventListener('keydown', (e) => {
    const tag = e.target && e.target.tagName ? e.target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;

    if (e.key === 'ArrowRight') {
      e.preventDefault();
      goToSlide(currentSlide + 1);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      goToSlide(currentSlide - 1);
    }
  });

  let touchStartX = 0;
  let touchStartY = 0;

  if (viewport) {
    viewport.addEventListener(
      'touchstart',
      (e) => {
        if (!e.touches.length) return;
        touchStartX = e.touches[0].clientX;
        touchStartY = e.touches[0].clientY;
      },
      { passive: true }
    );

    viewport.addEventListener(
      'touchend',
      (e) => {
        if (!e.changedTouches.length) return;
        const dx = e.changedTouches[0].clientX - touchStartX;
        const dy = e.changedTouches[0].clientY - touchStartY;

        if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.2) {
          if (dx < 0) goToSlide(currentSlide + 1);
          else goToSlide(currentSlide - 1);
        }
      },
      { passive: true }
    );
  }

  window.nexoraPresentation = { goToSlide };
  goToSlide(0);
})();
