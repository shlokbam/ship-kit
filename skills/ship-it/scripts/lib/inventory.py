"""Project inventory: stack, declared dependencies, imports, routes, client calls, links and env vars."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

from .common import Project, line_of, match_close

# ----------------------------------------------------------------------------- names

PY_STDLIB = set(getattr(sys, "stdlib_module_names", ())) | {"__future__", "typing_extensions"}
NODE_BUILTINS = {"assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants", "crypto", "dgram",
                 "diagnostics_channel", "dns", "domain", "events", "fs", "http", "http2", "https", "inspector", "module",
                 "net", "os", "path", "perf_hooks", "process", "punycode", "querystring", "readline", "repl", "stream",
                 "string_decoder", "sys", "timers", "tls", "trace_events", "tty", "url", "util", "v8", "vm", "wasi",
                 "worker_threads", "zlib", "test", "sqlite"}
# import name -> distribution name, for packages where they differ
PY_IMPORT_TO_DIST = {
    "cv2": "opencv-python", "PIL": "pillow", "sklearn": "scikit-learn", "yaml": "pyyaml", "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv", "jwt": "pyjwt", "docx": "python-docx", "pptx": "python-pptx", "fitz": "pymupdf",
    "dateutil": "python-dateutil", "jose": "python-jose", "multipart": "python-multipart", "magic": "python-magic",
    "telegram": "python-telegram-bot", "discord": "discord.py", "serial": "pyserial", "attr": "attrs",
    "Crypto": "pycryptodome", "Cryptodome": "pycryptodomex", "MySQLdb": "mysqlclient", "psycopg2": "psycopg2",
    "google.generativeai": "google-generativeai", "google.genai": "google-genai", "googleapiclient": "google-api-python-client",
    "google.oauth2": "google-auth", "google.auth": "google-auth", "google_auth_oauthlib": "google-auth-oauthlib",
    "google.cloud": "google-cloud", "OpenSSL": "pyopenssl", "skimage": "scikit-image", "slugify": "python-slugify",
    "socketio": "python-socketio", "engineio": "python-engineio", "websocket": "websocket-client", "zmq": "pyzmq",
    "usb": "pyusb", "win32api": "pywin32", "win32com": "pywin32", "pkg_resources": "setuptools", "setuptools": "setuptools",
    "_cffi_backend": "cffi", "speech_recognition": "speechrecognition", "faiss": "faiss-cpu", "fastembed": "fastembed",
    "mpl_toolkits": "matplotlib", "pydantic_settings": "pydantic-settings", "sentence_transformers": "sentence-transformers",
    "chromadb": "chromadb", "pinecone": "pinecone", "qdrant_client": "qdrant-client", "weaviate": "weaviate-client",
    "psycopg": "psycopg", "flask_cors": "flask-cors", "flask_sqlalchemy": "flask-sqlalchemy", "flask_login": "flask-login",
    "flask_wtf": "flask-wtf", "flask_migrate": "flask-migrate", "flask_jwt_extended": "flask-jwt-extended",
    "rest_framework": "djangorestframework", "corsheaders": "django-cors-headers", "environ": "django-environ",
    "dj_database_url": "dj-database-url", "nacl": "pynacl", "markdown": "markdown", "tiktoken": "tiktoken",
    "llama_index": "llama-index", "huggingface_hub": "huggingface-hub", "google.protobuf": "protobuf",
    "grpc": "grpcio", "kafka": "kafka-python", "ldap": "python-ldap", "editor": "python-editor", "lxml": "lxml",
    "playwright": "playwright", "streamlit_chat": "streamlit-chat", "st_aggrid": "streamlit-aggrid",
}
# distributions used without being imported (servers, drivers, tools, plugins)
PY_USED_WITHOUT_IMPORT = re.compile(
    r"^(gunicorn|uvicorn(\[.*\])?|hypercorn|daphne|waitress|pytest.*|black|ruff|mypy|flake8|pylint|isort|autopep8|pip|"
    r"setuptools|wheel|twine|build|pre-commit|coverage|tox|nox|ipykernel|jupyter.*|notebook|watchdog|"
    r"psycopg2(-binary)?|psycopg(\[.*\])?|pymysql|mysqlclient|asyncpg|aiosqlite|cx-oracle|oracledb|pyodbc|"
    r"python-multipart|email-validator|httptools|uvloop|websockets|gevent|eventlet|types-.*|.*-stubs|"
    r"python-dotenv|whitenoise|dj-database-url|psutil|certifi|cryptography|bcrypt|passlib.*|argon2-cffi|"
    r"sentencepiece|accelerate|safetensors|protobuf|einops|lxml|html5lib|openpyxl|xlrd|pyarrow|fastparquet|"
    r"tabulate|jinja2|markupsafe|itsdangerous|werkzeug|click|anyio|sniffio|h11|idna|charset-normalizer|urllib3|"
    r"langchain-community|langchain-core|tokenizers|torchvision|torchaudio|pyyaml|six|typing-extensions|"
    r"streamlit-.*|watchfiles|python-jose(\[.*\])?|pydantic(\[.*\])?|celery\[.*\]|redis|hiredis|alembic|flower|supervisor|"
    r"honcho|python-decouple|django-environ|mangum|awslambdaric|functions-framework)$", re.I)
JS_USED_WITHOUT_IMPORT = re.compile(
    r"^(typescript|ts-node|tsx|tslib|nodemon|concurrently|cross-env|dotenv-cli|rimraf|npm-run-all2?|husky|lint-staged|"
    r"eslint.*|@eslint/.*|@typescript-eslint/.*|prettier.*|@types/.*|vite|@vitejs/.*|vitest|jest|ts-jest|babel-.*|"
    r"@babel/.*|tailwindcss|@tailwindcss/.*|postcss.*|autoprefixer|sass|less|stylus|next|react-dom|react-scripts|"
    r"@testing-library/.*|cypress|@playwright/.*|playwright|webpack.*|@swc/.*|esbuild|rollup|parcel|turbo|"
    r"@next/.*|eslint-config-next|sharp|daisyui|tailwind-merge|tailwindcss-animate|tw-animate-css|prisma|"
    r"drizzle-kit|supabase|wrangler|vercel|netlify-cli|serve|http-server|pm2|@vercel/.*|@sveltejs/.*|svelte-check|"
    r"@vue/.*|vue-tsc|@nuxt/.*|nuxt|astro|@astrojs/.*|shadcn(-ui)?|knip|depcheck|@biomejs/biome|biome|"
    r"@storybook/.*|storybook|msw|jsdom|happy-dom|ts-node-dev|nodemon|@react-native.*|expo|expo-.*|@expo/.*|"
    r"react-native-(screens|safe-area-context|gesture-handler|reanimated|svg|vector-icons|web)|@capacitor/(android|ios|cli|core)|"
    r"@ionic/cli|cordova.*|electron|electron-builder|@electron/.*|@fontsource/.*|@fontsource-variable/.*|"
    r"workbox-.*|vite-plugin-.*|@sentry/cli|patch-package|postinstall-postinstall)$", re.I)


PROVIDED_BY = {  # importable because a declared package depends on it
    "starlette": {"fastapi"}, "pydantic": {"fastapi", "sqlmodel", "langchain", "langchain-core", "openai", "anthropic", "pydantic-settings"},
    "sqlalchemy": {"sqlmodel", "flask-sqlalchemy", "alembic", "langchain-community"}, "werkzeug": {"flask"}, "jinja2": {"flask", "fastapi"},
    "click": {"flask", "uvicorn", "typer"}, "urllib3": {"requests"}, "httpcore": {"httpx"}, "asgiref": {"django"},
    "langchain-core": {"langchain", "langchain-openai", "langchain-anthropic", "langchain-community", "langchain-groq", "langchain-mistralai", "langgraph"},
    "langchain-text-splitters": {"langchain"}, "typing-extensions": {"pydantic", "fastapi"}, "anyio": {"httpx", "starlette", "fastapi"},
    "numpy": {"pandas", "scipy", "scikit-learn", "matplotlib", "opencv-python", "torch"}, "markupsafe": {"jinja2", "flask"},
    "certifi": {"requests", "httpx"}, "idna": {"requests", "httpx"}, "itsdangerous": {"flask"}, "google-auth": {"google-api-python-client"},
    "botocore": {"boto3", "aiobotocore"}, "s3transfer": {"boto3"}, "bcrypt": {"passlib"}, "jose": {"python-jose"},
    "multipart": {"python-multipart"}, "dotenv": {"python-dotenv"}, "openai": {"langchain-openai"}, "anthropic": {"langchain-anthropic"},
    "groq": {"langchain-groq"}, "tiktoken": {"langchain-openai"}, "requests": {"langchain-community", "huggingface-hub"},
    "aiohttp": {"langchain-community"}, "pandas": {"streamlit"}, "altair": {"streamlit"}, "pyarrow": {"streamlit"},
    "kombu": {"celery"}, "greenlet": {"sqlalchemy"}, "h11": {"uvicorn", "httpx"}, "websockets": {"uvicorn"},
}


def norm_dist(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


PY_IMPORT_TO_DIST.update({"fpdf": "fpdf2", "PyPDF2": "pypdf2", "pypdf": "pypdf", "docx2txt": "docx2txt", "google.generativeai": "google-generativeai"})


def py_import_dist(mod: str) -> str:
    """Best-guess distribution for an import path."""
    parts = mod.split(".")
    for n in (2, 1):
        k = ".".join(parts[:n])
        if k in PY_IMPORT_TO_DIST:
            return PY_IMPORT_TO_DIST[k]
    return parts[0]

# ----------------------------------------------------------------------------- dependencies


def _req_lines(text):
    for i, raw in enumerate(text.splitlines(), 1):
        ln = raw.split(" #")[0].strip()
        if not ln or ln.startswith("#"):
            continue
        yield i, ln


def parse_requirements(rel, text, out, private):
    for i, ln in _req_lines(text):
        if ln.startswith(("--index-url", "-i ", "--extra-index-url", "--find-links", "-f ")):
            private.append(f"{rel}:{i}")
            continue
        if ln.startswith(("-r", "-c", "--", "-e")) or "://" in ln or ln.startswith((".", "/")):
            continue
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]*\])?\s*(.*)$", ln)
        if not m:
            continue
        spec = m.group(3).split(";")[0].strip()
        out.append({"eco": "pypi", "name": m.group(1), "spec": spec, "file": rel, "line": i,
                    "pinned": spec.startswith("==") or spec.startswith("==="), "dev": "dev" in Path(rel).name.lower(),
                    "extras": [x.strip() for x in (m.group(2) or "").strip("[]").split(",") if x.strip()]})


def parse_pyproject(rel, text, out):
    try:
        import tomllib
        data = tomllib.loads(text)
    except Exception:
        return
    lines = text.splitlines()

    def lineno(name):
        for i, ln in enumerate(lines, 1):
            if re.search(rf"""(^|["'\s]){re.escape(name)}\b""", ln):
                return i
        return None

    def add(spec_str, dev=False):
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]*\])?\s*(.*)$", spec_str)
        if m and m.group(1).lower() != "python":
            spec = m.group(3).split(";")[0].strip()
            out.append({"eco": "pypi", "name": m.group(1), "spec": spec, "file": rel, "line": lineno(m.group(1)),
                        "pinned": spec.startswith("=="), "dev": dev})
    proj = data.get("project", {})
    for d in proj.get("dependencies", []) or []:
        add(d)
    for grp in (proj.get("optional-dependencies") or {}).values():
        for d in grp:
            add(d, dev=True)
    for grp in (data.get("dependency-groups") or {}).values():
        for d in grp:
            if isinstance(d, str):
                add(d, dev=True)
    poetry = data.get("tool", {}).get("poetry", {})
    for sect, dev in (("dependencies", False), ("dev-dependencies", True)):
        for name, spec in (poetry.get(sect) or {}).items():
            if name.lower() == "python":
                continue
            s = spec if isinstance(spec, str) else (spec.get("version", "") if isinstance(spec, dict) else "")
            out.append({"eco": "pypi", "name": name, "spec": s, "file": rel, "line": lineno(name),
                        "pinned": bool(re.match(r"^=?=?\d", s or "")) and not s.startswith(("^", "~", ">", "<", "*")), "dev": dev})
    for gname, grp in (poetry.get("group") or {}).items():
        for name, spec in (grp.get("dependencies") or {}).items():
            out.append({"eco": "pypi", "name": name, "spec": spec if isinstance(spec, str) else "", "file": rel,
                        "line": lineno(name), "pinned": False, "dev": True})


def parse_package_json(rel, pj, text, out):
    lines = text.splitlines()
    for sect, dev in (("dependencies", False), ("devDependencies", True), ("peerDependencies", True),
                      ("optionalDependencies", True)):
        for name, spec in (pj.get(sect) or {}).items():
            if not isinstance(spec, str):
                continue
            real = name
            if spec.startswith("npm:"):
                real = spec[4:].rsplit("@", 1)[0] if spec.count("@") > (1 if spec[4:].startswith("@") else 0) else spec[4:]
            local = spec.startswith(("workspace:", "file:", "link:", "portal:", "git", "http", "github:", ".", "/")) or "/" in spec and not spec.startswith("@")
            ln = next((i for i, l in enumerate(lines, 1) if f'"{name}"' in l), None)
            out.append({"eco": "npm", "name": real, "alias": name, "spec": spec, "file": rel, "line": ln,
                        "pinned": bool(re.match(r"^\d", spec)), "dev": dev, "local": local})


def dependencies(pr: Project):
    deps, private = [], []
    for rel, text in pr.configs.items():
        name = Path(rel).name.lower()
        if re.match(r"requirements[-_.\w]*\.txt$", name):
            parse_requirements(rel, text, deps, private)
        elif name == "pyproject.toml":
            parse_pyproject(rel, text, deps)
        elif name == ".npmrc":
            private.append(rel)
    for rel, pj in pr.package_jsons.items():
        parse_package_json(rel, pj, pr.configs.get(rel, ""), deps)
    for s in pr.secret_files:
        if Path(s).name in (".npmrc", ".pypirc"):
            private.append(s)
    for rel, text in pr.configs.items():
        if Path(rel).name.lower() in ("pip.conf", "pyproject.toml") and re.search(r"(?m)^\s*(index-url|\[\[tool\.(poetry|uv)\.(source|index)\]\])", text):
            private.append(rel)
    return deps, private

# ----------------------------------------------------------------------------- imports


def python_local_modules(pr: Project) -> set[str]:
    mods = set()
    for f in pr.py():
        parts = Path(f.rel).with_suffix("").parts
        for i in range(len(parts)):
            mods.add(parts[i] if parts[i] != "__init__" else "")
        mods.add(Path(f.rel).stem)
    for p in pr.all_paths:
        mods.add(p.split("/")[-1])
    mods.discard("")
    return mods


def py_imports(f):
    """[(module, line, names)] for absolute imports."""
    try:
        tree = ast.parse(f.text)
    except SyntaxError:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.append((a.name, node.lineno))
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out.append((node.module, node.lineno))
    return out


JS_IMPORT = re.compile(r"""(?:\bimport\s+(?:type\s+)?(?:[\w*{}\s,$]+\s+from\s+)?|\bexport\s+[\w*{}\s,$]+\s+from\s+|\brequire\s*\(\s*|\bimport\s*\(\s*)(['"])([^'"\n]+)\1""")


def js_imports(f):
    out = []
    for m in JS_IMPORT.finditer(f.nocomment):
        spec = m.group(2)
        out.append((spec, line_of(f.text, m.start())))
    return out


def js_package_of(spec: str) -> str | None:
    if spec.startswith((".", "/", "~", "#", "node:", "http:", "https:", "data:", "virtual:", "$", "bun:")) or spec.startswith("@/"):
        return None
    if spec.startswith("@"):
        parts = spec.split("/")
        return "/".join(parts[:2]) if len(parts) >= 2 else None
    name = spec.split("/")[0]
    if name in NODE_BUILTINS:
        return None
    return name


def ts_path_aliases(pr: Project) -> list[str]:
    import json
    aliases = []
    for rel, text in pr.configs.items():
        if Path(rel).name in ("tsconfig.json", "jsconfig.json") or re.search(r"(vite|vitest|webpack)\.config", rel):
            for m in re.finditer(r"""["']?([@~#$][\w\-/]*?)/?\*?["']?\s*:\s*[\[{'"]""", text):
                a = m.group(1).rstrip("/")
                if a:
                    aliases.append(a)
            for m in re.finditer(r"""alias\s*:\s*\{([^}]*)\}""", text):
                for k in re.finditer(r"""["']?([@~#$\w][\w\-/]*)["']?\s*:""", m.group(1)):
                    aliases.append(k.group(1))
    return aliases


def imports(pr: Project):
    """Third-party imports: {'pypi': {dist_norm: [(file,line,module)]}, 'npm': {pkg: [...]}}"""
    local = python_local_modules(pr)
    py, npm = {}, {}
    for f in pr.py():
        for mod, ln in py_imports(f):
            top = mod.split(".")[0]
            if top in PY_STDLIB or top in local:
                continue
            dist = py_import_dist(mod)
            py.setdefault(norm_dist(dist), []).append((f.rel, ln, mod))
    aliases = ts_path_aliases(pr)
    for f in pr.js():
        for spec, ln in js_imports(f):
            if any(spec == a or spec.startswith(a + "/") for a in aliases):
                continue
            pkg = js_package_of(spec)
            if pkg:
                npm.setdefault(pkg, []).append((f.rel, ln, spec))
    return py, npm

# ----------------------------------------------------------------------------- env vars

PY_ENV = re.compile(r"""os\.(?:environ\.get|getenv)\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]|os\.environ\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]|\benv\(\s*['"]([A-Z_][A-Z0-9_]*)['"]|config\(\s*['"]([A-Z_][A-Z0-9_]*)['"]""")
JS_ENV = re.compile(r"""\b(?:process\.env|import\.meta\.env|Deno\.env\.get\(|Bun\.env)\s*(?:\.\s*([A-Za-z_][A-Za-z0-9_]*)|\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]|\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"])""")
JS_ENV_DESTRUCT = re.compile(r"""\{([^{}]+)\}\s*=\s*process\.env\b""")
ENV_IGNORE = re.compile(r"^(NODE_ENV|CI|HOME|PATH|PWD|USER|SHELL|LANG|TZ|TERM|HOSTNAME|DEBUG|MODE|DEV|PROD|SSR|BASE_URL|"
                        r"VERCEL(_\w+)?|NETLIFY|RENDER|RAILWAY_\w+|PORT|HOST|NEXT_RUNTIME|NEXT_PHASE|PYTHONPATH|"
                        r"GITHUB_(ACTIONS|WORKSPACE|SHA|REF|REF_NAME|REF_TYPE|RUN_ID|RUN_NUMBER|RUN_ATTEMPT|REPOSITORY|REPOSITORY_OWNER|"
                        r"EVENT_NAME|EVENT_PATH|ACTOR|HEAD_REF|BASE_REF|SERVER_URL|API_URL|GRAPHQL_URL|OUTPUT|ENV|PATH|STEP_SUMMARY|"
                        r"JOB|WORKFLOW|ACTION|STATE)|RUNNER_\w+|npm_\w+|__\w+|STREAMLIT_\w+|K_SERVICE|AWS_LAMBDA_\w+|LAMBDA_TASK_ROOT|"
                        r"DJANGO_SETTINGS_MODULE|FLASK_APP|FLASK_ENV|FLASK_DEBUG|PYTHONUNBUFFERED|WEB_CONCURRENCY)$")


def pydantic_settings_fields(f):
    out = []
    if "BaseSettings" not in f.text:
        return out
    try:
        tree = ast.parse(f.text)
    except SyntaxError:
        return out
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(getattr(b, "id", getattr(b, "attr", "")) == "BaseSettings" for b in node.bases):
            for st in node.body:
                if isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
                    out.append((st.target.id.upper(), st.lineno))
    return out


SDK_ENV = [  # (constructor regex without an explicit key, env var the SDK reads)
    (r"\bnew\s+OpenAI\(\s*(\{(?![^}]*apiKey)[^}]*\})?\s*\)|\bOpenAI\((?![^)]*api_key)[^)]*\)|\bAsyncOpenAI\((?![^)]*api_key)[^)]*\)|ChatOpenAI\((?![^)]*api_key)|OpenAIEmbeddings\((?![^)]*api_key)|@ai-sdk/openai", "OPENAI_API_KEY"),
    (r"\bnew\s+Anthropic\(\s*(\{(?![^}]*apiKey)[^}]*\})?\s*\)|\bAnthropic\((?![^)]*api_key)[^)]*\)|AsyncAnthropic\((?![^)]*api_key)|ChatAnthropic\((?![^)]*api_key)|@ai-sdk/anthropic", "ANTHROPIC_API_KEY"),
    (r"\bnew\s+Groq\(\s*(\{(?![^}]*apiKey)[^}]*\})?\s*\)|\bGroq\((?![^)]*api_key)[^)]*\)|ChatGroq\((?![^)]*api_key)|@ai-sdk/groq", "GROQ_API_KEY"),
    (r"ChatMistralAI\((?![^)]*api_key)|\bMistral\((?![^)]*api_key)[^)]*\)", "MISTRAL_API_KEY"),
    (r"genai\.Client\((?![^)]*api_key)[^)]*\)|ChatGoogleGenerativeAI\((?![^)]*google_api_key)|@ai-sdk/google", "GEMINI_API_KEY|GOOGLE_API_KEY|GOOGLE_GENERATIVE_AI_API_KEY"),
    (r"\bnew\s+PrismaClient\(|datasource\s+\w+\s*\{[^}]*env\(\s*\"DATABASE_URL", "DATABASE_URL"),
]


def sdk_env(pr: Project) -> dict[str, list]:
    """Env vars that SDKs read on their own when no key is passed in code."""
    out = {}
    texts = [(f, f.nocomment) for f in pr.files if not f.is_test] + [(None, t) for r, t in pr.configs.items() if r.endswith(".prisma")]
    for pat, names in SDK_ENV:
        rx = re.compile(pat)
        for f, t in texts:
            m = rx.search(t)
            if m:
                for n in names.split("|"):
                    out.setdefault(n, []).append((f.rel if f else "schema.prisma", line_of(f.text, m.start()) if f else None))
                break
    return out


def env_vars(pr: Project) -> dict[str, list]:
    """{NAME: [(file, line)]} read by the code (not counting tests)."""
    out = {}
    for f in pr.files:
        if f.is_test:
            continue
        if f.is_py:
            for m in PY_ENV.finditer(f.nocomment):
                name = next(g for g in m.groups() if g)
                out.setdefault(name, []).append((f.rel, line_of(f.text, m.start())))
            for name, ln in pydantic_settings_fields(f):
                out.setdefault(name, []).append((f.rel, ln))
        elif f.is_js:
            for m in JS_ENV.finditer(f.nocomment):
                name = next(g for g in m.groups() if g)
                out.setdefault(name, []).append((f.rel, line_of(f.text, m.start())))
            for m in JS_ENV_DESTRUCT.finditer(f.nocomment):
                for part in m.group(1).split(","):
                    name = part.split(":")[0].split("=")[0].strip()
                    if re.match(r"^[A-Z_][A-Z0-9_]*$", name):
                        out.setdefault(name, []).append((f.rel, line_of(f.text, m.start())))
    return {k: v for k, v in out.items() if not ENV_IGNORE.match(k)}


def env_vars_all(pr: Project) -> tuple[dict, dict]:
    """(read in code, read by SDKs implicitly)"""
    return env_vars(pr), {k: v for k, v in sdk_env(pr).items() if not ENV_IGNORE.match(k)}


def env_example_names(pr: Project) -> tuple[set[str], list[tuple[str, int, str]]]:
    """Names in .env.example files, plus lines whose value looks like a real key (values never returned)."""
    from .common import KEY_PATTERNS, PLACEHOLDER_VALUE, entropy
    names, real = set(), []
    for rel in pr.env_examples:
        try:
            text = (pr.root / rel).read_text(errors="replace")
        except OSError:
            continue
        for i, ln in enumerate(text.splitlines(), 1):
            m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", ln)
            if not m:
                continue
            names.add(m.group(1))
            val = m.group(2).strip().strip("'\"")
            kind = next((k for k, p in KEY_PATTERNS if p.search(val)), None)
            if kind == "Database URL with password":
                try:
                    from .check_security import placeholder_db_url
                except ImportError:  # Ship It: no security module; treat local/placeholder URLs the same way
                    def placeholder_db_url(u):
                        return bool(re.search(r"@(localhost|127\.0\.0\.1|db|postgres|mysql|mongo)\b|:(pass(word)?|postgres|changeme)@", u))
                kind = None if placeholder_db_url(val) else kind
            if kind or (len(val) >= 24 and entropy(val) > 4.0 and not PLACEHOLDER_VALUE.search(val)
                        and re.search(r"(KEY|SECRET|TOKEN|PASSWORD)", m.group(1), re.I) and not re.search(r"https?://", val)):
                real.append((rel, i, kind or "secret-looking value"))
    return names, real

# ----------------------------------------------------------------------------- routes

HTTP = ("get", "post", "put", "patch", "delete", "head", "options", "all", "use")


def norm_path(p: str) -> str:
    p = p.split("?")[0].split("#")[0]
    p = re.sub(r"\$\{[^}]*\}", ":p", p)
    p = re.sub(r"\{[^}]*\}", ":p", p)
    p = re.sub(r"\[\[?\.\.\.[^\]]*\]\]?", ":rest", p)
    p = re.sub(r"\[[^\]]*\]", ":p", p)
    p = re.sub(r"<[^>]*>", ":p", p)
    p = re.sub(r":[A-Za-z_][\w]*\??", ":p", p)
    p = re.sub(r"/+", "/", p)
    if len(p) > 1:
        p = p.rstrip("/")
    return p or "/"


def path_match(route: str, call: str) -> bool:
    r, c = route.split("/"), call.split("/")
    if ":rest" in r:
        i = r.index(":rest")
        return len(c) >= i + 1 and all(a == b or a == ":p" or b == ":p" for a, b in zip(r[:i], c[:i]))
    if r and r[-1] == "*":
        return all(a == b or a == ":p" or b == ":p" or a == "*" for a, b in zip(r, c))
    return len(r) == len(c) and all(a == b or a == ":p" or b == ":p" for a, b in zip(r, c))


AUTH_HINT = re.compile(
    r"(?i)\b(Depends\(\s*[\w.]*(user|auth|admin|superuser|verify|token|permission|login|session|api_?key|current|require|check_)\w*|"
    r"login_required|jwt_required|token_required|auth_required|permission_required|requires_auth|"
    r"current_user|get_current_user|request\.user|g\.user|session\[\s*['\"]user|verify_?token|verifyToken|"
    r"requireAuth|isAuthenticated|ensureAuth\w*|authenticate\w*|authorize\w*|protect(ed)?Route|\bprotect\b|withAuth|"
    r"getServerSession|getSession|auth\(\)|currentUser\(\)|clerkClient|getAuth\(|supabase\.auth\.getUser|"
    r"auth\.getUser|getToken\(|passport\.authenticate|req\.user|res\.locals\.user|IsAuthenticated|"
    r"HTTPBearer|APIKeyHeader|OAuth2PasswordBearer|Security\(|x-api-key|authorization|api_key\s*!=|admin_required|"
    r"get_?user\(|requireUser|getCurrentUser|status(_code)?\s*[:=]\s*40[13]\b|abort\(\s*40[13]|\b40[13]\b\s*\)|"
    r"unauthori[sz]ed|HTTP_401|HTTP_403)")
PUBLIC_ROUTE = re.compile(r"(?i)(login|log-in|signin|sign-in|signup|sign-up|register|logout|webhook|callback|oauth|auth|"
                          r"health|status|ping|ready|live|contact|subscribe|newsletter|feedback|token|refresh|reset|"
                          r"forgot|verify|public|docs|openapi|robots|sitemap|og|favicon|stripe|checkout-session|cron)")


def _fn_span(blank: str, start: int) -> tuple[int, int]:
    """From a decorator / route start, find the function body span (Python: indentation; JS: braces)."""
    return start, min(len(blank), start + 4000)


def py_routes(pr: Project):
    routes = []
    for f in pr.py():
        try:
            tree = ast.parse(f.text)
        except SyntaxError:
            continue
        router_prefix = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                fn = ast.unparse(node.value.func)
                if fn.endswith(("APIRouter", "Blueprint")):
                    pre = next((ast.literal_eval(k.value) for k in node.value.keywords if k.arg in ("prefix", "url_prefix")
                                and isinstance(k.value, ast.Constant)), "")
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            router_prefix[t.id] = pre or ""
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                    continue
                meth = dec.func.attr.lower()
                obj = ast.unparse(dec.func.value)
                if meth not in HTTP + ("route", "api_route", "websocket"):
                    continue
                if not dec.args or not isinstance(dec.args[0], ast.Constant) or not isinstance(dec.args[0].value, str):
                    continue
                path = dec.args[0].value
                methods = [meth.upper()]
                if meth in ("route", "api_route"):
                    mk = next((k for k in dec.keywords if k.arg == "methods"), None)
                    methods = [ast.literal_eval(e) for e in mk.value.elts] if mk and isinstance(mk.value, (ast.List, ast.Tuple)) else ["GET"]
                    methods = [str(m).upper() for m in methods]
                src = ast.get_source_segment(f.text, node) or ""
                decs = " ".join(ast.unparse(d) for d in node.decorator_list)
                routes.append({"file": f.rel, "line": node.lineno, "methods": methods, "path": router_prefix.get(obj, "") + path,
                               "handler": node.name, "lang": "py", "source": decs + "\n" + src,
                               "end": getattr(node, "end_lineno", node.lineno)})
    # Django urls: resolve each view to its function to learn methods and read its code
    defs = {}
    for f in pr.py():
        try:
            tree = ast.parse(f.text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defs.setdefault(node.name, (f, node))
    for f in pr.py():
        if Path(f.rel).name != "urls.py":
            continue
        for m in re.finditer(r"""\b(re_)?path\(\s*r?['"]([^'"]*)['"]\s*,\s*([\w.]+)""", f.nocomment):
            view = m.group(3).split(".")[-1]
            if view in ("include",):
                continue
            src, methods, vf, vline = "", ["GET"], f.rel, line_of(f.text, m.start())
            if view in defs:
                vfile, node = defs[view]
                src = "\n".join(ast.unparse(d) for d in getattr(node, "decorator_list", [])) + "\n" + (ast.get_source_segment(vfile.text, node) or "")
                if isinstance(node, ast.ClassDef):
                    methods = [n.name.upper() for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and n.name in ("get", "post", "put", "patch", "delete")] or ["ANY"]
                else:
                    found = re.findall(r"""request\.method\s*==\s*['"](\w+)['"]|require_(POST|GET|safe)|require_http_methods\(\s*\[([^\]]*)\]""", src)
                    ms = set()
                    for a, b, c in found:
                        if a:
                            ms.add(a.upper())
                        if b:
                            ms.add("GET" if b == "safe" else b.upper())
                        if c:
                            ms |= {x.strip(" '\"").upper() for x in c.split(",")}
                    methods = sorted(ms) or (["POST"] if re.search(r"request\.POST|request\.FILES|\.save\(|\.delete\(|\.create\(", src) else ["GET"])
            routes.append({"file": f.rel, "line": vline, "methods": methods,
                           "path": "/" + m.group(2).lstrip("^").rstrip("$"), "handler": view, "lang": "py", "source": src, "end": None})
    return routes


JS_ROUTE = re.compile(r"""\b([A-Za-z_$][\w$]*)\s*\.\s*(get|post|put|patch|delete|all|use|route)\s*\(\s*(['"`])(/[^'"`]*)\3""")


def js_routes(pr: Project):
    routes = []
    for f in pr.js():
        if f._client:
            continue
        # express / hono / fastify style
        mounts = {}
        for m in re.finditer(r"""\b\w+\s*\.\s*use\s*\(\s*['"`](/[^'"`]*)['"`]\s*,\s*([\w$]+)""", f.nocomment):
            mounts[m.group(2)] = m.group(1)
        for m in JS_ROUTE.finditer(f.nocomment):
            obj, meth, path = m.group(1), m.group(2).lower(), m.group(4)
            if obj in ("axios", "http", "https", "api", "client", "fetch", "request", "superagent", "ky", "got", "router.push",
                       "location", "history", "navigate", "res", "response", "url", "params", "searchParams", "headers",
                       "map", "cache", "localStorage", "sessionStorage", "formData", "Object", "z", "app_config"):
                continue
            if meth == "use":
                continue
            line = line_of(f.text, m.start())
            end = match_close(f.nocomment, f.nocomment.find("(", m.start()))
            routes.append({"file": f.rel, "line": line, "methods": [meth.upper() if meth not in ("all", "route") else "ANY"],
                           "path": path, "handler": None, "lang": "js", "source": f.nocomment[m.start():end + 1],
                           "router": obj, "end": line_of(f.text, end)})
        # Next.js app router: app/**/route.ts
        rel = f.rel
        mm = re.search(r"(?:^|/)app/(.*?)/?route\.(?:t|j)sx?$", rel)
        if mm:
            path = "/" + re.sub(r"\([^)]*\)/?", "", mm.group(1)).rstrip("/")
            for em in re.finditer(r"""export\s+(?:async\s+)?(?:function\s+|const\s+)(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b""", f.nocomment):
                start = em.start()
                brace = f.nocomment.find("{", start)
                end = match_close(f.nocomment, brace) if brace >= 0 else len(f.nocomment) - 1
                routes.append({"file": rel, "line": line_of(f.text, start), "methods": [em.group(1)], "path": path,
                               "handler": em.group(1), "lang": "js", "source": f.nocomment[start:end + 1], "next": True,
                               "end": line_of(f.text, end)})
        mm = re.search(r"(?:^|/)pages/(api/.*)\.(?:t|j)sx?$", rel)
        if mm:
            path = "/" + re.sub(r"/index$", "", mm.group(1))
            methods = sorted(set(re.findall(r"""req\.method\s*===?\s*['"](\w+)['"]""", f.text))) or ["ANY"]
            routes.append({"file": rel, "line": 1, "methods": [m.upper() for m in methods], "path": path, "handler": "default",
                           "lang": "js", "source": f.nocomment, "next": True, "end": len(f.lines)})
        # apply router mount prefixes found in other files (best effort: same-name router imported)
    mounts_all = {}
    for f in pr.js():
        for m in re.finditer(r"""\b\w+\s*\.\s*use\s*\(\s*['"`](/[^'"`]*)['"`]\s*,\s*(?:require\(\s*['"]([^'"]+)['"]\s*\)|([\w$]+))""", f.nocomment):
            target = m.group(2) or m.group(3)
            src_mod = m.group(2)
            if not src_mod:
                im = re.search(rf"""(?:import\s+{re.escape(target)}\s+from|const\s+{re.escape(target)}\s*=\s*require\()\s*['"]([^'"]+)['"]""", f.nocomment)
                src_mod = im.group(1) if im else None
            if src_mod:
                base = (Path(f.rel).parent / src_mod).as_posix()
                mounts_all[re.sub(r"\.(c|m)?(j|t)s$", "", str(Path(base)))] = m.group(1)
    for r in routes:
        key = re.sub(r"\.(c|m)?(j|t)s$", "", r["file"])
        key2 = re.sub(r"/index$", "", key)
        pre = mounts_all.get(key) or mounts_all.get(key2)
        if pre and not r.get("next"):
            r["path"] = pre.rstrip("/") + ("" if r["path"] == "/" else r["path"])
    return routes


def global_auth(pr: Project) -> bool:
    """Middleware that protects every route (Next middleware with auth, Express app.use(auth))."""
    for f in pr.js():
        if re.search(r"(^|/)middleware\.(t|j)s$", f.rel) and AUTH_HINT.search(f.text):
            return True
        if re.search(r"""\b(app|server|router)\s*\.\s*use\s*\(\s*(requireAuth|authenticate\w*|authMiddleware|auth\b|verifyToken|protect|isAuthenticated|clerkMiddleware|passport\.authenticate)""", f.nocomment):
            return True
    for f in pr.py():
        if re.search(r"add_middleware\(\s*\w*(Auth|JWT|Session)\w*|before_request[\s\S]{0,400}(abort\(\s*401|login|auth)", f.text):
            return True
        if re.search(r"""FastAPI\([^)]*dependencies\s*=\s*\[[^\]]*(auth|verify|current_user|api_key)""", f.text, re.I):
            return True
        if "DEFAULT_PERMISSION_CLASSES" in f.text and "IsAuthenticated" in f.text:
            return True
    return False


def routes(pr: Project):
    rs = py_routes(pr) + js_routes(pr)
    for r in rs:
        r["norm"] = norm_path(r["path"])
    return rs

# ----------------------------------------------------------------------------- client calls and links

FETCH_CALL = re.compile(r"""\b(?:fetch|axios(?:\.(get|post|put|patch|delete|request))?|\$fetch|useFetch|useSWR|ky(?:\.(get|post|put|patch|delete))?|api\.(get|post|put|patch|delete)|http\.(get|post|put|patch|delete))\s*\(\s*(['"`])(/[^'"`\s]*)\5""")


def client_calls(pr: Project):
    out = []
    for f in pr.js():
        for m in FETCH_CALL.finditer(f.nocomment):
            path = m.group(6)
            meth = (m.group(1) or m.group(2) or m.group(3) or m.group(4) or "").upper()
            if not meth:
                close = match_close(f.nocomment, f.nocomment.find("(", m.start()))
                args = f.nocomment[m.start():close]
                mm = re.search(r"""method\s*:\s*['"`](\w+)['"`]""", args)
                meth = mm.group(1).upper() if mm else "GET"
            out.append({"file": f.rel, "line": line_of(f.text, m.start()), "path": path, "norm": norm_path(path), "method": meth})
    return out


LINK = re.compile(r"""(?:<(?:Link|NavLink|a|RouterLink|router-link)\b[^>]*?\b(?:href|to)\s*=\s*\{?\s*(['"`])(/[^'"`\s]*)\1|"""
                  r"""\b(?:router\.(?:push|replace)|navigate|redirect|permanentRedirect)\s*\(\s*(['"`])(/[^'"`\s]*)\3)""")


def page_routes(pr: Project) -> set[str] | None:
    """Known front-end page paths (Next app/pages, react-router, vue-router, file-based). None if unknown."""
    pages, known = set(), False
    for f in pr.js():
        m = re.search(r"(?:^|/)app/(.*?)/?page\.(?:t|j)sx?$", f.rel)
        if m:
            known = True
            pages.add(norm_path("/" + re.sub(r"\([^)]*\)/?", "", m.group(1))))
        m = re.search(r"(?:^|/)pages/(?!api/)(.*?)\.(?:t|j)sx?$", f.rel)
        if m and not re.search(r"(^|/)_(app|document|error)$", m.group(1)):
            known = True
            pages.add(norm_path("/" + re.sub(r"(^|/)index$", "", m.group(1))))
        for mm in re.finditer(r"""<Route\b[^>]*\bpath\s*=\s*['"{`]+([^'"`}]+)""", f.nocomment):
            known = True
            pages.add(norm_path(mm.group(1) if mm.group(1).startswith("/") else "/" + mm.group(1)))
        for mm in re.finditer(r"""\bpath\s*:\s*['"`](/?[^'"`]*)['"`]""", f.nocomment):
            if re.search(r"createBrowserRouter|createRouter|RouterModule|routes\s*[:=]", f.text):
                known = True
                p = mm.group(1)
                pages.add(norm_path(p if p.startswith("/") else "/" + p))
    for f in pr.files:
        m = re.search(r"(?:^|/)(?:src/)?routes/(.*?)/?\+page\.svelte$", f.rel)
        if m is not None:
            known = True
            pages.add(norm_path("/" + m.group(1)))
    if not known:
        return None
    pages.add("/")
    return pages


def links(pr: Project):
    out = []
    for f in pr.js():
        for m in LINK.finditer(f.nocomment):
            path = m.group(2) or m.group(4)
            out.append({"file": f.rel, "line": line_of(f.text, m.start()), "path": path, "norm": norm_path(path)})
    return out

# ----------------------------------------------------------------------------- stack


def stack(pr: Project, deps) -> dict:
    names = {d["name"].lower() for d in deps}
    fw = []
    for n, label in (("next", "Next.js"), ("react", "React"), ("vite", "Vite"), ("express", "Express"), ("fastify", "Fastify"),
                     ("hono", "Hono"), ("vue", "Vue"), ("nuxt", "Nuxt"), ("svelte", "Svelte"), ("@sveltejs/kit", "SvelteKit"),
                     ("astro", "Astro"), ("@nestjs/core", "NestJS"), ("fastapi", "FastAPI"), ("flask", "Flask"),
                     ("django", "Django"), ("streamlit", "Streamlit"), ("gradio", "Gradio"), ("prisma", "Prisma"),
                     ("@prisma/client", "Prisma"), ("drizzle-orm", "Drizzle"), ("sqlalchemy", "SQLAlchemy"),
                     ("@supabase/supabase-js", "Supabase"), ("supabase", "Supabase"), ("firebase", "Firebase"),
                     ("mongoose", "MongoDB"), ("pymongo", "MongoDB"), ("langchain", "LangChain"), ("openai", "OpenAI"),
                     ("@anthropic-ai/sdk", "Anthropic"), ("anthropic", "Anthropic"), ("ai", "Vercel AI SDK"),
                     ("llama-index", "LlamaIndex"), ("electron", "Electron"), ("expo", "Expo")):
        if n in names and label not in fw:
            fw.append(label)
    if not fw and any(f.rel.endswith("manage.py") for f in pr.py()):
        fw.append("Django")
    langs = []
    if pr.py():
        langs.append("Python")
    if pr.js():
        langs.append("TypeScript" if any(f.ext in (".ts", ".tsx") for f in pr.js()) else "JavaScript")
    return {"languages": langs, "frameworks": fw}
