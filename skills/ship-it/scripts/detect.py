#!/usr/bin/env python3
"""Ship It: find every deployable part of a project, what each one needs, and what would break on a host.

Read-only. Never opens .env or other secret files (names only), never runs or installs anything, no network.

Usage:
    python3 detect.py <project_dir> [--out <dir>/detect.json]
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import inventory as inv  # noqa: E402
from lib.common import Project, line_of, mask  # noqa: E402

VERSION = "1.0.0"
SEV = {"critical": "🔴", "warn": "🟡", "polish": "🟢"}

# ----------------------------------------------------------------------------- services


def _under(rel: str, root: str) -> bool:
    return root == "." or rel == root or rel.startswith(root + "/")


def config_text(pr, root, pattern):
    """Text of config files matching the pattern under root, whether stored as config or as code (next.config.mjs…)."""
    out = [t for r, t in pr.configs.items() if _under(r, root) and re.search(pattern, r)]
    out += [f.text for f in pr.files if _under(f.rel, root) and re.search(pattern, f.rel)]
    return "\n".join(out)


def _files_in(pr, root):
    """Files that belong to this service root and not to a deeper service root."""
    return [f for f in pr.files if _under(f.rel, root)]


def _py_deps(pr, root):
    deps = []
    for rel, text in pr.configs.items():
        name = Path(rel).name.lower()
        if str(Path(rel).parent.as_posix()) != root and not (root == "." and "/" not in rel):
            continue
        if re.match(r"requirements[-_.\w]*\.txt$", name):
            inv.parse_requirements(rel, text, deps, [])
        elif name == "pyproject.toml":
            inv.parse_pyproject(rel, text, deps)
    return {inv.norm_dist(d["name"]) for d in deps} | {inv.norm_dist(x) for d in deps for x in d.get("extras", [])}, deps


def find_roots(pr):
    roots = set()
    for rel, pj in pr.package_jsons.items():
        base = str(Path(rel).parent.as_posix())
        if pj.get("workspaces") and base == ".":
            continue  # monorepo root: the workspaces are the services
        roots.add(base)
    for rel in pr.configs:
        name = Path(rel).name.lower()
        if re.match(r"requirements([-_.]?(prod|production|main|base))?\.txt$", name) or name in ("pyproject.toml", "pipfile", "manage.py", "environment.yml"):
            base = str(Path(rel).parent.as_posix())
            roots.add(base)
    for f in pr.py():
        if f.rel.endswith("manage.py"):
            roots.add(str(Path(f.rel).parent.as_posix()))
    # Python apps with no manifest at all: the folder of the entry file
    if not any(_under(f.rel, r) for f in pr.py() for r in roots):
        for f in pr.py():
            if re.search(r"\b(FastAPI|Flask)\(|^import streamlit|^from streamlit|import gradio", f.text, re.M) and not f.skip:
                roots.add(str(Path(f.rel).parent.as_posix()))
    if not roots and any(p.endswith("index.html") for p in pr.all_paths):
        roots.add(".")
    # a root that only holds tooling (eslint etc.) inside a parent with real code is dropped later by classify
    return sorted(roots, key=lambda r: (r.count("/"), r))


JS_KINDS = [  # (dependency, kind, framework)
    ("next", "ssr", "Next.js"), ("nuxt", "ssr", "Nuxt"), ("@sveltejs/kit", "ssr", "SvelteKit"), ("@remix-run/node", "ssr", "Remix"),
    ("astro", "static", "Astro"), ("@nestjs/core", "node-api", "NestJS"), ("express", "node-api", "Express"),
    ("fastify", "node-api", "Fastify"), ("koa", "node-api", "Koa"), ("hono", "node-api", "Hono"),
    ("discord.js", "worker", "discord.js bot"), ("telegraf", "worker", "Telegram bot"), ("node-telegram-bot-api", "worker", "Telegram bot"),
    ("expo", "mobile", "Expo"), ("react-native", "mobile", "React Native"), ("electron", "desktop", "Electron"),
    ("vite", "static", "Vite"), ("react-scripts", "static", "Create React App"), ("@vue/cli-service", "static", "Vue CLI"),
    ("@angular/core", "static", "Angular"), ("gatsby", "static", "Gatsby"), ("parcel", "static", "Parcel"),
]
PY_KINDS = [
    ("django", "python-web", "Django"), ("fastapi", "python-api", "FastAPI"), ("flask", "python-web", "Flask"),
    ("streamlit", "python-ui", "Streamlit"), ("gradio", "python-ui", "Gradio"), ("chainlit", "python-ui", "Chainlit"),
    ("discord-py", "worker", "Discord bot"), ("python-telegram-bot", "worker", "Telegram bot"), ("aiogram", "worker", "Telegram bot"),
    ("celery", "worker", "Celery"),
]


def classify(pr, root):
    files = _files_in(pr, root)
    pj = pr.package_jsons.get(f"{root}/package.json" if root != "." else "package.json")
    svc = {"root": root, "kind": None, "framework": None, "language": None, "files": len(files)}
    if pj is not None:
        alld = {**(pj.get("dependencies") or {}), **(pj.get("devDependencies") or {})}
        for dep, kind, fw in JS_KINDS:
            if dep in alld:
                svc.update(kind=kind, framework=fw, language="JavaScript/TypeScript")
                break
        if svc["kind"] is None and any(f.is_js and re.search(r"\b(createServer|listen)\s*\(", f.text) for f in files):
            svc.update(kind="node-api", framework="Node", language="JavaScript/TypeScript")
        if svc["kind"] is None and any(p.endswith("index.html") and _under(p, root) for p in pr.all_paths):
            svc.update(kind="static", framework="Static site", language="JavaScript/TypeScript")
        if svc["framework"] == "Next.js":
            cfg = config_text(pr, root, r"next\.config")
            if re.search(r"output\s*:\s*['\"]export['\"]", cfg):
                svc["kind"] = "static"
                svc["static_export"] = True
        if svc["framework"] == "Astro":
            cfg = config_text(pr, root, r"astro\.config")
            if re.search(r"output\s*:\s*['\"](server|hybrid)['\"]|adapter\s*:", cfg):
                svc["kind"] = "ssr"
    py_names, py_dep_rows = _py_deps(pr, root)
    py_files = [f for f in files if f.is_py and not f.skip]
    if svc["kind"] is None and (py_names or py_files):
        imported = set()
        for f in py_files:
            for mod, _ in inv.py_imports(f):
                imported.add(inv.norm_dist(inv.py_import_dist(mod)))
        names = py_names | imported
        for dep, kind, fw in PY_KINDS:
            if dep in names:
                svc.update(kind=kind, framework=fw, language="Python")
                break
        if svc["kind"] is None and any(f.rel.endswith("manage.py") for f in py_files):
            svc.update(kind="python-web", framework="Django", language="Python")
        if svc["kind"] is None and py_files:
            svc.update(kind="script", framework="Python script", language="Python")
    return svc

# ----------------------------------------------------------------------------- entry points, commands, versions


def python_entry(pr, svc):
    root = svc["root"]
    files = [f for f in _files_in(pr, root) if f.is_py and not f.skip]
    fw = svc["framework"]

    def modpath(f):
        rel = f.rel if root == "." else f.rel[len(root) + 1:]
        return rel[:-3].replace("/", ".")
    if fw == "FastAPI":
        for f in sorted(files, key=lambda f: (0 if re.search(r"(^|/)(main|app|server|api)\.py$", f.rel) else 1, f.rel.count("/"))):
            m = re.search(r"^(\w+)\s*=\s*FastAPI\(", f.text, re.M)
            if m:
                return {"file": f.rel, "module": f"{modpath(f)}:{m.group(1)}"}
    if fw == "Flask":
        for f in sorted(files, key=lambda f: (0 if re.search(r"(^|/)(app|main|wsgi|server|run)\.py$", f.rel) else 1, f.rel.count("/"))):
            m = re.search(r"^(\w+)\s*=\s*Flask\(", f.text, re.M) or re.search(r"^(\w+)\s*=\s*create_app\(", f.text, re.M)
            if m:
                return {"file": f.rel, "module": f"{modpath(f)}:{m.group(1)}"}
            if re.search(r"def create_app\(", f.text):
                return {"file": f.rel, "module": f"{modpath(f)}:create_app()"}
    if fw == "Django":
        for f in files:
            if f.rel.endswith("wsgi.py") and "get_wsgi_application" in f.text:
                return {"file": f.rel, "module": modpath(f).rsplit(".", 1)[0] + ".wsgi"}
    if fw in ("Streamlit", "Gradio", "Chainlit"):
        lib = fw.lower()
        cands = [f for f in files if re.search(rf"^\s*(import {lib}|from {lib})", f.text, re.M)]
        cands.sort(key=lambda f: (0 if re.search(r"(^|/)(app|main|streamlit_app|Home|home|ui)\.py$", f.rel) else 1,
                                  0 if "set_page_config" in f.text or "launch(" in f.text else 1, f.rel.count("/")))
        if cands:
            return {"file": cands[0].rel, "module": None}
    mains = [f for f in files if re.search(r"if\s+__name__\s*==\s*['\"]__main__['\"]", f.text)]
    if mains:
        mains.sort(key=lambda f: (0 if re.search(r"(^|/)(main|app|run|bot|worker)\w*\.py$", f.rel) else 1, f.rel.count("/")))
        return {"file": mains[0].rel, "module": None}
    return None


def versions(pr, svc):
    root = svc["root"]
    out = {}

    def cfg(name):
        for cand in ([f"{root}/{name}", name] if root != "." else [name]):
            if cand in pr.configs:
                return pr.configs[cand]
        return None
    for name in (".python-version", "runtime.txt"):
        t = cfg(name)
        if t:
            m = re.search(r"(\d+\.\d+(\.\d+)?)", t)
            if m:
                out["python"] = m.group(1)
    t = cfg("pyproject.toml")
    if t and "python" not in out:
        m = re.search(r"""requires-python\s*=\s*["']([^"']+)""", t)
        if m:
            out["python"] = m.group(1)
    pj = pr.package_jsons.get(f"{root}/package.json" if root != "." else "package.json")
    if pj and isinstance(pj.get("engines"), dict) and pj["engines"].get("node"):
        out["node"] = pj["engines"]["node"]
    t = cfg(".nvmrc") or cfg(".node-version")
    if t:
        out["node"] = t.strip()
    t = cfg("Dockerfile") or cfg("dockerfile")
    if t:
        m = re.search(r"FROM\s+(python|node):(\d+(\.\d+)?)", t, re.I)
        if m:
            out.setdefault(m.group(1).lower(), m.group(2))
    want = "python" if svc.get("language") == "Python" else "node" if svc.get("language") else None
    return {k: v for k, v in out.items() if k == want}


def commands(pr, svc, entry):
    root = svc["root"]
    pj = pr.package_jsons.get(f"{root}/package.json" if root != "." else "package.json") or {}
    scripts = pj.get("scripts") or {}
    out = {"build": None, "start": None, "output_dir": None, "install": None, "source": {}}
    fw = svc["framework"]
    if pj:
        lock = next((lf for lf in ("pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock", "package-lock.json")
                     if pr.exists((root + "/" if root != "." else "") + lf)), None)
        pm = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lockb": "bun", "bun.lock": "bun"}.get(lock, "npm")
        out["install"] = {"npm": "npm ci" if lock else "npm install", "pnpm": "pnpm install --frozen-lockfile",
                          "yarn": "yarn install --frozen-lockfile", "bun": "bun install"}[pm]
        run = "npm run" if pm == "npm" else pm
        if "build" in scripts:
            out["build"] = f"{run} build"
        if "start" in scripts:
            out["start"] = "npm start" if pm == "npm" else f"{pm} start"
        out["source"] = {"build": "package.json" if "build" in scripts else None, "start": "package.json" if "start" in scripts else None}
        out["scripts"] = scripts
        if svc["kind"] == "static":
            out["output_dir"] = {"Vite": "dist", "Create React App": "build", "Vue CLI": "dist", "Angular": f"dist/{pj.get('name', '')}".rstrip("/"),
                                 "Astro": "dist", "Gatsby": "public", "Next.js": "out", "Parcel": "dist"}.get(fw, "dist")
            cfg = config_text(pr, root, r"vite\.config")
            m = re.search(r"outDir\s*:\s*['\"]([^'\"]+)", cfg)
            if m:
                out["output_dir"] = m.group(1)
    if svc["language"] == "Python":
        req = next((f"{root}/{n}" if root != "." else n for n in ("requirements.txt", "requirements-prod.txt", "requirements/prod.txt")
                    if pr.exists(f"{root}/{n}" if root != "." else n)), None)
        has_pyproject = pr.exists(f"{root}/pyproject.toml" if root != "." else "pyproject.toml")
        out["install"] = ("pip install -r " + Path(req).name) if req else ("pip install ." if has_pyproject else None)
        mod = entry["module"] if entry else None
        file_rel = (entry["file"] if root == "." else entry["file"][len(root) + 1:]) if entry else None
        if fw == "FastAPI" and mod:
            out["start"] = f"uvicorn {mod} --host 0.0.0.0 --port $PORT"
        elif fw == "Flask" and mod:
            out["start"] = f"gunicorn '{mod}' --bind 0.0.0.0:$PORT"
        elif fw == "Django" and mod:
            out["start"] = f"gunicorn {mod} --bind 0.0.0.0:$PORT"
        elif fw == "Streamlit" and file_rel:
            out["start"] = f"streamlit run {file_rel} --server.port $PORT --server.address 0.0.0.0"
        elif fw in ("Gradio", "Chainlit") and file_rel:
            out["start"] = f"python {file_rel}" if fw == "Gradio" else f"chainlit run {file_rel} --host 0.0.0.0 --port $PORT"
        elif file_rel:
            out["start"] = f"python {file_rel}"
        out["source"]["start"] = "proposed"
    # an existing Procfile / start command wins
    for rel, text in pr.configs.items():
        if Path(rel).name.lower() == "procfile" and _under(rel, root):
            m = re.search(r"(?m)^web:\s*(.+)$", text)
            if m:
                out["start"] = m.group(1).strip()
                out["source"]["start"] = rel
    return out

# ----------------------------------------------------------------------------- needs


DB_PATTERNS = [
    ("sqlite", r"sqlite3\.connect\(|sqlite(\+\w+)?:///|better-sqlite3|['\"]sqlite3['\"]|provider\s*=\s*\"sqlite\"|new\s+Database\(\s*['\"][^'\"]+\.db|"
               r"\bdialect\s*:\s*['\"]sqlite|TortoiseORM.*sqlite|django\.db\.backends\.sqlite3"),
    ("postgres", r"psycopg|asyncpg|\bpg\b['\"]|from\s+['\"]pg['\"]|postgres(ql)?(\+\w+)?://|provider\s*=\s*\"postgresql\"|"
                 r"django\.db\.backends\.postgresql|@neondatabase|@vercel/postgres|drizzle-orm/(neon|postgres|node-postgres)"),
    ("mysql", r"pymysql|mysqlclient|mysql2|mysql(\+\w+)?://|provider\s*=\s*\"mysql\"|django\.db\.backends\.mysql"),
    ("mongodb", r"pymongo|\bmotor\b|mongoose|mongodb(\+srv)?://|from\s+['\"]mongodb['\"]"),
    ("redis", r"\bredis\b|ioredis|@upstash/redis|rediss?://"),
    ("supabase", r"supabase"),
    ("firebase", r"firebase-admin|firebase/firestore|firebase_admin|getFirestore"),
]
LOCAL_WRITE = re.compile(
    r"(UploadFile[\s\S]{0,400}?(open\([^)]*['\"]wb|shutil\.copyfileobj|\.write\()|request\.files\[[^\]]+\]\.save\(|\.save\(\s*os\.path\.join\(|"
    r"multer\(\s*\{\s*dest|multer\.diskStorage|fs\.(writeFile|createWriteStream)\(\s*(path\.join\(|`|['\"])\s*[^)]*(upload|public|static|tmp|data|files|images)|"
    r"os\.makedirs\(\s*['\"]?(uploads?|media|data|files|images|storage)|UPLOAD_(DIR|FOLDER)\s*=|MEDIA_ROOT\s*=)")
LOCAL_INDEX = re.compile(r"persist_directory\s*=|\.save_local\(|PersistentClient\(|faiss\.write_index|chromadb\.Client\(\s*Settings\([^)]*persist|"
                         r"LocalFileStore\(|SimpleDirectoryReader[\s\S]{0,200}persist|storage_context\.persist\(|joblib\.dump\(|pickle\.dump\(")
WEBSOCKET = re.compile(r"socket\.io|from\s+['\"]ws['\"]|require\(['\"]ws['\"]\)|new\s+WebSocketServer|@app\.websocket|\bWebSocket\b\s*\)|"
                       r"flask_socketio|SocketIO\(|channels\.layers|websockets\.serve|@WebSocketGateway")
SCHEDULER = re.compile(r"apscheduler|BackgroundScheduler|AsyncIOScheduler|\bschedule\.every\(|node-cron|cron\.schedule\(|"
                       r"setInterval\([^,]+,\s*(\d{5,}|\d+\s*\*\s*60\s*\*\s*1000|[A-Z_]*(HOUR|DAY|MINUTE)[A-Z_]*)|"
                       r"while\s+True:[\s\S]{0,300}?time\.sleep\(\s*(\d{3,}|\d+\s*\*\s*60)|@repeat_every|crontab\(")
QUEUE = re.compile(r"\bcelery\b|\brq\b|from\s+rq\s|dramatiq|huey|bullmq|\bbull\b['\"]|agenda")
LLM = re.compile(r"chat\.completions\.create|messages\.create|responses\.create|generateText|streamText|\.invoke\(|\.ainvoke\(|"
                 r"generate_content|ChatOpenAI|ChatAnthropic|ChatGroq|ChatGoogle|ChatMistral|\bollama\b|litellm|create_react_agent|"
                 r"StateGraph|AgentExecutor|crewai|\.kickoff\(")
HEAVY = {"torch": "PyTorch", "tensorflow": "TensorFlow", "transformers": "Transformers", "sentence-transformers": "Sentence Transformers",
         "opencv-python": "OpenCV", "opencv-python-headless": "OpenCV", "spacy": "spaCy", "chromadb": "Chroma", "onnxruntime": "ONNX Runtime",
         "easyocr": "EasyOCR", "ultralytics": "Ultralytics YOLO", "whisper": "Whisper", "openai-whisper": "Whisper", "mediapipe": "MediaPipe",
         "langchain-huggingface": "HF models", "scikit-learn": None, "pandas": None, "xgboost": None, "lightgbm": None}
LOCALHOST = re.compile(r"""(['"`])(https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?[^'"`]*)\1""")


def needs(pr, svc, py_names):
    files = [f for f in _files_in(pr, svc["root"]) if not f.skip and (f.is_py or f.is_js)]
    server_files = [f for f in files if not f._client]
    text = "\n".join(f.nocomment for f in server_files)
    out = {"databases": [], "local_files": [], "local_index": [], "websockets": [], "scheduler": [], "queue": [],
           "llm_routes": False, "heavy_deps": [], "health_route": None}
    for name, pat in DB_PATTERNS:
        hits = [f for f in server_files if re.search(pat, f.nocomment)] + \
               [type("C", (), {"rel": r})() for r, t in pr.configs.items() if _under(r, svc["root"]) and r.endswith(".prisma") and re.search(pat, t)]
        if hits:
            out["databases"].append({"kind": name, "files": sorted({h.rel for h in hits})[:4]})
    dep_db = {"postgres": {"psycopg", "psycopg2", "psycopg2-binary", "asyncpg", "pg", "postgres", "@neondatabase/serverless", "@vercel/postgres", "pg8000"},
              "mysql": {"pymysql", "mysqlclient", "mysql2", "mysql-connector-python", "aiomysql"},
              "mongodb": {"pymongo", "motor", "mongoose", "mongodb", "beanie"},
              "redis": {"redis", "ioredis", "@upstash/redis"}}
    pj = pr.package_jsons.get(f"{svc['root']}/package.json" if svc["root"] != "." else "package.json") or {}
    declared = set(py_names) | set((pj.get("dependencies") or {}))
    have = {d["kind"] for d in out["databases"]}
    for kind, pkgs in dep_db.items():
        hit = sorted(declared & pkgs)
        if hit and kind not in have:
            out["databases"].append({"kind": kind, "files": [f"dependency: {hit[0]}"]})
    sqlite = next((d for d in out["databases"] if d["kind"] == "sqlite"), None)
    if sqlite:
        # sqlite only as a local fallback when DATABASE_URL is set?
        fb = any(re.search(r"(DATABASE_URL|DB_URL|POSTGRES_URL)[\s\S]{0,300}sqlite|sqlite[\s\S]{0,300}(DATABASE_URL|DB_URL)|"
                           r"if\s+(not\s+)?DATABASE_URL|getenv\(\s*['\"]DATABASE_URL['\"]\s*,\s*['\"]sqlite", f.nocomment)
                 for f in server_files if f.rel in sqlite["files"])
        sqlite["fallback"] = fb
    for f in server_files:
        if LOCAL_WRITE.search(f.nocomment):
            out["local_files"].append(f"{f.rel}:{line_of(f.text, LOCAL_WRITE.search(f.nocomment).start())}")
        if LOCAL_INDEX.search(f.nocomment):
            out["local_index"].append(f"{f.rel}:{line_of(f.text, LOCAL_INDEX.search(f.nocomment).start())}")
        if WEBSOCKET.search(f.nocomment):
            out["websockets"].append(f.rel)
        if SCHEDULER.search(f.nocomment):
            out["scheduler"].append(f"{f.rel}:{line_of(f.text, SCHEDULER.search(f.nocomment).start())}")
        if QUEUE.search(f.nocomment):
            out["queue"].append(f.rel)
    for rel, t in pr.configs.items():
        if _under(rel, svc["root"]) and Path(rel).name == "package.json" and re.search(r'"(ws|socket\.io)"', t):
            out["websockets"].append(rel)
    out["websockets"] = sorted(set(out["websockets"]))
    out["llm_routes"] = bool(LLM.search(text))
    names = set(py_names)
    pj = pr.package_jsons.get(f"{svc['root']}/package.json" if svc["root"] != "." else "package.json") or {}
    names |= set((pj.get("dependencies") or {}))
    for dep, label in HEAVY.items():
        if dep in names and label:
            out["heavy_deps"].append(label)
    out["heavy_deps"] = sorted(set(out["heavy_deps"]))
    m = re.search(r"""['"`](/(api/)?(health|healthz|status|ping|ready|live))['"`]""", text)
    out["health_route"] = m.group(1) if m else None
    return out

# ----------------------------------------------------------------------------- deploy blockers (host-independent)


def blockers(pr, svc, cmds, entry, nd, env_by_service, services):
    out = []

    def add(rule, sev, file, line, title, why, fix, **kw):
        out.append({"rule": rule, "severity": sev, "service": svc["root"], "file": file, "line": line,
                    "title": title, "why": why, "fix": fix, **kw})
    root, fw, kind = svc["root"], svc["framework"], svc["kind"]
    files = [f for f in _files_in(pr, root) if not f.skip]
    pfx = "" if root == "." else root + "/"
    if kind in ("mobile", "desktop"):
        return out
    # --- install / build / start
    if svc["language"] == "Python" and not cmds.get("install"):
        add("NO_REQUIREMENTS", "critical", None, None, "No requirements.txt or pyproject.toml",
            "The host installs your packages from this file. Without it the build has nothing to install and the app crashes on the first import.",
            "Create requirements.txt with every package and its version (pip freeze > requirements.txt in your virtual environment).")
    pj = pr.package_jsons.get(f"{pfx}package.json")
    if pj is not None:
        scripts = pj.get("scripts") or {}
        if kind in ("static", "ssr") and "build" not in scripts:
            add("NO_BUILD_SCRIPT", "critical", f"{pfx}package.json", None, "No \"build\" script in package.json",
                "The host runs your build script to produce the site. Without it, there's nothing to publish.",
                "Add the framework's build command, e.g. \"build\": \"vite build\".")
        if kind in ("node-api", "worker") and "start" not in scripts and not cmds.get("start"):
            main = pj.get("main") or next((f.rel[len(pfx):] for f in files if f.is_js and re.search(r"\.listen\(", f.text)), None)
            add("NO_START_SCRIPT", "critical", f"{pfx}package.json", None, "No \"start\" script in package.json",
                "Hosts start a Node app with `npm start`. Without the script the deploy builds and then fails to start.",
                f"Add \"start\": \"node {main or 'server.js'}\".")
        start = scripts.get("start", "")
        if re.search(r"\b(nodemon|next dev|vite(?!\s+preview)\b|node --watch|ts-node-dev|tsx watch)", start):
            add("DEV_START", "warn", f"{pfx}package.json", None, f"\"start\" runs a development server: `{start}`",
                "Dev servers reload on file changes, use more memory and aren't built for real traffic.",
                "Use the production command (e.g. \"node dist/server.js\" or \"next start\") for start; keep the dev one under \"dev\".")
    start = cmds.get("start") or ""
    real_start = "" if (cmds.get("source") or {}).get("start") == "proposed" else start
    py_names_root, _ = _py_deps(pr, root)
    if re.search(r"--reload\b|flask\s+run|manage\.py\s+runserver|streamlit\s+run[^\n]*--server\.runOnSave", start):
        add("DEV_START", "warn", cmds["source"].get("start"), None, f"The start command is a development server: `{start}`",
            "It reloads on changes and isn't meant for real traffic.", "Use gunicorn/uvicorn without --reload.")
    # --- port and host binding
    for f in files:
        t = f.nocomment
        if f.is_py:
            for m in re.finditer(r"\b(app|application|server)\.run\(([^)]*)\)", t):
                args = m.group(2)
                served_by_wsgi = re.search(r"\b(gunicorn|uvicorn|waitress|hypercorn|daphne)\b", real_start) or \
                    ({"gunicorn", "waitress", "hypercorn"} & py_names_root and svc["framework"] in ("Flask", "Django"))
                if served_by_wsgi or not re.search(r"__main__", t[:m.start()]):
                    continue
                if "host" not in args or re.search(r"host\s*=\s*['\"](127\.0\.0\.1|localhost)", args):
                    add("BIND_LOCALHOST", "critical", f.rel, line_of(f.text, m.start()), "The server only listens on localhost",
                        "`app.run()` listens on 127.0.0.1 by default, so the host's router can't reach it and every request fails.",
                        "Start it with gunicorn (gunicorn app:app --bind 0.0.0.0:$PORT), or pass host=\"0.0.0.0\", port=int(os.environ.get(\"PORT\", 5000)).")
                elif "port" not in args or re.search(r"port\s*=\s*\d+", args):
                    add("PORT_HARDCODED", "critical", f.rel, line_of(f.text, m.start()), "The port is fixed in code",
                        "Hosts tell your app which port to use through the PORT variable; a fixed port means the host can't reach it.",
                        "Use port=int(os.environ.get(\"PORT\", 5000)).")
            for m in re.finditer(r"uvicorn\.run\(([^)]*)\)", t):
                args = m.group(1)
                if not re.search(r"__main__", t[:m.start()]) or (re.search(r"\buvicorn\b", start) and "python" not in start and "uvicorn" in py_names_root):
                    continue
                if "host" not in args or re.search(r"host\s*=\s*['\"](127\.0\.0\.1|localhost)", args):
                    add("BIND_LOCALHOST", "critical", f.rel, line_of(f.text, m.start()), "The server only listens on localhost",
                        "uvicorn.run() defaults to 127.0.0.1, which the host can't reach.",
                        "Start with `uvicorn module:app --host 0.0.0.0 --port $PORT` instead of python file.py.")
        elif f.is_js and not f._client:
            for m in re.finditer(r"\.listen\(\s*(\d{2,5})\s*[,)]", t):
                if re.search(r"process\.env\.PORT", t):
                    continue
                add("PORT_HARDCODED", "critical", f.rel, line_of(f.text, m.start()), f"The server listens on a fixed port ({m.group(1)})",
                    "Hosts assign the port through the PORT variable; with a fixed port the host can't reach the app and marks the deploy failed.",
                    f"Use `const PORT = process.env.PORT || {m.group(1)}` and `app.listen(PORT)`.")
    # --- localhost URLs in browser code
    for f in files:
        if not f.is_js or not f._client:
            continue
        for m in LOCALHOST.finditer(f.nocomment):
            ctx = f.nocomment[max(0, m.start() - 250):m.end() + 120]
            if re.search(r"location\.hostname|process\.env|import\.meta\.env|NODE_ENV|\bDEV\b|isDev|__DEV__|\?\?|\|\|", ctx):
                continue
            add("LOCALHOST_URL", "critical", f.rel, line_of(f.text, m.start()), f"Browser code calls `{m.group(2)}`",
                "In production that points at the visitor's own computer, so every API call fails.",
                "Read the API URL from an env var set at build time (e.g. import.meta.env.VITE_API_URL) with the local URL as the dev fallback.",
                key=f.rel)
            break
    # --- CORS that only allows localhost while the front end lives elsewhere
    api_kinds = ("python-api", "python-web", "node-api")
    has_separate_frontend = any(s["kind"] in ("static", "ssr") and s["root"] != root for s in services)
    if kind in api_kinds and has_separate_frontend:
        for f in files:
            m = re.search(r"allow_origins\s*=\s*\[([^\]]*)\]|CORS\(\s*app\s*,[^)]*origins\s*=\s*(\[[^\]]*\]|['\"][^'\"]*['\"])|cors\(\s*\{[^}]*origin\s*:\s*(\[[^\]]*\]|['\"][^'\"]*['\"])", f.nocomment)
            if not m:
                continue
            origins = next(g for g in m.groups() if g is not None)
            if "*" in origins or re.search(r"os\.|getenv|environ|process\.env|settings\.|\w+_ORIGINS?\b", origins):
                continue
            if re.search(r"localhost|127\.0\.0\.1", origins) and not re.search(r"https://(?!localhost)", origins):
                add("CORS_LOCAL_ONLY", "critical", f.rel, line_of(f.text, m.start()), "CORS only allows localhost",
                    "Once the front end is on its real domain, the browser blocks every API call with a CORS error.",
                    "Read allowed origins from an env var (e.g. ALLOWED_ORIGINS=https://yourapp.com) and add the production URL.")
    # --- SPA refresh 404
    if kind == "static" and any(f.is_js and re.search(r"BrowserRouter|createBrowserRouter|createWebHistory|mode\s*:\s*['\"]history['\"]", f.nocomment) for f in files):
        has_rewrite = any(_under(r, root) or "/" not in r for r in pr.configs if re.search(r"(vercel\.json|netlify\.toml|_redirects|render\.yaml|firebase\.json|static\.json|nginx)", r)) \
            or any(p.endswith("_redirects") or p.endswith("404.html") for p in pr.all_paths if _under(p, root))
        if not has_rewrite:
            add("SPA_REFRESH_404", "warn", None, None, "Refreshing any page except the home page will show 404",
                "The app uses client-side routing; static hosts look for a real file at /dashboard and don't find one.",
                "Add a rewrite of every path to /index.html (vercel.json \"rewrites\", Netlify _redirects, or the host's setting). I can write it.",
                fixable="spa_rewrite")
    # --- Next.js static export with server features
    if svc.get("static_export"):
        server_bits = [f.rel for f in files if re.search(r"(^|/)app/.*route\.(t|j)sx?$|(^|/)pages/api/", f.rel)]
        if server_bits:
            add("NEXT_EXPORT_API", "critical", server_bits[0], None, "Static export can't include API routes",
                "`output: 'export'` produces plain files; API routes and server actions don't exist on a static host.",
                "Remove output: 'export' and deploy as a server app (Vercel), or move the API elsewhere.")
    # --- Django production settings
    if fw == "Django":
        settings = [f for f in files if f.rel.endswith("settings.py") or "/settings/" in f.rel]
        st = "\n".join(f.nocomment for f in settings)
        if settings and re.search(r"ALLOWED_HOSTS\s*=\s*\[\s*\]", st):
            add("DJANGO_ALLOWED_HOSTS", "critical", settings[0].rel, None, "ALLOWED_HOSTS is empty",
                "With DEBUG off, Django rejects every request whose host isn't listed (400 Bad Request).",
                "Read it from an env var: ALLOWED_HOSTS = os.environ.get(\"ALLOWED_HOSTS\", \"\").split(\",\").")
        if settings and "STATIC_ROOT" not in st and "whitenoise" not in st.lower():
            add("DJANGO_STATIC", "warn", settings[0].rel, None, "Static files aren't set up for production",
                "Without STATIC_ROOT (and WhiteNoise or a CDN) CSS, JS and the admin's styles return 404 once DEBUG is off.",
                "Add STATIC_ROOT, run collectstatic in the build, and add WhiteNoise middleware.")
    # --- Flask/Django without a production server
    if fw in ("Flask", "Django"):
        py_names, _ = _py_deps(pr, root)
        if not ({"gunicorn", "waitress", "uvicorn", "hypercorn"} & py_names) and not re.search(r"gunicorn|waitress", real_start):
            add("NO_PROD_SERVER", "warn", None, None, f"No production server for {fw} (gunicorn)",
                f"{fw}'s built-in server is for development: one request at a time and not hardened.",
                "Add gunicorn to requirements.txt and start with it.", fixable=None)
    # --- versions
    vers = versions(pr, svc)
    lang = "python" if svc["language"] == "Python" else "node" if svc["language"] else None
    if lang and lang not in vers and kind not in ("static",):
        add("NO_RUNTIME_VERSION", "polish", None, None, f"No {'Python' if lang == 'python' else 'Node'} version is pinned",
            "Hosts pick their own default, which can differ from yours and change over time.",
            "Pin it (" + (".python-version with e.g. 3.12" if lang == "python" else 'engines.node in package.json, e.g. ">=20"') + ").",
            fixable="runtime_version")
    # --- env vars that crash on boot when missing
    required = [n for n, (req, uses) in env_by_service.get(root, {}).items() if req]
    if required:
        add("ENV_REQUIRED", "warn", None, None, f"{len(required)} environment variable(s) must be set or the app won't start",
            f"The code reads {', '.join(required[:8])}{' …' if len(required) > 8 else ''} without a default, so a missing one crashes at startup.",
            "Set every one in the host's environment settings before the first deploy (listed in the guide).")
    return out


def env_by_service(pr, services):
    """{root: {NAME: (required, [file:line])}}; required = read without a default."""
    out = {}
    roots = sorted((s["root"] for s in services), key=lambda r: -r.count("/") if r != "." else 99)
    for f in pr.files:
        if f.skip or not (f.is_py or f.is_js):
            continue
        root = next((r for r in roots if _under(f.rel, r)), None)
        if root is None:
            continue
        t = f.nocomment
        found = []
        if f.is_py:
            for m in re.finditer(r"os\.environ\[\s*['\"]([A-Z_][A-Z0-9_]*)['\"]\s*\](?!\s*=[^=])", t):
                found.append((m.group(1), True, m.start()))  # a read; `os.environ["X"] = ...` is the code setting it
            for m in re.finditer(r"os\.(?:environ\.get|getenv)\(\s*['\"]([A-Z_][A-Z0-9_]*)['\"]\s*(,)?", t):
                found.append((m.group(1), False, m.start()))
            for name, ln in inv.pydantic_settings_fields(f):
                found.append((name, False, 0))
        else:
            for m in inv.JS_ENV.finditer(t):
                name = next(g for g in m.groups() if g)
                after = t[m.end():m.end() + 12]
                found.append((name, bool(re.match(r"\s*!", after)), m.start()))
        for name, req, pos in found:
            if inv.ENV_IGNORE.match(name):
                continue
            cur = out.setdefault(root, {}).get(name, (False, []))
            out[root][name] = (cur[0] or req, cur[1] + [f"{f.rel}:{line_of(f.text, pos)}"])
    sdk = inv.sdk_env(pr)
    for name, uses in sdk.items():
        for rel, ln in uses:
            root = next((r for r in roots if _under(rel, r)), None)
            if root and not any(n in out.get(root, {}) for n in name.split("|")):
                out.setdefault(root, {})[name] = (False, [f"{rel}:{ln}"])
    return out


def existing_deploy(pr):
    found = []
    for p in sorted(pr.all_paths):
        name = Path(p).name.lower()
        if name in ("vercel.json", "netlify.toml", "_redirects", "render.yaml", "fly.toml", "railway.json", "railway.toml", "procfile",
                    "app.yaml", "firebase.json", "dockerfile", "docker-compose.yml", "docker-compose.yaml", "nixpacks.toml", "wrangler.toml",
                    "wrangler.json", "amplify.yml", "app.json", "runtime.txt", ".python-version", ".nvmrc"):
            found.append(p)
    cron = []
    for p in pr.all_paths:
        if p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml")):
            try:
                t = (pr.root / p).read_text(errors="replace")
            except OSError:
                continue
            if re.search(r"(?m)^\s*schedule\s*:", t):
                crons = re.findall(r"cron:\s*['\"]([^'\"]+)['\"]", t)
                runs = re.findall(r"run:\s*(.+)", t)
                cron.append({"file": p, "cron": crons, "runs": [r.strip()[:80] for r in runs][:3]})
            if re.search(r"(vercel|netlify|render|railway|fly|gcloud|firebase|heroku|pages)\b.*deploy|deploy.*\b(vercel|netlify|render|railway|fly)", t, re.I):
                found.append(p)
    return sorted(set(found)), cron


def detect(root: Path) -> dict:
    pr = Project(root)
    roots = find_roots(pr)
    services = []
    for r in roots:
        svc = classify(pr, r)
        if svc["kind"] is None:
            continue
        services.append(svc)
    # drop tooling-only roots (e.g. a root package.json with only eslint) when a real service lives inside
    services = [s for s in services if not (s["kind"] == "static" and s["framework"] == "Static site" and
                                            any(o is not s and _under(o["root"], s["root"]) for o in services))]
    envs = env_by_service(pr, services)
    for s in services:
        entry = python_entry(pr, s) if s["language"] == "Python" else None
        s["entry"] = entry
        s["commands"] = commands(pr, s, entry)
        py_names, _ = _py_deps(pr, s["root"])
        s["versions"] = versions(pr, s)
        s["needs"] = needs(pr, s, py_names)
        s["env"] = {n: {"required": req, "where": uses[:3], "build_time": bool(re.match(r"^(NEXT_PUBLIC_|VITE_|REACT_APP_|EXPO_PUBLIC_|PUBLIC_|NUXT_PUBLIC_|GATSBY_|VUE_APP_)", n))}
                    for n, (req, uses) in sorted(envs.get(s["root"], {}).items())}
    all_blockers = []
    for s in services:
        s_block = blockers(pr, s, s["commands"], s["entry"], s["needs"], {k: {n: (v["required"], v["where"]) for n, v in s["env"].items()} for k in [s["root"]]}, services)
        all_blockers += s_block
    configs, cron = existing_deploy(pr)
    order = {"critical": 0, "warn": 1, "polish": 2}
    all_blockers.sort(key=lambda b: (order[b["severity"]], b["service"], b["file"] or ""))
    for i, b in enumerate(all_blockers, 1):
        b["id"] = f"B{i}"
        for k in ("title", "why", "fix"):
            b[k] = mask(b[k])
    git_junk = []
    if pr.git:
        try:
            r = subprocess.run(["git", "-C", str(root), "ls-files", "node_modules", ".venv", "venv", "__pycache__"], capture_output=True, text=True, timeout=20)
            git_junk = sorted({p.split("/")[0] for p in r.stdout.split()})
        except Exception:
            pass
    return {"tool": f"ship-it detect.py {VERSION}", "project": root.name, "services": services, "blockers": all_blockers,
            "existing_deploy_files": configs, "scheduled_jobs": cron, "secret_files_seen_not_opened": pr.secret_files,
            "committed_build_junk": git_junk, "git": pr.git}


def summary(d):
    out = [f"Project: {d['project']} · {len(d['services'])} deployable part(s)"]
    for s in d["services"]:
        n = s["needs"]
        bits = [b for b in (", ".join(x["kind"] + (" (fallback)" if x.get("fallback") else "") for x in n["databases"]),
                            "local file writes" if n["local_files"] else "", "local vector index" if n["local_index"] else "",
                            "websockets" if n["websockets"] else "", "in-process scheduler" if n["scheduler"] else "",
                            "LLM calls" if n["llm_routes"] else "", "heavy ML deps: " + ", ".join(n["heavy_deps"]) if n["heavy_deps"] else "") if b]
        out.append(f"  [{s['root']}] {s['framework']} ({s['kind']}) · start: {s['commands'].get('start') or '—'}"
                   + (f" · build: {s['commands']['build']}" if s['commands'].get('build') else "")
                   + (f" · out: {s['commands']['output_dir']}" if s['commands'].get('output_dir') else ""))
        if bits:
            out.append(f"      needs: {'; '.join(bits)}")
        if s["env"]:
            out.append(f"      env: {', '.join(n + ('*' if v['required'] else '') for n, v in s['env'].items())}")
    if d["scheduled_jobs"]:
        out.append(f"Scheduled jobs: " + "; ".join(f"{c['file']} {c['cron']}" for c in d["scheduled_jobs"]))
    if d["existing_deploy_files"]:
        out.append("Existing deploy files: " + ", ".join(d["existing_deploy_files"]))
    out.append(f"Blockers: {len(d['blockers'])}")
    for b in d["blockers"]:
        loc = f"{b['file']}:{b['line']}" if b.get("line") else (b.get("file") or b["service"])
        out.append(f"  {b['id']:<4} {SEV[b['severity']]} {loc:<44} {b['title'][:90]}")
    return mask("\n".join(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--out")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    root = Path(a.project).resolve()
    if not root.is_dir():
        sys.exit(f"Not a folder: {root}")
    out = Path(a.out) if a.out else Path(tempfile.gettempdir()) / f"ship-it-{root.name}" / "detect.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    d = detect(root)
    out.write_text(json.dumps(d, indent=1, ensure_ascii=False))
    if not a.quiet:
        print(summary(d))
        print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
