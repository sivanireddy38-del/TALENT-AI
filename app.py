"""
TALENT AI – Smart AI Resume Screening & Recruitment Platform
Full-stack Flask + SQLite (SQLAlchemy) application with:
- Multi-format Resume Extraction (PyMuPDF / PyPDF2 for PDF, python-docx for DOCX, DOC/TXT fallback)
- Skill Identification (spaCy NER + 34-Skill Vocabulary + Dynamic Job Skill Matching)
- AI Job Description Matching (Scikit-learn TF-IDF + Cosine Similarity + Skill & Experience Scoring)
- Candidate Ranking, Shortlist/Reject Pipeline, Job Management, Analytics & PDF/CSV Reports
"""

from datetime import datetime, timedelta, timezone
from functools import wraps
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid

import docx
from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event, func, text as sql_text
from sqlalchemy.engine import Engine
import pandas as pd
import pymupdf as fitz
import PyPDF2
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import spacy
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

# ---------------------------------------------------------------------------
# Application & Folder Configuration
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
DATABASE_DIR = BASE_DIR / "database"
SAMPLE_RESUMES_DIR = BASE_DIR / "sample_resumes"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "txt"}
BULK_ALLOWED_EXTENSIONS = {"pdf", "docx"}
BULK_MAX_RESUMES = int(os.environ.get("BULK_MAX_RESUMES", 1000))
BULK_BATCH_SIZE = int(os.environ.get("BULK_BATCH_SIZE", 5))
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "talentai-smart-screening-secret-2026")
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=14)
app.config["MAX_CONTENT_LENGTH"] = 120 * 1024 * 1024
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{(DATABASE_DIR / 'talentai.db').as_posix()}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=15000")
    cursor.close()

try:
    NLP_MODEL = spacy.load("en_core_web_sm")
except Exception:
    NLP_MODEL = None


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


def utc_month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


# ---------------------------------------------------------------------------
# Skill Vocabularies
# ---------------------------------------------------------------------------

TECHNICAL_SKILLS: list[tuple[str, list[str]]] = [
    ("Python", [r"\bpython\b"]),
    ("Java", [r"\bjava\b"]),
    ("JavaScript", [r"\bjavascript\b", r"\bjs\b"]),
    ("TypeScript", [r"\btypescript\b", r"\bts\b"]),
    ("C++", [r"(?<![a-z0-9])c\+\+(?![a-z0-9])"]),
    ("C#", [r"(?<![a-z0-9])c#(?![a-z0-9])"]),
    ("SQL", [r"\bsql\b"]),
    ("PostgreSQL", [r"\bpostgresql\b", r"\bpostgres\b"]),
    ("MySQL", [r"\bmysql\b"]),
    ("MongoDB", [r"\bmongodb\b", r"\bmongo\b"]),
    ("HTML", [r"\bhtml5?\b"]),
    ("CSS", [r"\bcss3?\b"]),
    ("React", [r"\breact(?:\.?js)?\b"]),
    ("Node.js", [r"\bnode\.?js\b"]),
    ("Flask", [r"\bflask\b"]),
    ("Django", [r"\bdjango\b"]),
    ("FastAPI", [r"\bfastapi\b"]),
    ("AWS", [r"\baws\b", r"\bamazon web services\b"]),
    ("Docker", [r"\bdocker\b"]),
    ("Kubernetes", [r"\bkubernetes\b", r"\bk8s\b"]),
    ("Git", [r"\bgit\b", r"\bgithub\b", r"\bgitlab\b"]),
    ("Linux", [r"\blinux\b", r"\bubuntu\b"]),
    ("Machine Learning", [r"\bmachine learning\b", r"\bml\b"]),
    ("NLP", [r"\bnlp\b", r"\bnatural language processing\b"]),
    ("Pandas", [r"\bpandas\b"]),
    ("Scikit-learn", [r"\bscikit[- ]learn\b", r"\bsklearn\b"]),
    ("TensorFlow", [r"\btensorflow\b"]),
    ("PyTorch", [r"\bpytorch\b"]),
    ("REST API", [r"\brest(?:ful)?\s*apis?\b"]),
    ("Power BI", [r"\bpower\s*bi\b"]),
    ("Tableau", [r"\btableau\b"]),
    ("Excel", [r"\bexcel\b"]),
    ("CI/CD", [r"\bci/cd\b", r"\bgithub actions\b", r"\bjenkins\b"]),
    ("Data Analysis", [r"\bdata analysis\b", r"\bdata analytics\b"]),
]

SOFT_SKILLS: list[tuple[str, list[str]]] = [
    ("Communication", [r"\bcommunication\b", r"\bverbal\b", r"\bwritten\b"]),
    ("Leadership", [r"\bleadership\b", r"\bteam lead\b", r"\bmentored\b"]),
    ("Teamwork", [r"\bteamwork\b", r"\bteam player\b", r"\bcross[- ]functional\b"]),
    ("Problem Solving", [r"\bproblem[- ]solving\b", r"\btroubleshooting\b"]),
    ("Analytical Thinking", [r"\banalytical\b", r"\bcritical thinking\b"]),
    ("Project Management", [r"\bproject management\b", r"\bscrum\b", r"\bagile\b"]),
    ("Collaboration", [r"\bcollaboration\b", r"\bcollaborative\b"]),
]

IGNORED_NAME_WORDS = {
    "resume", "curriculum", "vitae", "cv", "profile", "summary", "contact",
    "objective", "skills", "education", "experience", "projects", "certifications",
    "linkedin", "github", "email", "phone", "address", "portfolio",
}


# ---------------------------------------------------------------------------
# SQLite Database Models
# ---------------------------------------------------------------------------


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    company_name = db.Column(db.String(160), default="TalentAI Corp")
    phone = db.Column(db.String(40), default="")
    password_hash = db.Column(db.String(256), nullable=False)
    notify_email = db.Column(db.Boolean, default=True)
    notify_shortlist = db.Column(db.Boolean, default=True)
    notify_weekly = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.String(32), default=utc_now_str)


class Job(db.Model):
    __tablename__ = "jobs"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    company_name = db.Column(db.String(160), nullable=False, default="TalentAI Corp")
    required_skills_json = db.Column(db.Text, default="[]")
    experience_required = db.Column(db.Float, default=1.0)
    description = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.String(32), default=utc_now_str)

    @property
    def required_skills(self) -> list[str]:
        return _safe_list(self.required_skills_json)

    @property
    def applicant_count(self) -> int:
        return Candidate.query.filter_by(job_id=self.id).count()


class Candidate(db.Model):
    __tablename__ = "candidates"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    job_id = db.Column(db.Integer, db.ForeignKey("jobs.id"), nullable=True)
    applied_job_role = db.Column(db.String(160), default="General Role")

    full_name = db.Column(db.String(160), nullable=False)
    email = db.Column(db.String(160), default="Not detected")
    phone = db.Column(db.String(60), default="Not detected")
    education_json = db.Column(db.Text, default="[]")
    work_experience_json = db.Column(db.Text, default="[]")
    experience_years = db.Column(db.Float, default=0.0)

    technical_skills_json = db.Column(db.Text, default="[]")
    extracted_skills_json = db.Column(db.Text, default="[]")
    required_skills_json = db.Column(db.Text, default="[]")
    matching_skills_json = db.Column(db.Text, default="[]")
    missing_skills_json = db.Column(db.Text, default="[]")

    match_score = db.Column(db.Float, default=0.0)
    tfidf_score = db.Column(db.Float, default=0.0)
    skill_score = db.Column(db.Float, default=0.0)
    experience_score = db.Column(db.Float, default=0.0)
    ai_summary = db.Column(db.Text, default="")
    recommendation = db.Column(db.String(80), default="Recommended for Review")
    status = db.Column(db.String(32), default="Analyzed")  # Analyzed, Shortlisted, Rejected

    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(16), nullable=False)
    raw_text = db.Column(db.Text, default="")
    screening_month = db.Column(db.String(16), default=utc_month_key)
    analyzed_at = db.Column(db.String(32), default=utc_now_str)

    @property
    def education(self) -> list[str]:
        return _safe_list(self.education_json)

    @property
    def work_experience(self) -> list[str]:
        return _safe_list(self.work_experience_json)

    @property
    def technical_skills(self) -> list[str]:
        return _safe_list(self.technical_skills_json)

    @property
    def extracted_skills(self) -> list[str]:
        return _safe_list(self.extracted_skills_json)

    @property
    def matching_skills(self) -> list[str]:
        return _safe_list(self.matching_skills_json)

    @property
    def required_skills(self) -> list[str]:
        reqs = _safe_list(self.required_skills_json)
        if reqs:
            return reqs
        return list(dict.fromkeys(self.matching_skills + self.missing_skills))

    @property
    def missing_skills(self) -> list[str]:
        return _safe_list(self.missing_skills_json)


class Activity(db.Model):
    __tablename__ = "activities"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    action = db.Column(db.String(80), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.String(32), default=utc_now_str)


class BulkBatch(db.Model):
    __tablename__ = "bulk_batches"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    job_role = db.Column(db.String(160), nullable=False)
    required_skills_json = db.Column(db.Text, default="[]")
    job_description = db.Column(db.Text, default="")
    experience_required = db.Column(db.Float, default=1.0)
    total_selected = db.Column(db.Integer, default=0)
    upload_finished = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(32), default="uploading")
    created_at = db.Column(db.String(32), default=utc_now_str)
    completed_at = db.Column(db.String(32), default="")


class BulkItem(db.Model):
    __tablename__ = "bulk_items"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_id = db.Column(db.String(36), db.ForeignKey("bulk_batches.id"), nullable=False, index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), default="")
    file_size = db.Column(db.Integer, default=0)
    status = db.Column(db.String(32), default="queued", index=True)  # queued, processing, analyzed, failed
    error_message = db.Column(db.Text, default="")
    retryable = db.Column(db.Boolean, default=True)
    candidate_id = db.Column(db.String(36), db.ForeignKey("candidates.id"), nullable=True)
    created_at = db.Column(db.String(32), default=utc_now_str)
    updated_at = db.Column(db.String(32), default=utc_now_str)


def _safe_list(raw: str | None) -> list[str]:
    try:
        val = json.loads(raw or "[]")
        return val if isinstance(val, list) else []
    except Exception:
        return []


def log_activity(user_id: int, action: str, message: str) -> None:
    db.session.add(Activity(user_id=user_id, action=action, message=message))
    db.session.commit()


# ---------------------------------------------------------------------------
# AI Resume Extraction, Skill Parsing & Job Matching Engine
# ---------------------------------------------------------------------------


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def extract_resume_text(file_path: Path, ext: str) -> str:
    """Extract text from PDF (PyMuPDF + PyPDF2 fallback), DOCX (python-docx), DOC, and TXT."""
    ext = ext.lower()
    if ext == "pdf":
        parts = []
        try:
            with fitz.open(str(file_path)) as doc_pdf:
                for page in doc_pdf:
                    t = (page.get_text("text") or "").strip()
                    if t:
                        parts.append(t)
        except Exception:
            parts = []

        if not parts:
            with open(file_path, "rb") as fh:
                reader = PyPDF2.PdfReader(fh)
                for page in reader.pages:
                    t = (page.extract_text() or "").strip()
                    if t:
                        parts.append(t)
        return "\n".join(parts).strip()

    if ext == "docx":
        document = docx.Document(str(file_path))
        parts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                if row_txt:
                    parts.append(row_txt)
        return "\n".join(parts).strip()

    # TXT or legacy DOC fallback
    raw_bytes = file_path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            decoded = raw_bytes.decode(enc)
            # Filter printable characters for legacy binary .doc files
            cleaned = re.sub(r"[^\x20-\x7E\r\n\t]", " ", decoded)
            cleaned = re.sub(r"[ ]{2,}", " ", cleaned).strip()
            if cleaned:
                return cleaned
        except UnicodeDecodeError:
            continue
    return ""


def classify_match_score(match_score: float) -> str:
    """Automatically classify candidate status from match percentage:
    75% - 100%: Shortlisted
    50% - 74%:  Pending
    0%  - 49%:  Rejected
    """
    score = float(match_score or 0.0)
    if score >= 75.0:
        return "Shortlisted"
    if score >= 50.0:
        return "Pending"
    return "Rejected"


def find_duplicate_candidate(email: str, original_filename: str) -> Candidate | None:
    """Find an existing candidate by non-placeholder email or original filename."""
    clean_email = (email or "").strip().lower()
    if clean_email and "@" in clean_email and clean_email != "not detected":
        existing = Candidate.query.filter(func.lower(Candidate.email) == clean_email).first()
        if existing:
            return existing
    if original_filename:
        return Candidate.query.filter(Candidate.original_filename == original_filename).first()
    return None


def upsert_candidate_record(
    *,
    user_id: int | None,
    job_role: str,
    required_skills: list[str],
    analysis: dict,
    original_filename: str,
    stored_filename: str,
    file_type: str,
    raw_text: str,
) -> Candidate:
    """Create or update a Candidate record while preventing duplicate candidates."""
    existing = find_duplicate_candidate(analysis["email"], original_filename)
    if existing:
        if existing.stored_filename and existing.stored_filename != stored_filename:
            old_path = UPLOAD_DIR / existing.stored_filename
            if old_path.exists():
                old_path.unlink(missing_ok=True)
        cand = existing
    else:
        cand = Candidate(user_id=user_id, job_id=None)
        db.session.add(cand)

    cand.applied_job_role = job_role
    cand.full_name = analysis["full_name"]
    cand.email = analysis["email"]
    cand.phone = analysis["phone"]
    cand.education_json = json.dumps(analysis["education"])
    cand.work_experience_json = json.dumps(analysis["work_experience"])
    cand.experience_years = analysis["experience_years"]
    cand.technical_skills_json = json.dumps(analysis["technical_skills"])
    cand.extracted_skills_json = json.dumps(analysis["extracted_skills"])
    cand.required_skills_json = json.dumps(required_skills)
    cand.matching_skills_json = json.dumps(analysis["matching_skills"])
    cand.missing_skills_json = json.dumps(analysis["missing_skills"])
    cand.match_score = analysis["match_score"]
    cand.tfidf_score = analysis["tfidf_score"]
    cand.skill_score = analysis["skill_score"]
    cand.experience_score = analysis["experience_score"]
    cand.ai_summary = analysis["ai_summary"]
    cand.recommendation = analysis["recommendation"]
    cand.status = analysis["status"]
    cand.original_filename = original_filename
    cand.stored_filename = stored_filename
    cand.file_type = file_type
    cand.raw_text = raw_text
    cand.analyzed_at = utc_now_str()
    return cand


def analyze_resume_against_job(
    raw_text: str,
    job_role: str,
    required_skills: list[str],
    job_description: str,
    req_experience: float,
) -> dict:
    """Parse candidate attributes and score resume against the target job requirements."""
    text = (raw_text or "").strip()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    text_lower = text.lower()

    # 1. Email & Phone
    email_match = re.search(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", text)
    cand_email = email_match.group(0).lower() if email_match else "Not detected"

    cand_phone = "Not detected"
    phone_re = re.compile(r"(?:(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)?\d{3,5}[\s.-]?\d{4,5})")
    for m in phone_re.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 10 <= len(digits) <= 15:
            if len(digits) == 8 and (digits.startswith("19") or digits.startswith("20")):
                continue
            cand_phone = m.group(0).strip()
            break

    # 2. Candidate Name (clean header line or spaCy PERSON)
    cand_name = "Unknown Candidate"
    for line in lines[:8]:
        cleaned = re.sub(r"[|•·]", " ", line).strip()
        if any(tok in cleaned.lower() for tok in ("@", "http", "www.")):
            continue
        if re.search(r"\d", cleaned):
            continue
        words = [w for w in cleaned.split() if re.match(r"^[A-Za-z][A-Za-z.\-']*$", w)]
        if 2 <= len(words) <= 4 and not any(w.lower() in IGNORED_NAME_WORDS for w in words):
            cand_name = cleaned.title() if cleaned.isupper() else cleaned
            break

    if cand_name == "Unknown Candidate" and NLP_MODEL is not None:
        doc_nlp = NLP_MODEL(text[:1500])
        for ent in doc_nlp.ents:
            if ent.label_ == "PERSON" and 2 <= len(ent.text.split()) <= 4:
                cand_name = ent.text.strip()
                break

    # 3. Technical & Soft Skills Extraction
    tech_skills = []
    for name, patterns in TECHNICAL_SKILLS:
        if any(re.search(pat, text_lower) for pat in patterns):
            tech_skills.append(name)

    soft_skills = []
    for name, patterns in SOFT_SKILLS:
        if any(re.search(pat, text_lower) for pat in patterns):
            soft_skills.append(name)

    # Also detect any custom required skills directly in text
    all_extracted = list(dict.fromkeys(tech_skills + soft_skills))
    for req_sk in required_skills:
        sk_clean = req_sk.strip()
        if sk_clean and re.search(rf"(?<![a-z0-9]){re.escape(sk_clean.lower())}(?![a-z0-9])", text_lower):
            if sk_clean not in all_extracted:
                all_extracted.append(sk_clean)
            if sk_clean not in tech_skills:
                tech_skills.append(sk_clean)

    # 4. Education Details
    education = []
    edu_re = re.compile(
        r"(b\.?tech|b\.?e\.?|b\.?sc|bachelor|m\.?tech|m\.?sc|m\.?s\.?|master|mba|ph\.?d|diploma|university|institute|college)",
        re.IGNORECASE,
    )
    for ln in lines:
        if edu_re.search(ln) and len(ln) <= 140 and ln not in education:
            education.append(ln)
            if len(education) >= 4:
                break

    # 5. Work Experience (Years + Highlights)
    exp_years = 0.0
    yr_matches = re.findall(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\b", text_lower)
    if yr_matches:
        exp_years = max(float(y) for y in yr_matches if float(y) <= 40)
    else:
        year_ranges = re.findall(r"(20\d{2}|19\d{2})\s*[-–to]+\s*(20\d{2}|present|current)", text_lower)
        if year_ranges:
            total = 0
            cur_yr = datetime.now().year
            for s_yr, e_yr in year_ranges:
                e_val = cur_yr if e_yr in ("present", "current") else int(e_yr)
                if e_val >= int(s_yr):
                    total += max(1, e_val - int(s_yr))
            exp_years = float(min(30, total))

    work_experience = []
    exp_re = re.compile(
        r"\b(engineer|developer|analyst|intern|manager|architect|scientist|lead|consultant|specialist|associate)\b",
        re.IGNORECASE,
    )
    for ln in lines:
        if exp_re.search(ln) and len(ln) <= 150 and ln != cand_name and ln not in work_experience:
            work_experience.append(ln)
            if len(work_experience) >= 5:
                break

    # 6. Skill Matching (Matching vs Missing)
    extracted_lower = {s.lower() for s in all_extracted}
    req_clean = [s.strip() for s in required_skills if s.strip()]
    matching_skills = [s for s in req_clean if s.lower() in extracted_lower]
    missing_skills = [s for s in req_clean if s.lower() not in extracted_lower]

    if req_clean:
        skill_pct = round((len(matching_skills) / len(req_clean)) * 100.0, 1)
    else:
        skill_pct = round(min(100.0, len(tech_skills) * 12.0), 1)

    # 7. TF-IDF + Cosine Similarity against Job Description
    job_corpus = f"{job_role} {job_description} {' '.join(req_clean)}"
    tfidf_pct = 0.0
    if text and job_corpus.strip():
        try:
            vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
            mat = vec.fit_transform([job_corpus, text])
            sim = float(cosine_similarity(mat[0:1], mat[1:2])[0][0])
            tfidf_pct = round(min(100.0, sim * 225.0), 1)
        except Exception:
            tfidf_pct = 0.0

    # 8. Experience Match Score
    req_exp_val = max(0.0, float(req_experience or 0.0))
    if req_exp_val == 0 or exp_years >= req_exp_val:
        exp_pct = 100.0
    else:
        exp_pct = round(max(25.0, (exp_years / req_exp_val) * 100.0), 1)

    # Composite Match Score (0 - 100)
    match_score = round((0.55 * skill_pct) + (0.25 * tfidf_pct) + (0.20 * exp_pct), 1)

    if match_score >= 75:
        recommendation = "Strongly Recommended for Shortlist"
    elif match_score >= 50:
        recommendation = "Recommended for Technical Review"
    else:
        recommendation = "Needs Further Review / Skill Gap"

    auto_status = classify_match_score(match_score)

    ai_summary = (
        f"{cand_name} achieved a {match_score}% match for '{job_role}', matching "
        f"{len(matching_skills)} of {len(req_clean)} required skills ({skill_pct}% skill alignment) "
        f"with {exp_years:.1f} years of detected experience and {tfidf_pct}% semantic TF-IDF similarity."
    )

    return {
        "full_name": cand_name,
        "email": cand_email,
        "phone": cand_phone,
        "education": education,
        "work_experience": work_experience,
        "experience_years": round(exp_years, 1),
        "technical_skills": tech_skills,
        "extracted_skills": all_extracted,
        "matching_skills": matching_skills,
        "missing_skills": missing_skills,
        "match_score": match_score,
        "tfidf_score": tfidf_pct,
        "skill_score": skill_pct,
        "experience_score": exp_pct,
        "ai_summary": ai_summary,
        "recommendation": recommendation,
        "status": auto_status,
    }


# ---------------------------------------------------------------------------
# Database Initialization & Starter Jobs
# ---------------------------------------------------------------------------


def seed_database() -> None:
    db.create_all()

    cols = [row[1] for row in db.session.execute(sql_text("PRAGMA table_info(candidates)")).fetchall()]
    if "required_skills_json" not in cols:
        db.session.execute(sql_text("ALTER TABLE candidates ADD COLUMN required_skills_json TEXT DEFAULT '[]'"))
        db.session.commit()

    if not User.query.filter_by(email="hr@talentai.io").first():
        demo_user = User(
            full_name="Priya Nair",
            email="hr@talentai.io",
            company_name="TalentAI Technologies",
            phone="+91 98765 43210",
            password_hash=generate_password_hash("Hr@123"),
        )
        db.session.add(demo_user)
        db.session.commit()

    if Job.query.count() == 0:
        owner = User.query.first()
        starter_jobs = [
            Job(
                title="AI / Machine Learning Engineer",
                company_name="TalentAI Technologies",
                required_skills_json=json.dumps(["Python", "Machine Learning", "NLP", "Flask", "AWS", "Docker", "Pandas", "SQL"]),
                experience_required=2.0,
                description="Build NLP resume extraction pipelines, Scikit-learn models, Flask REST APIs, and Dockerized AWS deployments.",
                user_id=owner.id if owner else None,
            ),
            Job(
                title="Full-Stack Software Developer",
                company_name="Nexora Cloud Systems",
                required_skills_json=json.dumps(["JavaScript", "TypeScript", "React", "Node.js", "HTML", "CSS", "PostgreSQL", "Git"]),
                experience_required=2.0,
                description="Develop responsive SaaS web interfaces with React, TypeScript, Node.js, PostgreSQL, and RESTful APIs.",
                user_id=owner.id if owner else None,
            ),
            Job(
                title="Data & Business Analyst",
                company_name="FinMetric Analytics",
                required_skills_json=json.dumps(["SQL", "Python", "Pandas", "Excel", "Power BI", "Data Analysis"]),
                experience_required=1.0,
                description="Analyze hiring and business datasets using SQL, Python, Pandas, and interactive BI dashboards.",
                user_id=owner.id if owner else None,
            ),
        ]
        db.session.add_all(starter_jobs)
        db.session.commit()


with app.app_context():
    seed_database()


# ---------------------------------------------------------------------------
# Authentication Helpers
# ---------------------------------------------------------------------------


def get_current_user() -> User | None:
    if hasattr(g, "_user"):
        return g._user
    uid = session.get("user_id")
    if not uid:
        g._user = None
        return None
    user = db.session.get(User, uid)
    if not user:
        session.clear()
        g._user = None
        return None
    g._user = user
    return user


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if get_current_user() is None:
            flash("Please sign in to access TalentAI.", "warning")
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)

    return wrapper


@app.context_processor
def inject_globals():
    return {
        "current_user": get_current_user(),
        "skills_vocab": [name for name, _ in TECHNICAL_SKILLS],
    }


@app.errorhandler(404)
def page_not_found(_err):
    return render_template("error.html", code=404, title="Page Not Found", message="The requested page or candidate record does not exist."), 404


# ---------------------------------------------------------------------------
# 1. Login & 2. Registration Routes (First Screen = Login Page)
# ---------------------------------------------------------------------------


@app.route("/")
def presentation_home():
    """Render the full-screen 6-slide NEXORA AI presentation experience."""
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user() is not None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        remember = request.form.get("remember_me") == "on"

        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password_hash, password):
            flash("Invalid email address or password.", "danger")
            return render_template("login.html"), 401

        session.clear()
        session["user_id"] = user.id
        session.permanent = remember
        log_activity(user.id, "Login", f"{user.full_name} signed into TalentAI.")

        next_url = request.args.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/forgot-password", methods=["POST"])
def forgot_password():
    email = (request.form.get("reset_email") or "").strip().lower()
    new_pw = request.form.get("new_password") or ""
    user = User.query.filter_by(email=email).first()
    if not user:
        flash("No account found with that email address.", "warning")
        return redirect(url_for("login"))
    if len(new_pw) < 6:
        flash("New password must be at least 6 characters.", "danger")
        return redirect(url_for("login"))

    user.password_hash = generate_password_hash(new_pw)
    db.session.commit()
    log_activity(user.id, "Password Reset", "Password was reset via Forgot Password.")
    flash("Password updated successfully! Please sign in.", "success")
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user() is not None:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        company_name = (request.form.get("company_name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if not full_name or not email or not company_name or not phone:
            flash("Please complete all required registration fields.", "danger")
            return render_template("register.html"), 400
        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html"), 400
        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html"), 400
        if User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "warning")
            return render_template("register.html"), 409

        user = User(
            full_name=full_name,
            email=email,
            company_name=company_name,
            phone=phone,
            password_hash=generate_password_hash(password),
        )
        db.session.add(user)
        db.session.commit()
        log_activity(user.id, "Account Created", f"Registered recruiter account for {company_name}.")
        flash("Account created successfully! Please sign in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/logout")
@login_required
def logout():
    user = get_current_user()
    if user:
        log_activity(user.id, "Logout", f"{user.full_name} signed out.")
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# 3. Main Dashboard
# ---------------------------------------------------------------------------


@app.route("/dashboard")
@login_required
def dashboard():
    user = get_current_user()
    candidates = Candidate.query.filter_by(user_id=user.id).order_by(Candidate.analyzed_at.desc()).all()
    jobs_count = Job.query.count()

    total_candidates = len(candidates)
    total_resumes = len(candidates)
    analyzed_resumes = sum(1 for c in candidates if bool(c.raw_text.strip()))
    shortlisted = sum(1 for c in candidates if c.status == "Shortlisted")
    rejected = sum(1 for c in candidates if c.status == "Rejected")
    avg_match = round(sum(c.match_score for c in candidates) / len(candidates), 1) if candidates else 0.0

    # Graph 1: Score Ranges
    score_ranges = {
        "80-100%": sum(1 for c in candidates if c.match_score >= 80),
        "60-79%": sum(1 for c in candidates if 60 <= c.match_score < 80),
        "40-59%": sum(1 for c in candidates if 40 <= c.match_score < 60),
        "0-39%": sum(1 for c in candidates if c.match_score < 40),
    }

    # Graph 2: Status Breakdown
    status_breakdown = {
        "Analyzed": sum(1 for c in candidates if c.status == "Analyzed"),
        "Shortlisted": shortlisted,
        "Rejected": rejected,
    }

    recent_activities = Activity.query.filter_by(user_id=user.id).order_by(Activity.id.desc()).limit(8).all()

    return render_template(
        "dashboard.html",
        stats={
            "total_candidates": total_candidates,
            "total_resumes": total_resumes,
            "analyzed_resumes": analyzed_resumes,
            "shortlisted": shortlisted,
            "rejected": rejected,
            "avg_match": avg_match,
            "jobs_count": jobs_count,
        },
        top_candidates=sorted(candidates, key=lambda c: c.match_score, reverse=True)[:5],
        recent_activities=recent_activities,
        score_ranges=score_ranges,
        status_breakdown=status_breakdown,
    )


# ---------------------------------------------------------------------------
# 4. Resume Upload & Screening
# ---------------------------------------------------------------------------


def _process_and_save_candidate(
    user: User,
    orig_name: str,
    dest_path: Path,
    job_id: int | None,
    job_role: str,
    required_skills: list[str],
    job_description: str,
    req_experience: float,
) -> Candidate | None:
    ext = orig_name.rsplit(".", 1)[1].lower()
    raw_text = extract_resume_text(dest_path, ext)
    if not raw_text:
        return None

    res = analyze_resume_against_job(raw_text, job_role, required_skills, job_description, req_experience)
    cand = Candidate(
        user_id=user.id,
        job_id=job_id,
        applied_job_role=job_role,
        full_name=res["full_name"],
        email=res["email"],
        phone=res["phone"],
        education_json=json.dumps(res["education"]),
        work_experience_json=json.dumps(res["work_experience"]),
        experience_years=res["experience_years"],
        technical_skills_json=json.dumps(res["technical_skills"]),
        extracted_skills_json=json.dumps(res["extracted_skills"]),
        matching_skills_json=json.dumps(res["matching_skills"]),
        missing_skills_json=json.dumps(res["missing_skills"]),
        match_score=res["match_score"],
        tfidf_score=res["tfidf_score"],
        skill_score=res["skill_score"],
        experience_score=res["experience_score"],
        ai_summary=res["ai_summary"],
        recommendation=res["recommendation"],
        status=res["status"],
        original_filename=orig_name,
        stored_filename=dest_path.name,
        file_type=ext.upper(),
        raw_text=raw_text,
    )
    db.session.add(cand)
    db.session.commit()
    return cand


@app.route("/screening", methods=["GET", "POST"])
@login_required
def screening():
    user = get_current_user()
    jobs = Job.query.order_by(Job.id.desc()).all()

    if request.method == "POST":
        files = request.files.getlist("resumes")
        job_id_raw = (request.form.get("job_id") or "").strip()
        job_role = (request.form.get("job_role") or "").strip()
        skills_raw = (request.form.get("required_skills") or "").strip()
        job_description = (request.form.get("job_description") or "").strip()
        exp_raw = (request.form.get("experience_required") or "1").strip()

        selected_job = db.session.get(Job, int(job_id_raw)) if job_id_raw.isdigit() else None
        if selected_job and not job_role:
            job_role = selected_job.title
        if not job_role:
            job_role = "Software / Technical Role"

        required_skills = [s.strip() for s in skills_raw.split(",") if s.strip()]
        if not required_skills and selected_job:
            required_skills = selected_job.required_skills
        if not job_description and selected_job:
            job_description = selected_job.description

        try:
            req_exp = max(0.0, float(exp_raw))
        except ValueError:
            req_exp = 1.0

        if not files or all(not (f.filename or "").strip() for f in files):
            flash("Please upload at least one PDF, DOC, DOCX, or TXT resume.", "warning")
            return redirect(url_for("screening"))

        created_ids = []
        for fs in files:
            orig_name = (fs.filename or "").strip()
            if not orig_name:
                continue
            if not allowed_file(orig_name):
                flash(f"Skipped '{orig_name}': only PDF, DOC, DOCX, and TXT files are supported.", "danger")
                continue

            fs.stream.seek(0, 2)
            size_bytes = fs.stream.tell()
            fs.stream.seek(0)
            if size_bytes <= 0 or size_bytes > MAX_FILE_SIZE_BYTES:
                flash(f"Skipped '{orig_name}': file must be between 1 byte and 10 MB.", "danger")
                continue

            stored_name = f"{uuid.uuid4().hex}_{secure_filename(orig_name)}"
            dest_path = UPLOAD_DIR / stored_name
            fs.save(str(dest_path))

            cand = _process_and_save_candidate(
                user=user,
                orig_name=orig_name,
                dest_path=dest_path,
                job_id=selected_job.id if selected_job else None,
                job_role=job_role,
                required_skills=required_skills,
                job_description=job_description,
                req_experience=req_exp,
            )
            if cand is None:
                flash(f"Could not extract selectable text from '{orig_name}'.", "danger")
                continue

            created_ids.append(cand.id)

        if created_ids:
            log_activity(user.id, "Resume Screening", f"Analyzed {len(created_ids)} resume(s) for '{job_role}'.")
            flash(f"Successfully analyzed {len(created_ids)} resume(s) for '{job_role}'!", "success")
            return redirect(url_for("analysis", candidate_id=created_ids[0]))

        return redirect(url_for("screening"))

    jobs_payload = [
        {
            "id": j.id,
            "title": j.title,
            "company_name": j.company_name,
            "required_skills": ", ".join(j.required_skills),
            "experience_required": j.experience_required,
            "description": j.description,
        }
        for j in jobs
    ]
    return render_template("screening.html", jobs=jobs, jobs_payload=jobs_payload)


@app.route("/screening/load-samples", methods=["POST"])
@login_required
def load_samples():
    user = get_current_user()
    if not SAMPLE_RESUMES_DIR.exists():
        flash("Sample resumes folder not found.", "warning")
        return redirect(url_for("dashboard"))

    first_job = Job.query.first()
    job_role = first_job.title if first_job else "AI / Machine Learning Engineer"
    req_skills = first_job.required_skills if first_job else ["Python", "Flask", "SQL", "AWS", "Docker"]
    job_desc = first_job.description if first_job else "Python, SQL, Flask, AWS, Machine Learning."
    req_exp = first_job.experience_required if first_job else 2.0

    count = 0
    first_id = None
    for fpath in sorted(SAMPLE_RESUMES_DIR.iterdir()):
        if fpath.is_file() and allowed_file(fpath.name):
            stored_name = f"{uuid.uuid4().hex}_{secure_filename(fpath.name)}"
            dest_path = UPLOAD_DIR / stored_name
            shutil.copy2(fpath, dest_path)
            cand = _process_and_save_candidate(
                user=user,
                orig_name=fpath.name,
                dest_path=dest_path,
                job_id=first_job.id if first_job else None,
                job_role=job_role,
                required_skills=req_skills,
                job_description=job_desc,
                req_experience=req_exp,
            )
            if cand:
                count += 1
                if first_id is None:
                    first_id = cand.id

    if count:
        log_activity(user.id, "Sample Resumes Loaded", f"Screened {count} sample resumes for '{job_role}'.")
        flash(f"Screened {count} sample resumes successfully!", "success")
        return redirect(url_for("analysis", candidate_id=first_id))
    flash("No sample resumes could be processed.", "warning")
    return redirect(url_for("dashboard"))


# ---------------------------------------------------------------------------
# 5. AI Resume Analysis Results
# ---------------------------------------------------------------------------


@app.route("/analysis")
@app.route("/analysis/<candidate_id>")
@login_required
def analysis(candidate_id: str | None = None):
    user = get_current_user()
    all_cands = (
        Candidate.query.filter_by(user_id=user.id)
        .order_by(Candidate.match_score.desc(), Candidate.analyzed_at.desc())
        .all()
    )
    selected = None
    rank_pos = None

    if candidate_id:
        selected = Candidate.query.filter_by(id=candidate_id, user_id=user.id).first()
        if selected is None:
            abort(404)
    elif all_cands:
        selected = all_cands[0]

    if selected and all_cands:
        for idx, item in enumerate(all_cands, 1):
            if item.id == selected.id:
                rank_pos = idx
                break

    return render_template(
        "analysis.html",
        candidates=all_cands,
        selected=selected,
        rank_pos=rank_pos,
        total_ranked=len(all_cands),
    )


# ---------------------------------------------------------------------------
# 6. Candidate Management & Candidate Profile
# ---------------------------------------------------------------------------


@app.route("/candidates")
@login_required
def candidates_page():
    user = get_current_user()
    q_text = (request.args.get("q") or "").strip().lower()
    skill_filter = (request.args.get("skill") or "").strip().lower()
    min_exp_raw = (request.args.get("min_exp") or "").strip()
    status_filter = (request.args.get("status") or "").strip()
    job_id_raw = (request.args.get("job_id") or "").strip()

    query = Candidate.query.filter_by(user_id=user.id)
    if job_id_raw.isdigit():
        query = query.filter_by(job_id=int(job_id_raw))

    all_cands = query.order_by(Candidate.match_score.desc(), Candidate.analyzed_at.desc()).all()
    filtered = []
    for c in all_cands:
        if q_text and not (
            q_text in c.full_name.lower()
            or q_text in c.email.lower()
            or q_text in c.applied_job_role.lower()
        ):
            continue
        if skill_filter and not any(skill_filter == sk.lower() for sk in c.extracted_skills):
            continue
        if min_exp_raw:
            try:
                if c.experience_years < float(min_exp_raw):
                    continue
            except ValueError:
                pass
        if status_filter and c.status != status_filter:
            continue
        filtered.append(c)

    page = max(1, request.args.get("page", 1, type=int))
    per_page = 24
    total_filtered = len(filtered)
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    if page > total_pages:
        page = total_pages
    paginated = filtered[(page - 1) * per_page : page * per_page]

    return render_template(
        "candidates.html",
        candidates=paginated,
        pagination={
            "page": page,
            "per_page": per_page,
            "total_items": total_filtered,
            "total_pages": total_pages,
        },
        filters={
            "q": request.args.get("q", ""),
            "skill": request.args.get("skill", ""),
            "min_exp": min_exp_raw,
            "status": status_filter,
            "job_id": job_id_raw,
        },
    )


@app.route("/candidate/<candidate_id>")
@login_required
def candidate_profile(candidate_id: str):
    user = get_current_user()
    cand = Candidate.query.filter_by(id=candidate_id, user_id=user.id).first()
    if cand is None:
        abort(404)
    return render_template("candidate_profile.html", candidate=cand)


@app.route("/candidate/<candidate_id>/status", methods=["POST"])
@login_required
def update_candidate_status(candidate_id: str):
    user = get_current_user()
    cand = Candidate.query.filter_by(id=candidate_id, user_id=user.id).first()
    if cand is None:
        abort(404)

    new_status = (request.form.get("status") or "").strip()
    if new_status in ("Analyzed", "Shortlisted", "Rejected"):
        cand.status = new_status
        db.session.commit()
        log_activity(user.id, f"Candidate {new_status}", f"Marked {cand.full_name} as {new_status}.")
        flash(f"{cand.full_name} marked as {new_status}.", "success")

    return redirect(request.referrer or url_for("candidates_page"))


@app.route("/candidate/<candidate_id>/delete", methods=["POST"])
@login_required
def delete_candidate(candidate_id: str):
    user = get_current_user()
    cand = Candidate.query.filter_by(id=candidate_id, user_id=user.id).first()
    if cand is None:
        abort(404)

    fpath = UPLOAD_DIR / cand.stored_filename
    if fpath.exists():
        try:
            fpath.unlink()
        except Exception:
            pass
    name = cand.full_name
    db.session.delete(cand)
    db.session.commit()
    log_activity(user.id, "Candidate Deleted", f"Removed candidate record for {name}.")
    flash(f"Removed candidate '{name}'.", "info")
    return redirect(url_for("candidates_page"))


# ---------------------------------------------------------------------------
# 7. Job Management
# ---------------------------------------------------------------------------


@app.route("/jobs")
@login_required
def jobs_page():
    jobs = Job.query.order_by(Job.id.desc()).all()
    return render_template("jobs.html", jobs=jobs)


@app.route("/jobs/create", methods=["POST"])
@login_required
def create_job():
    user = get_current_user()
    title = (request.form.get("title") or "").strip()
    company_name = (request.form.get("company_name") or user.company_name).strip()
    skills_raw = (request.form.get("required_skills") or "").strip()
    exp_raw = (request.form.get("experience_required") or "1").strip()
    description = (request.form.get("description") or "").strip()

    if not title or not description:
        flash("Job Title and Job Description are required.", "danger")
        return redirect(url_for("jobs_page"))

    skills_list = [s.strip() for s in skills_raw.split(",") if s.strip()]
    try:
        exp_val = max(0.0, float(exp_raw))
    except ValueError:
        exp_val = 1.0

    job = Job(
        title=title,
        company_name=company_name,
        required_skills_json=json.dumps(skills_list),
        experience_required=exp_val,
        description=description,
        user_id=user.id,
    )
    db.session.add(job)
    db.session.commit()
    log_activity(user.id, "Job Added", f"Created job '{job.title}' at {job.company_name}.")
    flash(f"Job '{job.title}' added successfully!", "success")
    return redirect(url_for("jobs_page"))


@app.route("/jobs/<int:job_id>/edit", methods=["POST"])
@login_required
def edit_job(job_id: int):
    user = get_current_user()
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)

    job.title = (request.form.get("title") or job.title).strip()
    job.company_name = (request.form.get("company_name") or job.company_name).strip()
    job.description = (request.form.get("description") or job.description).strip()
    skills_raw = (request.form.get("required_skills") or "").strip()
    job.required_skills_json = json.dumps([s.strip() for s in skills_raw.split(",") if s.strip()])
    try:
        job.experience_required = max(0.0, float(request.form.get("experience_required") or job.experience_required))
    except ValueError:
        pass

    db.session.commit()
    log_activity(user.id, "Job Updated", f"Updated job '{job.title}'.")
    flash(f"Updated job '{job.title}'.", "success")
    return redirect(url_for("jobs_page"))


@app.route("/jobs/<int:job_id>/delete", methods=["POST"])
@login_required
def delete_job(job_id: int):
    user = get_current_user()
    job = db.session.get(Job, job_id)
    if job is None:
        abort(404)

    title = job.title
    db.session.delete(job)
    db.session.commit()
    log_activity(user.id, "Job Deleted", f"Deleted job '{title}'.")
    flash(f"Deleted job '{title}'.", "info")
    return redirect(url_for("jobs_page"))


# ---------------------------------------------------------------------------
# 8. Reports & Analytics
# ---------------------------------------------------------------------------


@app.route("/reports")
@login_required
def reports():
    user = get_current_user()
    candidates = Candidate.query.filter_by(user_id=user.id).order_by(Candidate.match_score.desc()).all()

    total_processed = len(candidates)
    shortlisted = sum(1 for c in candidates if c.status == "Shortlisted")
    rejected = sum(1 for c in candidates if c.status == "Rejected")
    pending = sum(1 for c in candidates if c.status == "Analyzed")
    avg_match = round(sum(c.match_score for c in candidates) / len(candidates), 1) if candidates else 0.0

    # Skills distribution
    skill_counts: dict[str, int] = {}
    for c in candidates:
        for sk in c.extracted_skills:
            skill_counts[sk] = skill_counts.get(sk, 0) + 1
    top_skills = sorted(skill_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    # Monthly screening activity
    monthly_counts: dict[str, int] = {}
    for c in candidates:
        m = c.screening_month or utc_month_key()
        monthly_counts[m] = monthly_counts.get(m, 0) + 1
    monthly_sorted = sorted(monthly_counts.items())

    return render_template(
        "reports.html",
        candidates=candidates,
        stats={
            "total_processed": total_processed,
            "shortlisted": shortlisted,
            "rejected": rejected,
            "pending": pending,
            "avg_match": avg_match,
        },
        top_skills_labels=[x[0] for x in top_skills],
        top_skills_values=[x[1] for x in top_skills],
        monthly_labels=[x[0] for x in monthly_sorted],
        monthly_values=[x[1] for x in monthly_sorted],
    )


@app.route("/reports/export/csv")
@login_required
def export_csv():
    user = get_current_user()
    scope = request.args.get("scope", "all")
    q = Candidate.query.filter_by(user_id=user.id)
    if scope == "shortlisted":
        q = q.filter_by(status="Shortlisted")
    candidates = q.order_by(Candidate.match_score.desc()).all()

    rows = [
        {
            "Rank": idx,
            "Candidate Name": c.full_name,
            "Email": c.email,
            "Phone": c.phone,
            "Applied Job Role": c.applied_job_role,
            "Experience (Yrs)": c.experience_years,
            "Match Score (%)": c.match_score,
            "Status": c.status,
            "Matching Skills": ", ".join(c.matching_skills),
            "Missing Skills": ", ".join(c.missing_skills),
            "Recommendation": c.recommendation,
            "Analyzed At": c.analyzed_at,
        }
        for idx, c in enumerate(candidates, 1)
    ]
    df = pd.DataFrame(rows) if rows else pd.DataFrame([{"Message": "No candidate records found"}])
    buf = StringIO()
    df.to_csv(buf, index=False)

    log_activity(user.id, "CSV Report Exported", f"Downloaded {scope} CSV report ({len(rows)} rows).")
    return Response(
        buf.getvalue().encode("utf-8-sig"),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=talentai_{scope}_report.csv"},
    )


@app.route("/reports/export/pdf")
@login_required
def export_pdf():
    user = get_current_user()
    scope = request.args.get("scope", "all")
    q = Candidate.query.filter_by(user_id=user.id)
    if scope == "shortlisted":
        q = q.filter_by(status="Shortlisted")
    candidates = q.order_by(Candidate.match_score.desc()).all()

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=28, rightMargin=28, topMargin=30, bottomMargin=28)
    styles = getSampleStyleSheet()
    title = "TalentAI – Shortlisted Candidates Report" if scope == "shortlisted" else "TalentAI – Candidate Screening & Ranking Report"
    story = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Paragraph(f"Generated: {utc_now_str()} | Company: {user.company_name} | Recruiter: {user.full_name}", styles["Normal"]),
        Spacer(1, 14),
    ]

    if candidates:
        data = [["Rank", "Candidate", "Applied Role", "Exp", "Match %", "Status", "Matching Skills"]]
        for idx, c in enumerate(candidates[:40], 1):
            data.append(
                [
                    str(idx),
                    c.full_name[:22],
                    c.applied_job_role[:22],
                    f"{c.experience_years}y",
                    f"{c.match_score}%",
                    c.status,
                    ", ".join(c.matching_skills)[:36] or "-",
                ]
            )
        tbl = Table(data, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e1b4b")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ]
            )
        )
        story.append(tbl)
    else:
        story.append(Paragraph("No candidate records available for this report.", styles["Normal"]))

    doc.build(story)
    log_activity(user.id, "PDF Report Exported", f"Downloaded {scope} PDF report ({len(candidates)} rows).")
    return Response(
        buf.getvalue(),
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=talentai_{scope}_report.pdf"},
    )


# ---------------------------------------------------------------------------
# 9. Settings & Profile
# ---------------------------------------------------------------------------


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    user = get_current_user()
    if request.method == "POST":
        action = request.form.get("action", "profile")
        if action == "profile":
            user.full_name = (request.form.get("full_name") or user.full_name).strip()
            user.company_name = (request.form.get("company_name") or user.company_name).strip()
            user.phone = (request.form.get("phone") or "").strip()
            user.notify_email = request.form.get("notify_email") == "on"
            user.notify_shortlist = request.form.get("notify_shortlist") == "on"
            user.notify_weekly = request.form.get("notify_weekly") == "on"
            db.session.commit()
            log_activity(user.id, "Profile Updated", "Updated personal information & notification settings.")
            flash("Personal information and notification preferences saved!", "success")
        elif action == "password":
            cur_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            confirm_pw = request.form.get("confirm_password") or ""
            if not check_password_hash(user.password_hash, cur_pw):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("settings"))
            if len(new_pw) < 6 or new_pw != confirm_pw:
                flash("New password must be 6+ characters and match confirmation.", "danger")
                return redirect(url_for("settings"))
            user.password_hash = generate_password_hash(new_pw)
            db.session.commit()
            log_activity(user.id, "Password Changed", "Account password updated.")
            flash("Password changed successfully!", "success")

        return redirect(url_for("settings"))

    return render_template("settings.html")


# ---------------------------------------------------------------------------
# 10. NEXORA AI Presentation Dashboard API Endpoints
# ---------------------------------------------------------------------------


def _presentation_user_id() -> int:
    user = get_current_user()
    if user:
        return user.id
    first_user = User.query.first()
    return first_user.id if first_user else 1


def _normalize_status(raw_status: str | None) -> str:
    if raw_status == "Shortlisted":
        return "Shortlisted"
    if raw_status == "Rejected":
        return "Rejected"
    return "Pending"


def _serialize_candidate(cand: Candidate, rank: int) -> dict:
    norm_status = _normalize_status(cand.status)
    if norm_status == "Shortlisted":
        decision = "Approved — Shortlisted for Interview"
    elif norm_status == "Rejected":
        decision = "Declined — Not Shortlisted"
    elif cand.match_score >= 75:
        decision = "Pending Review (AI Suggests Shortlist)"
    elif cand.match_score >= 55:
        decision = "Pending Technical Evaluation"
    else:
        decision = "Pending Review (Skill Gap Detected)"

    return {
        "id": cand.id,
        "rank": rank,
        "full_name": cand.full_name,
        "email": cand.email,
        "phone": cand.phone,
        "education": cand.education,
        "work_experience": cand.work_experience,
        "experience_years": cand.experience_years,
        "technical_skills": cand.technical_skills,
        "extracted_skills": cand.extracted_skills,
        "required_skills": cand.required_skills,
        "matching_skills": cand.matching_skills,
        "missing_skills": cand.missing_skills,
        "match_score": round(float(cand.match_score or 0.0), 1),
        "tfidf_score": round(float(cand.tfidf_score or 0.0), 1),
        "skill_score": round(float(cand.skill_score or 0.0), 1),
        "experience_score": round(float(cand.experience_score or 0.0), 1),
        "ai_summary": cand.ai_summary,
        "recommendation": cand.recommendation,
        "status": norm_status,
        "shortlist_decision": decision,
        "applied_job_role": cand.applied_job_role,
        "original_filename": cand.original_filename,
        "file_type": cand.file_type,
        "analyzed_at": cand.analyzed_at,
    }


def build_dashboard_payload(
    page: int = 1,
    per_page: int = 20,
    status_filter: str = "ALL",
    search_q: str = "",
) -> dict:
    page = max(1, int(page or 1))
    per_page = max(1, min(100, int(per_page or 20)))
    status_filter = (status_filter or "ALL").strip()
    search_q = (search_q or "").strip().lower()

    total = db.session.query(func.count(Candidate.id)).scalar() or 0
    shortlisted = db.session.query(func.count(Candidate.id)).filter(Candidate.status == "Shortlisted").scalar() or 0
    rejected = db.session.query(func.count(Candidate.id)).filter(Candidate.status == "Rejected").scalar() or 0
    pending = max(0, total - shortlisted - rejected)
    avg_raw = db.session.query(func.avg(Candidate.match_score)).scalar()
    avg_score = round(float(avg_raw), 1) if avg_raw is not None else 0.0

    # Compute global rank map (id -> 1-based rank) efficiently
    ordered_ids = [
        row[0]
        for row in db.session.query(Candidate.id)
        .order_by(Candidate.match_score.desc(), Candidate.analyzed_at.desc())
        .all()
    ]
    rank_map = {cid: idx + 1 for idx, cid in enumerate(ordered_ids)}

    base_q = Candidate.query
    if status_filter == "Shortlisted":
        base_q = base_q.filter(Candidate.status == "Shortlisted")
    elif status_filter == "Rejected":
        base_q = base_q.filter(Candidate.status == "Rejected")
    elif status_filter == "Pending":
        base_q = base_q.filter(Candidate.status.notin_(["Shortlisted", "Rejected"]))

    if search_q:
        like_pat = f"%{search_q}%"
        base_q = base_q.filter(
            db.or_(
                func.lower(Candidate.full_name).like(like_pat),
                func.lower(Candidate.email).like(like_pat),
                func.lower(Candidate.applied_job_role).like(like_pat),
                func.lower(Candidate.original_filename).like(like_pat),
            )
        )

    total_filtered = base_q.count()
    total_pages = max(1, (total_filtered + per_page - 1) // per_page)
    if page > total_pages:
        page = total_pages

    page_rows = (
        base_q.order_by(Candidate.match_score.desc(), Candidate.analyzed_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )
    serialized = [_serialize_candidate(c, rank_map.get(c.id, 0)) for c in page_rows]

    top_rows = (
        Candidate.query.order_by(Candidate.match_score.desc(), Candidate.analyzed_at.desc())
        .limit(8)
        .all()
    )
    top_candidates = [_serialize_candidate(c, rank_map.get(c.id, idx + 1)) for idx, c in enumerate(top_rows)]

    jobs = [
        {
            "id": j.id,
            "title": j.title,
            "company_name": j.company_name,
            "required_skills": j.required_skills,
            "experience_required": j.experience_required,
            "description": j.description,
        }
        for j in Job.query.order_by(Job.id.asc()).all()
    ]

    return {
        "stats": {
            "total_uploaded": total,
            "total_analyzed": total,
            "shortlisted": shortlisted,
            "rejected": rejected,
            "pending": pending,
            "avg_match_score": avg_score,
        },
        "candidates": serialized,
        "top_candidates": top_candidates,
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total_items": total_filtered,
            "total_pages": total_pages,
        },
        "jobs": jobs,
    }


@app.route("/api/dashboard", methods=["GET"])
def api_dashboard():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 20, type=int)
    status_filter = request.args.get("status", "ALL")
    search_q = request.args.get("q", "")
    return jsonify(build_dashboard_payload(page=page, per_page=per_page, status_filter=status_filter, search_q=search_q))


@app.route("/api/analyze", methods=["POST"])
def api_analyze_resume():
    if "resume" not in request.files:
        return jsonify({"error": "Please select a PDF, DOCX, or TXT resume file to upload."}), 400

    file_obj = request.files["resume"]
    if not file_obj or not file_obj.filename:
        return jsonify({"error": "No resume file selected."}), 400

    if not allowed_file(file_obj.filename):
        return jsonify({"error": "Unsupported file format. Please upload PDF, DOCX, DOC, or TXT."}), 400

    req_skills_raw = (request.form.get("required_skills") or "").strip()
    required_skills = [s.strip() for s in re.split(r"[,;\n]+", req_skills_raw) if s.strip()]
    if not required_skills:
        return jsonify({"error": "Please enter at least one required job skill (comma-separated)."}), 400

    job_role = (request.form.get("job_role") or "").strip() or "Target Position"
    job_description = (request.form.get("job_description") or "").strip() or f"{job_role} requiring {', '.join(required_skills)}"
    try:
        req_exp = float(request.form.get("experience_required") or 1.0)
    except ValueError:
        req_exp = 1.0

    safe_name = secure_filename(file_obj.filename) or "resume.pdf"
    ext = safe_name.rsplit(".", 1)[1].lower()
    stored_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    dest_path = UPLOAD_DIR / stored_name
    file_obj.save(str(dest_path))

    if dest_path.stat().st_size > MAX_FILE_SIZE_BYTES:
        dest_path.unlink(missing_ok=True)
        return jsonify({"error": "File exceeds the 10 MB size limit."}), 400

    raw_text = extract_resume_text(dest_path, ext)
    if not raw_text.strip():
        dest_path.unlink(missing_ok=True)
        return jsonify({"error": "Could not extract readable text from the uploaded resume."}), 400

    analysis = analyze_resume_against_job(
        raw_text=raw_text,
        job_role=job_role,
        required_skills=required_skills,
        job_description=job_description,
        req_experience=req_exp,
    )

    cand = upsert_candidate_record(
        user_id=_presentation_user_id(),
        job_role=job_role,
        required_skills=required_skills,
        analysis=analysis,
        original_filename=safe_name,
        stored_filename=stored_name,
        file_type=ext.upper(),
        raw_text=raw_text,
    )
    db.session.commit()

    payload = build_dashboard_payload()
    created = next((c for c in payload["candidates"] if c["id"] == cand.id), None)
    return jsonify({"message": "Resume analyzed successfully.", "candidate": created, "dashboard": payload}), 201


@app.route("/api/candidate/<candidate_id>/status", methods=["POST"])
def api_update_candidate_status(candidate_id: str):
    cand = db.session.get(Candidate, candidate_id)
    if not cand:
        return jsonify({"error": "Candidate not found."}), 404

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip()
    if new_status not in ("Shortlisted", "Rejected", "Pending"):
        return jsonify({"error": "Status must be Shortlisted, Rejected, or Pending."}), 400

    cand.status = new_status
    db.session.commit()
    return jsonify({"message": f"Candidate marked as {new_status}.", "dashboard": build_dashboard_payload()})


@app.route("/api/candidate/<candidate_id>", methods=["DELETE"])
def api_delete_candidate(candidate_id: str):
    cand = db.session.get(Candidate, candidate_id)
    if not cand:
        return jsonify({"error": "Candidate not found."}), 404

    stored_path = UPLOAD_DIR / cand.stored_filename
    if stored_path.exists():
        stored_path.unlink(missing_ok=True)
    db.session.delete(cand)
    db.session.commit()
    return jsonify({"message": "Candidate removed.", "dashboard": build_dashboard_payload()})


@app.route("/api/load-samples", methods=["POST"])
def api_load_samples():
    if not SAMPLE_RESUMES_DIR.exists():
        return jsonify({"error": "Sample resumes directory not found."}), 404

    existing_names = {c.original_filename for c in Candidate.query.all()}
    default_skills = ["Python", "Machine Learning", "NLP", "Flask", "SQL", "Docker", "AWS"]
    added = 0

    for sample_file in sorted(SAMPLE_RESUMES_DIR.iterdir()):
        if not sample_file.is_file() or not allowed_file(sample_file.name):
            continue
        if sample_file.name in existing_names:
            continue

        ext = sample_file.suffix.lstrip(".").lower()
        stored_name = f"{uuid.uuid4().hex[:12]}_{secure_filename(sample_file.name)}"
        dest_path = UPLOAD_DIR / stored_name
        shutil.copy2(sample_file, dest_path)

        raw_text = extract_resume_text(dest_path, ext)
        if not raw_text.strip():
            dest_path.unlink(missing_ok=True)
            continue

        analysis = analyze_resume_against_job(
            raw_text=raw_text,
            job_role="AI / Machine Learning Engineer",
            required_skills=default_skills,
            job_description="AI & Machine Learning engineering role using Python, NLP, Flask, SQL, Docker, and AWS.",
            req_experience=2.0,
        )
        cand = upsert_candidate_record(
            user_id=_presentation_user_id(),
            job_role="AI / Machine Learning Engineer",
            required_skills=default_skills,
            analysis=analysis,
            original_filename=sample_file.name,
            stored_filename=stored_name,
            file_type=ext.upper(),
            raw_text=raw_text,
        )
        added += 1

    db.session.commit()
    return jsonify({"message": f"Loaded {added} sample resume(s).", "dashboard": build_dashboard_payload()})


@app.route("/api/clear-all", methods=["POST"])
def api_clear_all():
    """Clear all candidate screening results, bulk batches, and uploaded resume files."""
    try:
        candidates = Candidate.query.all()
        for cand in candidates:
            if cand.stored_filename:
                stored_path = UPLOAD_DIR / cand.stored_filename
                if stored_path.exists():
                    stored_path.unlink(missing_ok=True)

        bulk_items = BulkItem.query.all()
        for item in bulk_items:
            if item.stored_filename:
                item_path = UPLOAD_DIR / item.stored_filename
                if item_path.exists():
                    item_path.unlink(missing_ok=True)

        BulkItem.query.delete()
        BulkBatch.query.delete()
        Candidate.query.delete()
        db.session.commit()

        if UPLOAD_DIR.exists():
            for entry in UPLOAD_DIR.iterdir():
                if entry.is_file() and entry.name != ".gitkeep":
                    entry.unlink(missing_ok=True)

        return jsonify({
            "message": "All selected resumes and screening data cleared.",
            "dashboard": build_dashboard_payload(),
        })
    except Exception as exc:
        db.session.rollback()
        return jsonify({"error": f"Failed to clear screening data: {exc}"}), 500


# ---------------------------------------------------------------------------
# 8. Bulk Resume Upload & Background Batch Processing (up to 1,000 resumes)
# ---------------------------------------------------------------------------

_bulk_worker_lock = threading.Lock()
_active_batch_workers: set[str] = set()


def ensure_batch_worker(batch_id: str) -> None:
    """Start a background worker thread for batch_id if one is not already active."""
    with _bulk_worker_lock:
        if batch_id in _active_batch_workers:
            return
        _active_batch_workers.add(batch_id)

    t = threading.Thread(target=_run_bulk_batch_worker, args=(batch_id,), daemon=True)
    t.start()


def _run_bulk_batch_worker(batch_id: str) -> None:
    """Process queued BulkItems in small batches without blocking the Flask server."""
    idle_cycles = 0
    try:
        with app.app_context():
            while True:
                batch = db.session.get(BulkBatch, batch_id)
                if not batch:
                    break

                queued_items = (
                    BulkItem.query.filter_by(batch_id=batch_id, status="queued")
                    .order_by(BulkItem.created_at.asc(), BulkItem.id.asc())
                    .limit(BULK_BATCH_SIZE)
                    .all()
                )

                if not queued_items:
                    if batch.upload_finished:
                        failed_cnt = BulkItem.query.filter_by(batch_id=batch_id, status="failed").count()
                        batch.status = "completed_with_errors" if failed_cnt > 0 else "completed"
                        batch.completed_at = utc_now_str()
                        db.session.commit()
                        break
                    idle_cycles += 1
                    if idle_cycles > 480:  # ~120s safety timeout if client disconnected mid-upload
                        batch.upload_finished = True
                        batch.status = "completed_with_errors"
                        batch.completed_at = utc_now_str()
                        db.session.commit()
                        break
                    time.sleep(0.25)
                    continue

                idle_cycles = 0
                if batch.status == "uploading":
                    batch.status = "processing"
                    db.session.commit()

                req_skills = _safe_list(batch.required_skills_json)
                job_role = batch.job_role or "Target Position"
                job_desc = batch.job_description or f"{job_role} requiring {', '.join(req_skills)}"
                req_exp = float(batch.experience_required or 1.0)
                owner_id = batch.user_id

                item_ids = [it.id for it in queued_items]
                for item_id in item_ids:
                    item = db.session.get(BulkItem, item_id)
                    if not item or item.status != "queued":
                        continue

                    item.status = "processing"
                    item.updated_at = utc_now_str()
                    db.session.commit()

                    try:
                        if not item.stored_filename:
                            raise ValueError("Uploaded file is missing on server.")
                        dest_path = UPLOAD_DIR / item.stored_filename
                        if not dest_path.exists():
                            raise FileNotFoundError("Stored resume file not found on disk.")

                        ext = item.original_filename.rsplit(".", 1)[-1].lower()
                        if ext not in BULK_ALLOWED_EXTENSIONS:
                            raise ValueError(f"Unsupported format '.{ext}'. Only PDF and DOCX are supported.")

                        raw_text = extract_resume_text(dest_path, ext)
                        if not raw_text.strip():
                            raise ValueError("Could not extract readable text from resume (scanned/empty file).")

                        analysis = analyze_resume_against_job(
                            raw_text=raw_text,
                            job_role=job_role,
                            required_skills=req_skills,
                            job_description=job_desc,
                            req_experience=req_exp,
                        )

                        cand = upsert_candidate_record(
                            user_id=owner_id,
                            job_role=job_role,
                            required_skills=req_skills,
                            analysis=analysis,
                            original_filename=item.original_filename,
                            stored_filename=item.stored_filename,
                            file_type=ext.upper(),
                            raw_text=raw_text,
                        )
                        db.session.flush()

                        item.candidate_id = cand.id
                        item.status = "analyzed"
                        item.error_message = ""
                        item.updated_at = utc_now_str()
                        db.session.commit()
                    except Exception as exc:
                        db.session.rollback()
                        failed_item = db.session.get(BulkItem, item_id)
                        if failed_item:
                            failed_item.status = "failed"
                            failed_item.error_message = str(exc)[:300]
                            failed_item.retryable = bool(
                                failed_item.stored_filename and (UPLOAD_DIR / failed_item.stored_filename).exists()
                            )
                            failed_item.updated_at = utc_now_str()
                            db.session.commit()
    finally:
        with app.app_context():
            db.session.remove()
        with _bulk_worker_lock:
            _active_batch_workers.discard(batch_id)


@app.route("/api/bulk/start", methods=["POST"])
def api_bulk_start():
    data = request.get_json(silent=True) or {}
    try:
        total_selected = int(data.get("total_selected") or 0)
    except (TypeError, ValueError):
        total_selected = 0

    if total_selected < 1:
        return jsonify({"error": "Please select at least 1 PDF or DOCX resume."}), 400
    if total_selected > BULK_MAX_RESUMES:
        return jsonify({"error": f"Maximum {BULK_MAX_RESUMES} resumes allowed per batch."}), 400

    req_skills_raw = (data.get("required_skills") or "").strip()
    required_skills = [s.strip() for s in re.split(r"[,;\n]+", req_skills_raw) if s.strip()]
    if not required_skills:
        return jsonify({"error": "Please enter at least one required job skill (comma-separated)."}), 400

    job_role = (data.get("job_role") or "").strip() or "Target Position"
    job_description = (data.get("job_description") or "").strip() or f"{job_role} requiring {', '.join(required_skills)}"
    try:
        req_exp = max(0.0, float(data.get("experience_required") or 1.0))
    except (TypeError, ValueError):
        req_exp = 1.0

    batch = BulkBatch(
        user_id=_presentation_user_id(),
        job_role=job_role,
        required_skills_json=json.dumps(required_skills),
        job_description=job_description,
        experience_required=req_exp,
        total_selected=total_selected,
        upload_finished=False,
        status="uploading",
    )
    db.session.add(batch)
    db.session.commit()

    return jsonify({"batch_id": batch.id, "max_resumes": BULK_MAX_RESUMES}), 201


@app.route("/api/bulk/<batch_id>/upload", methods=["POST"])
def api_bulk_upload_chunk(batch_id: str):
    batch = db.session.get(BulkBatch, batch_id)
    if not batch:
        return jsonify({"error": "Bulk batch not found."}), 404

    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No files provided in chunk."}), 400

    existing_count = BulkItem.query.filter_by(batch_id=batch_id).count()
    if existing_count + len(files) > BULK_MAX_RESUMES:
        return jsonify({"error": f"Batch limit of {BULK_MAX_RESUMES} resumes exceeded."}), 400

    existing_names = {
        row[0].lower()
        for row in db.session.query(BulkItem.original_filename).filter_by(batch_id=batch_id).all()
    }

    uploaded_count = 0
    skipped_duplicates = 0
    failed_validation = 0

    for fs in files:
        orig_name = (fs.filename or "").strip()
        if not orig_name:
            continue

        if orig_name.lower() in existing_names:
            skipped_duplicates += 1
            continue
        existing_names.add(orig_name.lower())

        ext = orig_name.rsplit(".", 1)[-1].lower() if "." in orig_name else ""
        if ext not in BULK_ALLOWED_EXTENSIONS:
            db.session.add(
                BulkItem(
                    batch_id=batch_id,
                    original_filename=orig_name,
                    stored_filename="",
                    file_size=0,
                    status="failed",
                    error_message=f"Unsupported format '.{ext or 'unknown'}'. Only PDF and DOCX are supported.",
                    retryable=False,
                )
            )
            failed_validation += 1
            continue

        safe_name = secure_filename(orig_name) or f"resume.{ext}"
        stored_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
        dest_path = UPLOAD_DIR / stored_name
        fs.save(str(dest_path))

        size_bytes = dest_path.stat().st_size if dest_path.exists() else 0
        if size_bytes <= 0 or size_bytes > MAX_FILE_SIZE_BYTES:
            dest_path.unlink(missing_ok=True)
            reason = "File is empty (0 bytes)." if size_bytes <= 0 else "File exceeds the 10 MB size limit."
            db.session.add(
                BulkItem(
                    batch_id=batch_id,
                    original_filename=orig_name,
                    stored_filename="",
                    file_size=size_bytes,
                    status="failed",
                    error_message=reason,
                    retryable=False,
                )
            )
            failed_validation += 1
            continue

        db.session.add(
            BulkItem(
                batch_id=batch_id,
                original_filename=orig_name,
                stored_filename=stored_name,
                file_size=size_bytes,
                status="queued",
                retryable=True,
            )
        )
        uploaded_count += 1

    db.session.commit()
    ensure_batch_worker(batch_id)

    return jsonify(
        {
            "uploaded": uploaded_count,
            "skipped_duplicates": skipped_duplicates,
            "failed_validation": failed_validation,
        }
    )


@app.route("/api/bulk/<batch_id>/finalize", methods=["POST"])
def api_bulk_finalize(batch_id: str):
    batch = db.session.get(BulkBatch, batch_id)
    if not batch:
        return jsonify({"error": "Bulk batch not found."}), 404

    actual_items = BulkItem.query.filter_by(batch_id=batch_id).count()
    batch.total_selected = actual_items
    batch.upload_finished = True
    if batch.status == "uploading":
        batch.status = "processing"
    db.session.commit()

    ensure_batch_worker(batch_id)
    return jsonify({"status": batch.status, "total_selected": batch.total_selected})


@app.route("/api/bulk/<batch_id>/status", methods=["GET"])
def api_bulk_status(batch_id: str):
    batch = db.session.get(BulkBatch, batch_id)
    if not batch:
        return jsonify({"error": "Bulk batch not found."}), 404

    rows = (
        db.session.query(BulkItem.status, func.count(BulkItem.id))
        .filter(BulkItem.batch_id == batch_id)
        .group_by(BulkItem.status)
        .all()
    )
    counts = {st: cnt for st, cnt in rows}
    uploaded_successfully = (
        db.session.query(func.count(BulkItem.id))
        .filter(BulkItem.batch_id == batch_id, BulkItem.stored_filename != "")
        .scalar()
        or 0
    )

    total_selected = batch.total_selected or 0
    currently_processing = counts.get("processing", 0)
    analyzed_successfully = counts.get("analyzed", 0)
    failed = counts.get("failed", 0)
    done_count = analyzed_successfully + failed
    remaining = max(0, total_selected - done_count)
    percent_complete = round((done_count / total_selected) * 100, 1) if total_selected > 0 else 0.0

    failed_rows = (
        BulkItem.query.filter_by(batch_id=batch_id, status="failed")
        .order_by(BulkItem.updated_at.desc())
        .all()
    )
    failed_items = [
        {
            "id": it.id,
            "original_filename": it.original_filename,
            "error_message": it.error_message,
            "retryable": bool(it.retryable),
        }
        for it in failed_rows
    ]

    return jsonify(
        {
            "batch_id": batch.id,
            "batch_status": batch.status,
            "upload_finished": bool(batch.upload_finished),
            "total_selected": total_selected,
            "uploaded_successfully": uploaded_successfully,
            "currently_processing": currently_processing,
            "analyzed_successfully": analyzed_successfully,
            "failed": failed,
            "remaining": remaining,
            "percent_complete": min(100.0, percent_complete),
            "failed_items": failed_items,
        }
    )


@app.route("/api/bulk/<batch_id>/retry", methods=["POST"])
def api_bulk_retry(batch_id: str):
    batch = db.session.get(BulkBatch, batch_id)
    if not batch:
        return jsonify({"error": "Bulk batch not found."}), 404

    data = request.get_json(silent=True) or {}
    item_id = (data.get("item_id") or "").strip()

    q = BulkItem.query.filter_by(batch_id=batch_id, status="failed", retryable=True)
    if item_id:
        q = q.filter_by(id=item_id)

    items_to_retry = q.all()
    retried_count = 0
    for it in items_to_retry:
        if it.stored_filename and (UPLOAD_DIR / it.stored_filename).exists():
            it.status = "queued"
            it.error_message = ""
            it.updated_at = utc_now_str()
            retried_count += 1

    if retried_count > 0:
        batch.upload_finished = True
        batch.status = "processing"
        batch.completed_at = ""
        db.session.commit()
        ensure_batch_worker(batch_id)

    return jsonify({"retried_count": retried_count})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
