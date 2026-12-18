/* ==========================================================================
   SLIDE 3 — AI Resume Screening Dashboard Logic (Live Flask + SQLite + Chart.js)
   ========================================================================== */

(function () {
  let dashboardState = { stats: {}, candidates: [], jobs: [] };
  let selectedCandidateId = null;
  let activeFilter = 'ALL';
  let pieChart = null;

  const el = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function renderChips(containerId, items, chipClass, emptyText) {
    const container = el(containerId);
    if (!container) return;
    if (!items || !items.length) {
      container.innerHTML = `<span class="skill-chip" style="opacity:0.6;border:1px dashed rgba(148,163,184,0.3)">${escapeHtml(emptyText || 'None')}</span>`;
      return;
    }
    container.innerHTML = items
      .map((s) => `<span class="skill-chip ${chipClass}">${escapeHtml(s)}</span>`)
      .join('');
  }

  function renderList(containerId, items, emptyText) {
    const container = el(containerId);
    if (!container) return;
    if (!items || !items.length) {
      container.innerHTML = `<li style="opacity:0.65">${escapeHtml(emptyText || 'Not detected')}</li>`;
      return;
    }
    container.innerHTML = items.map((item) => `<li>${escapeHtml(item)}</li>`).join('');
  }

  function updatePieChart(stats) {
    const shortlisted = stats.shortlisted || 0;
    const rejected = stats.rejected || 0;
    const pending = stats.pending || 0;

    el('leg-shortlisted').textContent = shortlisted;
    el('leg-rejected').textContent = rejected;
    el('leg-pending').textContent = pending;

    const canvas = el('screening-pie-chart');
    if (!canvas || typeof Chart === 'undefined') return;

    const dataValues = [shortlisted, rejected, pending];
    const hasAny = shortlisted + rejected + pending > 0;

    if (pieChart) {
      pieChart.data.datasets[0].data = hasAny ? dataValues : [0, 0, 1];
      pieChart.update();
      return;
    }

    pieChart = new Chart(canvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels: ['Shortlisted Candidates', 'Rejected Candidates', 'Pending Candidates'],
        datasets: [
          {
            data: hasAny ? dataValues : [0, 0, 1],
            backgroundColor: ['#10b981', '#f43f5e', '#f59e0b'],
            borderColor: '#09102b',
            borderWidth: 3,
            hoverOffset: 8,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '62%',
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: 'rgba(10, 16, 43, 0.94)',
            titleColor: '#f8fafc',
            bodyColor: '#cbd5e1',
            borderColor: 'rgba(56, 189, 248, 0.4)',
            borderWidth: 1,
          },
        },
      },
    });
  }

  function updateSpotlightAndReport(cand) {
    if (!cand) {
      el('spotlight-score-val').textContent = '0%';
      el('spotlight-ring-circle').style.strokeDashoffset = 351.86;
      el('spotlight-name').textContent = 'No Candidate Selected';
      el('spotlight-role').textContent = 'Upload a resume to begin';
      el('score-rank-badge').textContent = 'Rank —';
      return;
    }

    const score = Math.max(0, Math.min(100, cand.match_score || 0));
    const circumference = 351.86;
    const offset = circumference - (score / 100) * circumference;

    el('spotlight-ring-circle').style.strokeDashoffset = offset.toFixed(2);
    el('spotlight-score-val').textContent = `${score}%`;
    el('spotlight-name').textContent = cand.full_name;
    el('spotlight-role').textContent = cand.applied_job_role;
    el('score-rank-badge').textContent = `Rank #${cand.rank}`;

    el('spotlight-skill-score').textContent = `${cand.skill_score}%`;
    el('bar-skill').style.width = `${cand.skill_score}%`;
    el('spotlight-tfidf-score').textContent = `${cand.tfidf_score}%`;
    el('bar-tfidf').style.width = `${cand.tfidf_score}%`;
    el('spotlight-exp-score').textContent = `${cand.experience_score}%`;
    el('bar-exp').style.width = `${cand.experience_score}%`;

    // 2. Resume Screening Analysis
    el('analysis-filename').textContent = `${cand.original_filename} (${cand.file_type})`;
    el('an-name').textContent = cand.full_name;
    el('an-email').textContent = cand.email;
    el('an-phone').textContent = cand.phone;
    el('an-exp-years').textContent = `${cand.experience_years} yrs`;

    renderList('an-education', cand.education, 'No education entries detected');
    renderList('an-work', cand.work_experience, 'No work experience entries detected');
    renderChips('an-tech-skills', cand.technical_skills, 'chip-tech', 'No technical skills detected');
    renderChips('an-req-skills', cand.required_skills, 'chip-req', 'None specified');
    renderChips('an-match-skills', cand.matching_skills, 'chip-match', 'No matching skills');
    renderChips('an-miss-skills', cand.missing_skills, 'chip-miss', 'Zero missing skills');

    // 6. AI Screening Report
    const badge = el('rep-status-badge');
    badge.textContent = cand.status;
    badge.className = `panel-badge status-${cand.status}`;

    el('rep-summary').textContent = cand.ai_summary || 'AI analysis completed.';
    el('rep-skill-results').textContent = `Matched ${cand.matching_skills.length} of ${cand.required_skills.length} required skills (${cand.skill_score}% skill alignment, ${cand.tfidf_score}% semantic TF-IDF similarity).`;
    el('rep-ranking').textContent = `#${cand.rank} of ${dashboardState.candidates.length} Candidates (${cand.match_score}%)`;
    el('rep-recommendation').textContent = cand.recommendation;
    el('rep-decision').textContent = cand.shortlist_decision;
  }

  function renderCandidateCards() {
    const grid = el('candidate-cards-grid');
    if (!grid) return;

    const list = dashboardState.candidates.filter((c) => activeFilter === 'ALL' || c.status === activeFilter);
    if (!list.length) {
      grid.innerHTML = `<div style="grid-column:1/-1;text-align:center;padding:28px;color:var(--text-muted)">No candidates found for this filter. Upload a PDF/DOCX resume or click "Load Sample Resumes".</div>`;
      return;
    }

    const r = 22;
    const circ = 2 * Math.PI * r;

    grid.innerHTML = list
      .map((c) => {
        const dashOffset = (circ - (Math.min(100, c.match_score) / 100) * circ).toFixed(2);
        const isSelected = c.id === selectedCandidateId ? 'selected' : '';
        const topSkills = (c.technical_skills || []).slice(0, 4);

        return `
          <article class="cand-card ${isSelected}" data-cand-id="${escapeHtml(c.id)}">
            <div class="cand-card-top">
              <div class="cand-profile">
                <h3>#${c.rank} ${escapeHtml(c.full_name)}</h3>
                <p>${escapeHtml(c.applied_job_role)}</p>
              </div>
              <div class="cand-ring-sm">
                <svg viewBox="0 0 56 56">
                  <circle class="sm-bg" cx="28" cy="28" r="${r}" />
                  <circle class="sm-fill" cx="28" cy="28" r="${r}" stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${dashOffset}" />
                </svg>
                <span>${Math.round(c.match_score)}%</span>
              </div>
            </div>

            <div class="cand-meta-row">
              <span>Exp: <strong>${c.experience_years} yrs</strong></span>
              <span class="status-pill status-${escapeHtml(c.status)}">${escapeHtml(c.status)}</span>
            </div>

            <div class="chip-wrap">
              ${topSkills.map((s) => `<span class="skill-chip chip-tech">${escapeHtml(s)}</span>`).join('')}
            </div>

            <div class="cand-actions">
              <button type="button" class="act-btn shortlist" data-status="Shortlisted" data-id="${escapeHtml(c.id)}">Shortlist</button>
              <button type="button" class="act-btn reject" data-status="Rejected" data-id="${escapeHtml(c.id)}">Reject</button>
              <button type="button" class="act-btn del" data-delete-id="${escapeHtml(c.id)}" title="Delete candidate">&times;</button>
            </div>
          </article>
        `;
      })
      .join('');
  }

  function renderJobPresets(jobs) {
    const wrap = el('job-presets');
    if (!wrap || !jobs || !jobs.length) return;
    wrap.innerHTML = jobs
      .map(
        (j) =>
          `<button type="button" class="preset-btn" data-role="${escapeHtml(j.title)}" data-skills="${escapeHtml((j.required_skills || []).join(', '))}" data-exp="${j.experience_required}">${escapeHtml(j.title)}</button>`
      )
      .join('');
  }

  function applyDashboardPayload(payload, preferredCandidateId = null) {
    dashboardState = payload;
    const s = payload.stats || {};
    el('stat-uploaded').textContent = s.total_uploaded ?? 0;
    el('stat-analyzed').textContent = s.total_analyzed ?? 0;
    el('stat-shortlisted').textContent = s.shortlisted ?? 0;
    el('stat-rejected').textContent = s.rejected ?? 0;

    updatePieChart(s);
    renderJobPresets(payload.jobs);

    if (preferredCandidateId && payload.candidates.some((c) => c.id === preferredCandidateId)) {
      selectedCandidateId = preferredCandidateId;
    } else if (!selectedCandidateId || !payload.candidates.some((c) => c.id === selectedCandidateId)) {
      selectedCandidateId = payload.candidates.length ? payload.candidates[0].id : null;
    }

    const activeCand = payload.candidates.find((c) => c.id === selectedCandidateId) || null;
    updateSpotlightAndReport(activeCand);
    renderCandidateCards();
  }

  async function fetchDashboard() {
    try {
      const res = await fetch('/api/dashboard');
      if (!res.ok) return;
      const data = await res.json();
      applyDashboardPayload(data);
    } catch (err) {
      console.error('Failed to load dashboard:', err);
    }
  }

  // Dropzone & File Input
  const dropzone = el('resume-dropzone');
  const fileInput = el('resume-file');
  const fileLabel = el('dropzone-filename');

  if (dropzone && fileInput) {
    dropzone.addEventListener('click', () => fileInput.click());
    dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropzone.classList.add('dragover');
    });
    dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragover'));
    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.classList.remove('dragover');
      if (e.dataTransfer.files.length) {
        fileInput.files = e.dataTransfer.files;
        fileLabel.textContent = e.dataTransfer.files[0].name;
      }
    });
    fileInput.addEventListener('change', () => {
      if (fileInput.files.length) {
        fileLabel.textContent = fileInput.files[0].name;
      }
    });
  }

  // Job Preset Buttons
  el('job-presets')?.addEventListener('click', (e) => {
    const btn = e.target.closest('.preset-btn');
    if (!btn) return;
    el('job-role-input').value = btn.dataset.role || '';
    el('required-skills-input').value = btn.dataset.skills || '';
    el('exp-req-input').value = btn.dataset.exp || '1';
  });

  // Analyze Resume Form Submit
  el('analyze-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const feedback = el('upload-feedback');
    const submitBtn = el('btn-analyze-resume');

    if (!fileInput.files.length) {
      feedback.className = 'upload-feedback err';
      feedback.textContent = 'Please select a PDF or DOCX resume file first.';
      return;
    }

    const formData = new FormData(e.target);
    formData.set('resume', fileInput.files[0]);

    submitBtn.classList.add('loading');
    submitBtn.disabled = true;
    feedback.className = 'upload-feedback';
    feedback.textContent = 'Running AI extraction & TF-IDF matching...';

    try {
      const res = await fetch('/api/analyze', { method: 'POST', body: formData });
      const data = await res.json();
      if (!res.ok) {
        feedback.className = 'upload-feedback err';
        feedback.textContent = data.error || 'Resume analysis failed.';
      } else {
        feedback.className = 'upload-feedback ok';
        feedback.textContent = `Analyzed ${data.candidate.full_name} (${data.candidate.match_score}% match)!`;
        applyDashboardPayload(data.dashboard, data.candidate.id);
        fileInput.value = '';
        fileLabel.textContent = 'Click or drag & drop resume (PDF, DOCX)';
      }
    } catch (err) {
      feedback.className = 'upload-feedback err';
      feedback.textContent = 'Network error while analyzing resume.';
    } finally {
      submitBtn.classList.remove('loading');
      submitBtn.disabled = false;
    }
  });

  // Load Sample Resumes
  el('btn-load-samples')?.addEventListener('click', async () => {
    const btn = el('btn-load-samples');
    btn.disabled = true;
    try {
      const res = await fetch('/api/load-samples', { method: 'POST' });
      const data = await res.json();
      if (res.ok && data.dashboard) {
        applyDashboardPayload(data.dashboard);
        const fb = el('upload-feedback');
        fb.className = 'upload-feedback ok';
        fb.textContent = data.message || 'Sample resumes loaded.';
      }
    } finally {
      btn.disabled = false;
    }
  });

  // Candidate Card Selection, Status Update & Delete
  el('candidate-cards-grid')?.addEventListener('click', async (e) => {
    const statusBtn = e.target.closest('[data-status]');
    if (statusBtn) {
      e.stopPropagation();
      const id = statusBtn.dataset.id;
      const status = statusBtn.dataset.status;
      const res = await fetch(`/api/candidate/${id}/status`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status }),
      });
      if (res.ok) {
        const data = await res.json();
        applyDashboardPayload(data.dashboard, id);
      }
      return;
    }

    const delBtn = e.target.closest('[data-delete-id]');
    if (delBtn) {
      e.stopPropagation();
      const id = delBtn.dataset.deleteId;
      const res = await fetch(`/api/candidate/${id}`, { method: 'DELETE' });
      if (res.ok) {
        const data = await res.json();
        applyDashboardPayload(data.dashboard);
      }
      return;
    }

    const card = e.target.closest('.cand-card');
    if (card) {
      selectedCandidateId = card.dataset.candId;
      const activeCand = dashboardState.candidates.find((c) => c.id === selectedCandidateId) || null;
      updateSpotlightAndReport(activeCand);
      renderCandidateCards();
    }
  });

  // Filter Pills
  el('candidate-filters')?.addEventListener('click', (e) => {
    const btn = e.target.closest('.filter-btn');
    if (!btn) return;
    activeFilter = btn.dataset.filter || 'ALL';
    document.querySelectorAll('#candidate-filters .filter-btn').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    renderCandidateCards();
  });

  // Initial Load
  fetchDashboard();
})();
