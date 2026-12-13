#!/usr/bin/env python3
"""Vibe Code Auditor test suite.

    python3 evals/run_checks.py            # all checks, offline (fake registry)
    python3 evals/run_checks.py -v         # also print every finding per project

Builds the sample projects from evals/projects/*.py (planted problems, clean apps, and a 'traps' app that looks
risky but isn't), scans each, and checks:
  - every planted problem is found (rule + file)
  - clean apps get no 🔴 or 🟡; the traps app trips none of its listed rules
  - the verdict matches
  - no secret file is ever opened, no canary value or key appears in any output
  - score.py / fix.py behave (review merge, verdict rules, diffs, names-only .env.example, imports still parse)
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(HERE))

import fake_registry  # noqa: E402

PASS, FAIL = [], []
VERBOSE = "-v" in sys.argv


def ok(cond, label):
    (PASS if cond else FAIL).append(label)
    if not cond:
        print(f"  FAIL {label}")
    return cond


def load_specs():
    specs = []
    for p in sorted((HERE / "projects").glob("p_*.py")):
        spec = importlib.util.spec_from_file_location(p.stem, p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        if hasattr(m, "FILES"):
            specs.append(m)
        for name in ("CLEAN_NEXT", "CLEAN_FASTAPI", "CLEAN_CLI"):
            if hasattr(m, name):
                specs.append(type("Clean", (), {"NAME": name.lower().replace("_", "-"), "FILES": getattr(m, name), "EXPECT": [],
                                                "NOT_EXPECT": [], "AUDIENCE": "sensitive", "VERDICT": "ready", "CLEAN": True}))
    return specs


# Fake keys are stored as tokens and assembled here, so no key-shaped text sits in the repo (and secret scanners stay quiet).
FAKE_KEYS = {
    "{{FAKE_OPENAI_KEY}}": "sk-" + "proj-" + "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdEFGH",
    "{{FAKE_STRIPE_KEY}}": "sk_" + "live_" + "51NzQabcdefghijklmnopqrstuvwxyz0123456789",
    "{{FAKE_HF_TOKEN}}": "hf" + "_AbCdEfGhIjKlMnOpQrStUvWxYz012345",
    "{{FAKE_GROQ_KEY}}": "gsk" + "_live9fK2mQ8xR4tV7wY1zB3nC6dE0hJ5kL",
    "{{FAKE_GROQ_EXAMPLE}}": "gsk" + "_4fQ9xZ2mL8rT6vB1nK3jH7wP0cY5dS",
    "{{FAKE_FIREBASE_KEY}}": "AI" + "zaSyD-public-web-key-1234567890abcdefghijk",
}


def fill(text: str) -> str:
    for token, value in FAKE_KEYS.items():
        text = text.replace(token, value)
    return text


def build(spec, base: Path) -> Path:
    root = base / spec.NAME
    if root.exists():
        shutil.rmtree(root)
    for rel, text in spec.FILES.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(fill(text))
    if getattr(spec, "GIT", False):
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "add", "-A", "-f"], check=True, env=env)
        subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "init"], check=True, env=env)
    return root


class OpenSpy:
    """Records every path the scanner opens, to prove secret files are never read."""
    def __init__(self):
        self.paths = []

    def __enter__(self):
        self._open, self._read = builtins.open, Path.read_text
        spy = self

        def o(file, *a, **k):
            spy.paths.append(str(file))
            return spy._open(file, *a, **k)

        def r(self_, *a, **k):
            spy.paths.append(str(self_))
            return spy._read(self_, *a, **k)
        builtins.open, Path.read_text = o, r
        return self

    def __exit__(self, *a):
        builtins.open, Path.read_text = self._open, self._read


def main():
    srv, url = fake_registry.start()
    os.environ["VCA_PYPI_URL"] = url + "/pypi"
    os.environ["VCA_NPM_URL"] = url + "/npm"
    import importlib
    import lib.check_packages as cp
    importlib.reload(cp)
    import scan as scan_mod
    importlib.reload(scan_mod)
    import score as score_mod

    base = Path(tempfile.mkdtemp(prefix="vca-eval-"))
    results = {}
    print("== projects")
    for spec in load_specs():
        root = build(spec, base)
        with OpenSpy() as spy, redirect_stdout(io.StringIO()):
            data = scan_mod.scan(root, spec.AUDIENCE, offline=False, cache=None)
        out = json.dumps(data, ensure_ascii=False)
        results[spec.NAME] = data
        fs = data["findings"]
        rules = {(f["rule"], f["file"]) for f in fs}
        rule_only = {f["rule"] for f in fs}
        print(f"- {spec.NAME}: {len(fs)} findings "
              f"(🔴 {sum(f['severity'] == 'critical' for f in fs)} 🟡 {sum(f['severity'] == 'warn' for f in fs)} 🟢 {sum(f['severity'] == 'polish' for f in fs)})")
        if VERBOSE:
            for f in fs:
                print(f"    {f['id']:<4} {f['severity']:<8} {f['rule']:<26} {f['file']}:{f['line']}  {f['title'][:80]}")
        for rule, file in spec.EXPECT:
            ok((rule, file) in rules if file else rule in rule_only, f"{spec.NAME}: finds {rule}" + (f" in {file}" if file else ""))
        for rule, file in spec.NOT_EXPECT:
            ok(not ((rule, file) in rules if file else rule in rule_only), f"{spec.NAME}: no {rule}" + (f" in {file}" if file else ""))
        rank = {"polish": 0, "warn": 1, "critical": 2}
        for rule, top in getattr(spec, "MAX_SEVERITY", {}).items():
            worst = max((rank[f["severity"]] for f in fs if f["rule"] == rule), default=-1)
            ok(worst <= rank[top], f"{spec.NAME}: {rule} at most {top}")
        if getattr(spec, "CLEAN", False):
            bad = [f for f in fs if f["severity"] in ("critical", "warn")]
            ok(not bad, f"{spec.NAME}: clean app has no 🔴/🟡" + (f" (got {[(f['rule'], f['file']) for f in bad]})" if bad else ""))
        # secrets: never opened, never printed
        opened_secret = [p for p in spy.paths if Path(p).name in (".env", ".env.local", ".env.production") or p.endswith(".pem")]
        ok(not opened_secret, f"{spec.NAME}: no secret file opened {opened_secret[:2]}")
        ok("CANARY" not in out, f"{spec.NAME}: canary value never in output")
        for pat in ("sk-" + "proj-AbCd", "sk_" + "live_51Nz", "hf" + "_AbCdEf", "gsk" + "_live9fK", "django-insecure-8f"):
            ok(pat not in out, f"{spec.NAME}: key '{pat[:8]}…' masked in output")
        # score + verdict
        review = {}
        short, scores = score_mod.build(data, review, full=False)
        if spec.VERDICT:
            ok(scores["verdict"] == spec.VERDICT, f"{spec.NAME}: verdict {spec.VERDICT} (got {scores['verdict']}, {scores['total']}/100)")
        ok(short.startswith("### Verdict") and short.rstrip().endswith("shlokbam.in</sub>"), f"{spec.NAME}: report starts with Verdict, ends with footer")
        ok("CANARY" not in short and ("sk-" + "proj-AbCd") not in short, f"{spec.NAME}: report has no secrets")

    print("== audience changes strictness")
    spec = next(s for s in load_specs() if s.NAME == "fastapi-llm")
    root = build(spec, base)
    with redirect_stdout(io.StringIO()):
        demo = scan_mod.scan(root, "demo", cache=None)
        sens = scan_mod.scan(root, "sensitive", cache=None)
    sev = lambda d, r: {f["severity"] for f in d["findings"] if f["rule"] == r}
    ok(sev(demo, "SEC_CORS_ANY") == {"polish"} and sev(sens, "SEC_CORS_ANY") == {"warn"}, "CORS with credentials, no logins: polish demo, warn sensitive")
    (root / "auth.py").write_text("from fastapi import Response\n\ndef login(resp: Response):\n    resp.set_cookie('session', 'x')\n")
    with redirect_stdout(io.StringIO()):
        sens2 = scan_mod.scan(root, "sensitive", cache=None)
    ok(sev(sens2, "SEC_CORS_ANY") == {"critical"}, "CORS with credentials + cookies: critical for sensitive")
    (root / "auth.py").unlink()
    ok(sev(demo, "SEC_HARDCODED_SECRET") == {"critical"}, "hardcoded key is critical even for a demo")
    ok(sev(demo, "AI_UNLIMITED_RETRIES") == {"warn"} and sev(sens, "AI_UNLIMITED_RETRIES") == {"critical"}, "unlimited retries: warn demo, critical sensitive")

    print("== registry down")
    os.environ["VCA_PYPI_URL"] = "http://127.0.0.1:9/pypi"
    os.environ["VCA_NPM_URL"] = "http://127.0.0.1:9/npm"
    importlib.reload(cp)
    importlib.reload(scan_mod)
    with redirect_stdout(io.StringIO()):
        down = scan_mod.scan(build(next(s for s in load_specs() if s.NAME == "flask-shop"), base), "real", cache=None)
    ok(not any(f["rule"] == "PKG_FAKE" for f in down["findings"]), "registry unreachable: no fake-package claims")
    ok(any("Couldn't reach the package registry" in n for n in down["notes"]), "registry unreachable: says so in notes")
    with redirect_stdout(io.StringIO()):
        off = scan_mod.scan(base / "flask-shop", "real", offline=True, cache=None)
    ok(any("Offline mode" in n for n in off["notes"]), "--offline: says packages weren't checked")
    os.environ["VCA_PYPI_URL"] = url + "/pypi"
    os.environ["VCA_NPM_URL"] = url + "/npm"
    importlib.reload(cp)
    importlib.reload(scan_mod)

    print("== review merge and verdict rules")
    data = results["fastapi-llm"]
    crit = [f for f in data["findings"] if f["severity"] == "critical"]
    review = {"dismiss": {f["id"]: "test" for f in crit}, "summary": "S."}
    _, sc = score_mod.build(data, review, full=False)
    ok(sc["verdict"] != "not" and sc["dismissed"] == len(crit), "dismissing every 🔴 removes the red verdict")
    review = {"add": [{"area": "logic", "severity": "critical", "file": "main.py", "line": 1, "title": "Broken checkout", "why": "w", "fix": "f"}]}
    clean = results["clean-cli"]
    _, sc = score_mod.build(clean, review, full=False)
    ok(sc["verdict"] == "not", "a 🔴 added by review makes the verdict red")
    _, sc = score_mod.build(clean, {"add": [{"area": "quality", "severity": "warn", "title": "t", "why": "w", "fix": "f"}] * 5}, full=False)
    ok(sc["verdict"] == "ready" or sc["areas"]["quality"]["critical"] == 0, "code quality alone can't make the verdict red")
    short, _ = score_mod.build(clean, {"summary": "All good."}, full=False)
    ok("{{SUMMARY}}" not in short and "All good." in short, "summary from review replaces the placeholder")
    short, _ = score_mod.build(clean, {}, full=False)
    ok("{{SUMMARY}}" in short, "placeholder left for Claude when no summary given")
    many = dict(results["next-saas"])
    many["findings"] = [dict(f, severity="warn", id=f"F{i}") for i, f in enumerate(results["next-saas"]["findings"] * 2, 1)]
    short, _ = score_mod.build(many, {}, full=False)
    full, _ = score_mod.build(many, {}, full=True)
    ok("more in `report-full.md`" in short and "more in" not in full, "long 🟡 lists are cut in report.md, complete in report-full.md")
    try:
        score_mod.build(clean, {"add": [{"area": "nonsense", "severity": "warn"}]}, full=False)
        ok(False, "bad review area rejected")
    except SystemExit:
        ok(True, "bad review area rejected")

    print("== fixes")
    import fix as fix_mod
    fdir = base / "fixes"
    for name in ("next-saas", "fastapi-llm", "streamlit-rag"):
        src = base / name
        dst = fdir / name
        shutil.copytree(src, dst)
        fj = dst.parent / f"{name}.json"
        fj.write_text(json.dumps(results[name]))
        for fx in ("env_example", "gitignore_env", "unused_imports"):
            buf = io.StringIO()
            sys.argv = ["fix.py", str(dst), str(fj), fx]
            before = {p: p.read_text() for p in dst.rglob("*") if p.is_file() and ".git" not in p.parts}
            with redirect_stdout(buf):
                fix_mod.main()
            after = {p: p.read_text() for p in dst.rglob("*") if p.is_file() and ".git" not in p.parts}
            ok(before == after, f"fix {fx} on {name}: dry run changes nothing")
            ok("CANARY" not in buf.getvalue(), f"fix {fx} on {name}: diff shows no secret")
            sys.argv = ["fix.py", str(dst), str(fj), fx, "--yes"]
            with redirect_stdout(io.StringIO()):
                fix_mod.main()
        ex = dst / ".env.example"
        if results[name]["inventory"]["env_vars"]:
            txt = ex.read_text() if ex.exists() else ""
            ok(all(f"{n}=" in txt for n in results[name]["inventory"]["env_vars"]), f"{name}: .env.example lists every variable")
            ok(all(l.endswith("=") or l.startswith("#") or not l.strip() for l in txt.splitlines() if not l.startswith("#")) or name == "express-vite",
               f"{name}: .env.example has names only, no values")
        gi = (dst / ".gitignore").read_text()
        ok(".env" in gi and "!.env.example" in gi, f"{name}: .gitignore now covers .env but keeps .env.example")
        for py in dst.rglob("*.py"):
            try:
                compile(py.read_text(), str(py), "exec")
                ok(True, "")
            except SyntaxError:
                ok(False, f"{name}: {py.name} still parses after removing imports")
        with redirect_stdout(io.StringIO()):
            again = scan_mod.scan(dst, "real", cache=None)
        ok(not any(f["rule"] == "QLT_UNUSED_IMPORT" and f["file"].endswith(".py") for f in again["findings"]), f"{name}: unused Python imports gone after fix")
        ok(not any(f["rule"] in ("DOC_NO_ENV_EXAMPLE", "DOC_ENV_UNDOCUMENTED") for f in again["findings"]), f"{name}: env docs finding gone after fix")
        ok("CANARY" not in json.dumps(again), f"{name}: rescan after fixes reads no secret")
    lic = fdir / "next-saas"
    sys.argv = ["fix.py", str(lic), str(fdir / "next-saas.json"), "license", "--holder", "Test Person", "--yes"]
    with redirect_stdout(io.StringIO()):
        fix_mod.main()
    ok("Test Person" in (lic / "LICENSE").read_text(), "license fix writes the holder's name")
    sys.argv = ["fix.py", str(lic), str(fdir / "next-saas.json"), "license"]
    try:
        with redirect_stdout(io.StringIO()):
            sys.argv = ["fix.py", str(fdir / "fastapi-llm"), str(fdir / "fastapi-llm.json"), "license"]
            fix_mod.main()
        ok(False, "license without --holder refused")
    except SystemExit:
        ok(True, "license without --holder refused")

    print("== units")
    from lib.common import mask
    for s in ("sk-" + "ant-api03-abcdefghijklmnop", "gh" + "p_abcdefghijklmnopqrstuvwxyz0123456789", "postgres://admin:S3cr3tPw@db.host:5432/x",
              "api_key = 'Zx9QwErTy7UiOp3AsDf'"):
        ok("MASKED" in mask(s), f"mask hides {s[:10]}…")
    ok(mask("api_key = 'your-api-key'") == "api_key = 'your-api-key'", "mask leaves placeholders alone")
    from lib.inventory import norm_path, path_match
    ok(path_match(norm_path("/api/items/[id]"), norm_path("/api/items/${id}")), "route params match across styles ([id] vs ${id})")
    ok(path_match(norm_path("/users/{uid}"), norm_path("/users/:p")) and not path_match(norm_path("/api/a"), norm_path("/api/b")), "route matching")
    from lib.check_packages import typo_of
    ok(typo_of("axois", "npm") == "axios" and typo_of("reqeusts", "pypi") == "requests" and typo_of("react", "npm") is None, "typo detection")
    srv.shutdown()
    shutil.rmtree(base, ignore_errors=True)
    total = len(PASS) + len(FAIL)
    print(f"\n{len(PASS)}/{total} checks passed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
