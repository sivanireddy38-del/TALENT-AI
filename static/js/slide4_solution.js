/* ==========================================================================
   SLIDE 4 — Interactive 5-Stage AI Workflow
   ========================================================================== */

(function () {
  const STAGES = [
    {
      tag: 'STAGE 01 • INGESTION',
      title: 'Multi-Format Resume Upload',
      desc: 'Recruiters upload single or batch resumes in PDF, DOCX, DOC, or TXT format alongside target job skills. Files are validated, securely stored, and queued for instant text extraction.',
      chips: ['Flask Multipart', 'PyMuPDF (fitz)', 'python-docx'],
    },
    {
      tag: 'STAGE 02 • NLP PARSING',
      title: 'Intelligent Information Extraction',
      desc: 'Our NLP pipeline extracts candidate full name, email, phone number, education history, and work experience using regex heuristics and spaCy Named Entity Recognition.',
      chips: ['spaCy en_core_web_sm', 'Regex NER', 'PyPDF2 Fallback'],
    },
    {
      tag: 'STAGE 03 • SKILL GRAPH',
      title: 'Technical & Soft Skill Matching',
      desc: 'Detects 34+ technical and soft skills plus custom job-specific keywords, automatically separating Matching Skills from Missing Skills for instant gap analysis.',
      chips: ['34+ Skill Vocab', 'Custom Skill Match', 'Gap Detection'],
    },
    {
      tag: 'STAGE 04 • ML SCORING',
      title: 'Composite Candidate Scoring',
      desc: 'Computes a transparent 0–100% Match Score combining Skill Alignment (55%), Scikit-learn TF-IDF Cosine Similarity (25%), and Experience Fit (20%).',
      chips: ['TF-IDF Vectorizer', 'Cosine Similarity', 'Weighted Score'],
    },
    {
      tag: 'STAGE 05 • DECISION',
      title: 'Smart Ranking & Screening Report',
      desc: 'Candidates are ranked automatically in SQLite with AI recommendations, visual pie/bar charts, circular progress indicators, and one-click Shortlist or Reject actions.',
      chips: ['SQLite Ranking', 'Chart.js Analytics', 'AI Report'],
    },
  ];

  const buttons = document.querySelectorAll('#s4-stages .s4-stage');
  const tagEl = document.getElementById('s4-detail-tag');
  const titleEl = document.getElementById('s4-detail-title');
  const descEl = document.getElementById('s4-detail-desc');
  const chipsEl = document.getElementById('s4-detail-chips');

  let activeIdx = 0;
  let cycleTimer = null;

  function selectStage(idx) {
    activeIdx = idx;
    const s = STAGES[idx];
    if (!s) return;

    buttons.forEach((b, i) => b.classList.toggle('active', i === idx));
    if (tagEl) tagEl.textContent = s.tag;
    if (titleEl) titleEl.textContent = s.title;
    if (descEl) descEl.textContent = s.desc;
    if (chipsEl) {
      chipsEl.innerHTML = s.chips.map((c) => `<span>${c}</span>`).join('');
    }
  }

  buttons.forEach((btn) => {
    btn.addEventListener('click', () => {
      if (cycleTimer) {
        clearInterval(cycleTimer);
        cycleTimer = null;
      }
      const idx = parseInt(btn.dataset.stage || '0', 10);
      selectStage(idx);
    });
  });

  window.addEventListener('slideChanged', (e) => {
    if (cycleTimer) {
      clearInterval(cycleTimer);
      cycleTimer = null;
    }
    if (e.detail && e.detail.index === 3) {
      cycleTimer = setInterval(() => {
        selectStage((activeIdx + 1) % STAGES.length);
      }, 4200);
    }
  });
})();
