#!/usr/bin/env python3
"""Vibe Code Auditor: scan a project and write every finding to a JSON file.

Read-only. Never opens .env or other secret files (only their names are noted), never prints a key,
never installs or runs the project's code. The only network use is looking package names up on
PyPI and npm (skip with --offline).

Usage:
    python3 scan.py <project_dir> --audience demo|real|sensitive [--out /tmp/vca-audit/findings.json] [--offline]

Prints a short summary; the full result goes to --out (default: a temp folder, never inside the project).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import check_ai, check_completeness, check_logic, check_packages, check_security  # noqa: E402
from lib import check_deps_docs_quality as check_rest  # noqa: E402
from lib import inventory as inv  # noqa: E402
from lib.common import AREAS, SEV, VERSION, Findings, Project, mask  # noqa: E402


def scan(root: Path, audience: str, offline=False, cache=None) -> dict:
    t0 = time.time()
    pr = Project(root)
    fs = Findings(audience)
    notes = []
    deps, private = inv.dependencies(pr)
    py_imp, npm_imp = inv.imports(pr)
    env, sdk_env = inv.env_vars_all(pr)
    env_example, real_in_example = inv.env_example_names(pr)
    routes = inv.routes(pr)
    calls = inv.client_calls(pr)
    links = inv.links(pr)
    pages = inv.page_routes(pr)
    stack = inv.stack(pr, deps)

    check_security.run(pr, fs, env, routes)
    pkg_results = check_packages.run(pr, fs, deps, py_imp, npm_imp, private, offline=offline, cache_path=cache, notes=notes)
    check_logic.run(pr, fs, routes, calls, notes)
    check_completeness.run(pr, fs, links, pages)
    llm = check_ai.run(pr, fs, routes)
    check_rest.run(pr, fs, deps, py_imp, npm_imp, pkg_results or {}, env, env_example, real_in_example, sdk_env)
    # the more specific finding wins: model output into eval/SQL/shell replaces the generic one on the same line
    ai_lines = {(f["file"], f["line"]) for f in fs.items if f["rule"] == "AI_OUTPUT_TO_SINK"}
    fs.items = [f for f in fs.items if not (f["rule"] in ("SEC_EVAL", "SEC_SHELL", "SEC_SQL_INJECTION", "SEC_XSS") and (f["file"], f["line"]) in ai_lines)]

    items = fs.finalize()
    code_files = [f for f in pr.files if f.is_py or f.is_js]
    if not code_files:
        notes.append("No Python or JavaScript/TypeScript files found. This auditor covers those two languages.")
    for e in pr.parse_errors:
        notes.append(e)
    return {
        "tool": f"vibe-code-auditor scan.py {VERSION}",
        "project": root.name,
        "audience": audience,
        "seconds": round(time.time() - t0, 1),
        "stack": stack,
        "inventory": {
            "files_scanned": len(pr.files),
            "code_files": len(code_files),
            "lines_of_code": sum(len(f.lines) for f in code_files),
            "secret_files_seen_not_opened": pr.secret_files,
            "dependencies": len(deps),
            "routes": [{"method": "/".join(r["methods"]), "path": r["path"], "file": r["file"], "line": r["line"]} for r in routes][:200],
            "llm_calls": [{"file": c["file"], "line": c["line"], "provider": c["provider"], "model": c["model"],
                           "function": c.get("function")} for c in getattr(llm, "calls", [])][:100],
            "env_vars": sorted(set(env) | set(sdk_env)),
            "git_repo": pr.git,
            "registry_checked": not offline,
        },
        "findings": items,
        "notes": [mask(n) for n in notes],
    }


def summary(data: dict) -> str:
    inv_ = data["inventory"]
    lines = [f"Scanned {inv_['code_files']} code files ({inv_['lines_of_code']} lines) in {data['seconds']}s · "
             f"stack: {', '.join(data['stack']['languages'] + data['stack']['frameworks']) or 'unknown'}",
             f"Routes: {len(inv_['routes'])} · LLM calls: {len(inv_['llm_calls'])} · dependencies: {inv_['dependencies']}"
             + (f" · secret files seen (not opened): {len(inv_['secret_files_seen_not_opened'])}" if inv_['secret_files_seen_not_opened'] else "")]
    by_area = {a: [0, 0, 0] for a in AREAS}
    for f in data["findings"]:
        by_area[f["area"]][["critical", "warn", "polish"].index(f["severity"])] += 1
    lines.append("Findings by area (🔴 🟡 🟢):")
    for a, (label, _) in AREAS.items():
        c, w, p = by_area[a]
        lines.append(f"  {label:<24} {c:>3} {w:>3} {p:>3}")
    check = [f for f in data["findings"] if f["confidence"] == "check"]
    lines.append(f"Total: {len(data['findings'])} · to confirm by reading the code: {len(check)}")
    for f in data["findings"][:40]:
        loc = f"{f['file']}:{f['line']}" if f["line"] else (f["file"] or "project")
        lines.append(f"  {f['id']:<4} {SEV[f['severity']]} {f['area']:<12} {loc:<40} {f['title'][:90]}{' (check)' if f['confidence'] == 'check' else ''}")
    if len(data["findings"]) > 40:
        lines.append(f"  … {len(data['findings']) - 40} more in the JSON")
    for n in data["notes"]:
        lines.append(f"Note: {n}")
    return mask("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--audience", choices=["demo", "real", "sensitive"], default="real",
                    help="demo/portfolio, real users, or payments/personal data (sets strictness)")
    ap.add_argument("--out", help="default: <system temp>/vca-audit-<project>/findings.json (outside the project)")
    ap.add_argument("--offline", action="store_true", help="don't look packages up on PyPI/npm")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    root = Path(a.project).resolve()
    if not root.is_dir():
        sys.exit(f"Not a folder: {root}")
    import tempfile
    out = Path(a.out) if a.out else Path(tempfile.gettempdir()) / f"vca-audit-{root.name}" / "findings.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = scan(root, a.audience, offline=a.offline, cache=str(out.parent / "registry-cache.json"))
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    if not a.quiet:
        print(summary(data))
        print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
