# ATS Lens — Executive Resume Intelligence & AI Mock Interview Suite

A clean-room ATS analysis workbench, website/ATS reverse-engineering probe, Unstop job & market-skill matcher, and configurable live video/voice AI mock interview studio.

## Features

- **Section 01 — Candidate Dossier & Mandate**: Upload resumes (`.pdf`, `.docx`, `.md`, `.txt`, `.html`) parsed locally via `pdf.js` or server-side, or probe any public job/ATS URL (`POST /api/inspect-url`) to fingerprint ATS vendors and extract `JobPosting` JSON-LD.
- **Section 02 — Multi-ATS Scoring & Improvement Brief**: Evaluates resumes across 5 modeled pipelines (Jobscan Heuristic, ResumeWorded Impact, Workday Strict Parser, Greenhouse/Lever BM25 Semantic, and REA Clean-Room Meta) with a projected score ceiling, lift ladder, bullet rewrite templates, and interactive Decompile Lab with a Three.js WebGL Signal Orb and live weight simulator.
- **Section 03 — Unstop Jobs & Market Skill Discovery**: Searches Unstop opportunities aligned with your resume (with market benchmark fallback), surfaces missing high-demand market skills, and lets you audit against any role in one click.
- **Section 04 — Live Video & Voice AI Mock Interview**: Designation-wise and resume-grounded mock interview studio featuring user-configurable duration (`1–60` min or Untimed, plus live Pause/Resume/`-1m`/`+1m`), webcam feed, Web Speech TTS/STT, live audio recording + RMS meter, and a combined ATS + interview executive debrief.
- **Authentication & History**: SQLite-backed Sign In / Sign Up (`hashlib.scrypt` + `HttpOnly` session cookies) that records audit history.

## Local Setup

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5050` in Chrome or Edge.

## Run Tests

```bash
python -m unittest test_ats_lens.py -v
```
