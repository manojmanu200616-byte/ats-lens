"""Flask backend for ATS Lens — Reverse-Engineered Multi-ATS Workbench."""

from __future__ import annotations

import io
import os
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from flask import Flask, jsonify, request, send_from_directory

from ats_engine import ENGINE_SPECS, SYNONYM_MAP, analyze_resume
from auth_db import AuthStore
from interview_engine import build_interview_plan, evaluate_answer, list_designations, summarize_interview
from unstop_jobs import recommend_unstop_jobs
from url_inspector import inspect_website

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SESSION_COOKIE = "ats_lens_session"

app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
auth_store = AuthStore(BASE_DIR / "ats_lens.db")
INTERVIEW_SESSIONS: dict[str, dict[str, Any]] = {}


@app.after_request
def _no_cache_static(response: Any) -> Any:
    if request.path == "/" or request.path.endswith((".js", ".css", ".html")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


def _current_user() -> dict[str, Any] | None:
    token = request.cookies.get(SESSION_COOKIE)
    return auth_store.get_user_by_token(token)


SAMPLES: list[dict[str, str]] = [
    {
        "id": "fullstack-ai",
        "label": "Senior Full-Stack & AI Engineer",
        "job_title": "Senior Full-Stack Engineer (AI Platform)",
        "jd": """Senior Full-Stack Engineer (AI Platform)
Required Qualifications:
- 4+ years building production web applications with TypeScript, React, Next.js, and Node.js or Python (FastAPI).
- Deep experience with PostgreSQL, Redis, REST APIs, and Docker/Kubernetes deployments on AWS.
- Experience integrating Large Language Models (LLMs), RAG pipelines, and streaming WebSockets.
- Strong ownership, cross-functional collaboration, and system design skills.
Preferred:
- Experience with Three.js, WebGL, CI/CD with GitHub Actions, and OpenTelemetry observability.""",
        "resume": """ALEXANDER CHEN
alex.chen@proton.me | (415) 890-3412 | linkedin.com/in/alexchen-dev | github.com/alexchen

SUMMARY
Senior Full-Stack Engineer with 5+ years architecting low-latency React, TypeScript, and Python platforms on AWS.

EXPERIENCE
Staff-Track Full-Stack Engineer — Orbital Labs | Jan 2023 - Present
- Architected a streaming LLM & RAG evaluation workbench using Next.js, TypeScript, FastAPI, and WebSockets, serving 45k+ daily requests at 99.95% uptime.
- Reduced PostgreSQL and Redis query latency by 62% by redesigning composite indexes and caching layers.
- Automated Docker and Kubernetes CI/CD pipelines via GitHub Actions on AWS EKS, cutting deploy time from 28 mins to 4 mins.
- Led cross-functional architecture reviews across 3 product squads, mentoring 4 junior engineers.

Software Engineer — NovaGrid | Jun 2020 - Dec 2022
- Built interactive WebGL and Three.js telemetry dashboards in React, improving operator triage speed by 38%.
- Developed REST API microservices in Node.js and Python handling 1.2M daily webhook events.

SKILLS
TypeScript, JavaScript, React, Next.js, Node.js, Python, FastAPI, PostgreSQL, Redis, Docker, Kubernetes, AWS, GitHub Actions, WebSockets, Three.js, WebGL, LLMs, RAG, System Design

EDUCATION
B.S. in Computer Science — University of California, San Diego | 2016 - 2020""",
    },
    {
        "id": "backend-systems",
        "label": "Distributed Systems Engineer",
        "job_title": "Senior Backend Systems Engineer",
        "jd": """Senior Backend Systems Engineer
Requirements:
- Strong proficiency in Go, Python, or Rust for high-throughput microservices and gRPC APIs.
- Production experience with Kafka, PostgreSQL, Redis, Kubernetes, Terraform, and AWS or GCP.
- Track record improving latency, reliability, Prometheus/Grafana observability, and incident response.
Nice to have:
- ClickHouse or Snowflake pipelines, GraphQL federation.""",
        "resume": """MAYA PATEL
maya.patel@gmail.com | +1 650-555-0194 | github.com/mayapatel

EXPERIENCE
Backend Engineer — Streamline Cloud | Mar 2021 - Present
- Engineered Go and gRPC ingestion services processing 18k req/s via Kafka with p99 latency under 14ms.
- Migrated legacy monolith databases to PostgreSQL and Redis clusters using Terraform on AWS, saving $140k annually.
- Implemented Prometheus and Grafana SLO alerting that cut MTTR by 47%.

Junior Developer — CoreBit | Jul 2019 - Feb 2021
- Responsible for working on Python REST APIs and helping with SQL migrations.
- Participated in agile sprints and wrote unit tests with pytest.

SKILLS
Go, Python, gRPC, Kafka, PostgreSQL, Redis, Kubernetes, Docker, Terraform, AWS, Prometheus, Grafana, Linux

EDUCATION
B.Tech in Computer Engineering | 2015 - 2019""",
    },
    {
        "id": "ats-risk-example",
        "label": "Unoptimized Resume (ATS Risk Demo)",
        "job_title": "Frontend Design Engineer",
        "jd": """Frontend Design Engineer
Required:
- Expert in React, TypeScript, Tailwind CSS, Three.js, WebGL, and Anime.js or GSAP animations.
- Experience with Figma design systems, Playwright testing, and CI/CD.
- Strong product sense and communication.""",
        "resume": """JORDAN LEE
Portfolio available upon request

ABOUT ME
Dynamic, hardworking, passionate team player and rockstar self-starter who thinks outside the box.

WORK HISTORY
Creative Technologist at Studio X (2022 - 2024)
- Helped with building websites and worked on interactive layouts.
- Duties included talking to clients and making things look modern with HTML and CSS.
- Responsible for fixing bugs in JavaScript.

SCHOOL
Art & Design Institute""",
    },
]


def _extract_docx_text(raw_bytes: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
            line = "".join(texts).strip()
            if line:
                paragraphs.append(line)
    return "\n".join(paragraphs)


def _extract_pdf_fallback(raw_bytes: bytes) -> str:
    """Lightweight pure-Python PDF text-stream extractor fallback."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw_bytes, re.S):
        stream_data = match.group(1)
        try:
            decompressed = zlib.decompress(stream_data)
        except Exception:
            decompressed = stream_data
        # Extract literal strings inside PDF Tj / TJ operators
        for lit in re.findall(rb"\(([^()]{1,240})\)\s*(?:Tj|'|\"|TJ)", decompressed):
            try:
                txt = lit.decode("utf-8", errors="ignore")
                txt = txt.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
                if any(c.isalnum() for c in txt):
                    chunks.append(txt)
            except Exception:
                continue
    return " ".join(chunks)


@app.get("/")
def index() -> Any:
    return send_from_directory(str(STATIC_DIR), "index.html")


@app.get("/api/engines")
def get_engines() -> Any:
    return jsonify({
        "engines": ENGINE_SPECS,
        "synonym_sample": dict(list(SYNONYM_MAP.items())[:18]),
    })


@app.get("/api/samples")
def get_samples() -> Any:
    return jsonify({"samples": SAMPLES})


@app.post("/api/analyze")
def post_analyze() -> Any:
    payload = request.get_json(silent=True) or {}
    resume_text = str(payload.get("resume_text", "")).strip()
    jd_text = str(payload.get("jd_text", "")).strip()
    job_title = str(payload.get("job_title", "")).strip()
    layout_hints = payload.get("layout_hints") or {}
    custom_weights = payload.get("custom_weights")

    if not resume_text or not jd_text:
        return jsonify({"error": "Both resume_text and jd_text are required."}), 400

    result = analyze_resume(
        resume_text=resume_text,
        jd_text=jd_text,
        job_title=job_title,
        layout_hints=layout_hints,
        custom_weights=custom_weights,
    )
    user = _current_user()
    if user:
        auth_store.record_audit(
            user_id=user["id"],
            job_title=result["reverse_engineering_trace"]["target_title"] or job_title,
            overall_score=result["overall_score"],
            ceiling_score=result["improvement_potential"]["projected_ceiling"],
            word_count=result["parser_simulation"]["word_count"],
        )
    return jsonify(result)


@app.post("/api/unstop-jobs")
def post_unstop_jobs() -> Any:
    payload = request.get_json(silent=True) or {}
    resume_text = str(payload.get("resume_text", "")).strip()
    role_query = str(payload.get("role_query", "")).strip()
    opp_type = str(payload.get("opportunity_type", "jobs")).strip().lower()

    if not resume_text:
        return jsonify({"error": "Provide resume_text to discover Unstop jobs and market skill gaps."}), 400

    data = recommend_unstop_jobs(
        resume_text=resume_text,
        role_query=role_query,
        opportunity_type=opp_type,
    )
    return jsonify(data)


@app.get("/api/auth/me")
def get_auth_me() -> Any:
    user = _current_user()
    if not user:
        return jsonify({"authenticated": False, "user": None, "history": []})
    history = auth_store.get_history(user["id"])
    return jsonify({"authenticated": True, "user": user, "history": history})


@app.post("/api/auth/signup")
def post_auth_signup() -> Any:
    payload = request.get_json(silent=True) or {}
    res = auth_store.create_user(
        name=str(payload.get("name", "")),
        email=str(payload.get("email", "")),
        password=str(payload.get("password", "")),
        role_focus=str(payload.get("role_focus", "")),
    )
    if not res.get("ok"):
        return jsonify(res), 400
    resp = jsonify({"ok": True, "user": res["user"], "history": []})
    resp.set_cookie(SESSION_COOKIE, res["token"], httponly=True, samesite="Lax", max_age=14 * 86400)
    return resp


@app.post("/api/auth/signin")
def post_auth_signin() -> Any:
    payload = request.get_json(silent=True) or {}
    res = auth_store.authenticate(
        email=str(payload.get("email", "")),
        password=str(payload.get("password", "")),
    )
    if not res.get("ok"):
        return jsonify(res), 401
    history = auth_store.get_history(res["user"]["id"])
    resp = jsonify({"ok": True, "user": res["user"], "history": history})
    resp.set_cookie(SESSION_COOKIE, res["token"], httponly=True, samesite="Lax", max_age=14 * 86400)
    return resp


@app.post("/api/auth/signout")
def post_auth_signout() -> Any:
    auth_store.delete_session(request.cookies.get(SESSION_COOKIE))
    resp = jsonify({"ok": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@app.get("/api/interview/designations")
def get_interview_designations() -> Any:
    return jsonify({"designations": list_designations()})


@app.post("/api/interview/start")
def post_interview_start() -> Any:
    payload = request.get_json(silent=True) or {}
    resume_text = str(payload.get("resume_text", "")).strip()
    designation = str(payload.get("designation", "")).strip()
    custom_jd = str(payload.get("custom_jd", "")).strip()
    raw_mins = payload.get("duration_minutes", 10)
    try:
        duration_minutes = int(raw_mins)
    except (TypeError, ValueError):
        duration_minutes = 10

    if not resume_text:
        return jsonify({"error": "Please upload or paste your resume before starting the mock interview."}), 400
    if not designation:
        return jsonify({"error": "Please select or enter a target designation."}), 400

    plan = build_interview_plan(
        resume_text=resume_text,
        designation=designation,
        custom_jd=custom_jd,
        duration_minutes=duration_minutes,
    )
    if len(INTERVIEW_SESSIONS) >= 40:
        oldest_key = next(iter(INTERVIEW_SESSIONS))
        INTERVIEW_SESSIONS.pop(oldest_key, None)
    INTERVIEW_SESSIONS[plan["session_id"]] = {"plan": plan, "evaluations": []}
    return jsonify(plan)


@app.post("/api/interview/answer")
def post_interview_answer() -> Any:
    payload = request.get_json(silent=True) or {}
    session_id = str(payload.get("session_id", "")).strip()
    question_id = int(payload.get("question_id", 0))
    answer_text = str(payload.get("answer_text", "")).strip()
    elapsed_sec = int(payload.get("elapsed_sec", 0))

    session = INTERVIEW_SESSIONS.get(session_id)
    if not session:
        return jsonify({"error": "Interview session not found or expired. Please start a new session."}), 404

    plan = session["plan"]
    question = next((q for q in plan["questions"] if q["id"] == question_id), None)
    if not question:
        return jsonify({"error": "Question ID not found in session."}), 400

    ev = evaluate_answer(
        question=question,
        answer_text=answer_text,
        resume_skills=plan["ats_snapshot"]["matched_skills"],
        elapsed_sec=elapsed_sec,
    )
    session["evaluations"] = [e for e in session["evaluations"] if e["question_id"] != question_id]
    session["evaluations"].append(ev)
    return jsonify(ev)


@app.post("/api/interview/finish")
def post_interview_finish() -> Any:
    payload = request.get_json(silent=True) or {}
    session_id = str(payload.get("session_id", "")).strip()
    total_elapsed_sec = int(payload.get("total_elapsed_sec", 0))

    session = INTERVIEW_SESSIONS.get(session_id)
    if not session:
        return jsonify({"error": "Interview session not found."}), 404

    summary = summarize_interview(
        session_plan=session["plan"],
        evaluations=session["evaluations"],
        total_elapsed_sec=total_elapsed_sec,
    )
    return jsonify(summary)


@app.post("/api/inspect-url")
def post_inspect_url() -> Any:
    payload = request.get_json(silent=True) or {}
    url = str(payload.get("url", "")).strip()
    if not url:
        return jsonify({"ok": False, "error": "Please provide a URL to inspect."}), 400
    result = inspect_website(url)
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.post("/api/extract-file")
def post_extract_file() -> Any:
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded."}), 400
    uploaded = request.files["file"]
    filename = (uploaded.filename or "resume.txt").lower()
    raw = uploaded.read()

    if filename.endswith((".txt", ".md")):
        text = raw.decode("utf-8", errors="replace")
    elif filename.endswith((".html", ".htm")):
        soup = BeautifulSoup(raw.decode("utf-8", errors="replace"), "html.parser")
        text = soup.get_text("\n", strip=True)
    elif filename.endswith(".docx"):
        try:
            text = _extract_docx_text(raw)
        except Exception as exc:
            return jsonify({"error": f"Failed to parse DOCX: {exc}"}), 400
    elif filename.endswith(".pdf"):
        text = _extract_pdf_fallback(raw)
        if not text.strip():
            return jsonify({"error": "Could not extract plain text from this PDF stream (may be scanned/image-based)."}), 422
    else:
        return jsonify({"error": "Unsupported file format. Upload PDF, DOCX, MD, HTML, or TXT."}), 400

    return jsonify({"filename": uploaded.filename, "text": text})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5050"))
    app.run(host="127.0.0.1", port=port, debug=False)
