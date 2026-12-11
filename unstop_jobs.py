"""Unstop job discovery and market skill-gap recommender.

Queries Unstop's public opportunity search endpoint for matching jobs and
internships, extracts required market skills across listings, compares them
against the candidate's resume, and falls back transparently to a benchmark
market dataset when Unstop is unreachable or bot-protected.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import requests
from bs4 import BeautifulSoup

from ats_engine import HARD_SKILL_LEXICON, extract_ngrams, normalize_text, parse_resume_structure, tokenize

UNSTOP_SEARCH_URL = "https://unstop.com/api/public/opportunity/search-result"

BENCHMARK_UNSTOP_ROLES: list[dict[str, Any]] = [
    {
        "id": "unstop-bm-1",
        "title": "Software Development Engineer (Full Stack + AI)",
        "company": "Razorpay / Fintech Track",
        "type": "Jobs",
        "location": "Bengaluru / Hybrid",
        "compensation": "18 - 28 LPA",
        "url": "https://unstop.com/jobs",
        "skills": ["typescript", "react", "next.js", "node.js", "python", "postgresql", "redis", "docker", "kubernetes", "aws", "large language models", "graphql", "opentelemetry"],
        "jd_text": (
            "Software Development Engineer (Full Stack + AI)\n"
            "Required Skills: TypeScript, React, Next.js, Node.js, Python, PostgreSQL, Redis, Docker, Kubernetes, AWS.\n"
            "Responsibilities: Build low-latency merchant dashboards, integrate Large Language Models (LLMs) and RAG workflows, "
            "design GraphQL and REST APIs, and maintain OpenTelemetry observability with GitHub Actions CI/CD."
        ),
    },
    {
        "id": "unstop-bm-2",
        "title": "AI / ML Platform Engineer",
        "company": "Flipkart Labs",
        "type": "Jobs",
        "location": "Bengaluru",
        "compensation": "20 - 32 LPA",
        "url": "https://unstop.com/jobs",
        "skills": ["python", "fastapi", "pytorch", "large language models", "rag", "langchain", "docker", "kubernetes", "aws", "kafka", "redis", "elasticsearch", "prometheus"],
        "jd_text": (
            "AI / ML Platform Engineer\n"
            "Required Skills: Python, FastAPI, PyTorch, Large Language Models, RAG, LangChain, Docker, Kubernetes, AWS.\n"
            "Experience with Kafka streaming, Redis vector caching, Elasticsearch, and Prometheus/Grafana monitoring."
        ),
    },
    {
        "id": "unstop-bm-3",
        "title": "Backend Systems Engineer",
        "company": "Swiggy Core Infrastructure",
        "type": "Jobs",
        "location": "Remote / Bengaluru",
        "compensation": "16 - 26 LPA",
        "url": "https://unstop.com/jobs",
        "skills": ["go", "python", "grpc", "kafka", "postgresql", "redis", "docker", "kubernetes", "terraform", "aws", "prometheus", "grafana", "cicd"],
        "jd_text": (
            "Backend Systems Engineer\n"
            "Required Skills: Go, Python, gRPC, Kafka, PostgreSQL, Redis, Docker, Kubernetes, Terraform, AWS.\n"
            "Build high-throughput distributed services with Prometheus and Grafana observability and automated CI/CD."
        ),
    },
    {
        "id": "unstop-bm-4",
        "title": "Frontend Design Engineer (WebGL & Motion)",
        "company": "CRED Studio",
        "type": "Jobs",
        "location": "Bengaluru",
        "compensation": "18 - 25 LPA",
        "url": "https://unstop.com/jobs",
        "skills": ["react", "typescript", "next.js", "tailwindcss", "three.js", "webgl", "anime.js", "gsap", "figma", "playwright", "cicd"],
        "jd_text": (
            "Frontend Design Engineer (WebGL & Motion)\n"
            "Required Skills: React, TypeScript, Next.js, Tailwind CSS, Three.js, WebGL, Anime.js, GSAP, Figma.\n"
            "Ship 60fps interactive UI surfaces backed by Playwright E2E testing and GitHub Actions CI/CD."
        ),
    },
    {
        "id": "unstop-bm-5",
        "title": "Cloud & DevOps Platform Intern / SDE",
        "company": "Atlassian India",
        "type": "Internships",
        "location": "Bengaluru / Remote",
        "compensation": "1.2L / month",
        "url": "https://unstop.com/internships",
        "skills": ["python", "go", "docker", "kubernetes", "terraform", "aws", "linux", "github actions", "prometheus", "grafana", "opentelemetry"],
        "jd_text": (
            "Cloud & DevOps Platform Intern / SDE\n"
            "Required Skills: Python, Go, Docker, Kubernetes, Terraform, AWS, Linux, GitHub Actions.\n"
            "Improve service reliability with Prometheus, Grafana, and OpenTelemetry instrumentation."
        ),
    },
    {
        "id": "unstop-bm-6",
        "title": "Data & Analytics Engineer",
        "company": "Zomato Data Platform",
        "type": "Jobs",
        "location": "Gurugram / Hybrid",
        "compensation": "15 - 22 LPA",
        "url": "https://unstop.com/jobs",
        "skills": ["python", "sql", "postgresql", "spark", "airflow", "dbt", "snowflake", "bigquery", "kafka", "docker", "aws"],
        "jd_text": (
            "Data & Analytics Engineer\n"
            "Required Skills: Python, SQL, PostgreSQL, Spark, Airflow, dbt, Snowflake, BigQuery, Kafka, Docker, AWS.\n"
            "Architect reliable batch and streaming pipelines powering real-time marketplace intelligence."
        ),
    },
]


def extract_resume_skills(resume_text: str) -> list[str]:
    doc = parse_resume_structure(resume_text)
    found = [skill for skill in HARD_SKILL_LEXICON if doc.ngrams.get(skill, 0) > 0]
    found.sort(key=lambda s: doc.ngrams.get(s, 0), reverse=True)
    return found


def _extract_skills_from_text(text: str, extra_tags: list[str] | None = None) -> list[str]:
    norm = normalize_text(text)
    grams = extract_ngrams(tokenize(norm))
    skills = {s for s in HARD_SKILL_LEXICON if grams.get(s, 0) > 0}
    for tag in extra_tags or []:
        t_norm = normalize_text(tag).strip()
        if t_norm in HARD_SKILL_LEXICON:
            skills.add(t_norm)
    return sorted(skills)


def _fetch_live_unstop(query: str, opp_type: str = "jobs") -> tuple[list[dict[str, Any]], str | None]:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://unstop.com/jobs",
    }
    params = {
        "opportunity": opp_type,
        "oppstatus": "open",
        "per_page": 12,
        "page": 1,
    }
    if query:
        params["search"] = query

    try:
        resp = requests.get(UNSTOP_SEARCH_URL, headers=headers, params=params, timeout=6)
        if resp.status_code != 200:
            return [], f"Unstop returned HTTP {resp.status_code}"
        payload = resp.json()
    except Exception as exc:
        return [], f"Unstop live feed unreachable ({type(exc).__name__})"

    raw_items = (
        payload.get("data", {}).get("data")
        if isinstance(payload.get("data"), dict)
        else payload.get("data")
    )
    if not isinstance(raw_items, list) or not raw_items:
        return [], "Unstop returned zero open items for query"

    parsed_roles: list[dict[str, Any]] = []
    for item in raw_items[:12]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "Untitled Opportunity").strip()
        org = item.get("organisation") or {}
        company = str(org.get("name") if isinstance(org, dict) else item.get("company_name") or "Unstop Employer").strip()
        public_url = str(item.get("public_url") or "").strip()
        full_url = public_url if public_url.startswith("http") else f"https://unstop.com/{public_url.lstrip('/')}" if public_url else "https://unstop.com/jobs"

        details_html = str(item.get("details") or item.get("description") or "")
        clean_desc = BeautifulSoup(details_html, "html.parser").get_text("\n", strip=True)
        raw_tags = []
        for sk in item.get("skills") or item.get("filters") or []:
            if isinstance(sk, dict):
                raw_tags.append(str(sk.get("name") or sk.get("skill") or ""))
            elif isinstance(sk, str):
                raw_tags.append(sk)

        job_detail = item.get("jobDetail") or {}
        loc_list = job_detail.get("locations") if isinstance(job_detail, dict) else []
        location = ", ".join(str(l) for l in loc_list[:2]) if isinstance(loc_list, list) and loc_list else "India / Remote"
        min_sal = job_detail.get("min_salary") if isinstance(job_detail, dict) else None
        max_sal = job_detail.get("max_salary") if isinstance(job_detail, dict) else None
        comp = f"{min_sal} - {max_sal}" if min_sal and max_sal else "Competitive"

        combined_text = f"{title}\n{clean_desc}\n{' '.join(raw_tags)}"
        skills = _extract_skills_from_text(combined_text, raw_tags)
        if not skills:
            skills = _extract_skills_from_text(title + " " + query)

        parsed_roles.append({
            "id": f"unstop-{item.get('id', len(parsed_roles))}",
            "title": title,
            "company": company,
            "type": opp_type.capitalize(),
            "location": location,
            "compensation": comp,
            "url": full_url,
            "skills": skills,
            "jd_text": f"{title} — {company}\nLocation: {location}\nSkills: {', '.join(skills)}\n\n{clean_desc[:2500]}",
        })

    return parsed_roles, None


def recommend_unstop_jobs(
    resume_text: str,
    role_query: str = "",
    opportunity_type: str = "jobs",
) -> dict[str, Any]:
    """Recommend next Unstop jobs and surface other high-demand market skills."""
    resume_skills = extract_resume_skills(resume_text)
    resume_skill_set = set(resume_skills)

    # Build targeted search query from user hint or top 3 resume skills
    search_terms = role_query.strip() or " ".join(resume_skills[:3]) or "software engineer"
    opp = opportunity_type if opportunity_type in ("jobs", "internships") else "jobs"

    live_roles, note = _fetch_live_unstop(search_terms, opp_type=opp)
    if live_roles:
        roles = live_roles
        feed_mode = "live_unstop"
        feed_note = f"Live Unstop API results for \"{search_terms}\""
    else:
        roles = BENCHMARK_UNSTOP_ROLES
        feed_mode = "market_benchmark"
        feed_note = f"Showing Unstop Market Benchmark roles ({note or 'offline fallback'})"

    # Aggregate market skill demand across all fetched roles
    market_counter: Counter[str] = Counter()
    skill_to_roles: dict[str, list[str]] = {}
    for role in roles:
        for sk in role["skills"]:
            market_counter[sk] += 1
            skill_to_roles.setdefault(sk, []).append(role["title"])

    total_roles = max(len(roles), 1)
    market_skills_needed: list[dict[str, Any]] = []
    for sk, count in market_counter.most_common():
        if sk not in resume_skill_set:
            demand_pct = round((count / total_roles) * 100)
            market_skills_needed.append({
                "skill": sk,
                "role_count": count,
                "demand_pct": demand_pct,
                "sample_roles": skill_to_roles.get(sk, [])[:2],
                "est_match_lift": f"+{min(14, max(4, round(demand_pct / 6)))}%",
            })

    # Score & rank each Unstop role against candidate's resume
    ranked_jobs: list[dict[str, Any]] = []
    for role in roles:
        req_skills = role["skills"]
        matched = [s for s in req_skills if s in resume_skill_set]
        missing = [s for s in req_skills if s not in resume_skill_set]
        fit_pct = round((len(matched) / max(len(req_skills), 1)) * 100)
        # Small boost if role matches optional role_query text
        if role_query.strip() and role_query.strip().lower() in role["title"].lower():
            fit_pct = min(99, fit_pct + 8)

        ranked_jobs.append({
            "id": role["id"],
            "title": role["title"],
            "company": role["company"],
            "type": role["type"],
            "location": role["location"],
            "compensation": role["compensation"],
            "url": role["url"],
            "fit_pct": fit_pct,
            "matched_skills": matched,
            "missing_skills": missing,
            "jd_text": role["jd_text"],
            "readiness": "Ready to Apply" if fit_pct >= 70 else ("Close 2-3 Gaps" if fit_pct >= 45 else "Upskill Target"),
        })

    ranked_jobs.sort(key=lambda j: (j["fit_pct"], len(j["matched_skills"])), reverse=True)

    return {
        "feed_mode": feed_mode,
        "feed_note": feed_note,
        "search_query": search_terms,
        "resume_skills": resume_skills,
        "market_skills_needed": market_skills_needed[:14],
        "jobs": ranked_jobs,
    }
