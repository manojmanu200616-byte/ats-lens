"""Clean-room website & ATS job-page inspector.

Fetches public web pages, fingerprints embedded ATS vendors / JS stacks,
extracts structured JobPosting JSON-LD or readable job descriptions, and
surfaces observable client-side scoring/parsing signals.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

ATS_FINGERPRINTS: list[dict[str, Any]] = [
    {"vendor": "Greenhouse", "patterns": ["greenhouse.io", "grnhse", "gh_src", "greenhouse-job-board"], "model_hint": "greenhouse"},
    {"vendor": "Lever", "patterns": ["lever.co", "jobs.lever.co", "lever-analytics"], "model_hint": "greenhouse"},
    {"vendor": "Workday", "patterns": ["myworkdayjobs.com", "workdaycdn", "wd1.", "wd5."], "model_hint": "workday"},
    {"vendor": "Ashby", "patterns": ["ashbyhq.com", "__ashby"], "model_hint": "greenhouse"},
    {"vendor": "SmartRecruiters", "patterns": ["smartrecruiters.com", "smartapply"], "model_hint": "workday"},
    {"vendor": "iCIMS", "patterns": ["icims.com", "icims_"], "model_hint": "workday"},
    {"vendor": "Taleo", "patterns": ["taleo.net", "taleo"], "model_hint": "workday"},
    {"vendor": "Jobscan / Resume Scanner", "patterns": ["jobscan", "matchrate", "hard-skills", "ats-score"], "model_hint": "jobscan"},
    {"vendor": "ResumeWorded / Impact", "patterns": ["resumeworded", "action-verbs", "bullet-score"], "model_hint": "resumeworded"},
]

CLIENT_SIGNAL_REGEXES: list[tuple[str, re.Pattern[str]]] = [
    ("Scoring / Weight Config", re.compile(r"\b(?:atsScore|matchRate|matchScore|skillWeight|hardSkills?|softSkills?|keywordDensity|tfidf|bm25)\b", re.I)),
    ("Client PDF/DOCX Parser", re.compile(r"\b(?:pdfjs|pdf\.worker|mammoth|docx|pdf-parse|tika)\b", re.I)),
    ("API Endpoints", re.compile(r"['\"](/api/[a-zA-Z0-9_/-]{2,48})['\"]")),
    ("Frontend Framework", re.compile(r"\b(?:__NEXT_DATA__|__NUXT__|react-dom|three\.min|anime\.min)\b", re.I)),
]


def _is_safe_public_url(url: str) -> tuple[bool, str]:
    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False, "Invalid URL format."
    if parsed.scheme not in ("http", "https"):
        return False, "Only http:// and https:// URLs are supported."
    host = parsed.hostname
    if not host:
        return False, "URL is missing a hostname."
    if host.lower() in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
        return False, "Localhost addresses are blocked."
    try:
        resolved = socket.gethostbyname(host)
        ip = ipaddress.ip_address(resolved)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False, "Private or reserved IP targets are not permitted."
    except Exception:
        # Let requests surface DNS error naturally if unreachable
        pass
    return True, ""


def inspect_website(url: str) -> dict[str, Any]:
    """Fetch a public job or ATS website and extract ATS vendor + JD + client signals."""
    ok, err = _is_safe_public_url(url)
    if not ok:
        return {"ok": False, "error": err}

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    try:
        resp = requests.get(url.strip(), headers=headers, timeout=10, allow_redirects=True)
    except requests.RequestException as exc:
        return {"ok": False, "error": f"Network request failed: {exc}"}

    final_url = resp.url
    html = resp.text[:600_000]
    lower_html = html.lower()
    soup = BeautifulSoup(html, "html.parser")

    # 1. Detect ATS vendor fingerprints
    detected_vendors: list[dict[str, str]] = []
    for fp in ATS_FINGERPRINTS:
        hits = [p for p in fp["patterns"] if p in lower_html or p in final_url.lower()]
        if hits:
            detected_vendors.append({
                "vendor": fp["vendor"],
                "matched_on": ", ".join(hits[:3]),
                "recommended_model": fp["model_hint"],
            })

    # 2. Extract JSON-LD JobPosting schema if present
    job_posting: dict[str, Any] = {}
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = (script.string or "").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("@type") == "JobPosting" or (isinstance(item.get("@type"), list) and "JobPosting" in item.get("@type", [])):
                raw_desc = str(item.get("description", ""))
                clean_desc = BeautifulSoup(raw_desc, "html.parser").get_text("\n", strip=True)
                org = item.get("hiringOrganization")
                org_name = org.get("name", "") if isinstance(org, dict) else str(org or "")
                job_posting = {
                    "title": item.get("title", ""),
                    "company": org_name,
                    "description": clean_desc,
                }
                break
        if job_posting:
            break

    # 3. Scan scripts & HTML for reverse-engineering signals
    script_srcs = [s.get("src", "") for s in soup.find_all("script") if s.get("src")]
    inline_code = "\n".join((s.string or "")[:40_000] for s in soup.find_all("script") if not s.get("src"))
    probe_corpus = html + "\n" + "\n".join(script_srcs) + "\n" + inline_code

    client_signals: list[dict[str, Any]] = []
    for label, pattern in CLIENT_SIGNAL_REGEXES:
        matches = list(dict.fromkeys(pattern.findall(probe_corpus)))[:8]
        if matches:
            client_signals.append({"category": label, "tokens": matches})

    # 4. Extract clean readable page text as fallback JD
    title_tag = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        tag.decompose()
    main_el = soup.find("main") or soup.find("article") or soup.body or soup
    raw_lines = [ln.strip() for ln in main_el.get_text("\n").splitlines()]
    clean_lines = [ln for ln in raw_lines if len(ln) > 2]
    fallback_text = "\n".join(clean_lines)[:12_000]

    extracted_title = job_posting.get("title") or title_tag.split("|")[0].split("-")[0].strip()
    extracted_jd = job_posting.get("description") or fallback_text

    return {
        "ok": True,
        "url": final_url,
        "status_code": resp.status_code,
        "page_title": title_tag,
        "job_title": extracted_title,
        "company": job_posting.get("company", ""),
        "schema_detected": bool(job_posting),
        "detected_vendors": detected_vendors,
        "client_signals": client_signals,
        "script_count": len(script_srcs),
        "sample_scripts": script_srcs[:8],
        "extracted_jd": extracted_jd,
    }
