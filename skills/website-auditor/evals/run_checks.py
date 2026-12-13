#!/usr/bin/env python3
"""Website Auditor evals: serve the sample sites on localhost and check each script's findings and safety rules.

    python3 evals/run_checks.py            # crawl + render + score (≈1 min)
    python3 evals/run_checks.py --speed    # also local Lighthouse (slow)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
PASS = FAIL = 0
FAILS = []


def check(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
    else:
        FAIL += 1
        FAILS.append(f"{name} {detail}")


def rules(findings):
    return {x["rule"] for x in findings}


def sev(findings, rule):
    return [x["severity"] for x in findings if x["rule"] == rule]


def serve(site, port):
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "serve.py"), site, str(port)])
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://localhost:{port}/robots.txt", timeout=1)
            break
        except Exception as e:
            if getattr(e, "code", None):
                break
            time.sleep(0.1)
    return p


def main():
    import crawl as C
    import render as R
    import score as S
    import speed as SP
    procs = [serve("clean", 8701), serve("broken", 8702), serve("spa", 8703)]
    tmp = tempfile.mkdtemp(prefix="wa-evals-")
    try:
        # ---------------- crawl
        c = C.crawl("http://localhost:8701", delay=0.02, check_external=False)
        r = rules(c["findings"])
        check("clean: no findings", not c["findings"], str(r))
        check("clean: 3 pages via sitemap+links", len(c["pages"]) == 3, str(len(c["pages"])))
        check("clean: og image dims read", (c.get("og_image") or {}).get("dims") == [1200, 630] or tuple((c.get("og_image") or {}).get("dims") or ()) == (1200, 630))
        check("clean: local note", any("local address" in n for n in c["notes"]))
        check("clean: robots rule for another bot isn't 'blocks all'", not c["robots"]["disallow_all"])
        check("clean: SVG <title> ignored", c["pages"][0]["title"] == "Asha Rao | Data engineer in Pune", c["pages"][0]["title"])
        import copy
        c2 = copy.deepcopy(c)
        c2["pages"][0]["og"] = {"og:image": "https://x/og.png"}
        r2 = rules(C.checks(c2))
        check("og text missing with title+description → 🟢 only", "OG_TEXT_MISSING" in r2 and "OG_MISSING" not in r2, str(r2))
        c3 = copy.deepcopy(c)
        home = c3["pages"][0]["url"]
        c3["images"]["https://badges.example.org/b.svg"] = {"pages": [home], "alt": "b", "width": "1", "height": "1", "status": 403}
        r3 = C.checks(c3)
        check("3rd-party image 403 → note, not finding", "BROKEN_IMAGES" not in rules(r3) and any("refused this checker" in n for n in c3["notes"]))
        c3["images"]["https://cdn.example.org/gone.png"] = {"pages": [home], "alt": "g", "width": "1", "height": "1", "status": 404}
        check("3rd-party image 404 → 🟡", sev(C.checks(c3), "BROKEN_IMAGES") == ["warn"])
        c3["images"][home + "img/gone.png"] = {"pages": [home], "alt": "g", "width": "1", "height": "1", "status": 404}
        check("own image 404 → 🔴", sev(C.checks(c3), "BROKEN_IMAGES") == ["critical"])

        b = C.crawl("http://localhost:8702", delay=0.02, check_external=False)
        r = rules(b["findings"])
        for want in ("NO_VIEWPORT", "BROKEN_INTERNAL", "MIXED_CONTENT", "NO_FAVICON", "OG_MISSING", "IMG_NO_ALT", "HEAVY_IMAGES", "NOINDEX",
                     "NO_TITLE", "NO_DESCRIPTION", "BROKEN_IMAGES", "STALE_COPYRIGHT", "MANY_H1", "DUPLICATE_TITLE", "NO_SITEMAP", "SECURITY_HEADERS"):
            check(f"broken: finds {want}", want in r)
        for not_want in ("CSR_EMPTY_SHELL", "NO_HTTPS", "NO_HSTS", "SOFT_404", "ROBOTS_BLOCKS_ALL"):
            check(f"broken: no false {not_want}", not_want not in r)
        check("broken: NO_VIEWPORT is 🔴", sev(b["findings"], "NO_VIEWPORT") == ["critical"])
        check("broken: BROKEN_INTERNAL is 🔴", "critical" in sev(b["findings"], "BROKEN_INTERNAL"))
        check("broken: grouped description finding (one per rule)", len(sev(b["findings"], "NO_DESCRIPTION")) == 1)
        urls = [p["url"] for p in b["pages"]]
        check("safety: robots.txt Disallow obeyed", not any("/private/" in u for u in urls) and not any("/private/" in u and v.get("status") for u, v in b["links"]["internal"].items()), str(urls))
        check("safety: robots skip noted", any("robots.txt" in n for n in b["notes"]))
        capped = C.crawl("http://localhost:8702", max_pages=2, delay=0.02, check_external=False)
        check("safety: page cap respected", len(capped["pages"]) <= 2, str(len(capped["pages"])))
        check("safety: page cap noted", any("Stopped at 2 pages" in n for n in capped["notes"]))
        check("safety: honest user agent", "WebsiteAuditor" in C.UA)

        s = C.crawl("http://localhost:8703", delay=0.02, check_external=False)
        r = rules(s["findings"])
        for want in ("CSR_EMPTY_SHELL", "SOFT_404", "OG_MISSING", "NO_DESCRIPTION"):
            check(f"spa: finds {want}", want in r)
        check("spa: no false NO_TITLE", "NO_TITLE" not in r)

        # ---------------- render
        rc = R.render(["http://localhost:8701/"], os.path.join(tmp, "c"), full=False)
        bad = [x for x in rc["findings"] if x["severity"] != "polish"]
        check("render clean: no 🔴/🟡", not bad, str([x["title"] for x in bad]))
        check("render clean: visually hidden text not judged", "LOW_CONTRAST" not in rules(rc["findings"]), str(rules(rc["findings"])))
        check("render clean: screenshots", all(os.path.exists(v["screenshot"]) for v in rc["pages"][0]["views"].values()))
        rb = R.render(["http://localhost:8702/", "http://localhost:8702/wide.html"], os.path.join(tmp, "b"), full=False)
        r = rules(rb["findings"])
        for want in ("MOBILE_OVERFLOW", "LOW_CONTRAST", "TINY_TEXT", "SMALL_TAP_TARGETS", "JS_ERRORS", "BROKEN_IMAGES", "STRETCHED_IMAGES", "MANY_FONTS"):
            check(f"render broken: finds {want}", want in r)
        check("render broken: overflow culprit named", any(x.get("evidence") for x in rb["findings"] if x["rule"] == "MOBILE_OVERFLOW"))
        # layout checks vs this machine's network
        base = {"vw": 390, "scrollWidth": 900, "wide": [{"sel": "figure", "right": 900, "failedImgs": ["https://img.blocked.example/a.png"]}],
                "unreachable_from_here": ["img.blocked.example"], "tinyCount": 0, "lowContrastCount": 0, "smallTargetCount": 0}
        fake = {"pages": [{"url": "https://s.example/", "views": {"mobile": dict(base), "desktop": {"unreachable_from_here": ["img.blocked.example"]}}}]}
        check("overflow from blocked images → not reported", "MOBILE_OVERFLOW" not in rules(R.checks(fake)) and any("couldn't load here" in n for n in fake.get("notes", [])))
        fake["pages"][0]["views"]["mobile"]["wide"][0]["failedImgs"] = []
        check("overflow with loaded images → reported", "MOBILE_OVERFLOW" in rules(R.checks(fake)))
        fake["pages"][0]["views"]["mobile"].update(styles_missing_here=["https://css.blocked.example/site.css"], lowContrastCount=9, smallTargetCount=9, tinyCount=9)
        check("styles blocked here → layout checks skipped", not ({"MOBILE_OVERFLOW", "SMALL_TAP_TARGETS", "TINY_TEXT", "LOW_CONTRAST"} & rules(R.checks(fake))))
        rs = R.render(["http://localhost:8703/"], os.path.join(tmp, "s"), full=False)
        d = rs["pages"][0]["views"]["desktop"]
        check("render spa: JS content seen", "Ravi Kumar" in (d.get("firstText") or ""), d.get("firstText", "")[:80])
        check("render spa: h1 rendered", d.get("h1") == ["Ravi Kumar, frontend developer"])
        check("render spa: no errors", not [x for x in rs["findings"] if x["severity"] == "critical"])

        # ---------------- score
        for name, cr, rr in (("clean", c, rc), ("broken", b, rb)):
            dd = os.path.join(tmp, "score-" + name)
            os.makedirs(dd, exist_ok=True)
            json.dump(cr, open(os.path.join(dd, "crawl.json"), "w"))
            json.dump(rr, open(os.path.join(dd, "render.json"), "w"))
            subprocess.run([sys.executable, os.path.join(SCRIPTS, "score.py"), dd], capture_output=True)
            rv = json.load(open(os.path.join(dd, "review.json")))
            check(f"score {name}: skeleton has rubric", len(rv["story"]["items"]) == 6)
            check(f"score {name}: brief written", os.path.exists(os.path.join(dd, "review-brief.md")))
            for i in rv["story"]["items"]:
                i["score"] = 9 if name == "clean" else 4
            if name == "broken":
                first = next(x for x in S.collect(dd)[3] if x["rule"] == "MANY_FONTS")
                rv["findings"]["dismiss"] = [{"id": first["id"], "reason": "test dismiss"}]
                rv["findings"]["add"] = [{"severity": "warn", "area": "story", "title": "Hero says nothing about what you do", "why": "w", "fix": "f"},
                                         {"severity": "warn", "title": "incomplete add is ignored"}]
            json.dump(rv, open(os.path.join(dd, "review.json"), "w"))
            p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "score.py"), dd, "--review", os.path.join(dd, "review.json"), "--html"], capture_output=True, text=True)
            sc = json.load(open(os.path.join(dd, "scores.json")))
            rep = open(os.path.join(dd, "report.md")).read()
            check(f"score {name}: report footer", "Website Auditor v1.0.0 · Ship Kit · shlokbam.in" in rep)
            check(f"score {name}: html report", os.path.getsize(os.path.join(dd, "report.html")) > 5000)
            if name == "clean":
                check("score clean: verdict ready", sc["verdict"] == "ready", str(sc))
                check("score clean: story 90", sc["story"] == 90)
                check("score clean: technical ≥ 95", sc["technical"] >= 95, str(sc["technical"]))
            else:
                check("score broken: verdict fix", sc["verdict"] == "fix")
                check("score broken: technical < 70", sc["technical"] < 70, str(sc["technical"]))
                check("score broken: story 40", sc["story"] == 40)
                check("score broken: dismissed gone", "MANY_FONTS" not in rep.split("## E.")[0] and "test dismiss" in rep)
                check("score broken: added finding shown", "Hero says nothing" in rep)
                check("score broken: incomplete add ignored", "incomplete add" not in rep)
                check("score broken: mobile area capped", sc["areas"]["mobile"]["score"] <= 49)
                check("score broken: dedupe across scripts", rep.count("image(s) don't load") == 1, str(rep.count("image(s) don't load")))

        # ---------------- speed safety (no network needed)
        os.environ["PAGESPEED_API_KEY"] = "AIzaFAKEKEY_for_tests_1234567890"
        check("safety: key scrubbed from errors", "AIzaFAKE" not in SP._scrub("failed https://x/?key=AIzaFAKEKEY_for_tests_1234567890&url=1"))
        check("safety: bare key scrubbed", "AIzaFAKE" not in SP._scrub("proxy said: bad token AIzaFAKEKEY_for_tests_1234567890"))
        check("safety: key not in output fields", "AIzaFAKE" not in json.dumps(SP.checks({"results": {}})))
        del os.environ["PAGESPEED_API_KEY"]
        if "--speed" in sys.argv:
            sp = SP.run("http://localhost:8701/", ("mobile",), local_only=True)
            check("speed: local lighthouse ran", "mobile" in sp["results"], str(sp["notes"]))

        # ---------------- static safety: read-only
        src = "".join(open(os.path.join(SCRIPTS, f)).read() for f in os.listdir(SCRIPTS) if f.endswith(".py"))
        check("safety: no POST/PUT/DELETE", not re.search(r'method\s*=\s*"(POST|PUT|DELETE|PATCH)"', src))
        check("safety: no form submits or clicks", not re.search(r"\.(click|fill|submit|press|type)\(", src))
        check("safety: no cookie/storage reads", not re.search(r"document\.cookie|localStorage|sessionStorage|\.cookies\(", src))
    finally:
        for p in procs:
            p.terminate()
    print(f"{PASS}/{PASS + FAIL} passed")
    for f in FAILS:
        print("FAIL:", f)
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
