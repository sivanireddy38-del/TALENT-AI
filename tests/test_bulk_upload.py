from io import BytesIO
from pathlib import Path
import time

import docx
import pymupdf as fitz
import pytest

import app as nexora_app


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes(text: str) -> bytes:
    d = docx.Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_talentai.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(nexora_app, "UPLOAD_DIR", upload_dir)
    nexora_app.app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_file.as_posix()}"
    nexora_app.app.config["TESTING"] = True

    with nexora_app.app.app_context():
        nexora_app.db.drop_all()
        nexora_app.seed_database()

    with nexora_app.app.test_client() as test_client:
        yield test_client

    with nexora_app.app.app_context():
        nexora_app.db.session.remove()
        nexora_app.db.drop_all()


def test_bulk_start_validation(client):
    # Reject 0 files
    r0 = client.post("/api/bulk/start", json={"total_selected": 0, "required_skills": "Python"})
    assert r0.status_code == 400

    # Reject > 1,000 files
    r1001 = client.post("/api/bulk/start", json={"total_selected": 1001, "required_skills": "Python"})
    assert r1001.status_code == 400
    assert "1000" in r1001.get_json()["error"]

    # Reject missing skills
    r_no_sk = client.post("/api/bulk/start", json={"total_selected": 2, "required_skills": ""})
    assert r_no_sk.status_code == 400


def test_bulk_upload_processing_ranking_pagination_and_retry(client):
    # 1. Start batch with 4 selected files (PDF, DOCX, duplicate PDF, unsupported TXT)
    start_res = client.post(
        "/api/bulk/start",
        json={
            "job_role": "AI / Machine Learning Engineer",
            "required_skills": "Python, Machine Learning, NLP, Flask, SQL, Docker",
            "experience_required": 2,
            "total_selected": 4,
        },
    )
    assert start_res.status_code == 201
    batch_id = start_res.get_json()["batch_id"]

    pdf_resume = _make_pdf_bytes(
        "Aarav Mehta\naarav.mehta@example.com\n+91 9876543210\n"
        "B.Tech Computer Science\n4 years experience\n"
        "Skills: Python, Machine Learning, NLP, Flask, SQL, Docker"
    )
    docx_resume = _make_docx_bytes(
        "Priya Sharma\npriya.sharma@example.com\n+91 9123456789\n"
        "M.Sc Data Science\n2 years experience\n"
        "Skills: Python, SQL"
    )

    # 2. Upload chunk with 1 PDF, 1 DOCX, 1 duplicate PDF filename, 1 unsupported TXT
    up_res = client.post(
        f"/api/bulk/{batch_id}/upload",
        data={
            "files": [
                (BytesIO(pdf_resume), "aarav_mehta.pdf"),
                (BytesIO(docx_resume), "priya_sharma.docx"),
                (BytesIO(pdf_resume), "aarav_mehta.pdf"),  # duplicate
                (BytesIO(b"plain text"), "notes.txt"),  # unsupported
            ]
        },
        content_type="multipart/form-data",
    )
    assert up_res.status_code == 200
    up_json = up_res.get_json()
    assert up_json["uploaded"] == 2
    assert up_json["skipped_duplicates"] == 1
    assert up_json["failed_validation"] == 1

    # 3. Finalize upload
    fin_res = client.post(f"/api/bulk/{batch_id}/finalize")
    assert fin_res.status_code == 200

    # 4. Poll until background worker completes
    status_data = None
    for _ in range(40):
        st_res = client.get(f"/api/bulk/{batch_id}/status")
        assert st_res.status_code == 200
        status_data = st_res.get_json()
        if status_data["batch_status"] in ("completed", "completed_with_errors"):
            break
        time.sleep(0.15)

    assert status_data is not None
    assert status_data["batch_status"] == "completed_with_errors"
    assert status_data["analyzed_successfully"] == 2
    assert status_data["failed"] == 1
    assert status_data["remaining"] == 0
    assert status_data["percent_complete"] == 100.0
    assert len(status_data["failed_items"]) == 1
    assert status_data["failed_items"][0]["retryable"] is False

    # 5. Verify dashboard stats, ranking, and pagination
    dash_res = client.get("/api/dashboard?page=1&per_page=1&status=ALL")
    assert dash_res.status_code == 200
    dash = dash_res.get_json()
    assert dash["stats"]["total_uploaded"] == 2
    assert dash["stats"]["total_analyzed"] == 2
    assert dash["stats"]["shortlisted"] == 1
    assert dash["stats"]["rejected"] == 1
    assert dash["stats"]["pending"] == 0
    assert dash["stats"]["avg_match_score"] > 0
    assert dash["pagination"]["total_items"] == 2
    assert dash["pagination"]["total_pages"] == 2
    assert len(dash["candidates"]) == 1
    assert dash["candidates"][0]["full_name"] == "Aarav Mehta"
    assert dash["candidates"][0]["status"] == "Shortlisted"
    assert dash["candidates"][0]["rank"] == 1

    # Page 2 should have Priya Sharma (lower match score, rank #2)
    dash_p2 = client.get("/api/dashboard?page=2&per_page=1&status=ALL").get_json()
    assert len(dash_p2["candidates"]) == 1
    assert dash_p2["candidates"][0]["full_name"] == "Priya Sharma"
    assert dash_p2["candidates"][0]["status"] == "Rejected"
    assert dash_p2["candidates"][0]["rank"] == 2

    assert nexora_app.classify_match_score(75.0) == "Shortlisted"
    assert nexora_app.classify_match_score(74.9) == "Pending"
    assert nexora_app.classify_match_score(50.0) == "Pending"
    assert nexora_app.classify_match_score(49.9) == "Rejected"

    # 6. Simulate a retryable failure and verify /retry re-processes it
    with nexora_app.app.app_context():
        item = nexora_app.BulkItem.query.filter_by(batch_id=batch_id, original_filename="priya_sharma.docx").first()
        item.status = "failed"
        item.error_message = "Simulated transient error"
        item.retryable = True
        nexora_app.db.session.commit()
        retry_item_id = item.id

    retry_res = client.post(f"/api/bulk/{batch_id}/retry", json={"item_id": retry_item_id})
    assert retry_res.status_code == 200
    assert retry_res.get_json()["retried_count"] == 1

    for _ in range(40):
        st_after = client.get(f"/api/bulk/{batch_id}/status").get_json()
        if st_after["batch_status"] in ("completed", "completed_with_errors") and st_after["analyzed_successfully"] == 2:
            break
        time.sleep(0.15)

    assert st_after["analyzed_successfully"] == 2
