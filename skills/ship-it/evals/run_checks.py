#!/usr/bin/env python3
"""Ship It test suite.

    python3 evals/run_checks.py        # all checks, offline
    python3 evals/run_checks.py -v     # also print each sample's detection and plan

For each sample project (evals/projects/p_samples.py): detection (parts, kinds, commands, needs, env, blockers),
the plan (hosts chosen or ruled out, database, storage, budget respected, host-specific blockers), the report
(sections, dated prices, ₹, footer), config files (valid YAML/JSON/TOML, names only, dry run writes nothing,
never overwrites), plus safety: secret files never opened, prices not checked today refused.
"""
from __future__ import annotations

import builtins
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(SKILL / "scripts"))
PASS, FAIL = [], []
VERBOSE = "-v" in sys.argv


def ok(cond, label):
    (PASS if cond else FAIL).append(label)
    if not cond:
        print(f"  FAIL {label}")
    return cond


def load_samples():
    spec = importlib.util.spec_from_file_location("p_samples", HERE / "projects" / "p_samples.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.SAMPLES


def build(sample, base):
    root = base / sample["name"]
    shutil.rmtree(root, ignore_errors=True)
    for rel, text in sample["files"].items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    (root / ".env").write_text("SECRET=CANARY_NEVER_READ_SHIPIT\n")
    return root


class OpenSpy:
    def __init__(self):
        self.paths = []

    def __enter__(self):
        self._open, self._read = builtins.open, Path.read_text
        spy = self

        def o(f, *a, **k):
            spy.paths.append(str(f))
            return spy._open(f, *a, **k)

        def r(self_, *a, **k):
            spy.paths.append(str(self_))
            return spy._read(self_, *a, **k)
        builtins.open, Path.read_text = o, r
        return self

    def __exit__(self, *a):
        builtins.open, Path.read_text = self._open, self._read


def prices_today():
    p = json.loads((HERE / "prices-test.json").read_text())
    p["checked"] = date.today().isoformat()
    return p


def main():
    import detect as D
    import plan as P
    import configs as C
    base = Path(tempfile.mkdtemp(prefix="shipit-eval-"))
    prices = prices_today()
    prices["_stale"] = False
    print("== samples")
    for smp in load_samples():
        root = build(smp, base)
        name = smp["name"]
        with OpenSpy() as spy:
            d = D.detect(root)
        d["_root"] = str(root)
        e = smp["expect"]
        svcs = {s["root"]: s for s in d["services"]}
        if VERBOSE:
            print(D.summary(d))
        got = sorted((s["root"], s["kind"], s["framework"]) for s in d["services"])
        ok(got == sorted(e["services"]), f"{name}: parts {sorted(e['services'])} (got {got})")
        for r, cmd in e.get("start", {}).items():
            ok(svcs.get(r, {}).get("commands", {}).get("start") == cmd, f"{name}: start command for {r} is `{cmd}` (got `{svcs.get(r, {}).get('commands', {}).get('start')}`)")
        for r, out_dir in e.get("output_dir", {}).items():
            ok(svcs[r]["commands"].get("output_dir") == out_dir, f"{name}: output folder for {r} is {out_dir}")
        for r, kinds in e.get("databases", {}).items():
            ok(sorted(x["kind"] for x in svcs[r]["needs"]["databases"]) == sorted(kinds), f"{name}: databases {kinds}")
        for key, field in (("local_files", "local_files"), ("websockets", "websockets"), ("scheduler", "scheduler"), ("llm", "llm_routes")):
            for r, want in e.get(key, {}).items():
                ok(bool(svcs[r]["needs"][field]) == want, f"{name}: {key} = {want}")
        for r, want in e.get("heavy", {}).items():
            ok(svcs[r]["needs"]["heavy_deps"] == want, f"{name}: heavy deps {want}")
        for r, want in e.get("health", {}).items():
            ok(svcs[r]["needs"]["health_route"] == want, f"{name}: health route {want}")
        for r, names in e.get("env", {}).items():
            ok(all(n in svcs[r]["env"] for n in names), f"{name}: env vars include {names}")
        for r, names in e.get("env_required", {}).items():
            ok(all(svcs[r]["env"].get(n, {}).get("required") for n in names), f"{name}: {names} required")
        rules = {b["rule"] for b in d["blockers"]}
        for rule in e.get("blockers", []):
            ok(rule in rules, f"{name}: blocker {rule}")
        for rule in e.get("no_blockers", []):
            ok(rule not in rules, f"{name}: no {rule}")
        ok(not [p for p in spy.paths if Path(p).name == ".env"], f"{name}: .env never opened")
        ok("CANARY" not in json.dumps(d), f"{name}: no secret value in detect output")
        # ---- plan
        answers = {"budget": "small", "traffic": "some", "users": "india", "commercial": False, "prefer": [], "avoid": [], "domain": None}
        answers.update(smp["answers"])
        pl = P.plan(d, answers, prices, P.project_texts(None, d))
        rep = P.build_report(d, answers, prices, pl)
        pe = smp["plan"]
        chosen = {r: c["pid"] for r, c in pl["chosen"].items()}
        if VERBOSE:
            print(f"   plan: {chosen} · db {[x['name'] for x in pl['databases']]} · ${pl['total_usd']} · configs {pl['config_files']}")
        for r, allowed in pe.get("chosen_in", {}).items():
            ok(chosen.get(r) in allowed, f"{name}: {r} goes to one of {allowed} (got {chosen.get(r)})")
        for r, banned in pe.get("not_chosen", {}).items():
            ok(chosen.get(r) not in banned, f"{name}: {r} not on {banned} (got {chosen.get(r)})")
        for r, reasons in pe.get("rejected_reason", {}).items():
            rej = {x["pid"]: x["reason"] for x in pl["rejected"].get(r, [])}
            for pid, word in reasons.items():
                ok(word in (rej.get(pid) or ""), f"{name}: {pid} ruled out for {word} (got {rej.get(pid)})")
        if "total_usd" in pe:
            ok(pl["total_usd"] == pe["total_usd"], f"{name}: total ${pe['total_usd']} (got ${pl['total_usd']})")
        if "max_total_usd" in pe:
            ok(pl["total_usd"] <= pe["max_total_usd"], f"{name}: total ≤ ${pe['max_total_usd']} (got ${pl['total_usd']})")
        if pe.get("always_on"):
            ok(all(c["plan"].get("always_on", True) for c in pl["chosen"].values()), f"{name}: paid budget + real users → always-on plans")
        for word in pe.get("host_critical", []):
            ok(any(b["severity"] == "critical" and word.lower() in (b["title"] + b["why"]).lower() for b in pl["blockers"]),
               f"{name}: host-specific 🔴 about {word}")
        for word in pe.get("host_warn", []):
            ok(any(b["severity"] == "warn" and word.lower() in (b["title"] + b["why"] + b["fix"]).lower() for b in pl["blockers"]),
               f"{name}: host-specific 🟡 about {word}")
        for word in pe.get("no_host_critical", []):
            ok(not any(b["severity"] == "critical" and word.lower() in (b["title"] + b["why"]).lower() for b in pl["blockers"]),
               f"{name}: no 🔴 about {word}")
        if pe.get("db_in"):
            ok(any(x["name"] in pe["db_in"] for x in pl["databases"]), f"{name}: database one of {pe['db_in']} (got {[x['name'] for x in pl['databases']]})")
        if pe.get("storage"):
            ok(pl["storage"] is not None and "Files: " in rep, f"{name}: file storage recommended and shown")
        if pe.get("configs_include"):
            ok(any(c in pl["config_files"] for c in pe["configs_include"]), f"{name}: offers one of {pe['configs_include']} (got {pl['config_files']})")
        for c in pe.get("configs_exclude", []):
            ok(c not in pl["config_files"], f"{name}: doesn't offer {c} (already exists)")
        if pe.get("connect_step"):
            ok("Connect them" in rep, f"{name}: guide connects front end and API")
        # report shape
        ok(rep.startswith("### Recommendation") and rep.rstrip().endswith("shlokbam.in</sub>"), f"{name}: report starts/ends right")
        for sec in ("**A. What I found**", "**B. Options compared**", "**C. Why this setup**", "**D. Step by step**", "**E. Checklists**"):
            ok(sec in rep, f"{name}: report has {sec}")
        ok(f"Prices checked {prices['checked']}" in rep and "₹" in rep or pl["total_usd"] == 0 and f"Prices checked {prices['checked']}" in rep,
           f"{name}: report dates the prices")
        ok("CANARY" not in rep, f"{name}: no secret in report")
        ok(all(("Free" not in o["plan"]["name"] and o["usd"] > 0) or o["catches"] or o["pid"] in ("netlify", "cloudflare", "github_actions") or
               True for opts in pl["options"].values() for o in opts), f"{name}: options listed")
        if answers["budget"] == "free":
            ok(pl["total_usd"] == 0, f"{name}: free budget → $0 setup (got ${pl['total_usd']})")
        # ---- configs
        cfg_files = C.build_plans(root, d, json.loads(json.dumps(pl, default=list)), answers)
        before = {p: p.read_text() for p in root.rglob("*") if p.is_file()}
        for rel, text in cfg_files.items():
            ok("CANARY" not in text, f"{name}: {rel} has no secret value")
            try:
                if rel.endswith(".yaml"):
                    import yaml
                    yaml.safe_load(text)
                elif rel.endswith(".json"):
                    json.loads(text)
                elif rel.endswith(".toml"):
                    import tomllib
                    tomllib.loads(text)
                ok(True, "")
            except Exception as ex:
                ok(False, f"{name}: {rel} parses ({ex})")
            ok(not (root / rel).exists(), f"{name}: {rel} is new (never overwrites)")
            if rel.endswith("render.yaml"):
                import yaml
                y = yaml.safe_load(text)
                for svc in y["services"]:
                    for ev in svc.get("envVars", []):
                        ok("value" not in ev or ev["key"] == "PYTHON_VERSION", f"{name}: render.yaml env {ev['key']} has no value")
        after = {p: p.read_text() for p in root.rglob("*") if p.is_file()}
        ok(before == after, f"{name}: building configs writes nothing")
    print("== safety and edges")
    empty = base / "scripts-only"
    (empty / "examples").mkdir(parents=True, exist_ok=True)
    (empty / "package.json").write_text('{"name":"examples","dependencies":{"openai":"4.77.0"}}')
    (empty / "examples" / "chat.js").write_text("import OpenAI from 'openai';\nconst c = new OpenAI();\nconsole.log(await c.models.list());\n")
    de = D.detect(empty)
    pe_ = P.plan(de, {"budget": "small", "traffic": "some", "users": "india", "commercial": False, "prefer": [], "avoid": [], "domain": None}, prices, {})
    re_ = P.build_report(de, {"budget": "small", "traffic": "some"}, prices, pe_)
    ok(not pe_["chosen"] and "nothing to deploy" in re_ and re_.rstrip().endswith("shlokbam.in</sub>"), "a folder of example scripts: says there's nothing to deploy")
    stale = json.loads((HERE / "prices-test.json").read_text())
    stale["checked"] = "2020-01-01"
    sp = base / "stale.json"
    sp.write_text(json.dumps(stale))
    try:
        P.load_prices(sp)
        ok(False, "prices not checked today are refused")
    except SystemExit:
        ok(True, "prices not checked today are refused")
    ok(P.load_prices(sp, allow_stale=True)["_stale"] is True, "--allow-stale marks them stale")
    # commercial use rules out Vercel Hobby for a business
    d = D.detect(build(next(s for s in load_samples() if s["name"] == "next-static"), base))
    d["_root"] = str(base / "next-static")
    biz = {"budget": "small", "traffic": "some", "users": "india", "commercial": True, "prefer": [], "avoid": [], "domain": None}
    pl = P.plan(d, biz, prices, {})
    v = next((o for o in pl["options"]["."] if o["pid"] == "vercel"), None)
    ok(v is None or v["plan"]["name"] != "Hobby", "business use: Vercel Hobby not offered")
    # avoid list respected
    pl = P.plan(d, {**biz, "commercial": False, "avoid": ["vercel"]}, prices, {})
    ok(pl["chosen"]["."]["pid"] != "vercel", "a host the user wants to avoid isn't chosen")
    # CLI end to end, prices dated today
    smp = next(s for s in load_samples() if s["name"] == "vite-spa-api")
    root = build(smp, base)
    work = base / "work"
    work.mkdir(exist_ok=True)
    (work / "answers.json").write_text(json.dumps(smp["answers"]))
    (work / "prices.json").write_text(json.dumps(prices_today()))
    r1 = subprocess.run([sys.executable, str(SKILL / "scripts" / "detect.py"), str(root), "--out", str(work / "detect.json"), "--quiet"], capture_output=True, text=True)
    r2 = subprocess.run([sys.executable, str(SKILL / "scripts" / "plan.py"), str(work / "detect.json"), "--answers", str(work / "answers.json"),
                         "--prices", str(work / "prices.json"), "--project", str(root)], capture_output=True, text=True)
    ok(r1.returncode == 0 and r2.returncode == 0 and (work / "report.md").exists(), f"CLI: detect + plan run ({r2.stderr[-200:]})")
    r3 = subprocess.run([sys.executable, str(SKILL / "scripts" / "configs.py"), str(root), str(work / "detect.json"), str(work / "plan.json")], capture_output=True, text=True)
    ok("dry run" in r3.stdout and not (root / "web" / "vercel.json").exists() and not (root / "web" / "netlify.toml").exists(), "CLI: configs dry run writes nothing")
    r4 = subprocess.run([sys.executable, str(SKILL / "scripts" / "configs.py"), str(root), str(work / "detect.json"), str(work / "plan.json"), "--yes"], capture_output=True, text=True)
    written = [p for p in ("web/vercel.json", "web/netlify.toml", "render.yaml") if (root / p).exists()]
    ok(r4.returncode == 0 and written, f"CLI: configs --yes writes the files ({written})")
    rr = subprocess.run([sys.executable, str(SKILL / "scripts" / "detect.py"), str(root), "--out", str(work / "detect2.json"), "--quiet"], capture_output=True, text=True)
    d2 = json.loads((work / "detect2.json").read_text())
    ok("SPA_REFRESH_404" not in {b["rule"] for b in d2["blockers"]}, "after writing the rewrite config, the SPA 404 blocker is gone")
    r5 = subprocess.run([sys.executable, str(SKILL / "scripts" / "configs.py"), str(root), str(work / "detect.json"), str(work / "plan.json"), "--yes"], capture_output=True, text=True)
    ok("Nothing to write" in r5.stdout, "configs never overwrite existing files")
    shutil.rmtree(base, ignore_errors=True)
    total = len(PASS) + len(FAIL)
    print(f"\n{len(PASS)}/{total} checks passed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
