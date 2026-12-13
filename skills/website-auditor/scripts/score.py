#!/usr/bin/env python3
"""Website Auditor: combine crawl/render/speed results and Claude's review into the report.

Step 1 (no review yet):  python3 score.py <audit-dir>
    writes review-brief.md (everything Claude needs to judge the story) and review.json (a skeleton to fill).
Step 2 (after review):   python3 score.py <audit-dir> --review <audit-dir>/review.json [--html]
    writes report.md (short), report-full.md (every finding), scores.json and, with --html, report.html.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import sys
import urllib.parse
from datetime import date

VERSION = "1.0.0"
FOOTER = f"<sub>— Website Auditor v{VERSION} · Ship Kit · shlokbam.in</sub>"
SEV_ICON = {"critical": "🔴", "warn": "🟡", "polish": "🟢"}
SEV_WORD = {"critical": "must fix", "warn": "should fix", "polish": "polish"}
RANK = {"critical": 0, "warn": 1, "polish": 2}

# Technical areas and weights (sum 20). Story is scored separately from Claude's review.
AREAS = {
    "security": ("Security", 3), "seo": ("Search (SEO)", 3), "share": ("Link preview", 2), "links": ("Links", 2),
    "mobile": ("Mobile", 2), "speed": ("Speed", 3), "accessibility": ("Accessibility", 2), "readability": ("Readability", 1),
    "reliability": ("Reliability", 1), "visual": ("Visual polish", 1),
}
AREA_ALIASES = {"brand": "visual", "story": None}

RUBRICS = {
    "portfolio": [
        ("first_screen", "First screen", "In 5 seconds: who is this, what do they do, and for whom? Name, role and a specific promise are visible without scrolling."),
        ("proof", "Proof", "Real projects with outcomes (numbers, users, links to live demos/code), not just a tech list."),
        ("credibility", "Credibility", "Experience, education, recognition, testimonials or recognisable names that make the claims believable."),
        ("next_step", "Next step", "An obvious way to act: hire/contact/résumé/book a call, visible on the first screen and at the end."),
        ("freshness", "Freshness", "Dates, roles and 'currently' lines are up to date; nothing reads as abandoned or contradicts itself."),
        ("consistency", "Consistency", "Same name, role, numbers and tone on every page; titles, buttons and design feel like one site."),
    ],
    "product": [
        ("first_screen", "First screen", "In 5 seconds: what is it, who is it for, why it beats the alternative."),
        ("value_prop", "Value", "Benefits in the customer's words, with specifics; features tied to outcomes."),
        ("social_proof", "Social proof", "Logos, numbers, testimonials, reviews or case studies."),
        ("next_step", "Call to action", "One clear primary action, repeated; low-friction (free trial, demo, sign up)."),
        ("pricing", "Pricing clarity", "Price or how pricing works is easy to find; no surprise steps."),
        ("consistency", "Consistency", "Same claims, numbers and tone everywhere; nothing stale or contradictory."),
    ],
    "other": [
        ("first_screen", "First screen", "In 5 seconds: what is this site and who is it for."),
        ("clarity", "Clarity", "Plain language; each page has one job; headings tell the story when skimmed."),
        ("credibility", "Credibility", "Who is behind it, proof, contact details, up-to-date information."),
        ("next_step", "Next step", "An obvious action for the visitor."),
        ("freshness", "Freshness", "Dates and content are current; nothing looks abandoned."),
        ("consistency", "Consistency", "Same facts, tone and design across pages."),
    ],
}
RUBRICS["business"] = RUBRICS["product"]
RUBRICS["blog"] = RUBRICS["other"]
RUBRICS["docs"] = [
    ("first_screen", "First screen", "In 5 seconds: what this tool is, who it's for, and where to start."),
    ("clarity", "Getting started", "A short path from install to a first working result, with copy-pasteable code."),
    ("navigation", "Findability", "Search, sidebar and headings make any topic two clicks away; pages link to the next step."),
    ("credibility", "Trust", "Versions, changelog, who maintains it, community and support links."),
    ("freshness", "Freshness", "Examples match the current version; no deprecated APIs or dead links."),
    ("consistency", "Consistency", "Same terms, code style and page layout across the docs."),
]


def load(d, name):
    p = os.path.join(d, name)
    return json.load(open(p)) if os.path.exists(p) else None


def collect(d):
    crawl, render, speed = load(d, "crawl.json"), load(d, "render.json"), load(d, "speed.json")
    findings, ids, by_rule = [], {}, {}
    for src, data in (("crawl", crawl), ("render", render), ("speed", speed)):
        for x in (data or {}).get("findings", []):
            x = dict(x)
            # The same problem seen by two scripts (e.g. broken images in the HTML and in the browser) is reported once.
            if x["rule"] in by_rule and x["rule"] not in ("LH_OPPORTUNITY",) and by_rule[x["rule"]]["source"] != src:
                first = by_rule[x["rule"]]
                if RANK[x["severity"]] < RANK[first["severity"]]:
                    first["severity"] = x["severity"]
                continue
            x["source"] = src
            base = x["rule"]
            ids[base] = ids.get(base, 0) + 1
            x["id"] = base if ids[base] == 1 else f"{base}#{ids[base]}"
            by_rule.setdefault(base, x)
            findings.append(x)
    notes = []
    for data in (crawl, render, speed):
        notes += (data or {}).get("notes", [])
    return crawl, render, speed, findings, notes


def apply_review(findings, review):
    if not review:
        return findings, []
    r = review.get("findings", {})
    dismissed = {x["id"]: x.get("reason", "") for x in r.get("dismiss", []) if x.get("id")}
    changes = {x["id"]: x for x in r.get("change", []) if x.get("id")}
    out, gone = [], []
    for x in findings:
        if x["id"] in dismissed:
            gone.append({**x, "dismiss_reason": dismissed[x["id"]]})
            continue
        if x["id"] in changes:
            c = changes[x["id"]]
            x = {**x, **{k: v for k, v in c.items() if k in ("severity", "title", "why", "fix", "where", "evidence", "area") and v}}
            x["review_note"] = c.get("reason")
        out.append(x)
    for i, a in enumerate(r.get("add", []), 1):
        if not all(a.get(k) for k in ("severity", "title", "why", "fix")):
            continue
        a = {**a, "id": a.get("id") or f"REVIEW_{i}", "rule": a.get("rule") or "REVIEW", "source": "review", "area": a.get("area") or "story"}
        out.append(a)
    for x in out:
        if x["severity"] not in RANK:
            x["severity"] = "warn"
    return sorted(out, key=lambda x: (RANK[x["severity"]], x.get("area", ""))), gone


def area_of(x):
    a = x.get("area", "visual")
    a = AREA_ALIASES.get(a, a)
    return a if a in AREAS else None


def technical_score(findings):
    per = {}
    for a in AREAS:
        fs = [x for x in findings if area_of(x) == a]
        pen, seen = 0.0, {}
        polish = 0.0
        for x in fs:
            seen[x["rule"]] = seen.get(x["rule"], 0) + 1
            mult = 1 if seen[x["rule"]] == 1 else 0.25
            if x["severity"] == "critical":
                pen += 30 * mult
            elif x["severity"] == "warn":
                pen += 10 * mult
            else:
                polish += 3 * mult
        pen += min(polish, 10)
        s = max(0, round(100 - pen))
        if any(x["severity"] == "critical" for x in fs):
            s = min(s, 49)
        per[a] = {"score": s, "critical": sum(x["severity"] == "critical" for x in fs), "warn": sum(x["severity"] == "warn" for x in fs),
                  "polish": sum(x["severity"] == "polish" for x in fs)}
    total = round(sum(per[a]["score"] * w for a, (_, w) in AREAS.items()) / sum(w for _, w in AREAS.values()))
    if any(p["critical"] for p in per.values()):
        total = min(total, 69)  # a site with a 🔴 can't look "mostly fine"
    return total, per


def story_score(review):
    st = (review or {}).get("story") or {}
    items = [i for i in st.get("items", []) if isinstance(i.get("score"), (int, float))]
    if not items:
        return None, []
    total = round(sum(max(0, min(10, i["score"])) for i in items) / (10 * len(items)) * 100)
    return total, items


def verdict(findings, tech, story):
    crit = [x for x in findings if x["severity"] == "critical"]
    if crit:
        return "fix", "🔴 Fix before sharing", f"{len(crit)} problem(s) visitors or search engines will hit right away."
    warn = [x for x in findings if x["severity"] == "warn"]
    if tech < 80 or (story is not None and story < 60) or len(warn) >= 5:
        return "improve", "🟡 Good base, a few fixes will lift it", "Nothing is broken, but fixing the 🟡 items will make a clear difference."
    story_line = "tells a clear story" if story is None or story >= 75 else "the story has room to grow (see the Story table)"
    if warn:
        return "ready", "🟢 Ready to share", f"Solid technically; {story_line}. Fix the {len(warn)} 🟡 item{'s' if len(warn) > 1 else ''} soon; the rest is polish."
    return "ready", "🟢 Ready to share", f"Solid technically; {story_line}. The rest is polish."


def loc(x):
    w = x.get("where")
    pages = x.get("pages")
    if pages:
        paths = [urllib.parse.urlsplit(p).path or "/" for p in pages if p]
        return ", ".join(paths[:4]) + (f" +{len(paths) - 4}" if len(paths) > 4 else "")
    if w:
        return urllib.parse.urlsplit(w).path or "/" if w.startswith("http") else w
    return "whole site"


def ev(x):
    e = x.get("evidence")
    if e is None or e == "" or isinstance(e, (dict, list)):
        return ""
    e = str(e)
    return f" `{e[:110]}{'…' if len(e) > 110 else ''}`"


def share_preview(crawl):
    if not crawl or not crawl.get("pages"):
        return None
    home = crawl["pages"][0]
    og = home.get("og") or {}
    host = crawl.get("host", "")
    oi = crawl.get("og_image") or {}
    return {"title": og.get("og:title") or home.get("title") or host, "description": og.get("og:description") or home.get("description") or "",
            "image": oi.get("url") if oi.get("status") == 200 else None, "dims": oi.get("dims"), "host": host.removeprefix("www."),
            "fallback_title": not og.get("og:title"), "fallback_desc": not og.get("og:description")}


def guess_site_type(crawl, render):
    """A first guess from signals any site of that kind shows; Claude corrects it in review.json."""
    pages = (crawl or {}).get("pages", [])
    text = " ".join((p.get("title") or "") + " " + (p.get("text_sample") or "") for p in pages[:6])
    text += " " + " ".join((p["views"].get("desktop", {}).get("text") or "")[:4000] for p in (render or {}).get("pages", [])[:3])
    low = text.lower()
    paths = " ".join(urllib.parse.urlsplit(p.get("url", "")).path for p in pages)
    score = {
        "docs": len(re.findall(r"/(docs?|tutorial|reference|guide|api|manual|learn)(/|$)", paths)) * 2
                + len(re.findall(r"\b(documentation|tutorial|reference|installation|getting started|user guide)\b", low)),
        "portfolio": len(re.findall(r"\b(i'm|i am|my (work|projects)|about me|hire me|résumé|resume|portfolio|case stud(y|ies))\b", low)) * 2,
        "product": len(re.findall(r"\b(pricing|plans?|sign up|free trial|get started|download|book a demo|customers|subscribe|newsletter|waitlist|enterprise)\b", low)),
        "blog": len(re.findall(r"\b(posted|read more|min read|articles?|archive)\b", low)) + len(re.findall(r"/(blog|posts?|\d{4}/\d{2})/", paths)) * 2,
    }
    kind, top = max(score.items(), key=lambda kv: kv[1])
    return kind if top >= 3 else "other"


def brief(d, crawl, render, speed, findings, notes):
    """review-brief.md for Claude + review.json skeleton."""
    site_type_guess = guess_site_type(crawl, render)
    L = [f"# Review brief — {(crawl or {}).get('final_url', d)}", "",
         f"Guessed site type: **{site_type_guess}** (change it in review.json if wrong: portfolio, product, business, blog, docs, other).", "",
         "## 1. Look at the screenshots", ""]
    for p in (render or {}).get("pages", []):
        for n, v in p["views"].items():
            if v.get("screenshot"):
                L.append(f"- {p['url']} {n}: `{v['screenshot']}`" + (f" (full page: `{v['screenshot_full']}`)" if v.get("screenshot_full") else ""))
    L += ["", "## 2. What the first screen says (rendered, desktop)", ""]
    for p in (render or {}).get("pages", []):
        dv = p["views"].get("desktop", {})
        L.append(f"**{p['url']}** — h1 {dv.get('h1')} · buttons/links on first screen: {dv.get('ctas')}")
        L.append(f"> {(dv.get('firstText') or '')[:700]}")
        L.append("")
    L += ["## 3. Page text (for proof, credibility, freshness, consistency)", ""]
    for p in (render or {}).get("pages", []):
        L.append(f"### {p['url']}\n```\n{(p['views'].get('desktop', {}).get('text') or '')[:3500]}\n```")
    rendered = {p["url"] for p in (render or {}).get("pages", [])}
    others = [p for p in (crawl or {}).get("pages", []) if p.get("url") not in rendered and p.get("text_sample")]
    if others:
        L.append("\nOther pages (raw HTML text, first 1500 chars):")
        for p in others[:12]:
            L.append(f"- **{p['url']}** — {p.get('title')!r}: {p['text_sample'][:400]}…")
    sp = share_preview(crawl)
    if sp:
        L += ["", "## 4. Link preview (what LinkedIn/WhatsApp show)", "", f"- title: {sp['title']!r}" + (" (fallback from <title>)" if sp["fallback_title"] else ""),
              f"- description: {sp['description']!r}" + (" (fallback)" if sp["fallback_desc"] else ""), f"- image: {sp['image']} {sp['dims']}"]
    L += ["", "## 5. Findings from the scripts (confirm, dismiss with a reason, or change)", ""]
    for x in findings:
        L.append(f"- `{x['id']}` {SEV_ICON[x['severity']]} [{x['area']}] {x['title']} — {loc(x)}{ev(x)}")
    if notes:
        L += ["", "Notes:"] + [f"- {n}" for n in notes]
    rubric = RUBRICS.get(site_type_guess, RUBRICS["other"])
    L += ["", "## 6. Score the story (0–10 each, with evidence quoted from the site)", ""]
    L += [f"- `{k}` {name}: {q}" for k, name, q in rubric]
    L += ["", "Rewrite weak lines (hero, CTAs, meta description, og:title) in the site's own voice. Keep facts the site states; never invent numbers.",
          "Don't count things this machine couldn't load (see Notes) as the site's fault."]
    open(os.path.join(d, "review-brief.md"), "w").write("\n".join(L))
    skel = {"site_type": site_type_guess,
            "first_impression": {"desktop": "", "mobile": ""},
            "story": {"items": [{"id": k, "name": name, "score": None, "evidence": "", "fix": ""} for k, name, _ in rubric], "summary": ""},
            "findings": {"confirm": [], "dismiss": [], "change": [], "add": []},
            "rewrites": [], "top3": [], "summary": ""}
    rp = os.path.join(d, "review.json")
    if not os.path.exists(rp):
        json.dump(skel, open(rp, "w"), indent=1, ensure_ascii=False)
    return site_type_guess


def report(d, crawl, render, speed, findings, gone, notes, review, html_out=False):
    tech, per = technical_score(findings)
    story, items = story_score(review)
    vkey, vtitle, vwhy = verdict(findings, tech, story)
    site = (crawl or {}).get("final_url") or (speed or {}).get("url") or d
    rv = review or {}
    L = [f"# Website audit — {site}", "", f"**{vtitle}** · Technical **{tech}/100** · Story **{story if story is not None else '–'}/100**", "", vwhy, ""]
    if rv.get("summary"):
        L += [rv["summary"], ""]
    if rv.get("top3"):
        L += ["**Do these first:**", ""] + [f"{i}. {t}" for i, t in enumerate(rv["top3"], 1)] + [""]
    # A. scores
    L += ["## A. Scores", "", "| Area | Score | 🔴 | 🟡 | 🟢 |", "|---|---|---|---|---|"]
    for a, (name, _) in AREAS.items():
        p = per[a]
        L.append(f"| {name} | {p['score']} | {p['critical'] or ''} | {p['warn'] or ''} | {p['polish'] or ''} |")
    if speed and speed.get("results"):
        L += ["", "Speed, measured by " + next(iter(speed["results"].values()))["source"] + ":"]
        for s, r in speed["results"].items():
            L.append(f"- {s}: " + " · ".join(f"{k} **{v}**" for k, v in r["scores"].items()) + " — " + " · ".join(f"{k} {v}" for k, v in r["metrics"].items()))
        f = (speed["results"].get("mobile") or {}).get("field")
        if f:
            L.append(f"- Real Chrome users ({f['scope']}): **{f.get('overall', '?').lower()}**")
    if items:
        L += ["", "| Story | Score | Why |", "|---|---|---|"]
        for i in items:
            L.append(f"| {i.get('name') or i['id']} | {i['score']}/10 | {i.get('evidence', '')} |")
    # B. first impression
    L += ["", "## B. First impression", ""]
    fi = rv.get("first_impression") or {}
    if fi.get("desktop"):
        L += [f"**Desktop:** {fi['desktop']}", ""]
    if fi.get("mobile"):
        L += [f"**Phone:** {fi['mobile']}", ""]
    shots = []
    for p in (render or {}).get("pages", [])[:1]:
        for n in ("desktop", "mobile"):
            s = p["views"].get(n, {}).get("screenshot")
            if s:
                shots.append(f"![{n}]({os.path.relpath(s, d)})")
    L += [" ".join(shots), ""] if shots else []
    # C. fixes
    L += ["## C. What to fix", ""]
    if not findings:
        L.append("Nothing found. 🎉")
    for sev in ("critical", "warn", "polish"):
        xs = [x for x in findings if x["severity"] == sev]
        if not xs:
            continue
        L += [f"### {SEV_ICON[sev]} {SEV_WORD[sev].capitalize()} ({len(xs)})", ""]
        for x in xs:
            if sev == "polish":
                L.append(f"- **{x['title']}** — {loc(x)}{ev(x)}. {x['fix']}")
            else:
                L += [f"- **{x['title']}** — {loc(x)}{ev(x)}", f"  - Why: {x['why']}", f"  - Fix: {x['fix']}"]
        L.append("")
    if rv.get("rewrites"):
        L += ["### ✍️ Suggested rewrites", ""]
        for r in rv["rewrites"]:
            L += [f"**{r.get('where', '')}**", f"- Now: {r.get('before', '')}", f"- Try: {r.get('after', '')}"] + ([f"- Why: {r['why']}"] if r.get("why") else []) + [""]
    # D. share preview
    sp = share_preview(crawl)
    if sp:
        L += ["## D. Link preview (LinkedIn, WhatsApp, Slack)", "", f"> **{sp['title'][:90]}**  ", f"> {sp['description'][:160]}  ", f"> {sp['host']}", ""]
        L.append(f"Image: {sp['image'] + ' (' + 'x'.join(map(str, sp['dims'])) + ')' if sp['image'] and sp['dims'] else sp['image'] or 'none'}")
        L.append("After changing it, re-scrape with LinkedIn's Post Inspector (linkedin.com/post-inspector) so old previews refresh.")
        L.append("")
    # E. notes
    if notes or gone:
        L += ["## E. Notes", ""]
        L += [f"- {n}" for n in notes]
        if gone:
            L.append(f"- {len(gone)} script finding(s) were checked and dismissed: " + "; ".join(f"{g['title']} ({g['dismiss_reason']})" for g in gone[:6]))
        L.append("")
    L.append(FOOTER)
    md = "\n".join(L)
    open(os.path.join(d, "report.md"), "w").write(md)
    full = md.replace(FOOTER, "") + "\n## All findings (raw)\n\n" + "\n".join(
        f"- `{x['id']}` {SEV_ICON[x['severity']]} [{x.get('area')}] {x['title']} — {loc(x)}{ev(x)}" for x in findings) + "\n\n" + FOOTER
    open(os.path.join(d, "report-full.md"), "w").write(full)
    scores = {"site": site, "date": date.today().isoformat(), "verdict": vkey, "technical": tech, "story": story, "areas": per,
              "counts": {s: sum(x["severity"] == s for x in findings) for s in RANK}}
    json.dump(scores, open(os.path.join(d, "scores.json"), "w"), indent=1)
    if html_out:
        html_report(d, md, render, sp, scores)
    return scores


def _img64(path, maxw=None):
    if not path or not os.path.exists(path):
        return ""
    mime = "image/png" if path.endswith(".png") else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(open(path, "rb").read()).decode()


def html_report(d, md, render, sp, scores):
    """Single self-contained page: verdict, scores, screenshots, share card, the markdown body."""
    head, _, md = md.partition("\n")
    title = html.escape(head.lstrip("# "))
    body = html.escape(md)
    body = re.sub(r"^(\d+)\. (.*)$", r"<li>\1. \2</li>", body, flags=re.M)
    body = re.sub(r"^### (.+)$", r"<h3>\1</h3>", body, flags=re.M)
    body = re.sub(r"^## (.+)$", r"<h2>\1</h2>", body, flags=re.M)
    body = re.sub(r"^# (.+)$", r"<h1>\1</h1>", body, flags=re.M)
    body = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", body)
    body = re.sub(r"`([^`]+)`", r"<code>\1</code>", body)
    body = re.sub(r"!\[(\w+)\]\(([^)]+)\)", "", body)
    body = re.sub(r"^&gt; (.*)$", r"<blockquote>\1</blockquote>", body, flags=re.M)
    body = re.sub(r"^(\s*)- (.*)$", lambda m: f"<li style='margin-left:{len(m.group(1)) * 8}px'>{m.group(2)}</li>", body, flags=re.M)
    body = re.sub(r"^\|(.+)\|$", lambda m: "<tr>" + "".join(f"<td>{c.strip()}</td>" for c in m.group(1).split("|")) + "</tr>", body, flags=re.M)
    body = re.sub(r"<tr><td>-+</td>(<td>-+</td>)*</tr>\n", "", body)
    body = re.sub(r"((?:<tr>.*</tr>\n?)+)", r"<table>\1</table>", body)
    body = body.replace("\n\n", "<br>")
    shots = ""
    for p in (render or {}).get("pages", [])[:1]:
        dsk, mob = p["views"].get("desktop", {}).get("screenshot"), p["views"].get("mobile", {}).get("screenshot")
        shots = (f"<div class=shots><figure><img src='{_img64(dsk)}' alt='desktop'><figcaption>Desktop 1440×900</figcaption></figure>"
                 f"<figure class=m><img src='{_img64(mob)}' alt='phone'><figcaption>Phone 390×844</figcaption></figure></div>")
    card = ""
    if sp:
        img = f"<img src='{html.escape(sp['image'])}' alt=''>" if sp["image"] else "<div class=noimg>no image</div>"
        card = (f"<div class=card>{img}<div class=ct><b>{html.escape(sp['title'][:90])}</b><span>{html.escape(sp['host'])}</span></div></div>")
    page = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Website audit — {html.escape(scores['site'])}</title><style>
:root{{--bg:#fafaf7;--fg:#1d1d1b;--mut:#6b6b66;--line:#e4e2dc;--acc:#e5531a}}
@media(prefers-color-scheme:dark){{:root{{--bg:#121211;--fg:#eceae4;--mut:#9a978f;--line:#2b2a27}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:980px;margin:0 auto;padding:32px 20px 64px}} h1{{font-size:26px;line-height:1.25}} h2{{margin-top:40px;border-top:1px solid var(--line);padding-top:24px}}
.big{{display:flex;gap:16px;flex-wrap:wrap;margin:16px 0}} .big div{{border:1px solid var(--line);border-radius:12px;padding:14px 20px;min-width:140px}}
.big b{{font-size:34px;display:block}} table{{border-collapse:collapse;width:100%;margin:8px 0}} td{{border-bottom:1px solid var(--line);padding:6px 8px;vertical-align:top}}
code{{font-size:13px;background:rgba(127,127,127,.12);padding:1px 5px;border-radius:4px;word-break:break-all}} li{{list-style:none;margin:4px 0}}
.shots{{display:flex;gap:16px;align-items:flex-start;margin:16px 0}} .shots figure{{margin:0;flex:3}} .shots .m{{flex:1}} .shots img{{width:100%;border:1px solid var(--line);border-radius:8px}}
figcaption{{font-size:13px;color:var(--mut)}} blockquote{{margin:0;padding:2px 12px;border-left:3px solid var(--acc)}}
.card{{max-width:520px;border:1px solid var(--line);border-radius:8px;overflow:hidden;margin:12px 0}} .card img{{width:100%;aspect-ratio:1.91;object-fit:cover;display:block}}
.noimg{{aspect-ratio:1.91;display:grid;place-items:center;color:var(--mut);background:rgba(127,127,127,.1)}} .ct{{padding:10px 12px}} .ct span{{display:block;color:var(--mut);font-size:13px}}
</style></head><body><main>
<h1>{title}</h1><div class=big><div>Technical<b>{scores['technical']}</b></div><div>Story<b>{scores['story'] if scores['story'] is not None else '–'}</b></div>
<div>🔴 {scores['counts']['critical']} · 🟡 {scores['counts']['warn']} · 🟢 {scores['counts']['polish']}</div></div>
{shots}{card}{body}</main></body></html>"""
    open(os.path.join(d, "report.html"), "w").write(page)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--review")
    ap.add_argument("--html", action="store_true")
    a = ap.parse_args()
    crawl, render, speed, findings, notes = collect(a.dir)
    if not (crawl or render):
        sys.exit("No crawl.json or render.json in " + a.dir)
    if not a.review:
        t = brief(a.dir, crawl, render, speed, findings, notes)
        tech, _ = technical_score(findings)
        print(f"{len(findings)} findings · technical {tech}/100 (before review) · site type guess: {t}")
        print(f"Wrote {os.path.join(a.dir, 'review-brief.md')} and the skeleton {os.path.join(a.dir, 'review.json')}")
        return
    review = json.load(open(a.review))
    findings, gone = apply_review(findings, review)
    s = report(a.dir, crawl, render, speed, findings, gone, notes, review, a.html)
    print(f"Verdict: {s['verdict']} · technical {s['technical']} · story {s['story']} · 🔴 {s['counts']['critical']} 🟡 {s['counts']['warn']} 🟢 {s['counts']['polish']}")
    print("Wrote report.md, report-full.md, scores.json" + (", report.html" if a.html else ""))


if __name__ == "__main__":
    main()
