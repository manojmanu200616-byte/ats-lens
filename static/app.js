// ATS // LENS — Swiss Editorial 3-Step Controller + Anime.js + Adaptive WebGL

import { initWebGLScenes } from "/webgl-scene.js";

let anime = null;
let pdfjsLib = null;

const state = {
  theme: localStorage.getItem("ats_lens_theme_v2") || "dark",
  step: 1,
  lastAudit: null,
  samples: [],
  layoutHints: {},
  unstopLoaded: false,
  unstopJobs: [],
  user: null,
  customWeights: {
    hard_skill: 30,
    bm25: 25,
    impact: 20,
    searchability: 15,
    title_align: 10,
    structure_flow: 10,
  },
  webgl: { setScoreAccent: () => {}, updateOrbSignals: () => {}, setTheme: () => {} },
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  if (anime) {
    anime.remove(el);
    anime({
      targets: el,
      opacity: [0, 1],
      translateY: [10, 0],
      duration: 240,
      easing: "easeOutCubic",
      complete: () => {
        setTimeout(() => {
          anime({ targets: el, opacity: 0, translateY: 10, duration: 240, easing: "easeInCubic" });
        }, 2300);
      },
    });
  } else {
    el.style.opacity = "1";
    el.style.transform = "translateY(0)";
    setTimeout(() => {
      el.style.opacity = "0";
    }, 2500);
  }
}

// Theme Switcher (Obsidian Dark <-> Alabaster Light)
function applyTheme(theme) {
  state.theme = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", state.theme);
  localStorage.setItem("ats_lens_theme_v2", state.theme);
  $("#theme-icon").textContent = state.theme === "dark" ? "☀" : "☾";
  $("#theme-label").textContent = state.theme === "dark" ? "Light Mode" : "Dark Mode";
  state.webgl.setTheme(state.theme);
  if (state.lastAudit) {
    state.webgl.setScoreAccent(Number(state.lastAudit.overall_score || 0));
  }
}

// Aceternity Hairline Spotlight Tracking
function bindSpotlights() {
  document.addEventListener("pointermove", (e) => {
    $$(".spotlight-surface").forEach((el) => {
      const rect = el.getBoundingClientRect();
      el.style.setProperty("--mx", `${e.clientX - rect.left}px`);
      el.style.setProperty("--my", `${e.clientY - rect.top}px`);
    });
  });
}

// Guided 3-Step Switcher
function goToStep(stepNum) {
  const target = Number(stepNum);
  state.step = target;

  $$(".step-tab").forEach((tab) => {
    const active = Number(tab.dataset.step) === target;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
  });

  $$(".step-panel").forEach((panel) => {
    const active = panel.id === `step-${target}`;
    panel.classList.toggle("active", active);
    if (active && anime) {
      anime({
        targets: panel,
        opacity: [0, 1],
        translateY: [10, 0],
        duration: 360,
        easing: "easeOutQuart",
      });
    }
  });

  if (target === 2 && !state.lastAudit && $("#resume-input").value.trim() && $("#jd-input").value.trim()) {
    runAudit(false);
  }
  if (target === 3 && !state.unstopLoaded) {
    runUnstopSearch();
  }
  if (target === 4) {
    const titleHint = $("#job-title-input").value.trim();
    if (titleHint && !$("#interview-custom-designation").value.trim()) {
      $("#interview-custom-designation").value = titleHint;
    }
  } else if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function updateWordCount() {
  const txt = $("#resume-input").value.trim();
  const words = txt ? txt.split(/\s+/).length : 0;
  $("#resume-meta").textContent = `${words} words`;
}

// Local PDF.js extraction with X-coordinate column clustering
async function parsePdfLocally(file) {
  if (!pdfjsLib) {
    pdfjsLib = await import("https://esm.sh/pdfjs-dist@4.8.69/build/pdf.mjs");
    pdfjsLib.GlobalWorkerOptions.workerSrc = "https://esm.sh/pdfjs-dist@4.8.69/build/pdf.worker.mjs";
  }
  const buf = await file.arrayBuffer();
  const pdf = await pdfjsLib.getDocument({ data: buf }).promise;
  let fullText = "";
  let multiColVotes = 0;

  for (let p = 1; p <= pdf.numPages; p++) {
    const page = await pdf.getPage(p);
    const content = await page.getTextContent();
    const xCoords = [];
    const lines = [];
    let currentY = null;
    let lineBuf = [];

    for (const item of content.items) {
      if (!item.str || !item.str.trim()) continue;
      const x = Math.round(item.transform[4]);
      const y = Math.round(item.transform[5]);
      xCoords.push(x);
      if (currentY === null || Math.abs(y - currentY) <= 4) {
        lineBuf.push(item.str);
      } else {
        lines.push(lineBuf.join(" "));
        lineBuf = [item.str];
      }
      currentY = y;
    }
    if (lineBuf.length) lines.push(lineBuf.join(" "));
    fullText += lines.join("\n") + "\n\n";

    const leftCount = xCoords.filter((x) => x < 240).length;
    const rightCount = xCoords.filter((x) => x > 295).length;
    if (leftCount > 15 && rightCount > 15) multiColVotes++;
  }

  return {
    text: fullText.trim(),
    layoutHints: {
      multi_column: multiColVotes > 0,
      low_text_density: fullText.trim().length < 120,
      pages: pdf.numPages,
    },
  };
}

async function handleFileUpload(file) {
  if (!file) return;
  $("#file-badge").textContent = file.name;
  state.layoutHints = {};

  if (file.name.toLowerCase().endsWith(".pdf")) {
    try {
      showToast("Parsing PDF locally via PDF.js...");
      const parsed = await parsePdfLocally(file);
      if (parsed.text.length > 40) {
        $("#resume-input").value = parsed.text;
        state.layoutHints = parsed.layoutHints;
        updateWordCount();
        showToast(
          parsed.layoutHints.multi_column
            ? "PDF parsed (multi-column risk flagged)"
            : `PDF parsed cleanly (${parsed.layoutHints.pages} page)`
        );
        return;
      }
    } catch (err) {
      console.warn("PDF.js fallback to Python:", err);
    }
  }

  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/extract-file", { method: "POST", body: fd });
  const data = await res.json();
  if (!res.ok) {
    showToast(data.error || "Could not parse file.");
    return;
  }
  $("#resume-input").value = data.text || "";
  updateWordCount();
  showToast(`Loaded ${data.filename}`);
}

function animateNumber(el, target, decimals = 1) {
  if (!el) return;
  const start = parseFloat(el.textContent) || 0;
  if (anime) {
    const obj = { val: start };
    anime({
      targets: obj,
      val: target,
      duration: 720,
      easing: "easeOutExpo",
      update: () => {
        el.textContent = obj.val.toFixed(decimals);
      },
    });
  } else {
    el.textContent = target.toFixed(decimals);
  }
}

function renderAuditResults(data) {
  state.lastAudit = data;
  const score = Number(data.overall_score || 0);

  state.webgl.setScoreAccent(score);
  state.webgl.updateOrbSignals(score);

  const circumference = 2 * Math.PI * 62; // ~389.56
  const offset = circumference * (1 - Math.min(100, Math.max(0, score)) / 100);
  const gauge = $("#gauge-fill");
  const strokeVar =
    score >= 82 ? "var(--emerald)" : score >= 65 ? "var(--accent)" : score >= 50 ? "var(--amber)" : "var(--rose)";
  gauge.style.stroke = strokeVar;

  if (anime) {
    anime({ targets: gauge, strokeDashoffset: offset, duration: 900, easing: "easeOutExpo" });
  } else {
    gauge.style.strokeDashoffset = String(offset);
  }

  animateNumber($("#overall-score"), score, 1);

  const badge = $("#grade-badge");
  badge.textContent = data.grade;
  badge.className = "grade-tag" + (score < 55 ? " risk" : score < 72 ? " warn" : "");

  $("#score-headline").textContent =
    score >= 85
      ? "High-confidence pass across major ATS parsers."
      : score >= 72
      ? "Competitive alignment — refine metrics and missing keywords."
      : score >= 55
      ? "Moderate ATS friction — close required gaps first."
      : "High rejection risk — structural or keyword mismatch.";

  const sig = data.signals || {};
  const imp = data.improvement_potential || {};
  $("#score-desc").textContent = `Target: "${data.reverse_engineering_trace?.target_title || "Role"}" · ${data.parser_simulation?.word_count || 0} words parsed.`;
  $("#stat-hard").textContent = `${sig.hard_skill ?? 0}%`;
  $("#stat-bm25").textContent = `${sig.bm25 ?? 0}%`;
  $("#stat-impact").textContent = `${sig.impact ?? 0}%`;
  $("#stat-ceiling").textContent = imp.projected_ceiling ? `${imp.projected_ceiling} (+${imp.total_gain_pts})` : "—";

  // 5-Engine Editorial Ledger
  $("#engines-grid").innerHTML = (data.engines || [])
    .map(
      (eng) => `
      <div class="engine-ledger-row" title="${escapeHtml(eng.philosophy)}">
        <div>
          <div class="engine-ledger-name">${escapeHtml(eng.name)}</div>
          <div class="engine-ledger-sub">${escapeHtml(eng.vendor)}</div>
        </div>
        <div class="hairline-bar"><div class="hairline-bar-fill" data-width="${eng.score}%"></div></div>
        <div class="engine-ledger-val">${Number(eng.score).toFixed(1)}</div>
      </div>
    `
    )
    .join("");

  if (anime) {
    anime({
      targets: ".hairline-bar-fill",
      width: (el) => el.dataset.width,
      delay: anime.stagger(60),
      duration: 700,
      easing: "easeOutQuart",
    });
  } else {
    $$(".hairline-bar-fill").forEach((el) => (el.style.width = el.dataset.width));
  }

  // Subtab 1: How Much Can It Improve
  const ladder = imp.lift_ladder || [];
  const rewrites = imp.bullet_rewrites || [];
  $("#subtab-improve").innerHTML = `
    <div class="two-col-grid">
      <div class="panel-box spotlight-surface">
        <div class="pane-meta">
          <span class="kicker">Projected Score Ceiling</span>
          <span class="mono-stat" style="color: var(--emerald);">+${imp.total_gain_pts ?? 0} pts upside</span>
        </div>
        <div style="display:flex; align-items:baseline; gap:14px; margin-bottom:14px;">
          <span class="serif-score" style="color: var(--text-muted); font-size: 36px;">${imp.current_score ?? score}</span>
          <span class="mono-stat">→</span>
          <span class="serif-score" style="color: var(--emerald); font-size: 46px;">${imp.projected_ceiling ?? score}</span>
        </div>
        <div class="hairline-bar" style="height: 6px; margin-bottom: 18px;">
          <div style="position:absolute; inset:0 auto 0 0; width:${Math.min(100, imp.projected_ceiling ?? score)}%; background: var(--emerald); opacity: 0.35;"></div>
          <div style="position:absolute; inset:0 auto 0 0; width:${Math.min(100, imp.current_score ?? score)}%; background: var(--text);"></div>
        </div>
        <div class="kicker" style="margin-bottom: 8px;">Score Lift Ladder</div>
        ${
          ladder.length
            ? ladder
                .map(
                  (l) => `
              <div class="ledger-item">
                <div>
                  <div style="font-weight:500; font-size:13px;">${escapeHtml(l.lever)} <span class="mono-stat">(${escapeHtml(l.current)} → ${escapeHtml(l.target)})</span></div>
                  <div class="score-subcopy">${escapeHtml(l.how_to)}</div>
                </div>
                <span class="pts-tag">+${l.gain_pts} pts</span>
              </div>
            `
                )
                .join("")
            : '<div class="empty-note">Already near optimal ATS score ceiling.</div>'
        }
      </div>

      <div class="panel-box spotlight-surface">
        <div class="pane-meta">
          <span class="kicker">Before → Suggested Bullet Upgrades</span>
          <span class="mono-stat">${rewrites.length} templates</span>
        </div>
        ${
          rewrites.length
            ? rewrites
                .map(
                  (rw) => `
              <div class="rewrite-block">
                <div class="kicker" style="color: var(--accent);">${escapeHtml(rw.reason)}</div>
                <div class="rewrite-before">Before: ${escapeHtml(rw.before)}</div>
                <div class="rewrite-after">Suggested: ${escapeHtml(rw.after)}</div>
              </div>
            `
                )
                .join("")
            : '<div class="empty-note">All scanned bullets already use strong verbs and metrics.</div>'
        }
      </div>
    </div>
  `;

  // Subtab 2: Keyword Matrix
  const kw = data.keywords || {};
  const missingReq = (kw.hard_missing || []).filter((k) => k.priority === "required");
  const missingOther = (kw.hard_missing || []).filter((k) => k.priority !== "required");
  $("#subtab-keywords").innerHTML = `
    <div class="panel-box spotlight-surface">
      <div class="kicker" style="margin-bottom: 8px;">Missing Required Skills (${missingReq.length})</div>
      <div class="kw-cloud">
        ${
          missingReq.length
            ? missingReq.map((k) => `<span class="kw-chip req">${escapeHtml(k.skill)} · JD:${k.jd_count}</span>`).join("")
            : '<span class="mono-stat">None — all required skills matched.</span>'
        }
      </div>
      <div class="kicker" style="margin-bottom: 8px;">Missing Core / Preferred Skills (${missingOther.length})</div>
      <div class="kw-cloud">
        ${
          missingOther.length
            ? missingOther.map((k) => `<span class="kw-chip warn">${escapeHtml(k.skill)} · JD:${k.jd_count}</span>`).join("")
            : '<span class="mono-stat">Full core skill coverage.</span>'
        }
      </div>
      <div class="kicker" style="margin-bottom: 8px;">Matched Hard Skills (${(kw.hard_matched || []).length})</div>
      <div class="kw-cloud">
        ${(kw.hard_matched || [])
          .map((k) => `<span class="kw-chip ok">${escapeHtml(k.skill)} · CV:${k.resume_count}</span>`)
          .join("")}
      </div>
      <div class="kicker" style="margin-bottom: 8px;">Soft Skills</div>
      <div class="kw-cloud" style="margin-bottom:0;">
        ${(kw.soft_matched || []).map((s) => `<span class="kw-chip ok">${escapeHtml(s)}</span>`).join("")}
        ${(kw.soft_missing || []).map((s) => `<span class="kw-chip warn">${escapeHtml(s)}</span>`).join("")}
      </div>
    </div>
  `;

  // Subtab 3: Parser & Traps
  const ps = data.parser_simulation || {};
  $("#subtab-parser").innerHTML = `
    <div class="panel-box spotlight-surface">
      <div class="two-col-grid" style="gap: 12px 24px;">
        ${(ps.searchability_checks || [])
          .map(
            (c) => `
            <div class="ledger-item">
              <div>
                <div style="font-weight:500; font-size:13px;">${c.passed ? "✓" : "✕"} ${escapeHtml(c.label)}</div>
                <div class="mono-stat">${escapeHtml(c.detail)}</div>
              </div>
              <span class="kw-chip ${c.passed ? "ok" : "req"}">${c.passed ? "PASS" : "MISSING"}</span>
            </div>
          `
          )
          .join("")}
        <div class="ledger-item">
          <div>
            <div style="font-weight:500; font-size:13px;">Single-Column Linear Flow</div>
            <div class="mono-stat">${ps.multi_column_risk ? "Multi-column / wide gap detected" : "Clean linear read order"}</div>
          </div>
          <span class="kw-chip ${ps.multi_column_risk ? "req" : "ok"}">${ps.multi_column_risk ? "RISK" : "PASS"}</span>
        </div>
        <div class="ledger-item">
          <div>
            <div style="font-weight:500; font-size:13px;">Dates Parsed (${(ps.dates_parsed || []).length})</div>
            <div class="mono-stat">${(ps.dates_parsed || []).slice(0, 3).map(escapeHtml).join(" · ") || "None detected"}</div>
          </div>
          <span class="kw-chip ${(ps.dates_parsed || []).length >= 2 ? "ok" : "warn"}">${(ps.dates_parsed || []).length >= 2 ? "PASS" : "CHECK"}</span>
        </div>
      </div>
    </div>
  `;

  // Subtab 4: Bullet Audit
  const bullets = data.bullets || [];
  $("#subtab-bullets").innerHTML = `
    <div class="panel-box spotlight-surface">
      ${
        bullets.length
          ? bullets
              .slice(0, 12)
              .map(
                (b) => `
              <div class="ledger-item">
                <div>
                  <div style="font-size:13px; margin-bottom:6px;">${escapeHtml(b.text)}</div>
                  <div style="display:flex; gap:6px; flex-wrap:wrap;">
                    <span class="kw-chip ${b.strong_verb ? "ok" : "req"}">${b.strong_verb ? "Strong Verb" : "Weak Opener"}</span>
                    <span class="kw-chip ${b.quantified ? "ok" : "warn"}">${b.quantified ? "Quantified" : "No Metric"}</span>
                    <span class="kw-chip">${b.words} words</span>
                  </div>
                </div>
                <span class="mono-stat">${b.score}/100</span>
              </div>
            `
              )
              .join("")
          : '<div class="empty-note">Prefix experience achievements with "-" or "•" for bullet telemetry.</div>'
      }
    </div>
  `;

  // Subtab 5: Decompile Trace
  const trace = data.reverse_engineering_trace || {};
  $("#equations-list").innerHTML = Object.entries(trace.equations || {})
    .map(
      ([name, expr]) => `
      <div class="formula-line">
        <div class="kicker" style="font-size: 9px; margin-bottom: 3px;">${escapeHtml(name)} model</div>
        <div>${escapeHtml(expr)}</div>
      </div>
    `
    )
    .join("");

  $("#entropy-pill").textContent = `Entropy: ${trace.token_entropy_bits ?? "—"} bits`;
  const bmRows = trace.bm25_top_terms || [];
  $("#bm25-table-wrap").innerHTML = bmRows.length
    ? `
      <table class="data-table">
        <thead><tr><th>Stem</th><th>JD tf</th><th>CV tf</th><th>IDF</th><th>BM25 Δ</th></tr></thead>
        <tbody>
          ${bmRows
            .map(
              (r) => `
              <tr>
                <td>${escapeHtml(r.term)}</td>
                <td>${r.jd_freq}</td>
                <td>${r.resume_freq}</td>
                <td>${r.idf}</td>
                <td style="color: var(--emerald);">+${r.bm25_contrib}</td>
              </tr>
            `
            )
            .join("")}
        </tbody>
      </table>
    `
    : '<div class="empty-note">No BM25 contributions yet.</div>';

  recomputeSimScore();
}

function recomputeSimScore() {
  const sig = state.lastAudit?.signals;
  if (!sig) {
    $("#sim-score").textContent = "—";
    return;
  }
  const entries = Object.entries(state.customWeights);
  const wSum = entries.reduce((acc, [, v]) => acc + v, 0) || 1;
  const score = entries.reduce((acc, [k, v]) => acc + (v / wSum) * (sig[k] ?? 0), 0);
  $("#sim-score").textContent = `${score.toFixed(1)} / 100`;
  state.webgl.updateOrbSignals(score);
}

function renderWeightSliders() {
  const labels = {
    hard_skill: "Hard Skills",
    bm25: "BM25 Semantic",
    impact: "Bullet Impact",
    searchability: "Searchability",
    title_align: "Title Align",
    structure_flow: "Linear Flow",
  };
  const wrap = $("#weight-sliders");
  wrap.innerHTML = Object.entries(state.customWeights)
    .map(
      ([k, v]) => `
      <div class="slider-row">
        <span>${labels[k] || k}</span>
        <input type="range" min="0" max="60" value="${v}" data-weight-key="${k}" />
        <span style="text-align:right;" id="wval-${k}">${v}%</span>
      </div>
    `
    )
    .join("");

  wrap.querySelectorAll('input[type="range"]').forEach((slider) => {
    slider.addEventListener("input", (e) => {
      const k = e.target.dataset.weightKey;
      const v = Number(e.target.value);
      state.customWeights[k] = v;
      $(`#wval-${k}`).textContent = `${v}%`;
      recomputeSimScore();
    });
  });
}

async function runAudit(advanceToStep2 = true) {
  const resumeText = $("#resume-input").value.trim();
  const jdText = $("#jd-input").value.trim();
  const jobTitle = $("#job-title-input").value.trim();

  if (!resumeText || !jdText) {
    showToast("Please provide both a Resume and a Job Description.");
    return;
  }

  const btn = $("#analyze-btn");
  btn.classList.add("scanning");
  btn.textContent = "Decompiling & Scoring...";

  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        resume_text: resumeText,
        jd_text: jdText,
        job_title: jobTitle,
        layout_hints: state.layoutHints,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.error || "Analysis failed.");
      return;
    }
    renderAuditResults(data);
    state.unstopLoaded = false; // refresh Unstop matches when resume changes
    if (state.user) refreshAuth();
    if (advanceToStep2) goToStep(2);
  } catch (err) {
    showToast("Server error during analysis.");
    console.error(err);
  } finally {
    btn.classList.remove("scanning");
    btn.textContent = "Analyze & Continue →";
  }
}

async function runUrlProbe() {
  const url = $("#probe-url-input").value.trim();
  if (!url) {
    showToast("Enter a public http(s) URL to inspect.");
    return;
  }
  const btn = $("#probe-btn");
  btn.textContent = "Probing...";
  btn.disabled = true;

  try {
    const res = await fetch("/api/inspect-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      $("#probe-results").innerHTML = `<div class="mono-stat" style="color:var(--rose);">${escapeHtml(data.error || "Probe failed.")}</div>`;
      return;
    }

    $("#job-title-input").value = data.job_title || "";
    $("#jd-input").value = data.extracted_jd || "";
    const vendors = (data.detected_vendors || []).map((v) => v.vendor).join(", ") || "None matched";
    const signals = (data.client_signals || []).map((s) => `${s.category}: ${s.tokens.slice(0, 3).join(", ")}`).join(" | ") || "No inline scoring vars";

    $("#probe-results").innerHTML = `
      <div class="formula-line" style="margin-bottom:0;">
        <div><strong>ATS Vendor:</strong> ${escapeHtml(vendors)} · <strong>Schema:</strong> ${data.schema_detected ? "JobPosting JSON-LD" : "HTML Content"}</div>
        <div style="margin-top:4px; color:var(--text-muted);"><strong>Client JS Signals:</strong> ${escapeHtml(signals)}</div>
      </div>
    `;
    showToast("Extracted job description and ATS vendor fingerprint.");
  } catch (err) {
    showToast("Failed to probe URL.");
    console.error(err);
  } finally {
    btn.textContent = "Inspect & Import";
    btn.disabled = false;
  }
}

async function runUnstopSearch() {
  const resumeText = $("#resume-input").value.trim();
  if (!resumeText) {
    showToast("Paste or load a resume in Step 01 first.");
    return;
  }
  const roleQuery = $("#unstop-query-input").value.trim();
  const oppType = $("#unstop-type-select").value;
  const btn = $("#unstop-search-btn");
  btn.textContent = "Scanning Unstop...";
  btn.disabled = true;

  try {
    const res = await fetch("/api/unstop-jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ resume_text: resumeText, role_query: roleQuery, opportunity_type: oppType }),
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.error || "Could not fetch Unstop roles.");
      return;
    }

    state.unstopLoaded = true;
    state.unstopJobs = data.jobs || [];
    $("#unstop-feed-badge").textContent = data.feed_note || data.feed_mode;

    const marketSkills = data.market_skills_needed || [];
    $("#market-skills-count").textContent = `${marketSkills.length} gaps`;
    $("#market-skills-list").innerHTML = marketSkills.length
      ? marketSkills
          .map(
            (ms) => `
          <div class="ledger-item">
            <div style="flex:1;">
              <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:12px;">
                <span>${escapeHtml(ms.skill)}</span>
                <span style="color:var(--emerald);">${ms.demand_pct}% · ${escapeHtml(ms.est_match_lift)}</span>
              </div>
              <div class="hairline-bar" style="margin:6px 0;"><div class="hairline-bar-fill" style="width:${ms.demand_pct}%;"></div></div>
              <div class="mono-stat" style="font-size:10.5px;">Asked in: ${escapeHtml((ms.sample_roles || []).join(", "))}</div>
            </div>
          </div>
        `
          )
          .join("")
      : '<div class="empty-note">Your resume covers all core skills in these listings.</div>';

    const jobs = data.jobs || [];
    $("#unstop-jobs-count").textContent = `${jobs.length} roles`;
    $("#unstop-jobs-list").innerHTML = jobs.length
      ? jobs
          .map(
            (j, idx) => `
          <div class="job-editorial-row spotlight-surface">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px; flex-wrap:wrap;">
              <div>
                <h3 class="job-title-serif">${escapeHtml(j.title)}</h3>
                <div class="mono-stat" style="margin-top:3px;">${escapeHtml(j.company)} · ${escapeHtml(j.location)} · ${escapeHtml(j.compensation)}</div>
              </div>
              <span class="kw-chip ${j.fit_pct >= 70 ? "ok" : j.fit_pct >= 45 ? "" : "warn"}">${j.fit_pct}% Match · ${escapeHtml(j.readiness)}</span>
            </div>
            <div class="kw-cloud" style="margin: 12px 0;">
              ${(j.matched_skills || []).map((s) => `<span class="kw-chip ok">${escapeHtml(s)}</span>`).join("")}
              ${(j.missing_skills || []).map((s) => `<span class="kw-chip warn">+ ${escapeHtml(s)}</span>`).join("")}
            </div>
            <div style="display:flex; gap:8px; flex-wrap:wrap;">
              <button class="ghost-btn audit-unstop-btn" data-job-idx="${idx}" type="button">Audit Resume Against This Role →</button>
              <a class="ghost-btn" href="${escapeHtml(j.url)}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">Open on Unstop ↗</a>
            </div>
          </div>
        `
          )
          .join("")
      : '<div class="empty-note">No Unstop opportunities matched this query.</div>';

    $$(".audit-unstop-btn").forEach((b) => {
      b.addEventListener("click", () => {
        const job = state.unstopJobs[Number(b.dataset.jobIdx)];
        if (!job) return;
        $("#job-title-input").value = job.title;
        $("#jd-input").value = job.jd_text;
        runAudit(true);
        showToast(`Auditing against ${job.title}`);
      });
    });
  } catch (err) {
    showToast("Failed to search Unstop.");
    console.error(err);
  } finally {
    btn.textContent = "Search Unstop & Market Skills";
    btn.disabled = false;
  }
}

// Auth Modal & Persistence
let authMode = "signin";

function renderAuthUI(user, history = []) {
  state.user = user;
  const trigger = $("#auth-trigger-btn");
  if (user) {
    const initials = (user.name || "U")
      .split(/\s+/)
      .map((w) => w[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();
    trigger.innerHTML = `<span class="avatar-badge">${escapeHtml(initials)}</span><span>${escapeHtml(user.name)}</span>`;
    $("#auth-guest-panel").style.display = "none";
    $("#auth-user-panel").style.display = "block";
    $("#auth-modal-title").textContent = "Profile & Saved Audits";
    $("#auth-user-summary").textContent = `${user.name} (${user.email})${user.role_focus ? " · " + user.role_focus : ""}`;
    $("#auth-history-list").innerHTML = history.length
      ? history
          .map(
            (h) => `
          <div class="ledger-item">
            <div>
              <div style="font-weight:500;">${escapeHtml(h.job_title)}</div>
              <div class="mono-stat">${escapeHtml(String(h.created_at).slice(0, 10))} · ${h.word_count}w</div>
            </div>
            <span class="pts-tag">${Number(h.overall_score).toFixed(1)} → ${Number(h.ceiling_score).toFixed(1)}</span>
          </div>
        `
          )
          .join("")
      : '<div class="empty-note">Run an audit while signed in to save history.</div>';
  } else {
    trigger.innerHTML = "<span>Sign In / Sign Up</span>";
    $("#auth-guest-panel").style.display = "block";
    $("#auth-user-panel").style.display = "none";
    $("#auth-modal-title").textContent = "Account // ATS Lens";
  }
}

async function refreshAuth() {
  try {
    const res = await fetch("/api/auth/me");
    const data = await res.json();
    renderAuthUI(data.user || null, data.history || []);
  } catch {
    renderAuthUI(null, []);
  }
}

function initAuthControls() {
  const backdrop = $("#auth-modal-backdrop");
  const openModal = () => {
    backdrop.classList.add("open");
    backdrop.setAttribute("aria-hidden", "false");
    if (anime) {
      anime({ targets: ".auth-dialog", opacity: [0, 1], translateY: [10, 0], duration: 220, easing: "easeOutCubic" });
    }
  };
  const closeModal = () => {
    backdrop.classList.remove("open");
    backdrop.setAttribute("aria-hidden", "true");
    $("#auth-error").textContent = "";
  };

  $("#auth-trigger-btn").addEventListener("click", openModal);
  $("#auth-close-btn").addEventListener("click", closeModal);
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) closeModal();
  });

  $$(".auth-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      authMode = tab.dataset.authMode;
      $$(".auth-tab").forEach((t) => t.classList.toggle("active", t === tab));
      const isSignup = authMode === "signup";
      $("#auth-name-wrap").style.display = isSignup ? "block" : "none";
      $("#auth-role-wrap").style.display = isSignup ? "block" : "none";
      $("#auth-submit-btn").textContent = isSignup ? "Create Account" : "Sign In";
      $("#auth-error").textContent = "";
    });
  });

  $("#auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#auth-error").textContent = "";
    const endpoint = authMode === "signup" ? "/api/auth/signup" : "/api/auth/signin";
    const body = { email: $("#auth-email").value.trim(), password: $("#auth-password").value };
    if (authMode === "signup") {
      body.name = $("#auth-name").value.trim();
      body.role_focus = $("#auth-role").value.trim();
    }
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      $("#auth-error").textContent = data.error || "Authentication failed.";
      return;
    }
    renderAuthUI(data.user, data.history || []);
    closeModal();
    showToast(authMode === "signup" ? `Welcome, ${data.user.name}` : `Signed in as ${data.user.name}`);
  });

  $("#auth-signout-btn").addEventListener("click", async () => {
    await fetch("/api/auth/signout", { method: "POST" });
    renderAuthUI(null, []);
    closeModal();
    showToast("Signed out.");
  });
}

// Section 04: Live Configurable Video & Voice AI Mock Interview
const interview = {
  sessionId: null,
  plan: null,
  currentIdx: 0,
  remainingSec: 600,
  elapsedSec: 0,
  untimed: false,
  paused: false,
  timerId: null,
  questionStartedAt: 0,
  stream: null,
  audioStream: null,
  mediaRecorder: null,
  audioChunks: [],
  audioUrl: null,
  audioCtx: null,
  meterRaf: null,
  recSeconds: 0,
  recTimerId: null,
  cameraOn: false,
  micOn: false,
  recognition: null,
  transcriptBase: "",
};

function getSelectedDurationMinutes() {
  const raw = parseInt($("#interview-duration-input")?.value ?? "10", 10);
  if (!Number.isFinite(raw)) return 10;
  if (raw <= 0) return 0;
  return Math.min(60, raw);
}

function formatMMSS(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

function speakQuestion(text) {
  if (!$("#interview-tts-toggle")?.checked || !("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
    window.speechSynthesis.resume();
    setTimeout(() => {
      try {
        const utter = new SpeechSynthesisUtterance(text);
        window.__atsUtter = utter;
        utter.rate = 0.98;
        utter.pitch = 1.0;
        const voices = window.speechSynthesis.getVoices();
        const preferred =
          voices.find((v) => v.lang.startsWith("en") && /natural|google|microsoft|samantha|daniel|aria|jenny/i.test(v.name)) ||
          voices.find((v) => v.lang.startsWith("en"));
        if (preferred) utter.voice = preferred;

        $("#ai-voice-bars").classList.add("speaking");
        $("#ai-voice-status").textContent = "Speaking question...";
        utter.onend = () => {
          $("#ai-voice-bars").classList.remove("speaking");
          $("#ai-voice-status").textContent = "Listening for response";
        };
        utter.onerror = () => {
          $("#ai-voice-bars").classList.remove("speaking");
          $("#ai-voice-status").textContent = "Ready (click Speak Question to replay)";
        };
        window.speechSynthesis.speak(utter);
      } catch {
        $("#ai-voice-bars").classList.remove("speaking");
      }
    }, 70);
  } catch {
    $("#ai-voice-bars").classList.remove("speaking");
  }
}

async function startCamera() {
  if (!navigator.mediaDevices?.getUserMedia) {
    showToast("Camera API unavailable in this browser; voice & text mode active.");
    return;
  }
  if (interview.cameraOn && interview.stream) return;
  try {
    // Request video ONLY here so the microphone stream is never double-locked
    const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    interview.stream = stream;
    interview.cameraOn = true;
    const vid = $("#candidate-video");
    vid.srcObject = stream;
    $("#video-fallback").style.display = "none";
    $("#toggle-camera-btn").textContent = "Turn Camera Off";
  } catch (err) {
    interview.cameraOn = false;
    $("#video-fallback").style.display = "flex";
    showToast(`Camera unavailable (${err?.name || "blocked"}) — voice & text mode active.`);
  }
}

function stopCamera() {
  if (interview.stream) {
    interview.stream.getTracks().forEach((t) => t.stop());
    interview.stream = null;
  }
  $("#candidate-video").srcObject = null;
  $("#video-fallback").style.display = "flex";
  interview.cameraOn = false;
  $("#toggle-camera-btn").textContent = "Turn Camera On";
}

function _setMicButtonsLabel(txt) {
  $("#toggle-mic-btn").textContent = txt;
  const inlineBtn = $("#inline-mic-btn");
  if (inlineBtn) inlineBtn.textContent = txt;
}

function stopMic() {
  interview.micOn = false;
  if (interview.recTimerId) {
    clearInterval(interview.recTimerId);
    interview.recTimerId = null;
  }
  if (interview.recognition) {
    try {
      interview.recognition.onend = null;
      interview.recognition.stop();
    } catch {}
    interview.recognition = null;
  }
  if (interview.mediaRecorder && interview.mediaRecorder.state !== "inactive") {
    try {
      interview.mediaRecorder.stop();
    } catch {}
  }
  if (interview.audioStream) {
    interview.audioStream.getTracks().forEach((t) => t.stop());
    interview.audioStream = null;
  }
  if (interview.meterRaf) {
    cancelAnimationFrame(interview.meterRaf);
    interview.meterRaf = null;
  }
  if (interview.audioCtx) {
    try {
      interview.audioCtx.close();
    } catch {}
    interview.audioCtx = null;
  }
  const meter = $("#mic-level-fill");
  if (meter) meter.style.width = "0%";
  $("#mic-status").textContent = "Mic idle (speak or type)";
  $("#mic-status").classList.remove("listening");
  _setMicButtonsLabel("Start Voice Mic");
}

function _pickSupportedAudioMime() {
  if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  return candidates.find((t) => MediaRecorder.isTypeSupported(t)) || "";
}

async function startMic() {
  if (interview.micOn) {
    stopMic();
    return;
  }

  interview.micOn = true;
  interview.recSeconds = 0;
  _setMicButtonsLabel("Stop Voice Mic");
  $("#mic-status").textContent = "Requesting microphone...";
  $("#mic-status").classList.add("listening");

  let micLabel = "REC 00:00";

  // 1. Start Audio Stream + Live RMS Volume Meter + MediaRecorder
  if (navigator.mediaDevices?.getUserMedia) {
    try {
      const aStream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (!interview.micOn) {
        aStream.getTracks().forEach((t) => t.stop());
        return;
      }
      interview.audioStream = aStream;
      interview.audioChunks = [];
      const preview = $("#recorded-audio-preview");
      if (preview) preview.style.display = "none";

      if (window.MediaRecorder) {
        const mimeType = _pickSupportedAudioMime();
        const mr = mimeType ? new MediaRecorder(aStream, { mimeType }) : new MediaRecorder(aStream);
        mr.ondataavailable = (ev) => {
          if (ev.data && ev.data.size > 0) interview.audioChunks.push(ev.data);
        };
        mr.onstop = () => {
          if (interview.audioChunks.length && preview) {
            if (interview.audioUrl) URL.revokeObjectURL(interview.audioUrl);
            const blob = new Blob(interview.audioChunks, { type: mr.mimeType || "audio/webm" });
            interview.audioUrl = URL.createObjectURL(blob);
            preview.src = interview.audioUrl;
            preview.style.display = "block";
          }
        };
        mr.start(250);
        interview.mediaRecorder = mr;
      }

      interview.recTimerId = setInterval(() => {
        if (!interview.micOn) return;
        interview.recSeconds += 1;
        $("#mic-status").textContent = `● REC ${formatMMSS(interview.recSeconds)} · ${micLabel}`;
      }, 1000);

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        const ctx = new AudioCtx();
        if (ctx.state === "suspended") {
          await ctx.resume();
        }
        const src = ctx.createMediaStreamSource(aStream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 512;
        src.connect(analyser);
        interview.audioCtx = ctx;
        const buf = new Uint8Array(analyser.fftSize);
        const tickMeter = () => {
          if (!interview.micOn) return;
          analyser.getByteTimeDomainData(buf);
          let sumSq = 0;
          for (let i = 0; i < buf.length; i++) {
            const v = (buf[i] - 128) / 128;
            sumSq += v * v;
          }
          const rms = Math.sqrt(sumSq / buf.length);
          const pct = Math.min(100, Math.round(rms * 360));
          const fill = $("#mic-level-fill");
          if (fill) fill.style.width = `${pct}%`;
          interview.meterRaf = requestAnimationFrame(tickMeter);
        };
        tickMeter();
      }
      micLabel = "Listening";
      $("#mic-status").textContent = `● REC 00:00 · ${micLabel}`;
    } catch (err) {
      showToast(`Microphone error (${err?.name || "denied"}) — allow mic in browser settings.`);
      stopMic();
      return;
    }
  } else {
    showToast("Microphone API unavailable in this browser — type your answer.");
    stopMic();
    return;
  }

  // 2. Start Speech-to-Text alongside audio recording
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    micLabel = "Audio recorded (speech-to-text unavailable in this browser)";
    $("#mic-status").textContent = `● REC 00:00 · ${micLabel}`;
    return;
  }

  const rec = new SR();
  rec.lang = "en-US";
  rec.continuous = true;
  rec.interimResults = true;
  interview.transcriptBase = $("#interview-answer").value.trim();
  if (interview.transcriptBase) interview.transcriptBase += " ";

  rec.onstart = () => {
    micLabel = "Transcribing live";
    $("#mic-status").textContent = `● REC ${formatMMSS(interview.recSeconds)} · ${micLabel}`;
  };
  rec.onresult = (event) => {
    let finalChunk = "";
    let interimChunk = "";
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const txt = event.results[i][0].transcript;
      if (event.results[i].isFinal) {
        finalChunk += txt + " ";
      } else {
        interimChunk += txt;
      }
    }
    if (finalChunk) {
      interview.transcriptBase += finalChunk;
    }
    $("#interview-answer").value = (interview.transcriptBase + interimChunk).trim();
  };
  rec.onerror = (ev) => {
    if (ev.error === "no-speech" || ev.error === "aborted") return;
    if (ev.error === "not-allowed" || ev.error === "service-not-allowed") {
      micLabel = `Speech API blocked (${ev.error}) — audio recording active`;
      $("#mic-status").textContent = `● REC ${formatMMSS(interview.recSeconds)} · ${micLabel}`;
      interview.recognition = null;
      return;
    }
    micLabel = `Dictation ${ev.error} — audio recording active`;
    $("#mic-status").textContent = `● REC ${formatMMSS(interview.recSeconds)} · ${micLabel}`;
  };
  rec.onend = () => {
    if (interview.micOn && interview.recognition === rec) {
      setTimeout(() => {
        if (interview.micOn && interview.recognition === rec) {
          try {
            rec.start();
          } catch {}
        }
      }, 280);
    }
  };
  interview.recognition = rec;
  try {
    rec.start();
  } catch (err) {
    micLabel = `Click Stop/Start Mic to retry dictation (${err?.name || "error"})`;
  }
}

function stopInterviewTimer() {
  if (interview.timerId) {
    clearInterval(interview.timerId);
    interview.timerId = null;
  }
  interview.paused = false;
  $("#interview-live-dot").style.display = "none";
  const controls = $("#live-time-controls");
  if (controls) controls.style.display = "none";
}

function updateTimerDisplay() {
  if (interview.untimed) {
    $("#interview-timer").textContent = `${formatMMSS(interview.elapsedSec)} (Untimed)`;
    $("#interview-timer").style.color = "var(--text)";
  } else {
    $("#interview-timer").textContent = formatMMSS(interview.remainingSec);
    $("#interview-timer").style.color = interview.remainingSec <= 90 ? "var(--amber)" : "var(--text)";
  }
}

function startInterviewTimer(totalSeconds) {
  stopInterviewTimer();
  interview.untimed = totalSeconds === 0;
  interview.remainingSec = totalSeconds;
  interview.elapsedSec = 0;
  interview.paused = false;

  $("#timer-pause-btn").textContent = "Pause";
  $("#timer-minus-btn").style.display = interview.untimed ? "none" : "inline-flex";
  $("#timer-plus-btn").style.display = interview.untimed ? "none" : "inline-flex";
  $("#live-time-controls").style.display = "inline-flex";
  $("#interview-live-dot").style.display = "inline-block";
  updateTimerDisplay();

  interview.timerId = setInterval(() => {
    if (interview.paused) return;
    interview.elapsedSec += 1;
    if (!interview.untimed) {
      interview.remainingSec = Math.max(0, interview.remainingSec - 1);
      if (interview.remainingSec <= 0) {
        updateTimerDisplay();
        stopInterviewTimer();
        showToast("Mock interview time completed.");
        finishMockInterview();
        return;
      }
    }
    updateTimerDisplay();
  }, 1000);
}

function renderCurrentQuestion() {
  const qs = interview.plan?.questions || [];
  const q = qs[interview.currentIdx];
  if (!q) {
    finishMockInterview();
    return;
  }
  interview.questionStartedAt = Date.now();
  interview.transcriptBase = "";
  $("#interview-answer").value = "";
  const preview = $("#recorded-audio-preview");
  if (preview) preview.style.display = "none";

  $("#question-pills").innerHTML = qs
    .map(
      (item, idx) =>
        `<button type="button" class="ghost-btn q-jump-btn ${idx === interview.currentIdx ? "active" : ""}" data-q-idx="${idx}" style="padding:4px 10px;">Q${idx + 1}</button>`
    )
    .join("");
  $$(".q-jump-btn").forEach((b) => {
    b.addEventListener("click", () => {
      interview.currentIdx = Number(b.dataset.qIdx);
      renderCurrentQuestion();
    });
  });

  $("#question-progress").textContent = `Question ${interview.currentIdx + 1} of ${qs.length} · ${q.category}`;
  $("#question-source").textContent = q.source;
  $("#question-prompt").textContent = q.prompt;
  $("#submit-answer-btn").textContent =
    interview.currentIdx === qs.length - 1 ? "Submit Final Answer & Grade →" : "Submit Answer & Next →";
  speakQuestion(q.prompt);
}

async function startMockInterview() {
  const resumeText = $("#resume-input").value.trim();
  if (!resumeText) {
    showToast("Upload or paste your resume in Section 01 first.");
    goToStep(1);
    return;
  }

  const customDes = $("#interview-custom-designation").value.trim();
  const designation = customDes || $("#interview-designation-select").value;
  const customJd = $("#jd-input").value.trim();
  const durationMinutes = getSelectedDurationMinutes();

  const btn = $("#start-interview-btn");
  btn.textContent = "Preparing Interview...";
  btn.disabled = true;

  try {
    const res = await fetch("/api/interview/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        resume_text: resumeText,
        designation,
        custom_jd: customJd,
        duration_minutes: durationMinutes,
      }),
    });
    const plan = await res.json();
    if (!res.ok) {
      showToast(plan.error || "Could not start interview.");
      return;
    }

    interview.sessionId = plan.session_id;
    interview.plan = plan;
    interview.currentIdx = 0;

    const snap = plan.ats_snapshot || {};
    $("#hud-ats-badge").textContent = `ATS: ${snap.overall_score ?? "—"}`;
    $("#interview-ats-score").textContent = `${snap.overall_score ?? 0} / 100 (${snap.grade || ""})`;
    const gaps = snap.missing_skills || [];
    $("#interview-ats-gaps").textContent = gaps.length
      ? `Target Gaps Probed: ${gaps.slice(0, 5).join(", ")}`
      : "Full core skill match for this designation.";

    $("#interview-debrief").style.display = "none";
    $("#live-reaction-wrap").style.display = "none";
    $("#interview-stage").style.display = "grid";

    startInterviewTimer(Number(plan.duration_seconds ?? 600));
    renderCurrentQuestion();
    await startCamera();
    if (!interview.micOn) await startMic();
    $("#interview-stage").scrollIntoView({ behavior: "smooth", block: "nearest" });
    showToast(
      plan.duration_minutes === 0
        ? `Started untimed ${plan.designation} mock interview`
        : `Started ${plan.duration_minutes}:00 ${plan.designation} mock interview`
    );
  } catch (err) {
    showToast("Error starting mock interview.");
    console.error(err);
  } finally {
    btn.textContent = "Restart Mock Interview";
    btn.disabled = false;
  }
}

async function submitInterviewAnswer() {
  const q = interview.plan?.questions?.[interview.currentIdx];
  if (!q || !interview.sessionId) return;

  const answerText = $("#interview-answer").value.trim();
  if (!answerText) {
    showToast("Speak or type your answer before submitting.");
    return;
  }

  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  const elapsed = Math.round((Date.now() - interview.questionStartedAt) / 1000);
  const btn = $("#submit-answer-btn");
  btn.disabled = true;

  try {
    const res = await fetch("/api/interview/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: interview.sessionId,
        question_id: q.id,
        answer_text: answerText,
        elapsed_sec: elapsed,
      }),
    });
    const ev = await res.json();
    if (!res.ok) {
      showToast(ev.error || "Could not grade answer.");
      return;
    }

    const reactEl = $("#live-reaction-wrap");
    reactEl.style.display = "block";
    reactEl.innerHTML = `
      <div class="pane-meta" style="margin-bottom:6px;">
        <span class="kicker" style="color:var(--accent);">Previous Answer Assessment</span>
        <span class="pts-tag">${ev.score} / 100</span>
      </div>
      <div style="font-size:13px; margin-bottom:4px;">${escapeHtml(ev.ai_reaction)}</div>
      <div class="mono-stat" style="font-size:11px;">Tip: ${escapeHtml(ev.improvement_tip)}</div>
    `;

    interview.currentIdx += 1;
    if (interview.currentIdx >= (interview.plan?.questions?.length || 0)) {
      await finishMockInterview();
    } else {
      renderCurrentQuestion();
    }
  } catch (err) {
    showToast("Error submitting answer.");
    console.error(err);
  } finally {
    btn.disabled = false;
  }
}

async function finishMockInterview() {
  if (!interview.sessionId) return;
  const totalUsed = interview.elapsedSec;
  stopInterviewTimer();
  stopMic();
  stopCamera();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  try {
    const res = await fetch("/api/interview/finish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: interview.sessionId, total_elapsed_sec: totalUsed }),
    });
    const report = await res.json();
    if (!res.ok) {
      showToast(report.error || "Could not summarize interview.");
      return;
    }

    $("#interview-stage").style.display = "none";
    const debrief = $("#interview-debrief");
    debrief.style.display = "block";

    const dims = report.dimensions || {};
    const planItems = report.improvement_plan || [];
    const evals = report.evaluations || [];

    debrief.innerHTML = `
      <div class="score-mast spotlight-surface" style="margin-bottom:20px;">
        <div class="score-mast-left">
          <div>
            <span class="kicker">Combined Readiness</span>
            <div class="serif-score" style="color:var(--accent); font-size:56px; margin:6px 0;">${report.combined_readiness}</div>
            <span class="grade-tag">${escapeHtml(report.verdict)}</span>
          </div>
          <div style="flex:1; min-width:220px;">
            <h2 class="score-verdict">${escapeHtml(report.designation)} — Executive Debrief</h2>
            <p class="score-subcopy">
              Completed ${report.answered_count}/${report.total_questions} questions in ${formatMMSS(report.duration_used_sec)}.
              Mock Score: <strong>${report.interview_score}</strong> · Resume ATS Score: <strong>${report.ats_score}</strong>.
            </p>
          </div>
        </div>
        <div class="score-mast-right">
          <div class="kicker" style="margin-bottom:8px;">Performance Dimensions</div>
          ${[
            ["Technical Depth", dims.technical_depth],
            ["Clarity & Structure", dims.clarity_structure],
            ["STAR & Metrics", dims.star_metrics],
            ["ATS Resume Fit", dims.ats_resume_fit],
          ]
            .map(
              ([lbl, val]) => `
            <div class="engine-ledger-row">
              <div class="engine-ledger-name">${lbl}</div>
              <div class="hairline-bar"><div class="hairline-bar-fill" style="width:${val ?? 0}%;"></div></div>
              <div class="engine-ledger-val">${Number(val ?? 0).toFixed(1)}</div>
            </div>
          `
            )
            .join("")}
        </div>
      </div>

      <div class="two-col-grid">
        <div class="panel-box spotlight-surface">
          <div class="pane-meta">
            <span class="kicker">Actionable Feedback to Improve</span>
            <span class="mono-stat">Interview + ATS</span>
          </div>
          ${
            planItems.length
              ? planItems
                  .map(
                    (p) => `
                <div class="ledger-item">
                  <div>
                    <div style="font-weight:500; font-size:13px;">${escapeHtml(p.area)}</div>
                    <div class="score-subcopy">${escapeHtml(p.advice)}</div>
                  </div>
                </div>
              `
                  )
                  .join("")
              : '<div class="empty-note">Strong execution across both spoken delivery and resume ATS fit.</div>'
          }
        </div>

        <div class="panel-box spotlight-surface">
          <div class="pane-meta">
            <span class="kicker">Question-by-Question Critique</span>
            <span class="mono-stat">${evals.length} graded</span>
          </div>
          ${
            evals.length
              ? evals
                  .map(
                    (ev) => `
                <div class="ledger-item">
                  <div>
                    <div style="font-weight:500; font-size:12.5px;">Q${ev.question_id}: ${escapeHtml(ev.ai_reaction)}</div>
                    <div class="mono-stat" style="font-size:11px; margin-top:3px;">${escapeHtml(ev.improvement_tip)}</div>
                  </div>
                  <span class="pts-tag">${ev.score}</span>
                </div>
              `
                  )
                  .join("")
              : '<div class="empty-note">No answers were submitted before ending the session.</div>'
          }
        </div>
      </div>
    `;
  } catch (err) {
    showToast("Failed to generate interview debrief.");
    console.error(err);
  }
}

function initInterviewControls() {
  const durInput = $("#interview-duration-input");

  const syncPresetHighlight = (mins) => {
    $$(".dur-preset-btn").forEach((b) => {
      b.classList.toggle("active", Number(b.dataset.mins) === mins);
    });
  };

  const previewDuration = () => {
    const mins = getSelectedDurationMinutes();
    syncPresetHighlight(mins);
    if (!interview.timerId) {
      $("#interview-timer").textContent = mins === 0 ? "Untimed" : formatMMSS(mins * 60);
    }
  };

  durInput.addEventListener("input", previewDuration);
  $$(".dur-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      durInput.value = btn.dataset.mins;
      previewDuration();
    });
  });

  $("#timer-pause-btn").addEventListener("click", () => {
    if (!interview.timerId) return;
    interview.paused = !interview.paused;
    $("#timer-pause-btn").textContent = interview.paused ? "Resume" : "Pause";
    $("#interview-live-dot").style.display = interview.paused ? "none" : "inline-block";
    showToast(interview.paused ? "Interview timer paused." : "Interview timer resumed.");
  });

  $("#timer-minus-btn").addEventListener("click", () => {
    if (!interview.timerId || interview.untimed) return;
    interview.remainingSec = Math.max(30, interview.remainingSec - 60);
    updateTimerDisplay();
  });

  $("#timer-plus-btn").addEventListener("click", () => {
    if (!interview.timerId || interview.untimed) return;
    interview.remainingSec = Math.min(3600, interview.remainingSec + 60);
    updateTimerDisplay();
  });

  $("#start-interview-btn").addEventListener("click", startMockInterview);
  $("#submit-answer-btn").addEventListener("click", submitInterviewAnswer);
  $("#finish-interview-btn").addEventListener("click", finishMockInterview);
  $("#repeat-question-btn").addEventListener("click", () => {
    const q = interview.plan?.questions?.[interview.currentIdx];
    if (q) speakQuestion(q.prompt);
  });
  $("#toggle-camera-btn").addEventListener("click", () => {
    if (interview.cameraOn) stopCamera();
    else startCamera();
  });
  $("#toggle-mic-btn").addEventListener("click", startMic);
  $("#inline-mic-btn").addEventListener("click", startMic);
}

function loadSample(sample, autoAudit = false) {
  if (!sample) return;
  $("#resume-input").value = sample.resume;
  $("#jd-input").value = sample.jd;
  $("#job-title-input").value = sample.job_title;
  $("#file-badge").textContent = "Preset";
  state.layoutHints = {};
  state.unstopLoaded = false;
  updateWordCount();
  if (autoAudit) runAudit(true);
}

async function bootstrap() {
  bindSpotlights();
  renderWeightSliders();
  applyTheme(state.theme);

  try {
    const mod = await import("https://esm.sh/animejs@3.2.2");
    anime = mod.default || mod;
  } catch (err) {
    console.warn("Anime.js CDN unavailable:", err);
  }

  state.webgl = await initWebGLScenes(state.theme);

  if (anime) {
    anime({
      targets: ".anim-entry",
      opacity: [0, 1],
      translateY: [12, 0],
      delay: anime.stagger(55),
      duration: 520,
      easing: "easeOutQuart",
    });
  }

  // Theme Toggle
  $("#theme-toggle-btn").addEventListener("click", () => {
    applyTheme(state.theme === "dark" ? "light" : "dark");
  });

  // Stepper & Navigation
  $$(".step-tab").forEach((tab) => {
    tab.addEventListener("click", () => goToStep(Number(tab.dataset.step)));
  });
  $("#back-step1-btn").addEventListener("click", () => goToStep(1));
  $("#goto-step3-btn").addEventListener("click", () => goToStep(3));
  $("#back-step2-btn").addEventListener("click", () => goToStep(2));
  $("#goto-step4-btn").addEventListener("click", () => goToStep(4));
  $("#back-step3-btn").addEventListener("click", () => goToStep(3));
  initInterviewControls();

  // Sub-tabs inside Step 2
  $$(".subnav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$(".subnav-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $$(".subpane").forEach((p) => p.classList.toggle("active", p.id === `subtab-${btn.dataset.subtab}`));
    });
  });

  // URL Probe Drawer inside Step 1
  $("#toggle-url-drawer").addEventListener("click", () => {
    $("#url-drawer").classList.toggle("open");
  });

  $("#resume-input").addEventListener("input", updateWordCount);
  $("#analyze-btn").addEventListener("click", () => runAudit(true));
  $("#probe-btn").addEventListener("click", runUrlProbe);
  $("#unstop-search-btn").addEventListener("click", runUnstopSearch);

  $("#reset-weights-btn").addEventListener("click", () => {
    state.customWeights = {
      hard_skill: 30,
      bm25: 25,
      impact: 20,
      searchability: 15,
      title_align: 10,
      structure_flow: 10,
    };
    renderWeightSliders();
    recomputeSimScore();
  });

  // File Dropzone
  const dz = $("#resume-dropzone");
  $("#resume-file").addEventListener("change", (e) => handleFileUpload(e.target.files?.[0]));
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    handleFileUpload(e.dataTransfer?.files?.[0]);
  });

  initAuthControls();
  refreshAuth();

  // Load Sample Presets cleanly into Step 01
  try {
    const res = await fetch("/api/samples");
    const data = await res.json();
    state.samples = data.samples || [];
    const bar = $("#presets-bar");
    state.samples.forEach((s, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ghost-btn";
      btn.textContent = idx === 0 ? "Full-Stack AI" : idx === 1 ? "Backend" : "Risk Demo";
      btn.addEventListener("click", () => loadSample(s, false));
      bar.appendChild(btn);
    });
    if (state.samples[0]) {
      loadSample(state.samples[0], false);
    }
  } catch (err) {
    console.error("Failed to fetch samples:", err);
  }
}

bootstrap();
