#!/usr/bin/env python3
"""Vibe Code Auditor: apply one safe, mechanical fix. Shows the diff; writes only with --yes.

Usage:
    python3 fix.py <project_dir> vca-audit/findings.json <fix> [--file path] [--holder "Name"] [--yes]

Fixes:
    env_example     write .env.example with every env var name the code reads (names only, empty values);
                    adds missing names if the file already exists. Never reads .env.
    gitignore_env   add .env / .env*.local (but not .env.example) to .gitignore
    unused_imports  remove unused Python imports (one file with --file, else every file listed in findings)
    license         add an MIT LICENSE (needs --holder)
Logic, security and AI-call changes are never applied by this script.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib.common import ENV_EXAMPLE  # noqa: E402

MIT = """MIT License

Copyright (c) {year} {holder}

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def plan_env_example(root, data, args):
    names = sorted(set(data["inventory"]["env_vars"]))
    if not names:
        return []
    existing = next((p for p in sorted(root.iterdir()) if ENV_EXAMPLE.search(p.name)), None) if root.exists() else None
    path = existing or root / ".env.example"
    old = path.read_text() if existing else ""
    have = set(re.findall(r"(?m)^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", old))
    add = [n for n in names if n not in have]
    if not add:
        return []
    block = ("" if not old or old.endswith("\n") else "\n") + ("\n# Added by Vibe Code Auditor: variables the code reads\n" if old else
                                                              "# Copy to .env and fill in. Never commit .env.\n") + "".join(f"{n}=\n" for n in add)
    return [(path, old, old + block)]


def plan_gitignore(root, data, args):
    path = root / ".gitignore"
    old = path.read_text() if path.exists() else ""
    lines = [l.strip() for l in old.splitlines()]
    want = [p for p in (".env", ".env.local", ".env.*.local", ".env.production") if p not in lines and ".env*" not in lines]
    if not want:
        return []
    neg = [] if "!.env.example" in lines else ["!.env.example"]
    block = ("" if not old or old.endswith("\n") else "\n") + "\n# secrets (added by Vibe Code Auditor)\n" + "\n".join(want + neg) + "\n"
    return [(path, old, old + block)]


def _remove_unused(src: str, names: set[str]) -> str:
    tree = ast.parse(src)
    lines = src.splitlines(keepends=True)
    edits = []
    for node in tree.body:
        if not isinstance(node, (ast.Import, ast.ImportFrom)) or (isinstance(node, ast.ImportFrom) and node.module == "__future__"):
            continue
        keep = [a for a in node.names if (a.asname or a.name) not in names]
        if len(keep) == len(node.names):
            continue
        start, end = node.lineno - 1, node.end_lineno
        indent = re.match(r"\s*", lines[start]).group(0)
        if not keep:
            new = ""
        elif isinstance(node, ast.Import):
            new = indent + "import " + ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in keep) + "\n"
        else:
            new = indent + f"from {'.' * node.level}{node.module or ''} import " + \
                ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in keep) + "\n"
        edits.append((start, end, new))
    for start, end, new in sorted(edits, reverse=True):
        lines[start:end] = [new] if new else []
    out = "".join(lines)
    ast.parse(out)  # never write something that doesn't parse
    return out


def plan_unused_imports(root, data, args):
    plans = []
    for f in data["findings"]:
        if f["rule"] != "QLT_UNUSED_IMPORT" or not f["file"].endswith(".py"):
            continue
        if args.file and f["file"] != args.file:
            continue
        path = root / f["file"]
        old = path.read_text()
        try:
            new = _remove_unused(old, set(f.get("names") or []))
        except SyntaxError:
            continue
        if new != old:
            plans.append((path, old, new))
    return plans


def plan_license(root, data, args):
    if not args.holder:
        sys.exit("license needs --holder \"Your Name\" (ask the user whose name goes on it).")
    path = root / "LICENSE"
    if path.exists():
        return []
    return [(path, "", MIT.format(year=date.today().year, holder=args.holder))]


PLANS = {"env_example": plan_env_example, "gitignore_env": plan_gitignore, "unused_imports": plan_unused_imports, "license": plan_license}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("findings")
    ap.add_argument("fix", choices=sorted(PLANS))
    ap.add_argument("--file")
    ap.add_argument("--holder")
    ap.add_argument("--yes", action="store_true", help="write the change (only after the user has seen the diff and said yes)")
    a = ap.parse_args()
    root = Path(a.project).resolve()
    data = json.loads(Path(a.findings).read_text())
    plans = PLANS[a.fix](root, data, a)
    if not plans:
        print("Nothing to change.")
        return
    for path, old, new in plans:
        rel = path.relative_to(root).as_posix()
        diff = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                    fromfile=f"a/{rel}" if old else "/dev/null", tofile=f"b/{rel}")
        sys.stdout.writelines(diff)
        if not new.endswith("\n") or not old.endswith("\n") and old:
            print()
    if not a.yes:
        print(f"\n(dry run: {len(plans)} file(s) would change; rerun with --yes after the user approves)")
        return
    for path, old, new in plans:
        path.write_text(new)
    print(f"\nApplied {a.fix} to {len(plans)} file(s).")


if __name__ == "__main__":
    main()
