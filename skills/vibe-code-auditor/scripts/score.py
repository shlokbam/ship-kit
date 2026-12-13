#!/usr/bin/env python3
"""Vibe Code Auditor: turn findings (+ Claude's review) into area scores, a verdict and the report.

Usage:
    python3 score.py vca-audit/findings.json [--review vca-audit/review.json] [--out vca-audit]

review.json (written by Claude after reading the code; every field optional):
{
  "confirm": ["F4", "F9"],                       # checked by reading the code: real
  "dismiss": {"F12": "login route, public on purpose"},   # false alarm, with the reason
  "change":  {"F7": {"severity": "polish", "note": "only used in the admin script"}},
  "add": [{"area": "logic", "severity": "critical", "file": "app/api/pay/route.ts", "line": 40,
           "title": "...", "why": "...", "fix": "..."}],   # found by tracing flows
  "flows": [{"name": "Sign up → dashboard", "status": "ok|partial|broken", "note": "..."}],
  "summary": "One or two sentences for the top of the report."
}
Writes report.md (the reply), report-full.md (every finding) and scores.json.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import AREAS, SEV, VERSION, mask  # noqa: E402

PENALTY = {"critical": 30, "warn": 10, "polish": 2}
POLISH_CAP = 10
AUDIENCE_LABEL = {"demo": "a demo or portfolio project", "real": "an app with real users",
                  "sensitive": "an app handling payments or personal data"}
VERDICT = {"ready": ("✅", "Ready to ship"), "fixes": ("🟡", "Ready after fixes"), "not": ("🔴", "Not ready")}
MAX_WARN_SHOWN = 15
FOOTER = f"<sub>— Vibe Code Auditor v{VERSION} · Ship Kit · shlokbam.in</sub>"


def apply_review(findings, review):
    by_id = {f["id"]: f for f in findings}
    dismissed = []
    for fid, reason in (review.get("dismiss") or {}).items():
        if fid in by_id:
            by_id[fid]["dismissed"] = reason
            dismissed.append(by_id[fid])
    for fid in review.get("confirm") or []:
        if fid in by_id:
            by_id[fid]["confidence"] = "sure"
    for fid, ch in (review.get("change") or {}).items():
        if fid in by_id:
            if ch.get("severity") in PENALTY:
                by_id[fid]["severity"] = ch["severity"]
            if ch.get("note"):
                by_id[fid]["note"] = mask(ch["note"])
            by_id[fid]["confidence"] = "sure"
    n = len(findings)
    for i, a in enumerate(review.get("add") or [], 1):
        if a.get("area") not in AREAS or a.get("severity") not in PENALTY:
            raise SystemExit(f"review.add[{i}]: area must be one of {list(AREAS)} and severity critical/warn/polish")
        findings.append({"id": f"R{i}", "rule": "REVIEW", "area": a["area"], "severity": a["severity"], "file": a.get("file"),
                         "line": a.get("line"), "title": mask(a.get("title", "")), "why": mask(a.get("why", "")),
                         "fix": mask(a.get("fix", "")), "evidence": None, "confidence": "sure", "fixable": None, "added": True})
    live = [f for f in findings if not f.get("dismissed")]
    return live, dismissed


def _penalty(fs, sev):
    """Each rule costs its full penalty once; repeats of the same rule add a quarter each, up to double."""
    by_rule = {}
    for f in fs:
        if f["severity"] == sev:
            by_rule[f["rule"] if f["rule"] != "REVIEW" else f["id"]] = by_rule.get(f["rule"] if f["rule"] != "REVIEW" else f["id"], 0) + 1
    return sum(PENALTY[sev] * min(2.0, 1 + 0.25 * (n - 1)) for n in by_rule.values())


def area_scores(live):
    out = {}
    for a, (label, weight) in AREAS.items():
        fs = [f for f in live if f["area"] == a]
        c = sum(f["severity"] == "critical" for f in fs)
        w = sum(f["severity"] == "warn" for f in fs)
        p = sum(f["severity"] == "polish" for f in fs)
        score = 100 - _penalty(fs, "critical") - _penalty(fs, "warn") - min(POLISH_CAP, PENALTY["polish"] * p)
        if c:
            score = min(score, 49)
        out[a] = {"label": label, "weight": weight, "score": max(0, round(score)), "critical": c, "warn": w, "polish": p}
    return out


def overall(scores):
    tw = sum(s["weight"] for s in scores.values())
    return round(sum(s["score"] * s["weight"] for s in scores.values()) / tw)


def verdict(scores, total):
    crit = sum(s["critical"] for a, s in scores.items() if a != "quality")
    warn = sum(s["warn"] for a, s in scores.items() if a != "quality")
    if crit:
        return "not"
    if warn or total < 85:
        return "fixes"
    return "ready"


def loc(f):
    if f["file"] and f["line"]:
        return f"`{f['file']}:{f['line']}`"
    if f["file"]:
        return f"`{f['file']}`"
    return "project"


def finding_block(i, f, full=True):
    tag = " · *to confirm*" if f["confidence"] == "check" else ""
    lines = [f"{i}. **{f['title']}** — {loc(f)}{tag}"]
    if full:
        lines.append(f"   {f['why']}" + (f" *({f['note']})*" if f.get("note") else ""))
        lines.append(f"   **Fix:** {f['fix']}" + (f" *(I can apply this: `{f['fixable']}`)*" if f.get("fixable") else ""))
    else:
        lines.append(f"   {f['fix']}" + (f" *(I can apply this: `{f['fixable']}`)*" if f.get("fixable") else ""))
    return "\n".join(lines)


def build(data, review, full, areas=None):
    findings = [dict(f) for f in data["findings"] if not areas or f["area"] in areas]
    live, dismissed = apply_review(findings, review)
    scores = area_scores(live)
    if areas:
        scores = {a: v for a, v in scores.items() if a in areas}
    total = overall(scores)
    v = verdict(scores, total)
    emoji, label = VERDICT[v]
    crit = [f for f in live if f["severity"] == "critical"]
    warn = [f for f in live if f["severity"] == "warn"]
    pol = [f for f in live if f["severity"] == "polish"]
    scope = "" if not areas else " · areas: " + ", ".join(AREAS[a][0] for a in areas)
    out = ["### Verdict", "",
           f"{emoji} **{label}** · **{total}/100** · audited as {AUDIENCE_LABEL[data['audience']]}{scope}", "",
           review.get("summary") or "{{SUMMARY}}", ""]
    st = data["stack"]
    inv = data["inventory"]
    out.append(f"<sub>{', '.join(st['languages'] + st['frameworks']) or 'Unknown stack'} · {inv['code_files']} code files · "
               f"{inv['lines_of_code']:,} lines · {len(inv['routes'])} routes · {len(inv['llm_calls'])} LLM calls</sub>")
    out += ["", "**Scores by area**", "", "| Area | Score | 🔴 | 🟡 | 🟢 |", "| --- | --- | --- | --- | --- |"]
    for a, s in scores.items():
        out.append(f"| {s['label']} | {s['score']} | {s['critical'] or '·'} | {s['warn'] or '·'} | {s['polish'] or '·'} |")
    if crit:
        out += ["", f"**🔴 Must fix before shipping ({len(crit)})**", ""]
        out += [finding_block(i, f) for i, f in enumerate(crit, 1)]
    if warn:
        shown = warn if full else warn[:MAX_WARN_SHOWN]
        out += ["", f"**🟡 Should fix ({len(warn)})**", ""]
        out += [finding_block(i, f, full=full) for i, f in enumerate(shown, 1)]
        if len(shown) < len(warn):
            out.append(f"\n…and {len(warn) - len(shown)} more in `report-full.md`.")
    if pol:
        out += ["", f"**🟢 Polish ({len(pol)})**", ""]
        if full:
            out += [finding_block(i, f, full=False) for i, f in enumerate(pol, 1)]
        else:
            groups = {}
            for f in pol:
                groups.setdefault(f["rule"] if f["rule"] != "REVIEW" else f["id"], []).append(f)
            for rule, fs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
                where = ", ".join(loc(f) for f in fs[:3]) + (f" +{len(fs) - 3}" if len(fs) > 3 else "")
                title = fs[0]["title"] if len(fs) == 1 else _group_title(fs)
                out.append(f"- {title} ({where})")
    flows = review.get("flows") or []
    if flows:
        icon = {"ok": "✅", "partial": "🟡", "broken": "🔴"}
        out += ["", "**Flows traced**", "", "| Flow | Result | Note |", "| --- | --- | --- |"]
        for fl in flows:
            out.append(f"| {fl.get('name', '')} | {icon.get(fl.get('status'), '·')} | {mask(fl.get('note', ''))} |")
    fixes = sorted({f["fixable"] for f in live if f.get("fixable")})
    if fixes:
        desc = {"env_example": "write a `.env.example` with every variable name the code reads (names only)",
                "gitignore_env": "add `.env` files to `.gitignore`",
                "unused_imports": "remove unused Python imports",
                "license": "add an MIT LICENSE file"}
        out += ["", "**Safe fixes I can apply** (one at a time, each shown as a diff first):", ""]
        out += [f"- `{k}`: {desc.get(k, k)}" for k in fixes]
    notes = list(data.get("notes") or [])
    unconfirmed = [f for f in live if f["confidence"] == "check"]
    if unconfirmed:
        notes.append(f"{len(unconfirmed)} finding(s) still marked *to confirm*: they come from patterns and weren't checked by reading the code.")
    if dismissed:
        notes.append(f"{len(dismissed)} pattern match(es) dismissed after reading the code: " +
                     "; ".join(f"{f['title']} ({f['dismissed']})" for f in dismissed[:5]) + (" …" if len(dismissed) > 5 else ""))
    if inv.get("secret_files_seen_not_opened"):
        notes.append(f"Secret files seen but never opened: {', '.join(inv['secret_files_seen_not_opened'][:5])}.")
    if notes:
        out += ["", "**Notes**", ""] + [f"- {n}" for n in notes]
    out += ["", FOOTER]
    return "\n".join(out), {"total": total, "verdict": v, "areas": scores, "counts": {"critical": len(crit), "warn": len(warn), "polish": len(pol)},
                            "dismissed": len(dismissed), "unconfirmed": len(unconfirmed)}


def _group_title(fs):
    t = fs[0]["title"]
    rule = fs[0]["rule"]
    names = {"QLT_UNUSED_IMPORT": "Unused imports", "CMP_TODO": "TODO / FIXME notes", "DEP_UNUSED": "Packages listed but never imported",
             "CMP_DEAD_LINK": "Links with href=\"#\"", "QLT_COMMENTED_CODE": "Commented-out code", "AI_NO_TIMEOUT": "LLM calls without a timeout",
             "CMP_NO_LOADING_STATE": "No loading state while data loads", "LOG_FETCH_NO_STATUS": "Responses used without checking they succeeded",
             "QLT_GIANT_FILE": "Very long files", "QLT_DUPLICATE_FUNCTION": "Duplicated functions", "LOG_BARE_EXCEPT": "Bare `except:`",
             "LOG_NO_TIMEOUT": "HTTP requests without a timeout", "LOG_SWALLOWED_ERROR": "Errors caught without telling the user",
             "CMP_PLACEHOLDER_TEXT": "Placeholder text", "CMP_DEAD_HANDLER": "Controls that do nothing", "SEC_CORS_ANY": "CORS open to every site",
             "SEC_XSS": "Raw HTML inserted into the page", "AI_NO_MAX_TOKENS": "LLM calls without an output limit"}
    return f"{names.get(rule, t)} ×{len(fs)}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("findings")
    ap.add_argument("--review")
    ap.add_argument("--out")
    ap.add_argument("--areas", help="comma-separated subset: " + ",".join(AREAS))
    a = ap.parse_args()
    areas = [x.strip() for x in a.areas.split(",")] if a.areas else None
    if areas and any(x not in AREAS for x in areas):
        sys.exit(f"--areas must be from: {', '.join(AREAS)}")
    data = json.loads(Path(a.findings).read_text())
    review = json.loads(Path(a.review).read_text()) if a.review else {}
    out = Path(a.out or Path(a.findings).parent)
    out.mkdir(parents=True, exist_ok=True)
    short, scores = build(data, review, full=False, areas=areas)
    full, _ = build(data, review, full=True, areas=areas)
    (out / "report.md").write_text(short)
    (out / "report-full.md").write_text(full)
    (out / "scores.json").write_text(json.dumps(scores, indent=1))
    e, l = VERDICT[scores["verdict"]]
    print(f"{e} {l} · {scores['total']}/100 · 🔴 {scores['counts']['critical']} 🟡 {scores['counts']['warn']} 🟢 {scores['counts']['polish']}"
          f" · dismissed {scores['dismissed']} · still to confirm {scores['unconfirmed']}")
    print(f"Wrote {out / 'report.md'}, report-full.md, scores.json")


if __name__ == "__main__":
    main()
