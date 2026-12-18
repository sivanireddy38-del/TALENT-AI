# TALENT AI – Smart AI Resume Screening & Recruitment Platform

A modern, dark-navy & purple HR SaaS web application built with **Python Flask**, **SQLite (SQLAlchemy)**, **HTML5**, **CSS3**, **JavaScript**, **Bootstrap 5**, **Chart.js**, **spaCy**, **Scikit-learn (TF-IDF + Cosine Similarity)**, **PyMuPDF / PyPDF2**, **python-docx**, **Pandas**, and **ReportLab**.

---

## 1. Project Folder Structure

```text
NEXORA AI/
├── app.py                          # Complete Flask backend, SQLite models & AI matching engine
├── requirements.txt                # Python dependencies
├── README.md                       # Project documentation & run guide
├── database/
│   └── talentai.db                 # SQLite database (auto-created on startup)
├── uploads/                        # Uploaded resume files (PDF, DOC, DOCX, TXT)
├── sample_resumes/                 # Sample PDF, DOCX, and TXT resumes for testing
├── static/
│   ├── css/style.css               # Dark navy & purple SaaS theme styles
│   ├── js/app.js                   # Interactive sidebar & password visibility toggles
│   └── images/ai_recruitment_hero.svg
└── templates/
    ├── base.html                   # Shared sidebar, topbar & layout
    ├── login.html                  # First screen: Login + Remember Me + Forgot Password
    ├── register.html               # Recruiter registration page
    ├── dashboard.html              # KPIs, Chart.js graphs, top candidates & activities
    ├── screening.html              # Drag-and-drop resume screening & job matching form
    ├── analysis.html               # Detailed AI resume analysis, scores & skill gaps
    ├── candidates.html             # Candidate profile cards, search & skill/exp filters
    ├── candidate_profile.html      # Full candidate profile, actions & document text
    ├── jobs.html                   # Job management (add, edit, delete, view applicants)
    ├── reports.html                # Analytics graphs & downloadable PDF/CSV reports
    ├── settings.html               # Profile editor, password change, notifications & logout
    └── error.html                  # Custom 404 error page
```

---

## 2. Application Flow

1. **Login Page (`/`, `/login`)**: Opens first with Talent AI branding, password show/hide toggle, Remember Me, Forgot Password modal, and demo recruiter quick-fill (`hr@talentai.io` / `Hr@123`).
2. **Registration (`/register`)**: Create a new recruiter account with Full Name, Email, Company Name, Phone Number, and validated Password.
3. **Dashboard (`/dashboard`)**: Live KPIs (*Total Candidates, Resumes Uploaded, Analyzed Resumes, Shortlisted, Rejected*), Chart.js score & decision graphs, top ranked candidates, and recent activities.
4. **Resume Screening (`/screening`)**: Drag-and-drop PDF, DOC, DOCX, or TXT resumes, select a saved Job Role (or customize Required Skills, Job Description & Experience), and run AI analysis.
5. **AI Analysis Results (`/analysis`)**: Displays Candidate Name, Email, Phone, Education, Work Experience, Technical/Extracted/Matching/Missing Skills, Match Score %, Candidate Ranking, AI summary, and Shortlisting Recommendation.
6. **Candidate Management (`/candidates`, `/candidate/<id>`)**: Search and filter candidates by skills, experience, and status; Shortlist, Reject, or inspect full profiles.
7. **Job Management (`/jobs`)**: Create, edit, and delete jobs and view applicants per job.
8. **Reports & Analytics (`/reports`)**: View Shortlisted vs Rejected, Skills Distribution, and Monthly Screening Activity charts, and download PDF (ReportLab) or CSV (Pandas) reports.
9. **Settings & Profile (`/settings`)**: Edit personal details, update notification preferences, change password, or log out.

---

## 3. Running Locally (Windows PowerShell)

1. Run the Flask server using the project virtual environment:
   ```powershell
   .\.venv\Scripts\python app.py
   ```
2. Open `http://127.0.0.1:5000` in your browser.
3. Sign in with the seeded recruiter account (`hr@talentai.io` / `Hr@123`) or create a new account via **Create New Account**.
4. Click **Screen 3 Sample Resumes** on the Dashboard or Screening page to test with the built-in PDF, DOCX, and TXT resumes.
