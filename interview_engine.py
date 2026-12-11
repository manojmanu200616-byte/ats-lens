"""Designation-wise, resume-aware AI mock interview engine.

Generates structured 10-minute mock interview sessions grounded in the
candidate's uploaded resume and chosen designation, evaluates spoken/written
answers in real time, and produces combined ATS + interview improvement briefs.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from ats_engine import (
    HARD_SKILL_LEXICON,
    STRONG_ACTION_VERBS,
    analyze_resume,
    normalize_text,
    parse_resume_structure,
    tokenize,
)

DESIGNATION_BLUEPRINTS: dict[str, dict[str, Any]] = {
    "Full-Stack Engineer": {
        "core_skills": ["typescript", "react", "next.js", "node.js", "python", "postgresql", "redis", "docker", "rest api", "aws"],
        "benchmark_jd": (
            "Full-Stack Engineer\nRequired: TypeScript, React, Next.js, Node.js, Python, PostgreSQL, Redis, REST APIs, Docker, AWS.\n"
            "Design scalable frontend interfaces, resilient backend services, caching, and automated CI/CD."
        ),
        "questions": [
            {
                "category": "Architecture & Full-Stack",
                "prompt": "Walk me through how you structure an end-to-end feature from React/UI state down to database indexing and API caching.",
                "expected": ["state", "api", "database", "index", "cache", "redis", "latency", "schema", "validation"],
            },
            {
                "category": "Performance & Trade-offs",
                "prompt": "When an application suffers slow page loads or API p99 spikes, what telemetry do you inspect first and how do you isolate the bottleneck?",
                "expected": ["profiler", "query", "n+1", "bundle", "cache", "metrics", "tracing", "latency", "network"],
            },
        ],
    },
    "Backend Systems Engineer": {
        "core_skills": ["go", "python", "java", "postgresql", "redis", "kafka", "grpc", "kubernetes", "docker", "aws", "prometheus"],
        "benchmark_jd": (
            "Backend Systems Engineer\nRequired: Go, Python, PostgreSQL, Redis, Kafka, gRPC, Docker, Kubernetes, AWS, Prometheus.\n"
            "Build high-throughput distributed microservices, idempotent queues, and low-latency data stores."
        ),
        "questions": [
            {
                "category": "Distributed Systems",
                "prompt": "How do you guarantee idempotency and prevent duplicate side effects when consuming asynchronous events from a message broker?",
                "expected": ["idempotency", "key", "retry", "dead letter", "transaction", "outbox", "dedup", "at-least-once"],
            },
            {
                "category": "Database & Scale",
                "prompt": "Explain how you would diagnose lock contention or slow writes in PostgreSQL under heavy concurrent traffic.",
                "expected": ["explain", "index", "lock", "connection pool", "vacuum", "partition", "read replica", "transaction"],
            },
        ],
    },
    "AI / ML Engineer": {
        "core_skills": ["python", "pytorch", "fastapi", "large language models", "rag", "langchain", "docker", "kubernetes", "aws", "machine learning"],
        "benchmark_jd": (
            "AI / ML Engineer\nRequired: Python, PyTorch, FastAPI, Large Language Models, RAG, LangChain, Docker, Kubernetes, AWS.\n"
            "Evaluate model quality, reduce hallucination and inference latency, and deploy production AI pipelines."
        ),
        "questions": [
            {
                "category": "RAG & Evaluation",
                "prompt": "In a production RAG or LLM pipeline, how do you measure retrieval precision, catch hallucinations, and optimize time-to-first-token?",
                "expected": ["chunk", "embedding", "rerank", "eval", "grounding", "latency", "streaming", "benchmark", "precision"],
            },
            {
                "category": "Model Serving",
                "prompt": "What trade-offs do you evaluate when choosing between prompt engineering, fine-tuning, and tool-calling agents?",
                "expected": ["cost", "latency", "context", "accuracy", "eval", "dataset", "lora", "deterministic", "guardrail"],
            },
        ],
    },
    "Frontend Design Engineer": {
        "core_skills": ["react", "typescript", "tailwindcss", "three.js", "webgl", "anime.js", "figma", "playwright", "next.js"],
        "benchmark_jd": (
            "Frontend Design Engineer\nRequired: React, TypeScript, Next.js, Tailwind CSS, Three.js, WebGL, Anime.js, Figma, Playwright.\n"
            "Craft 60fps interactive interfaces, accessible design systems, and automated visual regression tests."
        ),
        "questions": [
            {
                "category": "Rendering & Motion",
                "prompt": "How do you keep complex animations or WebGL canvases at a steady 60fps without triggering main-thread layout thrashing?",
                "expected": ["transform", "opacity", "compositor", "raf", "gpu", "shader", "dispose", "memo", "fps"],
            },
            {
                "category": "Accessibility & Systems",
                "prompt": "How do you balance expressive visual minimalism with keyboard accessibility, contrast ratios, and screen-reader semantics?",
                "expected": ["aria", "keyboard", "focus", "contrast", "semantic", "reduced-motion", "wcag", "token"],
            },
        ],
    },
    "Data & Analytics Engineer": {
        "core_skills": ["python", "sql", "postgresql", "spark", "airflow", "dbt", "snowflake", "bigquery", "kafka", "aws"],
        "benchmark_jd": (
            "Data & Analytics Engineer\nRequired: Python, SQL, PostgreSQL, Spark, Airflow, dbt, Snowflake, BigQuery, Kafka, AWS.\n"
            "Design reliable ELT/ETL pipelines, data quality contracts, and partitioned analytical warehouses."
        ),
        "questions": [
            {
                "category": "Pipeline Reliability",
                "prompt": "How do you design incremental data models and automated data-quality checks so upstream schema drift never corrupts downstream dashboards?",
                "expected": ["dbt", "contract", "idempotent", "partition", "backfill", "test", "null", "schema", "lineage"],
            },
            {
                "category": "Query Optimization",
                "prompt": "When a warehouse SQL query scans terabytes and misses SLA, what partitioning, clustering, and join strategies do you apply?",
                "expected": ["partition", "cluster", "broadcast", "skew", "materialized", "prune", "window", "cte"],
            },
        ],
    },
    "Product Manager": {
        "core_skills": ["product sense", "agile", "jira", "sql", "analytics", "stakeholder management", "cross-functional", "roadmap"],
        "benchmark_jd": (
            "Product Manager\nRequired: Product Sense, Stakeholder Management, Cross-Functional Collaboration, Agile, SQL, Execution, Strategic Prioritization.\n"
            "Define clear product metrics, prioritize high-leverage bets, and align engineering and design teams."
        ),
        "questions": [
            {
                "category": "Product Prioritization",
                "prompt": "Tell me how you decide what NOT to build when engineering capacity is tight and two key stakeholders disagree on priorities.",
                "expected": ["impact", "metric", "north star", "rice", "trade-off", "customer", "data", "alignment"],
            },
            {
                "category": "Experimentation",
                "prompt": "A core feature launch lifts activation by 12% but retention drops at Day 14. How do you investigate and decide next steps?",
                "expected": ["cohort", "funnel", "segment", "hypothesis", "experiment", "guardrail", "qualitative", "rollback"],
            },
        ],
    },
}

DEFAULT_DESIGNATION = "Full-Stack Engineer"


def list_designations() -> list[str]:
    return list(DESIGNATION_BLUEPRINTS.keys())


def _match_blueprint(designation: str) -> tuple[str, dict[str, Any]]:
    clean = designation.strip().lower()
    for name, bp in DESIGNATION_BLUEPRINTS.items():
        if name.lower() == clean:
            return name, bp
    if any(k in clean for k in ("ml", "ai", "llm", "machine")):
        return "AI / ML Engineer", DESIGNATION_BLUEPRINTS["AI / ML Engineer"]
    if any(k in clean for k in ("front", "ui", "ux", "react", "design")):
        return "Frontend Design Engineer", DESIGNATION_BLUEPRINTS["Frontend Design Engineer"]
    if any(k in clean for k in ("back", "system", "infra", "devops", "cloud", "sre")):
        return "Backend Systems Engineer", DESIGNATION_BLUEPRINTS["Backend Systems Engineer"]
    if any(k in clean for k in ("data", "analyst", "analytics")):
        return "Data & Analytics Engineer", DESIGNATION_BLUEPRINTS["Data & Analytics Engineer"]
    if any(k in clean for k in ("product", "pm")):
        return "Product Manager", DESIGNATION_BLUEPRINTS["Product Manager"]
    if any(k in clean for k in ("full", "stack", "sde", "software")):
        return "Full-Stack Engineer", DESIGNATION_BLUEPRINTS["Full-Stack Engineer"]
    return designation.strip() or DEFAULT_DESIGNATION, DESIGNATION_BLUEPRINTS[DEFAULT_DESIGNATION]


def build_interview_plan(
    resume_text: str,
    designation: str,
    custom_jd: str = "",
    duration_minutes: int = 10,
) -> dict[str, Any]:
    """Create a user-timed designation-wise & resume-grounded mock interview session."""
    clamped_mins = 0 if duration_minutes == 0 else max(1, min(60, int(duration_minutes)))
    resolved_title, bp = _match_blueprint(designation)
    jd_to_use = custom_jd.strip() or bp["benchmark_jd"]
    ats_report = analyze_resume(resume_text=resume_text, jd_text=jd_to_use, job_title=resolved_title)
    doc = parse_resume_structure(resume_text)

    matched_skills = [m["skill"] for m in ats_report["keywords"]["hard_matched"]]
    missing_skills = [m["skill"] for m in ats_report["keywords"]["hard_missing"]]
    bullets = ats_report.get("bullets", [])

    # Select strongest concrete bullet & weakest unquantified bullet from user's resume
    best_bullet = max(bullets, key=lambda b: b["score"], default=None)
    weak_bullet = min(bullets, key=lambda b: b["score"], default=None)

    questions: list[dict[str, Any]] = []

    # Q1: Resume Opening & Role Fit
    top_skills_str = ", ".join(matched_skills[:4]) if matched_skills else "your core technical stack"
    duration_label = "untimed" if clamped_mins == 0 else f"{clamped_mins}-minute"
    questions.append({
        "id": 1,
        "category": "Resume Opening",
        "source": "Resume + Designation",
        "prompt": (
            f"Welcome to your {duration_label} {resolved_title} mock interview. "
            f"Looking at your resume, your background highlights {top_skills_str}. "
            f"Give me a crisp 60-second introduction connecting your most impactful recent work to this {resolved_title} role."
        ),
        "expected": matched_skills[:4] + ["impact", "built", "led", "users", "scale", "result"],
        "time_budget_sec": 90,
    })

    # Q2: Deep Dive on a Real Bullet from Their Uploaded Resume
    if best_bullet:
        snippet = best_bullet["text"][:145].rstrip(".")
        questions.append({
            "id": 2,
            "category": "Resume Deep-Dive",
            "source": "From Your Resume",
            "prompt": (
                f"On your resume you state: \"{snippet}.\" "
                f"Walk me through the technical architecture behind this achievement, the hardest failure mode you hit, and how you measured the outcome."
            ),
            "expected": matched_skills[:3] + ["architecture", "latency", "trade-off", "metric", "database", "testing", "scale"],
            "time_budget_sec": 120,
        })
    else:
        questions.append({
            "id": 2,
            "category": "Project Deep-Dive",
            "source": "Resume Experience",
            "prompt": (
                f"Tell me about the most complex production project you have shipped relevant to {resolved_title}. "
                f"What design decisions did you own and what would you redesign today?"
            ),
            "expected": matched_skills[:3] + ["architecture", "trade-off", "scale", "monitoring", "testing"],
            "time_budget_sec": 120,
        })

    # Q3 & Q4: Designation-Wise Core Technical Questions
    for idx, bq in enumerate(bp["questions"], start=3):
        questions.append({
            "id": idx,
            "category": bq["category"],
            "source": f"{resolved_title} Track",
            "prompt": bq["prompt"],
            "expected": bq["expected"],
            "time_budget_sec": 120,
        })

    # Q5: Resume Quantification / Missing Skill Gap Probe
    if missing_skills:
        gap_pair = " and ".join(missing_skills[:2])
        questions.append({
            "id": 5,
            "category": "Skill-Gap & Readiness",
            "source": "ATS Gap Probe",
            "prompt": (
                f"For {resolved_title} mandates, teams frequently require {gap_pair}, which did not stand out on your resume. "
                f"How familiar are you with {missing_skills[0]}, and how would you ramp up or apply your existing skills to deliver with it in week one?"
            ),
            "expected": [missing_skills[0], "learn", "production", "prototype", "documentation", "similar"] + matched_skills[:2],
            "time_budget_sec": 90,
        })
    elif weak_bullet:
        snippet = weak_bullet["text"][:130].rstrip(".")
        questions.append({
            "id": 5,
            "category": "Impact Clarification",
            "source": "Resume Bullet Probe",
            "prompt": (
                f"Your resume mentions: \"{snippet}.\" "
                f"It currently lacks hard numbers—what concrete metrics, latency gains, or user impact did that work actually produce?"
            ),
            "expected": ["percent", "%", "users", "latency", "reduced", "improved", "revenue", "time"],
            "time_budget_sec": 90,
        })

    # Q6: Behavioral / Ownership Closing Question
    questions.append({
        "id": len(questions) + 1,
        "category": "Ownership & Behavioral (STAR)",
        "source": "Executive Fit",
        "prompt": (
            f"Describe a high-stakes situation where a release broke or requirements shifted late in a sprint. "
            f"Using Situation, Task, Action, and Result, how did you communicate and resolve it?"
        ),
        "expected": ["situation", "action", "result", "team", "root cause", "resolved", "prevent", "postmortem"],
        "time_budget_sec": 90,
    })

    session_id = uuid.uuid4().hex[:12]
    return {
        "session_id": session_id,
        "designation": resolved_title,
        "duration_minutes": clamped_mins,
        "duration_seconds": clamped_mins * 60,
        "ats_snapshot": {
            "overall_score": ats_report["overall_score"],
            "grade": ats_report["grade"],
            "projected_ceiling": ats_report["improvement_potential"]["projected_ceiling"],
            "total_gain_pts": ats_report["improvement_potential"]["total_gain_pts"],
            "matched_skills": matched_skills,
            "missing_skills": missing_skills,
            "lift_ladder": ats_report["improvement_potential"]["lift_ladder"],
            "bullet_rewrites": ats_report["improvement_potential"]["bullet_rewrites"],
            "word_count": doc.word_count,
        },
        "questions": questions,
    }


def evaluate_answer(
    question: dict[str, Any],
    answer_text: str,
    resume_skills: list[str],
    elapsed_sec: int = 0,
) -> dict[str, Any]:
    """Score a candidate's spoken/written answer and return live AI interviewer feedback."""
    clean_answer = answer_text.strip()
    words = re.findall(r"\b[\w.%+-]+\b", clean_answer)
    word_count = len(words)

    if word_count < 6:
        return {
            "question_id": question["id"],
            "score": 25.0,
            "depth_score": 20.0,
            "clarity_score": 30.0,
            "star_score": 20.0,
            "matched_concepts": [],
            "has_metrics": False,
            "ai_reaction": "That answer was very brief. In a live interview, expand with specific technical choices, trade-offs, and a measurable outcome.",
            "improvement_tip": "Aim for 45–110 words per answer with concrete tools and numbers.",
        }

    norm_ans = normalize_text(clean_answer)
    ans_tokens = set(tokenize(norm_ans))
    expected = [normalize_text(e) for e in question.get("expected", [])]

    matched_concepts = [
        e for e in expected if e in norm_ans or any(part in ans_tokens for part in e.split())
    ]
    concept_ratio = len(matched_concepts) / max(1, min(len(expected), 5))
    depth_score = min(100.0, round(38.0 + concept_ratio * 58.0, 1))

    has_metrics = bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:%|x|ms|s|sec|mins?|k|m|users|requests|rps)\b", clean_answer, re.I))
    uses_action_verbs = any(w.lower() in STRONG_ACTION_VERBS for w in words)
    uses_resume_skills = any(sk in norm_ans for sk in resume_skills)

    # Ideal spoken response length for a live interview turn: 22-175 words
    length_bonus = 24.0 if 22 <= word_count <= 175 else (14.0 if word_count >= 14 else 6.0)
    clarity_score = min(100.0, round(48.0 + length_bonus + (14.0 if uses_action_verbs else 0.0) + (12.0 if uses_resume_skills else 0.0), 1))

    star_signals = sum(
        1
        for cue in ("because", "so i", "we decided", "therefore", "result", "improved", "reduced", "reducing", "saving", "learned", "trade-off", "when")
        if cue in norm_ans
    )
    star_score = min(100.0, round(38.0 + star_signals * 12.0 + (26.0 if has_metrics else 0.0) + (10.0 if uses_action_verbs else 0.0), 1))

    overall = round(0.45 * depth_score + 0.30 * clarity_score + 0.25 * star_score, 1)

    if overall >= 80:
        reaction = "Strong, structured response with solid technical grounding."
    elif overall >= 62:
        reaction = "Good direction—sharpen your answer by naming one concrete trade-off and a quantified outcome."
    else:
        reaction = "High-level so far. Anchor your explanation in specific architecture, numbers, and your direct ownership."

    tips: list[str] = []
    if not has_metrics:
        tips.append("Include a measurable result (%, latency, scale, or time saved).")
    if len(matched_concepts) < 2 and expected:
        missing_cues = [e for e in expected if e not in matched_concepts][:2]
        tips.append(f"Weave in key concepts like {', '.join(missing_cues)}.")
    if word_count < 35:
        tips.append("Elaborate slightly more on the 'Action' and 'Result' steps.")

    return {
        "question_id": question["id"],
        "score": overall,
        "depth_score": depth_score,
        "clarity_score": clarity_score,
        "star_score": star_score,
        "word_count": word_count,
        "elapsed_sec": elapsed_sec,
        "matched_concepts": matched_concepts[:6],
        "has_metrics": has_metrics,
        "ai_reaction": reaction,
        "improvement_tip": " ".join(tips) if tips else "Great pacing and precision.",
    }


def summarize_interview(
    session_plan: dict[str, Any],
    evaluations: list[dict[str, Any]],
    total_elapsed_sec: int,
) -> dict[str, Any]:
    """Generate final post-interview executive debrief combining ATS + Live Mock scores."""
    answered = len(evaluations)
    total_q = len(session_plan.get("questions", []))

    if answered == 0:
        avg_interview = 0.0
        avg_depth = 0.0
        avg_clarity = 0.0
        avg_star = 0.0
    else:
        avg_interview = round(sum(e["score"] for e in evaluations) / answered, 1)
        avg_depth = round(sum(e["depth_score"] for e in evaluations) / answered, 1)
        avg_clarity = round(sum(e["clarity_score"] for e in evaluations) / answered, 1)
        avg_star = round(sum(e["star_score"] for e in evaluations) / answered, 1)

    ats_score = float(session_plan["ats_snapshot"]["overall_score"])
    combined_readiness = round(0.55 * avg_interview + 0.45 * ats_score, 1) if answered else ats_score

    verdict = (
        "Strong Hire Signal"
        if combined_readiness >= 82
        else ("Borderline — Polish Delivery & Resume Gaps" if combined_readiness >= 65 else "Needs Structured Preparation")
    )

    action_plan: list[dict[str, str]] = []
    if avg_star < 70:
        action_plan.append({
            "area": "STAR & Quantification",
            "advice": "Quantify outcomes in both spoken answers and resume bullets (%, ms, req/s, revenue/cost impact).",
        })
    if avg_depth < 72:
        missing_sk = session_plan["ats_snapshot"].get("missing_skills", [])[:3]
        action_plan.append({
            "area": f"{session_plan['designation']} Technical Depth",
            "advice": (
                f"Prepare crisp system explanations covering {', '.join(missing_sk)}."
                if missing_sk
                else "Go one level deeper on failure modes, caching, and architectural trade-offs."
            ),
        })
    if ats_score < 78:
        action_plan.append({
            "area": "Resume ATS Alignment",
            "advice": (
                f"Your ATS score ({ats_score}) can reach {session_plan['ats_snapshot']['projected_ceiling']} "
                f"(+{session_plan['ats_snapshot']['total_gain_pts']} pts) by applying the Optimization Brief in Section 02."
            ),
        })
    if answered < total_q:
        action_plan.append({
            "area": "10-Minute Pacing",
            "advice": f"Completed {answered}/{total_q} questions in {total_elapsed_sec}s; keep answers to ~75–90 seconds each.",
        })

    return {
        "designation": session_plan["designation"],
        "answered_count": answered,
        "total_questions": total_q,
        "duration_used_sec": total_elapsed_sec,
        "interview_score": avg_interview,
        "ats_score": ats_score,
        "combined_readiness": combined_readiness,
        "verdict": verdict,
        "dimensions": {
            "technical_depth": avg_depth,
            "clarity_structure": avg_clarity,
            "star_metrics": avg_star,
            "ats_resume_fit": ats_score,
        },
        "evaluations": evaluations,
        "improvement_plan": action_plan,
        "ats_snapshot": session_plan["ats_snapshot"],
    }
