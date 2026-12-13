"""Area 2: Fake packages. Every dependency (and every third-party import) is looked up on the real registry.

Network: GET https://pypi.org/pypi/<name>/json and https://registry.npmjs.org/<name>. Nothing is installed or run.
Base URLs can be overridden (VCA_PYPI_URL, VCA_NPM_URL) for tests.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .common import S
from .inventory import JS_USED_WITHOUT_IMPORT, norm_dist

A = "packages"
PYPI = os.environ.get("VCA_PYPI_URL", "https://pypi.org/pypi")
NPM = os.environ.get("VCA_NPM_URL", "https://registry.npmjs.org")
NEW_DAYS = 60

POPULAR_PY = """requests numpy pandas flask django fastapi uvicorn pydantic sqlalchemy openai anthropic langchain
langchain-openai langchain-community langchain-core llama-index transformers torch tensorflow scikit-learn scipy
matplotlib seaborn plotly streamlit gradio boto3 botocore pillow opencv-python beautifulsoup4 lxml selenium
playwright pytest httpx aiohttp celery redis pymongo psycopg2 psycopg2-binary python-dotenv pyyaml jinja2 click
typer rich tqdm tiktoken sentence-transformers chromadb pinecone faiss-cpu qdrant-client google-generativeai
google-genai groq mistralai cohere huggingface-hub datasets accelerate peft bitsandbytes pymupdf pypdf python-docx
openpyxl xlrd stripe twilio sendgrid flask-cors flask-sqlalchemy flask-login djangorestframework
django-cors-headers gunicorn alembic marshmallow passlib bcrypt pyjwt python-jose cryptography paramiko
websockets python-multipart email-validator orjson ujson arrow pendulum python-dateutil pytz loguru structlog
sentry-sdk tenacity backoff nltk spacy gensim xgboost lightgbm catboost statsmodels networkx sympy numba polars
duckdb pyarrow fsspec s3fs firebase-admin supabase motor beanie tortoise-orm peewee asyncpg aiosqlite
discord.py python-telegram-bot tweepy praw slack-sdk notion-client gspread google-api-python-client
langgraph langsmith crewai autogen instructor litellm ollama replicate together""".split()
POPULAR_JS = """react react-dom next vue nuxt svelte express axios lodash moment dayjs date-fns zod yup
typescript vite webpack tailwindcss postcss autoprefixer eslint prettier jest vitest mongoose prisma
@prisma/client drizzle-orm pg mysql2 sqlite3 better-sqlite3 redis ioredis socket.io socket.io-client cors
dotenv bcrypt bcryptjs jsonwebtoken passport nodemailer multer body-parser cookie-parser helmet morgan uuid
nanoid chalk commander inquirer openai @anthropic-ai/sdk ai @ai-sdk/openai @ai-sdk/react langchain
@langchain/openai @langchain/core groq-sdk @google/generative-ai @google/genai stripe @stripe/stripe-js
firebase firebase-admin @supabase/supabase-js @clerk/nextjs next-auth @auth/core react-router-dom react-router
@tanstack/react-query swr zustand redux @reduxjs/toolkit react-redux jotai framer-motion clsx
tailwind-merge class-variance-authority lucide-react react-icons @radix-ui/react-dialog @headlessui/react
@mui/material @emotion/react styled-components sass three @react-three/fiber chart.js recharts d3 marked
react-markdown remark-gfm rehype-raw dompurify isomorphic-dompurify sharp cheerio puppeteer playwright
node-fetch got ky formik react-hook-form @hookform/resolvers sonner react-hot-toast react-toastify
express-rate-limit @upstash/ratelimit @upstash/redis resend @vercel/analytics @vercel/kv pinecone
@pinecone-database/pinecone chromadb hono fastify koa nestjs @nestjs/core""".split()


def lev(a, b, cap=3):
    """Edit distance where swapping two neighbouring letters counts as one edit (optimal string alignment)."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def typo_of(name, eco):
    pool = POPULAR_PY if eco == "pypi" else POPULAR_JS
    n = norm_dist(name) if eco == "pypi" else name.lower()
    if n in ((norm_dist(p) for p in pool) if eco == "pypi" else pool):
        return None
    best = None
    for p in pool:
        pn = norm_dist(p) if eco == "pypi" else p
        if len(n) < 5 or len(pn) < 5:
            continue
        d = lev(n, pn, 2)
        if d <= (1 if len(pn) < 8 else 2) and not (n.startswith(pn) or pn.startswith(n)):
            best = p
            break
        if eco == "npm" and n.replace("-", "") == pn.replace("-", "") and n != pn:
            best = p
            break
    return best


def _get(url, timeout=10):
    ctx = None
    ca = os.environ.get("SSL_CERT_FILE") or os.path.expanduser("~/.ccr/ca-bundle.crt")
    if url.startswith("https") and os.path.exists(ca):
        ctx = ssl.create_default_context(cafile=ca)
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "vibe-code-auditor/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:  # network blocked, DNS, timeout
        return None, str(e)[:120]


def lookup(eco, name):
    """-> {'status': 'ok'|'missing'|'error', 'created': iso|None, 'versions': n, 'deprecated': str|None, 'error': str}"""
    if eco == "pypi":
        code, data = _get(f"{PYPI}/{urllib.parse.quote(name)}/json")
        if code == 404:
            return {"status": "missing"}
        if code != 200 or not isinstance(data, dict):
            return {"status": "error", "error": f"HTTP {code}" if code else data}
        rel = data.get("releases") or {}
        times = [f.get("upload_time_iso_8601") or f.get("upload_time") for files in rel.values() for f in files or []]
        times = [t for t in times if t]
        info = data.get("info") or {}
        yanked = bool((data.get("urls") or [{}])[0].get("yanked")) if data.get("urls") else False
        return {"status": "ok", "created": min(times) if times else None, "versions": len(rel), "deprecated": None,
                "yanked": yanked, "summary": (info.get("summary") or "")[:100]}
    code, data = _get(f"{NPM}/{urllib.parse.quote(name, safe='@')}".replace("@", "%40", 1) if name.startswith("@") else f"{NPM}/{urllib.parse.quote(name)}")
    if code == 404:
        return {"status": "missing"}
    if code != 200 or not isinstance(data, dict):
        return {"status": "error", "error": f"HTTP {code}" if code else data}
    latest = (data.get("dist-tags") or {}).get("latest")
    ver = (data.get("versions") or {}).get(latest) or {}
    return {"status": "ok", "created": (data.get("time") or {}).get("created"), "versions": len(data.get("versions") or {}),
            "deprecated": ver.get("deprecated"), "summary": (data.get("description") or "")[:100]}


def check_all(names, cache_path=None, offline=False):
    cache = {}
    if cache_path and os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path))
        except ValueError:
            cache = {}
    todo = [(e, n) for e, n in names if f"{e}:{n}" not in cache]
    if offline:
        return {f"{e}:{n}": cache.get(f"{e}:{n}", {"status": "skipped"}) for e, n in names}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for (e, n), res in zip(todo, ex.map(lambda t: lookup(*t), todo)):
            if res["status"] != "error":
                cache[f"{e}:{n}"] = res
            else:
                cache.setdefault(f"__errors__", {})[f"{e}:{n}"] = res
    out = {f"{e}:{n}": cache.get(f"{e}:{n}") or cache.get("__errors__", {}).get(f"{e}:{n}", {"status": "error"}) for e, n in names}
    if cache_path:
        cache.pop("__errors__", None)
        try:
            json.dump(cache, open(cache_path, "w"), indent=1)
        except OSError:
            pass
    return out


def run(pr, fs, deps, py_imp, npm_imp, private, offline=False, cache_path=None, notes=None):
    notes = notes if notes is not None else []
    targets = {}
    for d in deps:
        if d.get("local"):
            continue
        targets.setdefault((d["eco"], d["name"] if d["eco"] == "npm" else norm_dist(d["name"])), {"dep": d, "imports": []})
    declared_py = {norm_dist(d["name"]) for d in deps if d["eco"] == "pypi"}
    declared_npm = {d.get("alias") or d["name"] for d in deps if d["eco"] == "npm"} | {d["name"] for d in deps if d["eco"] == "npm"}
    for dist, uses in py_imp.items():
        if dist not in declared_py and not any(dist.startswith(x + "-") for x in declared_py):
            targets.setdefault(("pypi", dist), {"dep": None, "imports": uses})
    local_names = {pj.get("name") for pj in pr.package_jsons.values() if isinstance(pj, dict)}
    for pkg, uses in npm_imp.items():
        if pkg not in declared_npm and pkg not in local_names:
            targets.setdefault(("npm", pkg), {"dep": None, "imports": uses})
    if not targets:
        return {}
    results = check_all(list(targets), cache_path=cache_path, offline=offline)
    errors = [k for k, v in results.items() if v.get("status") == "error"]
    skipped = [k for k, v in results.items() if v.get("status") == "skipped"]
    if errors:
        notes.append(f"Couldn't reach the package registry for {len(errors)} package(s) ({', '.join(errors[:5])}); "
                     "those weren't checked for fake names.")
    if skipped:
        notes.append(f"Offline mode: {len(skipped)} package(s) not checked against the registry.")
    now = datetime.now(timezone.utc)
    for (eco, name), t in targets.items():
        r = results.get(f"{eco}:{name}") or {}
        d = t["dep"]
        file, line = (d["file"], d["line"]) if d else (t["imports"][0][0], t["imports"][0][1])
        reg = "PyPI" if eco == "pypi" else "npm"
        shown = d["name"] if d else name
        typo = typo_of(shown, eco)
        if r.get("status") == "missing":
            is_private = bool(private) or (eco == "npm" and shown.startswith("@") and not any(shown.startswith(p) for p in
                                           ("@types/", "@babel/", "@radix-ui/", "@tanstack/", "@vercel/", "@next/", "@ai-sdk/", "@langchain/")))
            where = "is listed in your dependencies" if d else "is imported in the code"
            if is_private:
                fs.add("PKG_NOT_ON_REGISTRY", A, "warn", file, line, f"`{shown}` isn't on public {reg}",
                       f"It {where} but doesn't exist on the public registry. That's fine if it comes from your private "
                       "registry; if not, an install will fail, or install an attacker's package if someone registers the name.",
                       "Confirm it comes from your private registry. Otherwise remove it or replace it with the real package.",
                       confidence="check", fixable=None)
            elif not d and eco == "pypi":
                mod = t["imports"][0][2]
                fs.add("PKG_IMPORT_UNKNOWN", A, "warn", file, line, f"No package named `{shown}` on PyPI (imported as `{mod}`)",
                       "It isn't in your dependency list and no PyPI package has that name. Either it comes from a package "
                       "with a different name (then add that one to requirements), or the AI invented it and the code will "
                       "fail at runtime." + (f" Did you mean `{typo}`?" if typo else ""),
                       "Find which package provides it and add that to your dependencies; if none does, remove the import.",
                       confidence="check", typo=typo)
            else:
                fs.add("PKG_FAKE", A, "critical", file, line, f"`{shown}` doesn't exist on {reg}",
                       f"It {where}, but no such package exists. AI tools often invent package names; attackers register "
                       "those names with malware inside (\"slopsquatting\"), so a later install could run their code."
                       + (f" Did you mean `{typo}`?" if typo else ""),
                       f"Don't install it. Replace it with the real package{f' (probably `{typo}`)' if typo else ''}, or remove it "
                       + ("from " + Path(file).name if d else "and its import") + " if nothing needs it.", typo=typo)
            continue
        if r.get("status") != "ok":
            continue
        age_days = None
        if r.get("created"):
            try:
                age_days = (now - datetime.fromisoformat(r["created"].replace("Z", "+00:00"))).days
            except ValueError:
                pass
        established = (age_days is not None and age_days > 365) and (r.get("versions") or 0) > 10
        if typo and not established:
            fs.add("PKG_TYPO", A, "warn", file, line, f"`{shown}` looks like a misspelling of `{typo}`",
                   "It exists on the registry, but names one letter off popular packages are a common way to slip in malware.",
                   f"Check you meant `{shown}`. If you meant `{typo}`, switch to it.", confidence="check", typo=typo)
        created = r.get("created")
        if created:
            try:
                age = (now - datetime.fromisoformat(created.replace("Z", "+00:00"))).days
            except ValueError:
                age = None
            if age is not None and age < NEW_DAYS and (r.get("versions") or 0) <= 5:
                fs.add("PKG_VERY_NEW", A, "warn", file, line, f"`{shown}` was first published {age} days ago",
                       "Brand-new packages with few releases are where name-squatting malware usually hides.",
                       f"Check it's the package you meant (registry page, source repo, downloads) before installing.",
                       confidence="check", age_days=age)
        if r.get("deprecated") and d:
            fs.add("PKG_DEPRECATED", "deps", "polish", file, line, f"`{shown}` is deprecated",
                   f"The author marked the latest version deprecated: \"{str(r['deprecated'])[:140]}\"",
                   "Move to the replacement the notice suggests.")
        if r.get("yanked") and d:
            fs.add("PKG_YANKED", "deps", "warn", file, line, f"The latest `{shown}` release was yanked",
                   "Yanked releases were pulled by the author, usually for a serious bug.", "Pin a version that isn't yanked.")
    return results
