"""Reverse-engineered multi-ATS scoring and parser simulation engine.

Models the observable heuristics of major commercial ATS platforms and resume
scanners (Jobscan, ResumeWorded, Workday, Greenhouse/Lever) and exposes the
full mathematical scoring trace for transparent inspection.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

# Canonical skill and technology aliases observed across ATS tokenizers
SYNONYM_MAP: dict[str, str] = {
    "reactjs": "react",
    "react.js": "react",
    "nextjs": "next.js",
    "next": "next.js",
    "nodejs": "node.js",
    "node": "node.js",
    "vuejs": "vue",
    "vue.js": "vue",
    "angularjs": "angular",
    "ts": "typescript",
    "js": "javascript",
    "py": "python",
    "golang": "go",
    "c++": "cpp",
    "c#": "csharp",
    "dotnet": ".net",
    "postgres": "postgresql",
    "mongo": "mongodb",
    "k8s": "kubernetes",
    "tf": "terraform",
    "gcp": "google cloud",
    "google cloud platform": "google cloud",
    "amazon web services": "aws",
    "ci/cd": "cicd",
    "ci cd": "cicd",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "nlp": "natural language processing",
    "llm": "large language models",
    "llms": "large language models",
    "restful": "rest api",
    "rest apis": "rest api",
    "rest": "rest api",
    "graphql": "graphql",
    "tailwind": "tailwindcss",
    "tailwind css": "tailwindcss",
    "threejs": "three.js",
    "webgl": "webgl",
    "animejs": "anime.js",
    "git hub": "github",
    "scrum": "agile",
}

HARD_SKILL_LEXICON: set[str] = {
    "python", "javascript", "typescript", "java", "go", "rust", "cpp", "csharp",
    "sql", "nosql", "postgresql", "mysql", "mongodb", "redis", "elasticsearch",
    "react", "next.js", "vue", "angular", "svelte", "tailwindcss", "html", "css",
    "node.js", "express", "fastapi", "django", "flask", "spring", "spring boot",
    ".net", "graphql", "rest api", "grpc", "websockets", "microservices",
    "aws", "azure", "google cloud", "docker", "kubernetes", "terraform", "ansible",
    "cicd", "github actions", "jenkins", "linux", "nginx", "kafka", "rabbitmq",
    "spark", "airflow", "dbt", "snowflake", "bigquery", "pandas", "numpy",
    "pytorch", "tensorflow", "scikit-learn", "machine learning", "deep learning",
    "natural language processing", "large language models", "rag", "langchain",
    "three.js", "webgl", "anime.js", "d3", "gsap", "figma", "playwright",
    "cypress", "jest", "pytest", "git", "github", "agile", "jira", "oauth", "jwt",
    "prometheus", "grafana", "datadog", "opentelemetry", "system design",
}

SOFT_SKILL_LEXICON: set[str] = {
    "leadership", "communication", "collaboration", "mentorship", "mentoring",
    "ownership", "stakeholder management", "cross-functional", "problem solving",
    "analytical", "architecture", "strategic", "adaptability", "execution",
    "presentation", "negotiation", "project management", "product sense",
    "ambiguity", "documentation", "code review", "incident response",
}

STRONG_ACTION_VERBS: set[str] = {
    "architected", "accelerated", "automated", "built", "championed", "consolidated",
    "created", "cut", "decreased", "delivered", "deployed", "designed", "developed",
    "directed", "drove", "eliminated", "engineered", "established", "executed",
    "expanded", "expedited", "founded", "generated", "grew", "implemented",
    "improved", "increased", "initiated", "innovated", "integrated", "launched",
    "led", "maximized", "migrated", "minimized", "modernized", "negotiated",
    "optimized", "orchestrated", "overhauled", "pioneered", "predicted", "produced",
    "re-architected", "reduced", "refactored", "reimagined", "resolved", "scaled",
    "shipped", "simplified", "spearheaded", "standardized", "streamlined",
    "structured", "transformed", "tuned", "unified", "upgraded",
}

WEAK_PHRASES: tuple[str, ...] = (
    "responsible for", "helped with", "worked on", "assisted with",
    "duties included", "tasked with", "participated in", "involved in",
)

BUZZWORDS: set[str] = {
    "synergy", "hardworking", "team player", "go-getter", "self-starter",
    "detail-oriented", "thought leader", "rockstar", "ninja", "guru",
    "passionate", "dynamic", "results-driven", "proactive", "best-of-breed",
}

STOPWORDS: set[str] = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "in", "is", "it", "its", "of", "on", "or", "that", "the", "to",
    "was", "were", "will", "with", "you", "your", "we", "our", "they", "their",
    "this", "these", "those", "can", "could", "should", "would", "may", "might",
    "about", "into", "over", "per", "such", "than", "then", "there", "when",
    "where", "which", "who", "whom", "why", "how", "all", "any", "both", "each",
    "more", "most", "other", "some", "no", "not", "only", "own", "same", "so",
    "too", "very", "just", "but", "if", "while", "during", "including", "using",
    "experience", "years", "work", "working", "role", "team", "company", "ability",
    "strong", "skills", "knowledge", "understanding", "equivalent", "plus",
}

SECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "summary": re.compile(r"^\s*(?:#{1,3}\s*)?(?:summary|profile|about|objective|executive summary)\b", re.I),
    "experience": re.compile(r"^\s*(?:#{1,3}\s*)?(?:experience|work experience|employment|career history|professional experience)\b", re.I),
    "education": re.compile(r"^\s*(?:#{1,3}\s*)?(?:education|academic|qualifications|degrees)\b", re.I),
    "skills": re.compile(r"^\s*(?:#{1,3}\s*)?(?:skills|technical skills|core competencies|tech stack|technologies)\b", re.I),
    "projects": re.compile(r"^\s*(?:#{1,3}\s*)?(?:projects|selected projects|open source|key projects)\b", re.I),
    "certifications": re.compile(r"^\s*(?:#{1,3}\s*)?(?:certifications|certificates|licenses|awards)\b", re.I),
}

DATE_RANGE_RE = re.compile(
    r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}/\d{4}|\b(?:19|20)\d{2}\b)"
    r"\s*(?:-|–|—|to)\s*"
    r"(?:present|current|now|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}/\d{4}|\b(?:19|20)\d{2}\b)",
    re.I,
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in/[\w-]+|github\.com/[\w-]+|[\w.-]+\.(?:dev|io|me|com)/?[\w/-]*)", re.I)
METRIC_RE = re.compile(r"(?:\$\s?\d+(?:[.,]\d+)?[kmb]?|\d+(?:[.,]\d+)?\s?%|\d+(?:[.,]\d+)?x\b|\b\d+(?:[.,]\d+)?\s?(?:ms|s|sec|mins?|hrs?|users|requests|req/s|rps|qps|k|m|b|\+))", re.I)


ENGINE_SPECS: list[dict[str, Any]] = [
    {
        "id": "jobscan",
        "name": "Jobscan Heuristic",
        "vendor": "Exact-Match + Recruiter Checklist",
        "philosophy": "Heavy exact/canonical hard-skill match rate, job title alignment, measurable results, and ATS searchability checks.",
        "formula": "0.45·HardSkill + 0.10·SoftSkill + 0.15·TitleAlign + 0.15·Searchability + 0.15·Impact",
        "weights": {
            "hard_skill": 0.45,
            "soft_skill": 0.10,
            "title_align": 0.15,
            "searchability": 0.15,
            "impact": 0.15,
        },
    },
    {
        "id": "resumeworded",
        "name": "ResumeWorded Impact",
        "vendor": "Bullet Quality & Quantified Impact",
        "philosophy": "Prioritizes CAR/STAR bullet structure, strong action verbs, quantified metrics, and penalizes buzzwords/repetition.",
        "formula": "0.40·Impact + 0.25·BrevityStyle + 0.20·HardSkill + 0.15·Readability",
        "weights": {
            "impact": 0.40,
            "brevity_style": 0.25,
            "hard_skill": 0.20,
            "readability": 0.15,
        },
    },
    {
        "id": "workday",
        "name": "Workday Strict Parser",
        "vendor": "Enterprise Schema & Linear Flow",
        "philosophy": "Enforces canonical section headers, parseable date ranges, contact fields, and linear single-column text extraction.",
        "formula": "0.35·Searchability + 0.25·StructureFlow + 0.25·HardSkill + 0.15·DateIntegrity",
        "weights": {
            "searchability": 0.35,
            "structure_flow": 0.25,
            "hard_skill": 0.25,
            "date_integrity": 0.15,
        },
    },
    {
        "id": "greenhouse",
        "name": "Greenhouse / Lever Semantic",
        "vendor": "BM25 + Contextual Relevance",
        "philosophy": "Evaluates BM25 term saturation, required-vs-preferred context, and anti-stuffing entropy alongside core skills.",
        "formula": "0.40·BM25 + 0.30·HardSkill + 0.15·TitleAlign + 0.15·EntropyAntiStuff",
        "weights": {
            "bm25": 0.40,
            "hard_skill": 0.30,
            "title_align": 0.15,
            "entropy_anti_stuff": 0.15,
        },
    },
    {
        "id": "composite",
        "name": "REA Clean-Room Meta",
        "vendor": "Reverse-Engineered Ensemble",
        "philosophy": "Balanced synthesis across parser integrity, semantic BM25 fit, keyword coverage, and recruiter impact heuristics.",
        "formula": "0.30·Jobscan + 0.25·Greenhouse + 0.25·ResumeWorded + 0.20·Workday",
        "weights": {
            "jobscan": 0.30,
            "greenhouse": 0.25,
            "resumeworded": 0.25,
            "workday": 0.20,
        },
    },
]


@dataclass
class ParsedDocument:
    raw_text: str
    normalized_text: str
    tokens: list[str]
    ngrams: Counter[str]
    sections: dict[str, str]
    bullets: list[str]
    dates: list[str]
    contacts: dict[str, Any]
    word_count: int
    line_count: int


def normalize_text(text: str) -> str:
    """Lowercase and normalize tech synonyms into canonical ATS tokens."""
    cleaned = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2022", "\n- ")
    lowered = cleaned.lower()
    for alias, canonical in sorted(SYNONYM_MAP.items(), key=lambda kv: len(kv[0]), reverse=True):
        pattern = re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])")
        lowered = pattern.sub(canonical, lowered)
    return lowered


def simple_stem(token: str) -> str:
    """Lightweight deterministic Porter-inspired suffix reduction."""
    if len(token) <= 3 or token in HARD_SKILL_LEXICON:
        return token
    for suffix in ("ings", "ing", "ations", "ation", "ments", "ment", "ness", "ities", "ity", "ies", "ied", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            if suffix == "ies":
                return token[:-3] + "y"
            if suffix == "ied":
                return token[:-3] + "y"
            return token[: -len(suffix)]
    return token


def tokenize(normalized: str) -> list[str]:
    raw_tokens = re.findall(r"[a-z0-9][a-z0-9.+#/-]*", normalized)
    tokens: list[str] = []
    for tok in raw_tokens:
        tok = tok.strip(".-/")
        if not tok or tok in STOPWORDS or len(tok) == 1:
            continue
        tokens.append(tok)
    return tokens


def extract_ngrams(tokens: list[str]) -> Counter[str]:
    counts: Counter[str] = Counter(tokens)
    for n in (2, 3):
        for i in range(len(tokens) - n + 1):
            phrase = " ".join(tokens[i : i + n])
            counts[phrase] += 1
    return counts


def parse_resume_structure(text: str) -> ParsedDocument:
    normalized = normalize_text(text)
    tokens = tokenize(normalized)
    ngrams = extract_ngrams(tokens)

    lines = [ln.rstrip() for ln in text.splitlines()]
    sections: dict[str, list[str]] = {"header": []}
    current_section = "header"
    bullets: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        matched_sec = None
        if len(stripped) <= 48:
            for sec_name, pat in SECTION_PATTERNS.items():
                if pat.match(stripped):
                    matched_sec = sec_name
                    break
        if matched_sec:
            current_section = matched_sec
            sections.setdefault(current_section, [])
            continue

        sections.setdefault(current_section, []).append(stripped)
        if re.match(r"^(?:[-*•▪◦]|\d+[.)])\s+", stripped):
            bullets.append(re.sub(r"^(?:[-*•▪◦]|\d+[.)])\s+", "", stripped))

    section_text = {k: "\n".join(v) for k, v in sections.items()}
    dates = DATE_RANGE_RE.findall(text)

    emails = EMAIL_RE.findall(text)
    phones = PHONE_RE.findall(text)
    urls = URL_RE.findall(text)
    contacts = {
        "email": emails[0] if emails else None,
        "phone": phones[0] if phones else None,
        "linkedin": next((u for u in urls if "linkedin.com" in u.lower()), None),
        "github": next((u for u in urls if "github.com" in u.lower()), None),
        "urls": urls[:5],
    }

    return ParsedDocument(
        raw_text=text,
        normalized_text=normalized,
        tokens=tokens,
        ngrams=ngrams,
        sections=section_text,
        bullets=bullets,
        dates=dates,
        contacts=contacts,
        word_count=len(re.findall(r"\b\w+\b", text)),
        line_count=len([l for l in lines if l.strip()]),
    )


def extract_jd_keywords(jd_text: str) -> dict[str, Any]:
    """Extract weighted required/preferred skills and key phrases from a Job Description."""
    norm_jd = normalize_text(jd_text)
    jd_tokens = tokenize(norm_jd)
    jd_ngrams = extract_ngrams(jd_tokens)

    # Identify line-level priority (required vs preferred)
    required_context_tokens: set[str] = set()
    preferred_context_tokens: set[str] = set()
    mode = "neutral"
    for raw_line in norm_jd.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if any(k in line for k in ("required", "must have", "minimum qualifications", "requirements", "what you bring")):
            mode = "required"
        elif any(k in line for k in ("preferred", "nice to have", "bonus", "plus")):
            mode = "preferred"
        line_toks = tokenize(line)
        line_grams = extract_ngrams(line_toks)
        if mode == "required":
            required_context_tokens.update(line_grams.keys())
        elif mode == "preferred":
            preferred_context_tokens.update(line_grams.keys())

    hard_skills: dict[str, dict[str, Any]] = {}
    soft_skills: dict[str, dict[str, Any]] = {}

    for skill in HARD_SKILL_LEXICON:
        cnt = jd_ngrams.get(skill, 0)
        if cnt > 0:
            priority = "required" if skill in required_context_tokens else ("preferred" if skill in preferred_context_tokens else "core")
            weight = 1.5 if priority == "required" else (0.75 if priority == "preferred" else 1.1)
            hard_skills[skill] = {"count": cnt, "priority": priority, "weight": weight}

    for skill in SOFT_SKILL_LEXICON:
        cnt = jd_ngrams.get(skill, 0)
        if cnt > 0:
            soft_skills[skill] = {"count": cnt, "priority": "soft", "weight": 1.0}

    # Also capture frequent domain terms from JD not in fixed lexicons
    stemmed_counts: Counter[str] = Counter(simple_stem(t) for t in jd_tokens if not t.isdigit())
    domain_terms: list[str] = []
    for term, cnt in jd_ngrams.most_common(40):
        if " " not in term and term not in HARD_SKILL_LEXICON and term not in SOFT_SKILL_LEXICON:
            if cnt >= 2 and len(term) >= 4 and not term.isdigit():
                domain_terms.append(term)
        if len(domain_terms) >= 12:
            break

    # Title extraction heuristic (first non-empty short line or explicit title phrase)
    jd_lines = [l.strip() for l in jd_text.splitlines() if l.strip()]
    inferred_title = jd_lines[0] if jd_lines else ""
    if len(inferred_title) > 72:
        inferred_title = " ".join(inferred_title.split()[:7])

    return {
        "hard_skills": hard_skills,
        "soft_skills": soft_skills,
        "domain_terms": domain_terms,
        "inferred_title": inferred_title,
        "tokens": jd_tokens,
        "stemmed_counts": stemmed_counts,
    }


def compute_bm25_score(resume_tokens: list[str], jd_tokens: list[str]) -> tuple[float, list[dict[str, Any]]]:
    """Compute normalized BM25-inspired relevance score between JD terms and Resume."""
    if not jd_tokens or not resume_tokens:
        return 0.0, []

    k1 = 1.5
    b = 0.75
    avgdl = 480.0
    dl = max(len(resume_tokens), 1)

    res_stems = Counter(simple_stem(t) for t in resume_tokens)
    jd_stems = Counter(simple_stem(t) for t in jd_tokens)

    total_score = 0.0
    max_possible = 0.0
    contributions: list[dict[str, Any]] = []

    for stem, q_freq in jd_stems.items():
        if len(stem) < 3 or stem.isdigit():
            continue
        # Proxy IDF favoring rare / multi-char technical stems
        idf = 1.2 + (0.6 if stem in HARD_SKILL_LEXICON else 0.25) + min(0.5, q_freq * 0.15)
        max_tf_factor = (k1 + 1.0) / (1.0 + k1 * ((1.0 - b) + b * (dl / avgdl)))
        max_possible += idf * max_tf_factor

        tf = res_stems.get(stem, 0)
        if tf > 0:
            tf_norm = (tf * (k1 + 1.0)) / (tf + k1 * ((1.0 - b) + b * (dl / avgdl)))
            term_score = idf * tf_norm
            total_score += term_score
            contributions.append({
                "term": stem,
                "jd_freq": q_freq,
                "resume_freq": tf,
                "idf": round(idf, 3),
                "bm25_contrib": round(term_score, 3),
            })

    contributions.sort(key=lambda x: x["bm25_contrib"], reverse=True)
    ratio = (total_score / max_possible) if max_possible > 0 else 0.0
    # Calibrate curve so realistic strong resumes hit 75-95%
    calibrated = min(100.0, round((ratio ** 0.72) * 108.0, 1))
    return calibrated, contributions[:15]


def analyze_resume(
    resume_text: str,
    jd_text: str,
    job_title: str = "",
    layout_hints: dict[str, Any] | None = None,
    custom_weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Run the full reverse-engineered ATS audit and return scores + mathematical trace."""
    doc = parse_resume_structure(resume_text)
    jd = extract_jd_keywords(jd_text)
    target_title = (job_title or jd["inferred_title"] or "").strip()

    # 1. Hard-skill & Soft-skill coverage (weighted by required/preferred context)
    hard_matched: list[dict[str, Any]] = []
    hard_missing: list[dict[str, Any]] = []
    total_hard_weight = 0.0
    matched_hard_weight = 0.0

    for skill, meta in sorted(jd["hard_skills"].items(), key=lambda kv: (-kv[1]["weight"], -kv[1]["count"], kv[0])):
        res_cnt = doc.ngrams.get(skill, 0)
        total_hard_weight += meta["weight"]
        entry = {
            "skill": skill,
            "jd_count": meta["count"],
            "resume_count": res_cnt,
            "priority": meta["priority"],
            "weight": meta["weight"],
        }
        if res_cnt > 0:
            matched_hard_weight += meta["weight"]
            hard_matched.append(entry)
        else:
            hard_missing.append(entry)

    # Fallback if JD had few explicit lexicon skills: use domain terms
    if total_hard_weight == 0 and jd["domain_terms"]:
        for term in jd["domain_terms"]:
            res_cnt = doc.ngrams.get(term, 0)
            total_hard_weight += 1.0
            entry = {"skill": term, "jd_count": 2, "resume_count": res_cnt, "priority": "core", "weight": 1.0}
            if res_cnt > 0:
                matched_hard_weight += 1.0
                hard_matched.append(entry)
            else:
                hard_missing.append(entry)

    hard_skill_score = round((matched_hard_weight / total_hard_weight) * 100.0, 1) if total_hard_weight > 0 else 75.0

    soft_matched: list[str] = []
    soft_missing: list[str] = []
    for skill in sorted(jd["soft_skills"].keys()):
        if doc.ngrams.get(skill, 0) > 0:
            soft_matched.append(skill)
        else:
            soft_missing.append(skill)
    total_soft = len(soft_matched) + len(soft_missing)
    soft_skill_score = round((len(soft_matched) / total_soft) * 100.0, 1) if total_soft > 0 else 80.0

    # 2. Job Title Alignment
    title_tokens = [t for t in tokenize(normalize_text(target_title)) if t not in {"senior", "jr", "ii", "iii", "staff", "lead", "principal"}]
    if title_tokens:
        title_hits = sum(1 for t in title_tokens if doc.ngrams.get(t, 0) > 0)
        exact_phrase = 1.0 if normalize_text(target_title) in doc.normalized_text else 0.0
        title_align_score = round(min(100.0, (title_hits / len(title_tokens)) * 80.0 + exact_phrase * 20.0), 1)
    else:
        title_align_score = 75.0

    # 3. Searchability & Workday Parser Checks
    has_email = doc.contacts["email"] is not None
    has_phone = doc.contacts["phone"] is not None
    has_links = bool(doc.contacts["linkedin"] or doc.contacts["github"])
    core_sections = ["experience", "education", "skills"]
    found_sections = [s for s in core_sections if s in doc.sections]
    optional_sections = [s for s in ("summary", "projects", "certifications") if s in doc.sections]

    searchability_checks = [
        {"label": "Contact Email Detected", "passed": has_email, "detail": doc.contacts["email"] or "Missing email"},
        {"label": "Phone Number Parseable", "passed": has_phone, "detail": doc.contacts["phone"] or "Missing phone"},
        {"label": "Professional Link (LinkedIn/GitHub)", "passed": has_links, "detail": doc.contacts["linkedin"] or doc.contacts["github"] or "None detected"},
        {"label": "Canonical Experience Section", "passed": "experience" in doc.sections, "detail": "Present" if "experience" in doc.sections else "Header not recognized"},
        {"label": "Canonical Skills Section", "passed": "skills" in doc.sections, "detail": "Present" if "skills" in doc.sections else "Header not recognized"},
        {"label": "Canonical Education Section", "passed": "education" in doc.sections, "detail": "Present" if "education" in doc.sections else "Header not recognized"},
    ]
    searchability_score = round((sum(1 for c in searchability_checks if c["passed"]) / len(searchability_checks)) * 100.0, 1)

    # 4. Date Integrity & Experience Span
    date_integrity_score = 100.0 if len(doc.dates) >= 2 else (65.0 if len(doc.dates) == 1 else 30.0)

    # 5. Structure & Linear Flow (Column/Table Trap Detection)
    layout_hints = layout_hints or {}
    multi_column_detected = bool(layout_hints.get("multi_column", False))
    image_heavy = bool(layout_hints.get("low_text_density", False))
    # Heuristic text-based multi-column check (excessive horizontal spacing inside lines)
    wide_gap_lines = sum(1 for ln in resume_text.splitlines() if re.search(r"\S\s{6,}\S", ln))
    if wide_gap_lines >= 6:
        multi_column_detected = True

    structure_flow_score = 96.0
    if multi_column_detected:
        structure_flow_score -= 28.0
    if image_heavy:
        structure_flow_score -= 30.0
    if doc.word_count < 180:
        structure_flow_score -= 25.0
    elif doc.word_count > 1250:
        structure_flow_score -= 12.0
    structure_flow_score = max(10.0, round(structure_flow_score, 1))

    # 6. Bullet Impact & Brevity / Style (ResumeWorded model)
    analyzed_bullets: list[dict[str, Any]] = []
    bullets_to_eval = doc.bullets if doc.bullets else [
        ln.strip() for ln in doc.sections.get("experience", "").splitlines() if len(ln.split()) >= 6
    ]
    quantified_count = 0
    strong_verb_count = 0
    weak_phrase_hits = 0
    pronoun_hits = 0

    for b in bullets_to_eval[:30]:
        words = b.split()
        first_word = re.sub(r"[^a-z-]", "", words[0].lower()) if words else ""
        has_verb = first_word in STRONG_ACTION_VERBS
        has_metric = bool(METRIC_RE.search(b))
        has_weak = any(wp in b.lower() for wp in WEAK_PHRASES)
        has_pronoun = bool(re.search(r"\b(i|my|me|we|our)\b", b, re.I))
        ideal_len = 9 <= len(words) <= 30

        if has_verb:
            strong_verb_count += 1
        if has_metric:
            quantified_count += 1
        if has_weak:
            weak_phrase_hits += 1
        if has_pronoun:
            pronoun_hits += 1

        bullet_score = 40 + (25 if has_verb else 0) + (25 if has_metric else 0) + (10 if ideal_len else 0) - (15 if has_weak else 0) - (10 if has_pronoun else 0)
        analyzed_bullets.append({
            "text": b,
            "words": len(words),
            "strong_verb": has_verb,
            "first_word": first_word,
            "quantified": has_metric,
            "weak_phrase": has_weak,
            "score": max(0, min(100, bullet_score)),
        })

    if bullets_to_eval:
        n_b = len(analyzed_bullets)
        quant_ratio = quantified_count / n_b
        verb_ratio = strong_verb_count / n_b
        impact_score = round(min(100.0, quant_ratio * 58.0 + verb_ratio * 42.0 + 10.0), 1)
    else:
        impact_score = 35.0

    buzzword_hits = [bw for bw in BUZZWORDS if bw in doc.normalized_text]
    brevity_style_score = 92.0 - len(buzzword_hits) * 8.0 - weak_phrase_hits * 6.0 - pronoun_hits * 5.0
    if doc.word_count < 250 or doc.word_count > 1100:
        brevity_style_score -= 12.0
    brevity_style_score = max(15.0, min(100.0, round(brevity_style_score, 1)))

    readability_score = round(min(100.0, 50.0 + (len(found_sections) * 10.0) + (len(optional_sections) * 6.0) + (12.0 if bullets_to_eval else 0.0)), 1)

    # 7. BM25 & Anti-Stuffing Entropy (Greenhouse / Lever model)
    bm25_score, bm25_terms = compute_bm25_score(doc.tokens, jd["tokens"])

    token_counts = Counter(doc.tokens)
    total_tok = max(len(doc.tokens), 1)
    entropy = -sum((c / total_tok) * math.log2(c / total_tok) for c in token_counts.values())
    max_single_ratio = (token_counts.most_common(1)[0][1] / total_tok) if token_counts else 0.0
    stuffed_terms = [t for t, c in token_counts.items() if c >= 9 and t in HARD_SKILL_LEXICON]
    entropy_anti_stuff = 95.0 if (entropy >= 5.5 and max_single_ratio < 0.06 and not stuffed_terms) else max(40.0, round(90.0 - len(stuffed_terms) * 12.0, 1))

    # 8. Evaluate each reverse-engineered ATS engine
    signals = {
        "hard_skill": hard_skill_score,
        "soft_skill": soft_skill_score,
        "title_align": title_align_score,
        "searchability": searchability_score,
        "impact": impact_score,
        "brevity_style": brevity_style_score,
        "readability": readability_score,
        "structure_flow": structure_flow_score,
        "date_integrity": date_integrity_score,
        "bm25": bm25_score,
        "entropy_anti_stuff": entropy_anti_stuff,
    }

    jobscan_score = round(
        0.45 * signals["hard_skill"]
        + 0.10 * signals["soft_skill"]
        + 0.15 * signals["title_align"]
        + 0.15 * signals["searchability"]
        + 0.15 * signals["impact"],
        1,
    )
    resumeworded_score = round(
        0.40 * signals["impact"]
        + 0.25 * signals["brevity_style"]
        + 0.20 * signals["hard_skill"]
        + 0.15 * signals["readability"],
        1,
    )
    workday_score = round(
        0.35 * signals["searchability"]
        + 0.25 * signals["structure_flow"]
        + 0.25 * signals["hard_skill"]
        + 0.15 * signals["date_integrity"],
        1,
    )
    greenhouse_score = round(
        0.40 * signals["bm25"]
        + 0.30 * signals["hard_skill"]
        + 0.15 * signals["title_align"]
        + 0.15 * signals["entropy_anti_stuff"],
        1,
    )

    if custom_weights:
        w_sum = sum(max(0.0, float(v)) for v in custom_weights.values()) or 1.0
        composite_score = round(
            sum((max(0.0, float(custom_weights.get(k, 0.0))) / w_sum) * signals.get(k, 0.0) for k in signals),
            1,
        )
    else:
        composite_score = round(
            0.30 * jobscan_score
            + 0.25 * greenhouse_score
            + 0.25 * resumeworded_score
            + 0.20 * workday_score,
            1,
        )

    engine_results = [
        {**ENGINE_SPECS[0], "score": jobscan_score},
        {**ENGINE_SPECS[1], "score": resumeworded_score},
        {**ENGINE_SPECS[2], "score": workday_score},
        {**ENGINE_SPECS[3], "score": greenhouse_score},
        {**ENGINE_SPECS[4], "score": composite_score},
    ]

    # Actionable prioritized recommendations
    recommendations: list[dict[str, Any]] = []
    req_missing = [m for m in hard_missing if m["priority"] == "required"]
    core_missing = [m for m in hard_missing if m["priority"] != "required"]
    if req_missing:
        recommendations.append({
            "severity": "critical",
            "title": f"Add {len(req_missing)} required JD skill(s) missing from resume",
            "detail": f"Missing high-weight required terms: {', '.join(m['skill'] for m in req_missing[:6])}.",
            "impact_pts": f"+{min(16, len(req_missing) * 3)} pts",
        })
    elif core_missing:
        recommendations.append({
            "severity": "warning",
            "title": f"Bridge {len(core_missing)} core technical keyword gap(s)",
            "detail": f"Consider weaving in: {', '.join(m['skill'] for m in core_missing[:6])}.",
            "impact_pts": f"+{min(10, len(core_missing) * 2)} pts",
        })

    if impact_score < 72:
        recommendations.append({
            "severity": "warning",
            "title": "Quantify more experience bullets with concrete metrics",
            "detail": f"Only {quantified_count}/{max(1, len(analyzed_bullets))} bullets contain measurable numbers (%, $, ms, scale).",
            "impact_pts": "+8 pts",
        })

    if multi_column_detected:
        recommendations.append({
            "severity": "critical",
            "title": "Multi-column or table-gap layout risk detected",
            "detail": "Workday/Taleo parsers read left-to-right across columns, scrambling dates and job titles. Use a single-column flow.",
            "impact_pts": "+7 pts",
        })

    if buzzword_hits or weak_phrase_hits:
        recommendations.append({
            "severity": "info",
            "title": "Replace passive phrasing and clichés with action verbs",
            "detail": f"Detected {len(buzzword_hits)} buzzword(s) and {weak_phrase_hits} passive bullet opener(s).",
            "impact_pts": "+4 pts",
        })

    if not has_email or not has_phone or len(found_sections) < 3:
        recommendations.append({
            "severity": "critical",
            "title": "Fix missing contact or canonical section headers",
            "detail": "Ensure Email, Phone, Experience, Skills, and Education appear as plain text (not inside PDF header/footer boxes).",
            "impact_pts": "+6 pts",
        })

    improvement_potential = compute_improvement_potential(
        signals=signals,
        composite_score=composite_score,
        hard_missing=hard_missing,
        analyzed_bullets=analyzed_bullets,
        multi_column_detected=multi_column_detected,
        searchability_checks=searchability_checks,
        buzzword_hits=buzzword_hits,
        weak_phrase_hits=weak_phrase_hits,
    )

    return {
        "overall_score": composite_score,
        "grade": "Elite Match" if composite_score >= 85 else ("Strong Fit" if composite_score >= 72 else ("Needs Tuning" if composite_score >= 55 else "ATS Risk")),
        "engines": engine_results,
        "signals": signals,
        "improvement_potential": improvement_potential,
        "keywords": {
            "hard_matched": hard_matched,
            "hard_missing": hard_missing,
            "soft_matched": soft_matched,
            "soft_missing": soft_missing,
            "domain_terms": jd["domain_terms"],
        },
        "parser_simulation": {
            "word_count": doc.word_count,
            "line_count": doc.line_count,
            "sections_found": list(doc.sections.keys()),
            "dates_parsed": doc.dates,
            "contacts": doc.contacts,
            "searchability_checks": searchability_checks,
            "multi_column_risk": multi_column_detected,
            "buzzwords_found": buzzword_hits,
            "weak_phrase_hits": weak_phrase_hits,
        },
        "bullets": analyzed_bullets,
        "reverse_engineering_trace": {
            "target_title": target_title,
            "title_tokens": title_tokens,
            "bm25_top_terms": bm25_terms,
            "token_entropy_bits": round(entropy, 3),
            "stuffed_terms": stuffed_terms,
            "equations": {
                "jobscan": f"0.45({signals['hard_skill']}) + 0.10({signals['soft_skill']}) + 0.15({signals['title_align']}) + 0.15({signals['searchability']}) + 0.15({signals['impact']}) = {jobscan_score}",
                "resumeworded": f"0.40({signals['impact']}) + 0.25({signals['brevity_style']}) + 0.20({signals['hard_skill']}) + 0.15({signals['readability']}) = {resumeworded_score}",
                "workday": f"0.35({signals['searchability']}) + 0.25({signals['structure_flow']}) + 0.25({signals['hard_skill']}) + 0.15({signals['date_integrity']}) = {workday_score}",
                "greenhouse": f"0.40({signals['bm25']}) + 0.30({signals['hard_skill']}) + 0.15({signals['title_align']}) + 0.15({signals['entropy_anti_stuff']}) = {greenhouse_score}",
            },
        },
        "recommendations": recommendations,
    }


def _rewrite_bullet(bullet: dict[str, Any], missing_skills: list[str]) -> dict[str, str]:
    raw = bullet["text"].strip()
    cleaned = raw
    for wp in WEAK_PHRASES:
        cleaned = re.sub(rf"^{re.escape(wp)}\s*", "", cleaned, flags=re.I)
    cleaned = cleaned.lstrip(" :-")
    if cleaned:
        cleaned = cleaned[0].lower() + cleaned[1:]

    verb = "Engineered" if any(k in raw.lower() for k in ("api", "service", "code", "bug", "system", "web", "app")) else "Architected"
    if bullet["strong_verb"]:
        rewritten = raw
    else:
        rewritten = f"{verb} {cleaned}"

    if not bullet["quantified"]:
        rewritten = rewritten.rstrip(".") + ", improving throughput/latency by [X%] across [N+] users."

    if missing_skills:
        skill_hint = missing_skills[0]
        if skill_hint.lower() not in rewritten.lower():
            rewritten = rewritten.rstrip(".") + f" using {skill_hint}."

    issues = []
    if not bullet["strong_verb"]:
        issues.append("Passive opener")
    if not bullet["quantified"]:
        issues.append("No quantified metric")
    if bullet["weak_phrase"]:
        issues.append("Weak filler phrase")

    return {
        "before": raw,
        "after": rewritten,
        "reason": " · ".join(issues) if issues else "Keyword enrichment",
    }


def compute_improvement_potential(
    signals: dict[str, float],
    composite_score: float,
    hard_missing: list[dict[str, Any]],
    analyzed_bullets: list[dict[str, Any]],
    multi_column_detected: bool,
    searchability_checks: list[dict[str, Any]],
    buzzword_hits: list[str],
    weak_phrase_hits: int,
) -> dict[str, Any]:
    """Simulate realistic score ceiling and generate step-by-step lift levers + rewrites."""
    target_signals = {
        "hard_skill": min(96.0, max(signals["hard_skill"], 90.0)),
        "soft_skill": min(95.0, max(signals["soft_skill"], 88.0)),
        "title_align": min(96.0, max(signals["title_align"], 90.0)),
        "searchability": 100.0,
        "impact": min(94.0, max(signals["impact"], 88.0)),
        "brevity_style": min(96.0, max(signals["brevity_style"], 92.0)),
        "readability": min(96.0, max(signals["readability"], 92.0)),
        "structure_flow": 96.0,
        "date_integrity": 100.0,
        "bm25": min(92.0, max(signals["bm25"], 84.0)),
        "entropy_anti_stuff": 95.0,
    }

    def _composite_from(sig: dict[str, float]) -> float:
        js = 0.45 * sig["hard_skill"] + 0.10 * sig["soft_skill"] + 0.15 * sig["title_align"] + 0.15 * sig["searchability"] + 0.15 * sig["impact"]
        rw = 0.40 * sig["impact"] + 0.25 * sig["brevity_style"] + 0.20 * sig["hard_skill"] + 0.15 * sig["readability"]
        wd = 0.35 * sig["searchability"] + 0.25 * sig["structure_flow"] + 0.25 * sig["hard_skill"] + 0.15 * sig["date_integrity"]
        gh = 0.40 * sig["bm25"] + 0.30 * sig["hard_skill"] + 0.15 * sig["title_align"] + 0.15 * sig["entropy_anti_stuff"]
        return round(min(98.5, 0.30 * js + 0.25 * gh + 0.25 * rw + 0.20 * wd), 1)

    projected_ceiling = max(composite_score, _composite_from(target_signals))
    total_gain = round(max(0.0, projected_ceiling - composite_score), 1)

    lift_ladder: list[dict[str, Any]] = []

    if hard_missing and signals["hard_skill"] < target_signals["hard_skill"]:
        s_copy = dict(signals)
        s_copy["hard_skill"] = target_signals["hard_skill"]
        s_copy["bm25"] = target_signals["bm25"]
        gain = round(max(0.5, _composite_from(s_copy) - composite_score), 1)
        missing_names = [m["skill"] for m in hard_missing[:5]]
        lift_ladder.append({
            "lever": "Close Missing JD Skills",
            "gain_pts": gain,
            "current": f"{signals['hard_skill']}%",
            "target": f"{target_signals['hard_skill']}%",
            "how_to": f"Integrate authentic experience with: {', '.join(missing_names)}.",
        })

    if signals["impact"] < target_signals["impact"] or buzzword_hits or weak_phrase_hits:
        s_copy = dict(signals)
        s_copy["impact"] = target_signals["impact"]
        s_copy["brevity_style"] = target_signals["brevity_style"]
        gain = round(max(0.5, _composite_from(s_copy) - composite_score), 1)
        lift_ladder.append({
            "lever": "Quantify Bullets & Action Verbs",
            "gain_pts": gain,
            "current": f"{signals['impact']}%",
            "target": f"{target_signals['impact']}%",
            "how_to": "Open every bullet with a strong past-tense verb and add measurable scale (%, $, ms, req/s).",
        })

    failed_checks = [c["label"] for c in searchability_checks if not c["passed"]]
    if failed_checks or multi_column_detected or signals["date_integrity"] < 100.0:
        s_copy = dict(signals)
        s_copy["searchability"] = 100.0
        s_copy["structure_flow"] = 96.0
        s_copy["date_integrity"] = 100.0
        gain = round(max(0.5, _composite_from(s_copy) - composite_score), 1)
        lift_ladder.append({
            "lever": "Fix Workday Parser & Layout Traps",
            "gain_pts": gain,
            "current": f"{signals['searchability']}%",
            "target": "100%",
            "how_to": "Use a single-column layout, standard Experience/Skills/Education headings, and MM/YYYY date ranges.",
        })

    if signals["title_align"] < target_signals["title_align"]:
        s_copy = dict(signals)
        s_copy["title_align"] = target_signals["title_align"]
        gain = round(max(0.4, _composite_from(s_copy) - composite_score), 1)
        lift_ladder.append({
            "lever": "Align Target Role Title",
            "gain_pts": gain,
            "current": f"{signals['title_align']}%",
            "target": f"{target_signals['title_align']}%",
            "how_to": "Mirror the exact target role title in your Summary headline to boost exact-phrase weighting.",
        })

    lift_ladder.sort(key=lambda x: x["gain_pts"], reverse=True)

    weakest_bullets = sorted(analyzed_bullets, key=lambda b: b["score"])[:4]
    missing_skill_names = [m["skill"] for m in hard_missing]
    rewrites = [
        _rewrite_bullet(b, missing_skill_names[i : i + 1])
        for i, b in enumerate(weakest_bullets)
        if b["score"] < 90 or missing_skill_names
    ]

    tier = (
        "High Upside (+15 pts or more)"
        if total_gain >= 15
        else ("Strong Refinement (+6 to +14 pts)" if total_gain >= 6 else "Near Optimal Ceiling")
    )

    return {
        "current_score": composite_score,
        "projected_ceiling": projected_ceiling,
        "total_gain_pts": total_gain,
        "tier": tier,
        "lift_ladder": lift_ladder,
        "bullet_rewrites": rewrites[:4],
    }
