/* ==========================================================================
   SLIDE 5 — Live Dashboard (Bulk Upload up to 1,000 + Pie/Bar Charts + API)
   ========================================================================== */

(function () {
  const MAX_BULK_FILES = 1000;
  const UPLOAD_CHUNK_SIZE = 10;
  const PAGE_SIZE = 15;

  let dashboardState = { stats: {}, candidates: [], top_candidates: [], pagination: {}, jobs: [] };
  let selectedCandidateId = null;
  let activeFilter = 'ALL';
  let searchQuery = '';
  let currentPage = 1;
  let pieChart = null;
  let barChart = null;

  // Bulk upload & tracking state
  let selectedFiles = [];
  let activeBatchId = null;
  let pollTimer = null;
  let lastAnalyzedRefresh = 0;

  const el = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function renderChips(id, items, cls, empty) {
    const node = el(id);
    if (!node) return;
    if (!items || !items.length) {
      node.innerHTML = `<span class="s5-chip" style="opacity:0.6;border:1px dashed #334155">${esc(empty)}</span>`;
      return;
    }
    node.innerHTML = items.map((s) => `<span class="s5-chip ${cls}">${esc(s)}</span>`).join('');
  }

  // --------------------------------------------------------------------------
  // Charts
  // --------------------------------------------------------------------------

  function updatePieChart(stats) {
    const shortlisted = stats.shortlisted || 0;
    const rejected = stats.rejected || 0;
    const pending = stats.pending || 0;

    if (el('leg-shortlisted')) el('leg-shortlisted').textContent = shortlisted;
    if (el('leg-rejected')) el('leg-rejected').textContent = rejected;
    if (el('leg-pending')) el('leg-pending').textContent = pending;

    const canvas = el('screening-pie-chart');
    if (!canvas || typeof Chart === 'undefined') return;

    const vals = [shortlisted, pending, rejected];
    const hasData = shortlisted + rejected + pending > 0;
    const labels = hasData ? ['Shortlisted', 'Pending', 'Rejected'] : ['No Data'];
    const bgColors = hasData ? ['#10b981', '#f59e0b', '#f43f5e'] : ['rgba(51, 65, 85, 0.35)'];

    if (pieChart) {
      pieChart.data.labels = labels;
      pieChart.data.datasets[0].data = hasData ? vals : [1];
      pieChart.data.datasets[0].backgroundColor = bgColors;
      pieChart.options.plugins.tooltip.enabled = hasData;
      pieChart.update();
      return;
    }

    pieChart = new Chart(canvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels,
        datasets: [{
          data: hasData ? vals : [1],
          backgroundColor: bgColors,
          borderColor: '#111827',
          borderWidth: 3,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '60%',
        onClick: (_evt, elements) => {
          if (!elements || !elements.length) return;
          if ((shortlisted + rejected + pending) === 0) return;
          const idx = elements[0].index;
          const statuses = ['Shortlisted', 'Pending', 'Rejected'];
          const chosen = statuses[idx];
          if (!chosen) return;
          activeFilter = activeFilter === chosen ? 'ALL' : chosen;
          currentPage = 1;
          document.querySelectorAll('#candidate-filters .s5-fbtn').forEach((b) => {
            b.classList.toggle('active', (b.dataset.filter || 'ALL') === activeFilter);
          });
          fetchDashboard();
        },
        plugins: {
          legend: { display: false },
          tooltip: { enabled: hasData },
        },
      },
    });
  }

  function updateBarChart(candidates) {
    const canvas = el('candidate-bar-chart');
    if (!canvas || typeof Chart === 'undefined') return;

    const top = (candidates || []).slice(0, 6);
    const labels = top.map((c) => c.full_name.split(' ')[0]);
    const matchScores = top.map((c) => c.match_score);
    const skillScores = top.map((c) => c.skill_score);

    if (barChart) {
      barChart.data.labels = labels;
      barChart.data.datasets[0].data = matchScores;
      barChart.data.datasets[1].data = skillScores;
      barChart.update();
      return;
    }

    barChart = new Chart(canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: 'Match %',
            data: matchScores,
            backgroundColor: '#0ea5e9',
            borderRadius: 6,
          },
          {
            label: 'Skill %',
            data: skillScores,
            backgroundColor: '#6366f1',
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        onClick: (_evt, elements) => {
          if (!elements || !elements.length) return;
          const idx = elements[0].index;
          const topList = dashboardState.top_candidates || dashboardState.candidates || [];
          const cand = topList[idx];
          if (!cand) return;
          selectedCandidateId = cand.id;
          updateInspector(cand);
          renderCandidateList();
        },
        scales: {
          y: { beginAtZero: true, max: 100, ticks: { color: '#94a3b8' }, grid: { color: '#1e293b' } },
          x: { ticks: { color: '#cbd5e1' }, grid: { display: false } },
        },
        plugins: {
          legend: { labels: { color: '#cbd5e1', boxWidth: 10, font: { size: 11 } } },
        },
      },
    });
  }

  // --------------------------------------------------------------------------
  // Inspector & Ranked Candidates List (with Pagination)
  // --------------------------------------------------------------------------

  function updateInspector(cand) {
    const profileBtn = el('btn-view-full-profile');
    if (!cand) {
      if (el('spotlight-ring-circle')) el('spotlight-ring-circle').style.strokeDashoffset = '301.59';
      if (el('spotlight-score-val')) el('spotlight-score-val').textContent = '0%';
      if (el('score-rank-badge')) el('score-rank-badge').textContent = 'Rank —';
      if (el('analysis-filename')) el('analysis-filename').textContent = '—';
      if (el('an-name')) el('an-name').textContent = '—';
      if (el('an-email')) el('an-email').textContent = '—';
      if (el('an-phone')) el('an-phone').textContent = '—';
      if (el('an-exp-years')) el('an-exp-years').textContent = '—';
      renderChips('an-match-skills', [], 'match', 'No matches');
      renderChips('an-miss-skills', [], 'miss', 'None missing');
      const badge = el('rep-status-badge');
      if (badge) {
        badge.textContent = 'Pending';
        badge.className = 's5-status-pill status-Pending';
      }
      if (el('rep-summary')) {
        el('rep-summary').textContent = 'Select a candidate card below or upload a resume to inspect the AI screening report.';
      }
      if (el('rep-decision')) el('rep-decision').textContent = '—';
      if (profileBtn) profileBtn.style.display = 'none';
      return;
    }
    const score = Math.max(0, Math.min(100, cand.match_score || 0));
    const circ = 301.59;
    el('spotlight-ring-circle').style.strokeDashoffset = (circ - (score / 100) * circ).toFixed(2);
    el('spotlight-score-val').textContent = `${score}%`;
    el('score-rank-badge').textContent = `Rank #${cand.rank}`;
    el('analysis-filename').textContent = `${cand.original_filename} (${cand.file_type})`;
    el('an-name').textContent = cand.full_name;
    el('an-email').textContent = cand.email;
    el('an-phone').textContent = cand.phone;
    el('an-exp-years').textContent = `${cand.experience_years} yrs`;

    renderChips('an-match-skills', cand.matching_skills, 'match', 'No matches');
    renderChips('an-miss-skills', cand.missing_skills, 'miss', 'None missing');

    const badge = el('rep-status-badge');
    badge.textContent = cand.status;
    badge.className = `s5-status-pill status-${cand.status}`;
    el('rep-summary').textContent = cand.ai_summary || '';
    el('rep-decision').textContent = cand.shortlist_decision || cand.recommendation;

    if (profileBtn) {
      profileBtn.href = `/candidate/${encodeURIComponent(cand.id)}`;
      profileBtn.style.display = 'inline-block';
    }
  }

  function renderCandidateList() {
    const listEl = el('candidate-cards-grid');
    if (!listEl) return;

    const list = dashboardState.candidates || [];
    if (!list.length) {
      listEl.innerHTML = '<div style="padding:18px;text-align:center;color:#64748b">No candidates match this filter.</div>';
    } else {
      listEl.innerHTML = list
        .map((c) => {
          const matched = (c.matching_skills || []).slice(0, 4);
          const missing = (c.missing_skills || []).slice(0, 3);
          return `
          <div class="s5-cand-item ${c.id === selectedCandidateId ? 'selected' : ''}" data-cand-id="${esc(c.id)}">
            <div class="s5-cand-row">
              <div>
                <h3>#${c.rank} ${esc(c.full_name)}</h3>
                <small>${esc(c.email)} &bull; ${esc(c.applied_job_role)} &bull; ${c.experience_years} yrs</small>
              </div>
              <span class="s5-score-badge">${c.match_score}%</span>
            </div>
            <div class="s5-chips">
              ${matched.map((s) => `<span class="s5-chip match">&#10003; ${esc(s)}</span>`).join('')}
              ${missing.map((s) => `<span class="s5-chip miss">&times; ${esc(s)}</span>`).join('')}
            </div>
            <div class="s5-cand-foot">
              <span class="s5-status-pill status-${esc(c.status)}">${esc(c.status)}</span>
              <div class="s5-act-group">
                <button type="button" class="s5-act ok" data-status="Shortlisted" data-id="${esc(c.id)}">Shortlist</button>
                <button type="button" class="s5-act no" data-status="Rejected" data-id="${esc(c.id)}">Reject</button>
                <button type="button" class="s5-act no" data-delete-id="${esc(c.id)}" title="Delete">&times;</button>
              </div>
            </div>
          </div>`;
        })
        .join('');
    }

    const pg = dashboardState.pagination || {};
    const pgWrap = el('candidate-pagination');
    if (pgWrap) {
      if ((pg.total_pages || 1) > 1) {
        pgWrap.hidden = false;
        el('page-info').textContent = `Page ${pg.page} of ${pg.total_pages} (${pg.total_items} total)`;
        el('btn-page-prev').disabled = pg.page <= 1;
        el('btn-page-next').disabled = pg.page >= pg.total_pages;
      } else {
        pgWrap.hidden = true;
      }
    }
  }

  function renderPresets(jobs) {
    const wrap = el('job-presets');
    if (!wrap || !jobs) return;
    wrap.innerHTML = jobs
      .map((j) => `<button type="button" class="s5-preset-btn" data-role="${esc(j.title)}" data-skills="${esc((j.required_skills || []).join(', '))}" data-exp="${j.experience_required}">${esc(j.title)}</button>`)
      .join('');
  }

  function applyPayload(payload, preferId = null) {
    dashboardState = payload;
    const s = payload.stats || {};
    if (el('stat-uploaded')) el('stat-uploaded').textContent = s.total_uploaded ?? 0;
    if (el('stat-analyzed')) el('stat-analyzed').textContent = s.total_analyzed ?? 0;
    if (el('stat-shortlisted')) el('stat-shortlisted').textContent = s.shortlisted ?? 0;
    if (el('stat-rejected')) el('stat-rejected').textContent = s.rejected ?? 0;
    if (el('stat-pending')) el('stat-pending').textContent = s.pending ?? 0;
    if (el('stat-avg-score')) el('stat-avg-score').textContent = `${s.avg_match_score ?? 0}%`;

    updatePieChart(s);
    updateBarChart(payload.top_candidates || payload.candidates);
    renderPresets(payload.jobs);

    const list = payload.candidates || [];
    if (preferId && list.some((c) => c.id === preferId)) {
      selectedCandidateId = preferId;
    } else if (!selectedCandidateId || !list.some((c) => c.id === selectedCandidateId)) {
      selectedCandidateId = list.length ? list[0].id : null;
    }

    const active = list.find((c) => c.id === selectedCandidateId) || null;
    updateInspector(active);
    renderCandidateList();

    window.dispatchEvent(new CustomEvent('nexoraDashboardUpdated', { detail: payload }));
  }

  async function fetchDashboard(preferId = null) {
    try {
      const params = new URLSearchParams({
        page: String(currentPage),
        per_page: String(PAGE_SIZE),
        status: activeFilter,
        q: searchQuery,
      });
      const res = await fetch(`/api/dashboard?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        if (data.pagination && data.pagination.page) {
          currentPage = data.pagination.page;
        }
        applyPayload(data, preferId);
      }
    } catch (err) {
      console.error('Dashboard fetch error:', err);
    }
  }

  // --------------------------------------------------------------------------
  // Bulk File Selection, Validation, Deduplication & Queue Rendering
  // --------------------------------------------------------------------------

  function setFeedback(msg, type) {
    const fb = el('upload-feedback');
    if (!fb) return;
    fb.className = `s5-feedback ${type || ''}`;
    fb.textContent = msg || '';
  }

  function renderSelectedFiles() {
    const bar = el('selected-files-bar');
    const countBadge = el('selected-count-badge');
    const listWrap = el('selected-files-list');
    const titleEl = el('dropzone-filename');

    if (!selectedFiles.length) {
      if (bar) bar.hidden = true;
      if (listWrap) {
        listWrap.hidden = true;
        listWrap.innerHTML = '';
      }
      if (titleEl) titleEl.textContent = 'Drop up to 1,000 PDF / DOCX resumes here or click to browse';
      return;
    }

    if (bar) bar.hidden = false;
    if (countBadge) countBadge.textContent = `${selectedFiles.length} / ${MAX_BULK_FILES.toLocaleString()} selected`;
    if (titleEl) titleEl.textContent = `${selectedFiles.length} resume(s) ready — drop or click to add more`;

    if (listWrap) {
      listWrap.hidden = false;
      listWrap.innerHTML = '';
      const frag = document.createDocumentFragment();
      selectedFiles.forEach((f, idx) => {
        const row = document.createElement('div');
        row.className = 's5-fq-item';
        const ext = f.name.includes('.') ? f.name.split('.').pop().toUpperCase() : 'FILE';
        row.innerHTML = `
          <span class="s5-fq-name" title="${esc(f.name)}">${esc(f.name)}</span>
          <span class="s5-fq-meta">${esc(ext)} &bull; ${formatSize(f.size)}</span>
          <button type="button" class="s5-fq-rm" data-remove-idx="${idx}" title="Remove file">&times;</button>
        `;
        frag.appendChild(row);
      });
      listWrap.appendChild(frag);
    }
  }

  function addFilesToSelection(fileList) {
    const incoming = Array.from(fileList || []);
    if (!incoming.length) return;

    const existingKeys = new Set(selectedFiles.map((f) => `${f.name.toLowerCase()}::${f.size}`));
    let added = 0;
    let duplicates = 0;
    let unsupported = 0;
    let limitHit = false;
    const unsupportedNames = [];

    for (const file of incoming) {
      const ext = file.name.includes('.') ? file.name.split('.').pop().toLowerCase() : '';
      if (ext !== 'pdf' && ext !== 'docx') {
        unsupported += 1;
        if (unsupportedNames.length < 3) unsupportedNames.push(file.name);
        continue;
      }

      const key = `${file.name.toLowerCase()}::${file.size}`;
      if (existingKeys.has(key)) {
        duplicates += 1;
        continue;
      }

      if (selectedFiles.length >= MAX_BULK_FILES) {
        limitHit = true;
        break;
      }

      existingKeys.add(key);
      selectedFiles.push(file);
      added += 1;
    }

    renderSelectedFiles();

    const warnings = [];
    if (unsupported > 0) {
      warnings.push(`${unsupported} unsupported file(s) skipped (only PDF/DOCX allowed: ${unsupportedNames.join(', ')}${unsupported > 3 ? '...' : ''})`);
    }
    if (duplicates > 0) {
      warnings.push(`${duplicates} duplicate file(s) prevented`);
    }
    if (limitHit) {
      warnings.push(`maximum ${MAX_BULK_FILES.toLocaleString()} resumes per batch reached`);
    }

    if (warnings.length) {
      setFeedback(warnings.join(' | '), unsupported > 0 || limitHit ? 'err' : 'ok');
    } else if (added > 0) {
      setFeedback(`Added ${added} resume(s) to queue (${selectedFiles.length} total).`, 'ok');
    }
  }

  el('selected-files-list')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-remove-idx]');
    if (!btn) return;
    const idx = Number(btn.dataset.removeIdx);
    if (!Number.isNaN(idx) && idx >= 0 && idx < selectedFiles.length) {
      selectedFiles.splice(idx, 1);
      renderSelectedFiles();
    }
  });

  el('btn-clear-files')?.addEventListener('click', () => {
    selectedFiles = [];
    if (el('resume-file')) el('resume-file').value = '';
    renderSelectedFiles();
    setFeedback('Selected resume queue cleared.', 'ok');
  });

  function resetBulkProgressUI() {
    const panel = el('bulk-progress-panel');
    if (panel) panel.hidden = true;
    if (el('bulk-progress-pct')) el('bulk-progress-pct').textContent = '0%';
    if (el('bulk-progress-fill')) el('bulk-progress-fill').style.width = '0%';
    if (el('bp-total')) el('bp-total').textContent = '0';
    if (el('bp-uploaded')) el('bp-uploaded').textContent = '0';
    if (el('bp-processing')) el('bp-processing').textContent = '0';
    if (el('bp-analyzed')) el('bp-analyzed').textContent = '0';
    if (el('bp-failed')) el('bp-failed').textContent = '0';
    if (el('bp-remaining')) el('bp-remaining').textContent = '0';
    const badge = el('bulk-batch-status');
    if (badge) {
      badge.textContent = 'Initializing';
      badge.className = 's5-status-pill status-Pending';
    }
    if (el('bulk-errors-wrap')) el('bulk-errors-wrap').hidden = true;
    if (el('bulk-errors-list')) el('bulk-errors-list').innerHTML = '';
    const analyzeBtn = el('btn-analyze-resume');
    if (analyzeBtn) {
      analyzeBtn.classList.remove('loading');
      analyzeBtn.disabled = false;
    }
  }

  function destroyAndRecreateCharts() {
    if (pieChart) {
      pieChart.destroy();
      pieChart = null;
    }
    if (barChart) {
      barChart.destroy();
      barChart = null;
    }
  }

  async function handleAllClear() {
    const clearBtn = el('btn-all-clear');
    if (clearBtn) clearBtn.disabled = true;

    try {
      stopPolling();
      activeBatchId = null;
      lastAnalyzedRefresh = 0;

      // Clear selected files & reset file input so the same files can be re-uploaded
      selectedFiles = [];
      const fileInput = el('resume-file');
      if (fileInput) fileInput.value = '';
      renderSelectedFiles();
      resetBulkProgressUI();

      // Clear backend database & uploaded resume files
      const res = await fetch('/api/clear-all', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setFeedback(data.error || 'Failed to clear screening data on server.', 'err');
        return;
      }

      // Reset filters, search, pagination, and selection
      selectedCandidateId = null;
      activeFilter = 'ALL';
      searchQuery = '';
      currentPage = 1;
      if (el('candidate-search')) el('candidate-search').value = '';
      document.querySelectorAll('#candidate-filters .s5-fbtn').forEach((b) => {
        b.classList.toggle('active', (b.dataset.filter || 'ALL') === 'ALL');
      });

      // Destroy and recreate Chart.js instances cleanly
      destroyAndRecreateCharts();

      const emptyPayload = data.dashboard || {
        stats: {
          total_uploaded: 0,
          total_analyzed: 0,
          shortlisted: 0,
          rejected: 0,
          pending: 0,
          avg_match_score: 0,
        },
        candidates: [],
        top_candidates: [],
        pagination: { page: 1, per_page: PAGE_SIZE, total_items: 0, total_pages: 1 },
        jobs: dashboardState.jobs || [],
      };

      applyPayload(emptyPayload);
      setFeedback('All selected resumes, charts, and screening data cleared.', 'ok');
    } catch (err) {
      console.error('All Clear error:', err);
      setFeedback('Network error while clearing screening data.', 'err');
    } finally {
      if (clearBtn) clearBtn.disabled = false;
    }
  }

  el('btn-all-clear')?.addEventListener('click', handleAllClear);

  // Dropzone events
  const dz = el('resume-dropzone');
  const fi = el('resume-file');
  if (dz && fi) {
    dz.addEventListener('click', () => fi.click());
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault();
      dz.classList.remove('dragover');
      if (e.dataTransfer && e.dataTransfer.files.length) {
        addFilesToSelection(e.dataTransfer.files);
      }
    });
    fi.addEventListener('change', () => {
      if (fi.files.length) {
        addFilesToSelection(fi.files);
        fi.value = '';
      }
    });
  }

  el('job-presets')?.addEventListener('click', (e) => {
    const b = e.target.closest('.s5-preset-btn');
    if (!b) return;
    el('job-role-input').value = b.dataset.role || '';
    el('required-skills-input').value = b.dataset.skills || '';
    el('exp-req-input').value = b.dataset.exp || '1';
  });

  // --------------------------------------------------------------------------
  // Bulk Progress Polling & Retry
  // --------------------------------------------------------------------------

  function updateBulkProgressUI(statusData) {
    const panel = el('bulk-progress-panel');
    if (!panel || !statusData) return;
    panel.hidden = false;

    const pct = Number(statusData.percent_complete || 0);
    el('bulk-progress-pct').textContent = `${pct}%`;
    el('bulk-progress-fill').style.width = `${pct}%`;

    el('bp-total').textContent = statusData.total_selected ?? 0;
    el('bp-uploaded').textContent = statusData.uploaded_successfully ?? 0;
    el('bp-processing').textContent = statusData.currently_processing ?? 0;
    el('bp-analyzed').textContent = statusData.analyzed_successfully ?? 0;
    el('bp-failed').textContent = statusData.failed ?? 0;
    el('bp-remaining').textContent = statusData.remaining ?? 0;

    const badge = el('bulk-batch-status');
    const st = statusData.batch_status || 'processing';
    if (st === 'completed') {
      badge.textContent = 'Completed';
      badge.className = 's5-status-pill status-Shortlisted';
    } else if (st === 'completed_with_errors') {
      badge.textContent = 'Completed with Errors';
      badge.className = 's5-status-pill status-Rejected';
    } else if (st === 'uploading') {
      badge.textContent = 'Uploading & Processing';
      badge.className = 's5-status-pill status-Pending';
    } else {
      badge.textContent = 'Processing';
      badge.className = 's5-status-pill status-Pending';
    }

    const errorsWrap = el('bulk-errors-wrap');
    const errorsList = el('bulk-errors-list');
    const failedItems = statusData.failed_items || [];
    if (failedItems.length > 0) {
      errorsWrap.hidden = false;
      const retryableCount = failedItems.filter((it) => it.retryable).length;
      el('btn-retry-all').style.display = retryableCount > 0 ? 'inline-block' : 'none';
      errorsList.innerHTML = failedItems
        .map((it) => `
          <div class="s5-bp-err-row">
            <div class="s5-bp-err-info">
              <strong>${esc(it.original_filename)}</strong>
              <span>${esc(it.error_message || 'Processing failed')}</span>
            </div>
            ${it.retryable ? `<button type="button" class="s5-retry-btn" data-retry-item="${esc(it.id)}">Retry</button>` : ''}
          </div>
        `)
        .join('');
    } else {
      errorsWrap.hidden = true;
      errorsList.innerHTML = '';
    }
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function pollBatchStatus() {
    if (!activeBatchId) return;
    try {
      const res = await fetch(`/api/bulk/${encodeURIComponent(activeBatchId)}/status`);
      if (!res.ok) return;
      const data = await res.json();
      updateBulkProgressUI(data);

      const now = Date.now();
      const analyzed = data.analyzed_successfully || 0;
      const isDone = data.upload_finished && (data.batch_status === 'completed' || data.batch_status === 'completed_with_errors');

      if (isDone) {
        stopPolling();
        await fetchDashboard();
        const btn = el('btn-analyze-resume');
        if (btn) {
          btn.classList.remove('loading');
          btn.disabled = false;
        }
        if (data.failed > 0) {
          setFeedback(`Batch finished: ${data.analyzed_successfully} analyzed, ${data.failed} failed.`, 'err');
        } else {
          setFeedback(`Batch complete: ${data.analyzed_successfully} resume(s) analyzed and ranked!`, 'ok');
        }
      } else if (analyzed > 0 && now - lastAnalyzedRefresh > 1500) {
        lastAnalyzedRefresh = now;
        fetchDashboard();
      }
    } catch (err) {
      console.error('Batch poll error:', err);
    }
  }

  function startPolling() {
    stopPolling();
    pollTimer = setInterval(pollBatchStatus, 700);
  }

  async function retryFailed(itemId = null) {
    if (!activeBatchId) return;
    try {
      const res = await fetch(`/api/bulk/${encodeURIComponent(activeBatchId)}/retry`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(itemId ? { item_id: itemId } : {}),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.retried_count > 0) {
          setFeedback(`Retrying ${data.retried_count} failed resume(s)...`, 'ok');
          startPolling();
          pollBatchStatus();
        }
      }
    } catch (err) {
      console.error('Retry error:', err);
    }
  }

  el('btn-retry-all')?.addEventListener('click', () => retryFailed(null));
  el('bulk-errors-list')?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-retry-item]');
    if (btn) retryFailed(btn.dataset.retryItem);
  });

  // --------------------------------------------------------------------------
  // Form Submit: Chunked Bulk Upload
  // --------------------------------------------------------------------------

  el('analyze-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = el('btn-analyze-resume');

    if (!selectedFiles.length) {
      setFeedback('Please select at least 1 PDF or DOCX resume first.', 'err');
      return;
    }
    if (selectedFiles.length > MAX_BULK_FILES) {
      setFeedback(`Maximum ${MAX_BULK_FILES.toLocaleString()} resumes allowed per batch.`, 'err');
      return;
    }

    const reqSkills = (el('required-skills-input')?.value || '').trim();
    if (!reqSkills) {
      setFeedback('Please enter at least one required skill.', 'err');
      return;
    }

    btn.classList.add('loading');
    btn.disabled = true;
    setFeedback(`Starting bulk screening for ${selectedFiles.length} resume(s)...`, 'ok');

    try {
      const startRes = await fetch('/api/bulk/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_role: el('job-role-input')?.value || 'Target Position',
          required_skills: reqSkills,
          experience_required: el('exp-req-input')?.value || 1,
          total_selected: selectedFiles.length,
        }),
      });
      const startData = await startRes.json();
      if (!startRes.ok) {
        setFeedback(startData.error || 'Could not start bulk batch.', 'err');
        btn.classList.remove('loading');
        btn.disabled = false;
        return;
      }

      activeBatchId = startData.batch_id;
      lastAnalyzedRefresh = 0;
      updateBulkProgressUI({
        batch_id: activeBatchId,
        batch_status: 'uploading',
        total_selected: selectedFiles.length,
        uploaded_successfully: 0,
        currently_processing: 0,
        analyzed_successfully: 0,
        failed: 0,
        remaining: selectedFiles.length,
        percent_complete: 0,
        failed_items: [],
      });
      startPolling();

      // Upload files in small chunks so browser/server memory stays low
      const filesToUpload = [...selectedFiles];
      selectedFiles = [];
      renderSelectedFiles();

      for (let i = 0; i < filesToUpload.length; i += UPLOAD_CHUNK_SIZE) {
        const chunk = filesToUpload.slice(i, i + UPLOAD_CHUNK_SIZE);
        const fd = new FormData();
        chunk.forEach((f) => fd.append('files', f, f.name));
        const upRes = await fetch(`/api/bulk/${encodeURIComponent(activeBatchId)}/upload`, {
          method: 'POST',
          body: fd,
        });
        if (!upRes.ok) {
          const errData = await upRes.json().catch(() => ({}));
          setFeedback(errData.error || 'Chunk upload error.', 'err');
        }
      }

      await fetch(`/api/bulk/${encodeURIComponent(activeBatchId)}/finalize`, { method: 'POST' });
      pollBatchStatus();
    } catch (err) {
      console.error('Bulk upload error:', err);
      setFeedback('Network error during bulk upload.', 'err');
      btn.classList.remove('loading');
      btn.disabled = false;
    }
  });

  // --------------------------------------------------------------------------
  // Sample Resumes, Candidate Actions, Filters, Search & Pagination
  // --------------------------------------------------------------------------

  el('btn-load-samples')?.addEventListener('click', async () => {
    const res = await fetch('/api/load-samples', { method: 'POST' });
    if (res.ok) {
      await fetchDashboard();
    }
  });

  el('candidate-cards-grid')?.addEventListener('click', async (e) => {
    const st = e.target.closest('[data-status]');
    if (st) {
      e.stopPropagation();
      const res = await fetch(`/api/candidate/${st.dataset.id}/status`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: st.dataset.status }),
      });
      if (res.ok) await fetchDashboard(st.dataset.id);
      return;
    }
    const del = e.target.closest('[data-delete-id]');
    if (del) {
      e.stopPropagation();
      const res = await fetch(`/api/candidate/${del.dataset.deleteId}`, { method: 'DELETE' });
      if (res.ok) await fetchDashboard();
      return;
    }
    const item = e.target.closest('.s5-cand-item');
    if (item) {
      selectedCandidateId = item.dataset.candId;
      updateInspector((dashboardState.candidates || []).find((c) => c.id === selectedCandidateId));
      renderCandidateList();
    }
  });

  el('candidate-filters')?.addEventListener('click', (e) => {
    const b = e.target.closest('.s5-fbtn');
    if (!b) return;
    activeFilter = b.dataset.filter || 'ALL';
    currentPage = 1;
    document.querySelectorAll('#candidate-filters .s5-fbtn').forEach((x) => x.classList.remove('active'));
    b.classList.add('active');
    fetchDashboard();
  });

  let searchTimer = null;
  el('candidate-search')?.addEventListener('input', (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      searchQuery = (e.target.value || '').trim();
      currentPage = 1;
      fetchDashboard();
    }, 250);
  });

  el('btn-page-prev')?.addEventListener('click', () => {
    if (currentPage > 1) {
      currentPage -= 1;
      fetchDashboard();
    }
  });

  el('btn-page-next')?.addEventListener('click', () => {
    const totalPages = dashboardState.pagination?.total_pages || 1;
    if (currentPage < totalPages) {
      currentPage += 1;
      fetchDashboard();
    }
  });

  window.addEventListener('slideChanged', (e) => {
    if (e.detail && e.detail.index === 4) {
      if (pieChart) pieChart.resize();
      if (barChart) barChart.resize();
    }
  });

  fetchDashboard();
})();
