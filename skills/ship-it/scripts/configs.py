#!/usr/bin/env python3
"""Ship It: write the deploy config files for the recommended setup. Shows a diff; writes only with --yes.

Usage:
    python3 configs.py <project_dir> <work>/detect.json <work>/plan.json [--only render.yaml] [--yes]

Writes only files that don't exist yet (never overwrites a config you have). Env var NAMES only, never values:
secrets are set in the host's dashboard.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

RENDER_REGION = {"india": "singapore", "asia": "singapore", "us": "oregon", "europe": "frankfurt"}
FLY_REGION = {"india": "bom", "asia": "sin", "us": "iad", "europe": "fra"}


def svc_of(detect, root):
    return next(s for s in detect["services"] if s["root"] == root)


def render_yaml(detect, plan, answers):
    lines = ["# Render Blueprint, written by Ship It. Secrets are not here: Render asks for each `sync: false` value.", "services:"]
    region = RENDER_REGION.get(answers.get("users", "india"), "singapore")
    for root, c in plan["chosen"].items():
        if c["pid"] != "render":
            continue
        s = svc_of(detect, root)
        name = re.sub(r"[^a-z0-9-]+", "-", (detect["project"] + ("-" + root if root != "." else "")).lower()).strip("-")
        cmds = s["commands"]
        if s["kind"] == "static":
            lines += [f"  - type: web", f"    name: {name}", "    runtime: static"]
            if root != ".":
                lines.append(f"    rootDir: {root}")
            lines += [f"    buildCommand: {cmds.get('install') or 'npm install'} && {cmds.get('build') or 'npm run build'}",
                      f"    staticPublishPath: {cmds.get('output_dir') or 'dist'}"]
            if any(b["rule"] == "SPA_REFRESH_404" and b["service"] == root for b in plan["blockers"]):
                lines += ["    routes:", "      - type: rewrite", "        source: /*", "        destination: /index.html"]
        else:
            runtime = "python" if s["language"] == "Python" else "node"
            plan_name = "free" if (c["plan"].get("usd") or 0) == 0 else "starter"
            lines += [f"  - type: web", f"    name: {name}", f"    runtime: {runtime}", f"    plan: {plan_name}", f"    region: {region}"]
            if root != ".":
                lines.append(f"    rootDir: {root}")
            build = cmds.get("install") or ("pip install -r requirements.txt" if runtime == "python" else "npm install")
            if runtime == "node" and cmds.get("build"):
                build += f" && {cmds['build']}"
            lines.append(f"    buildCommand: {build}")
            lines.append(f"    startCommand: {cmds.get('start') or ('npm start' if runtime == 'node' else 'python main.py')}")
            if s["needs"].get("health_route"):
                lines.append(f"    healthCheckPath: {s['needs']['health_route']}")
            env = list(s.get("env", {}).items())
            ver = (s.get("versions") or {}).get("python")
            if env or (runtime == "python" and ver):
                lines.append("    envVars:")
                if runtime == "python" and ver and re.match(r"^\d+\.\d+(\.\d+)?$", ver):
                    lines += ["      - key: PYTHON_VERSION", f"        value: \"{ver if ver.count('.') == 2 else ver + '.0'}\""]
                for n, v in env:
                    if v.get("build_time"):
                        continue
                    lines += [f"      - key: {n}", "        sync: false"]
    return "\n".join(lines) + "\n"


def vercel_json(detect, plan, root):
    return json.dumps({"rewrites": [{"source": "/(.*)", "destination": "/index.html"}]}, indent=2) + "\n"


def netlify_toml(detect, plan, root):
    s = svc_of(detect, root)
    c = s["commands"]
    out = ["[build]", f'  command = "{c.get("build") or "npm run build"}"', f'  publish = "{c.get("output_dir") or "dist"}"']
    if any(b["rule"] == "SPA_REFRESH_404" and b["service"] == root for b in plan["blockers"]):
        out += ["", "[[redirects]]", '  from = "/*"', '  to = "/index.html"', "  status = 200"]
    return "\n".join(out) + "\n"


def dockerfile(detect, plan, root):
    s = svc_of(detect, root)
    c = s["commands"]
    if s["language"] == "Python":
        ver = (s.get("versions") or {}).get("python") or "3.12"
        ver = re.sub(r"[^\d.]", "", ver.split(",")[0]) or "3.12"
        ver = ".".join(ver.split(".")[:2])
        start = (c.get("start") or "python main.py").replace("$PORT", "${PORT}")
        req = (c.get("install") or "pip install -r requirements.txt").replace("pip install", "pip install --no-cache-dir")
        return (f"# Written by Ship It\nFROM python:{ver}-slim\nWORKDIR /app\nENV PYTHONUNBUFFERED=1 PORT=8080\n"
                f"COPY . .\nRUN {req}\nEXPOSE 8080\nCMD [\"sh\", \"-c\", \"{start}\"]\n")
    node = re.sub(r"[^\d]", "", ((s.get("versions") or {}).get("node") or "20").split(".")[0]) or "20"
    build = f"RUN {c['build']}\n" if c.get("build") else ""
    return (f"# Written by Ship It\nFROM node:{node}-slim\nWORKDIR /app\nENV NODE_ENV=production PORT=8080\nCOPY package*.json ./\n"
            f"RUN {c.get('install') or 'npm install'}\nCOPY . .\n{build}EXPOSE 8080\nCMD [\"sh\", \"-c\", \"{c.get('start') or 'npm start'}\"]\n")


def dockerignore():
    return ".git\nnode_modules\n.venv\nvenv\n__pycache__\n.env\n.env.*\n!.env.example\ndist\nbuild\n.next\n"


def fly_toml(detect, plan, root, answers):
    name = re.sub(r"[^a-z0-9-]+", "-", (detect["project"] + ("-" + root if root != "." else "")).lower()).strip("-")
    region = FLY_REGION.get(answers.get("users", "india"), "bom")
    s = svc_of(detect, root)
    health = s["needs"].get("health_route")
    out = [f'app = "{name}"', f'primary_region = "{region}"', "", "[http_service]", "  internal_port = 8080", "  force_https = true",
           '  auto_stop_machines = "stop"', "  auto_start_machines = true", "  min_machines_running = 0"]
    if health:
        out += ["", "[[http_service.checks]]", '  interval = "30s"', '  timeout = "5s"', '  method = "GET"', f'  path = "{health}"']
    out += ["", "[[vm]]", '  memory = "512mb"', '  cpu_kind = "shared"', "  cpus = 1"]
    return "\n".join(out) + "\n"


def python_version(detect, root):
    return "3.12\n"


def build_plans(project: Path, detect, plan, answers, only=None):
    files = {}
    for rel in plan.get("config_files", []):
        name = Path(rel).name
        root = str(Path(rel).parent.as_posix()) if "/" in rel else "."
        if only and name != only and rel != only:
            continue
        if name == "render.yaml":
            files[rel] = render_yaml(detect, plan, answers)
        elif name == "vercel.json":
            files[rel] = vercel_json(detect, plan, root)
        elif name == "netlify.toml":
            files[rel] = netlify_toml(detect, plan, root)
        elif name == "Dockerfile":
            files[rel] = dockerfile(detect, plan, root)
            di = (root + "/" if root != "." else "") + ".dockerignore"
            if not (project / di).exists():
                files[di] = dockerignore()
        elif name == "fly.toml":
            files[rel] = fly_toml(detect, plan, root, answers)
        elif name == ".python-version":
            files[rel] = python_version(detect, root)
    return {rel: text for rel, text in files.items() if not (project / rel).exists()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("detect")
    ap.add_argument("plan")
    ap.add_argument("--answers")
    ap.add_argument("--only")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    project = Path(a.project).resolve()
    detect = json.loads(Path(a.detect).read_text())
    plan = json.loads(Path(a.plan).read_text())
    answers = json.loads(Path(a.answers).read_text()) if a.answers else {"users": "india"}
    files = build_plans(project, detect, plan, answers, a.only)
    if not files:
        print("Nothing to write (the files already exist, or the plan needs none).")
        return
    for rel, text in files.items():
        sys.stdout.writelines(difflib.unified_diff([], text.splitlines(keepends=True), fromfile="/dev/null", tofile=f"b/{rel}"))
        print()
    if not a.yes:
        print(f"(dry run: {len(files)} new file(s); rerun with --yes after the user approves)")
        return
    for rel, text in files.items():
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    print(f"Wrote {len(files)} file(s): {', '.join(files)}")


if __name__ == "__main__":
    main()
