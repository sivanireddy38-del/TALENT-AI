/* ==========================================================================
   SLIDE 6 — Sync Live Results onto Conclusion Screen
   ========================================================================== */

(function () {
  window.addEventListener('nexoraDashboardUpdated', (e) => {
    const stats = (e.detail && e.detail.stats) || {};
    const t = document.getElementById('s6-total-screened');
    const s = document.getElementById('s6-shortlisted');
    const a = document.getElementById('s6-avg-score');
    if (t) t.textContent = stats.total_analyzed ?? 0;
    if (s) s.textContent = stats.shortlisted ?? 0;
    if (a) a.textContent = `${stats.avg_match_score ?? 0}%`;
  });
})();
