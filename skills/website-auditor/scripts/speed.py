#!/usr/bin/env python3
"""Website Auditor: Lighthouse scores (performance, accessibility, best practices, SEO) for phone and desktop.

Tries, in order:
  1. Google PageSpeed Insights API (real Lighthouse on Google's servers, plus real-user Chrome data if the site has enough traffic).
     Works without a key but the shared quota is often used up; set PAGESPEED_API_KEY to use your own free key.
     The key is read from the environment only. It is never printed or written to the output.
  2. Local Lighthouse (`npx lighthouse`, needs Node and Chrome). Lab data only.
If neither works it says so; the rest of the audit still runs.

Usage:
    python3 speed.py https://example.com [--out <dir>] [--local] [--strategy mobile|desktop|both]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.0.0"
API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
CATS = ("performance", "accessibility", "best-practices", "seo")
METRICS = {"first-contentful-paint": "FCP", "largest-contentful-paint": "LCP", "total-blocking-time": "TBT",
           "cumulative-layout-shift": "CLS", "speed-index": "Speed Index"}
KEY_VARS = ("PAGESPEED_API_KEY", "GOOGLE_PAGESPEED_KEY")


def _ctx():
    ca = os.environ.get("SSL_CERT_FILE") or os.path.expanduser("~/.ccr/ca-bundle.crt")
    return ssl.create_default_context(cafile=ca) if os.path.exists(ca) else ssl.create_default_context()


def _scrub(text):
    """Never let a key leave this process, even inside an error message."""
    for v in KEY_VARS:
        k = os.environ.get(v)
        if k:
            text = text.replace(k, "***")
    return re.sub(r"key=[\w-]+", "key=***", text)


def summarize(lhr, source, field=None):
    cats = {c: round((lhr.get("categories", {}).get(c, {}).get("score") or 0) * 100) for c in CATS if c in lhr.get("categories", {})}
    audits = lhr.get("audits", {})
    metrics = {name: audits[k].get("displayValue") for k, name in METRICS.items() if k in audits}
    opps = []
    for k, a in audits.items():
        d = a.get("details") or {}
        if d.get("type") == "opportunity" and (a.get("score") is not None and a["score"] < 0.9):
            ms = d.get("overallSavingsMs") or 0
            kb = (d.get("overallSavingsBytes") or 0) // 1024
            if ms >= 150 or kb >= 50:
                opps.append({"id": k, "title": a.get("title"), "saves_ms": round(ms), "saves_kb": kb})
    opps.sort(key=lambda o: (-o["saves_ms"], -o["saves_kb"]))
    failed_a11y = [{"id": k, "title": audits[k].get("title")} for k in
                   [r["id"] for r in lhr.get("categories", {}).get("accessibility", {}).get("auditRefs", [])]
                   if k in audits and audits[k].get("score") == 0][:10]
    return {"source": source, "scores": cats, "metrics": metrics, "opportunities": opps[:6], "accessibility_fails": failed_a11y,
            "field": field, "lighthouse": lhr.get("lighthouseVersion")}


def pagespeed(url, strategy):
    q = [("url", url), ("strategy", strategy)] + [("category", c.upper().replace("-", "_")) for c in CATS]
    key = next((os.environ[v] for v in KEY_VARS if os.environ.get(v)), None)
    if key:
        q.append(("key", key))
    req = urllib.request.Request(API + "?" + urllib.parse.urlencode(q), headers={"User-Agent": f"WebsiteAuditor/{VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=120, context=_ctx()) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        msg = {429: "PageSpeed's shared quota is used up (set PAGESPEED_API_KEY to use your own free key)",
               400: "PageSpeed couldn't load the page", 403: "the PageSpeed key was refused"}.get(e.code, f"PageSpeed returned {e.code}")
        return None, msg
    except Exception as e:
        return None, _scrub(f"PageSpeed unreachable: {str(e)[:120]}")
    le = data.get("loadingExperience") or {}
    field = None
    if le.get("metrics") and le.get("id"):
        field = {"overall": le.get("overall_category"),
                 "metrics": {k: {"p75": v.get("percentile"), "category": v.get("category")} for k, v in le["metrics"].items()},
                 "scope": "this page" if le.get("id") == url or le.get("id", "").rstrip("/") == url.rstrip("/") else "whole site (origin)"}
    return summarize(data.get("lighthouseResult", {}), "PageSpeed Insights", field), None


def local_lighthouse(url, strategy, chrome=None):
    npx = shutil.which("npx")
    lh = shutil.which("lighthouse")
    if not (lh or npx):
        return None, "Node isn't installed, so local Lighthouse can't run"
    chrome = chrome or os.environ.get("CHROME_PATH") or shutil.which("google-chrome") or shutil.which("chromium")
    env = dict(os.environ)
    if chrome:
        env["CHROME_PATH"] = chrome
    out = tempfile.mktemp(suffix=".json")
    cmd = ([lh] if lh else [npx, "--yes", "lighthouse"]) + [url, "--output=json", f"--output-path={out}", "--quiet",
                                                                "--chrome-flags=--headless=new --no-sandbox --disable-gpu",
                                                                "--only-categories=" + ",".join(CATS)]
    if strategy == "desktop":
        cmd.append("--preset=desktop")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=240, env=env)
    except subprocess.TimeoutExpired:
        return None, "local Lighthouse timed out"
    if not os.path.exists(out):
        return None, "local Lighthouse failed: " + (p.stderr.strip().splitlines() or ["no output"])[-1][:160]
    lhr = json.load(open(out))
    os.unlink(out)
    if lhr.get("runtimeError"):
        return None, "local Lighthouse couldn't load the page: " + lhr["runtimeError"].get("message", "")[:120]
    return summarize(lhr, "Lighthouse (local)"), None


def run(url, strategies=("mobile", "desktop"), local_only=False, chrome=None):
    res = {"tool": f"website-auditor speed.py {VERSION}", "url": url, "results": {}, "notes": []}
    for s in strategies:
        r, why = (None, "skipped (--local)") if local_only else pagespeed(url, s)
        if not r:
            if why and not local_only:
                res["notes"].append(f"{s}: {why}; trying local Lighthouse.")
            r, why2 = local_lighthouse(url, s, chrome)
            if not r:
                res["notes"].append(f"{s}: no speed scores ({why2}).")
                continue
        res["results"][s] = r
    res["findings"] = checks(res)
    return res


def F(rule, sev, area, title, why, fix, **extra):
    d = {"rule": rule, "severity": sev, "area": area, "title": title, "why": why, "fix": fix, "where": None}
    d.update(extra)
    return d


def checks(res):
    f = []
    m = res["results"].get("mobile") or res["results"].get("desktop")
    if not m:
        return f
    which = "phone" if res["results"].get("mobile") else "desktop"
    perf = m["scores"].get("performance")
    if perf is not None and perf < 50:
        f.append(F("LH_PERFORMANCE", "warn", "speed", f"Lighthouse performance {perf}/100 on {which}", "The page is slow to show and respond on a typical phone.",
                   "Start with the biggest savings listed below.", evidence=m["metrics"]))
    elif perf is not None and perf < 80:
        f.append(F("LH_PERFORMANCE", "polish", "speed", f"Lighthouse performance {perf}/100 on {which}", "There's room to load faster.",
                   "See the savings listed below.", evidence=m["metrics"]))
    for o in (m["opportunities"][:3] if perf is not None and perf < 90 else []):
        f.append(F("LH_OPPORTUNITY", "polish", "speed", f"{o['title']} (saves ~{o['saves_ms']} ms{', ' + str(o['saves_kb']) + ' KB' if o['saves_kb'] else ''})",
                   "Lighthouse measured this saving on this page.", "Search the Lighthouse audit name for the fix for your framework.", evidence=o["id"]))
    a11y = m["scores"].get("accessibility")
    if a11y is not None and a11y < 90:
        f.append(F("LH_ACCESSIBILITY", "warn" if a11y < 75 else "polish", "accessibility", f"Lighthouse accessibility {a11y}/100",
                   "Some visitors (screen readers, keyboard users, low vision) will struggle.",
                   "Fix the failed checks: " + "; ".join(x["title"] for x in m["accessibility_fails"][:4]), evidence=m["accessibility_fails"]))
    field = m.get("field")
    if field and field.get("overall") == "SLOW":
        f.append(F("FIELD_SLOW", "warn", "speed", f"Real Chrome users find the site slow ({field['scope']})",
                   "This is measured from real visits over the last 28 days, not a test.", "Fix LCP and INP first."))
    return f


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--strategy", choices=("mobile", "desktop", "both"), default="both")
    ap.add_argument("--local", action="store_true", help="skip PageSpeed and run Lighthouse locally")
    ap.add_argument("--chrome")
    ap.add_argument("--out")
    a = ap.parse_args()
    url = a.url if "://" in a.url else "https://" + a.url
    strategies = ("mobile", "desktop") if a.strategy == "both" else (a.strategy,)
    res = run(url, strategies, a.local, a.chrome)
    host = re.sub(r"[^\w.-]", "_", urllib.parse.urlsplit(url).netloc)
    out = a.out or os.path.join(tempfile.gettempdir(), f"website-audit-{host}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "speed.json"), "w") as fh:
        json.dump(res, fh, indent=1)
    for s, r in res["results"].items():
        print(f"{s:<8} {r['source']}: " + " · ".join(f"{k} {v}" for k, v in r["scores"].items()) + "  |  " +
              " · ".join(f"{k} {v}" for k, v in r["metrics"].items()))
    for n in res["notes"]:
        print("Note:", n)
    print(f"Wrote {os.path.join(out, 'speed.json')}")


if __name__ == "__main__":
    main()
