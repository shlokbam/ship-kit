"""Shared pieces for Vibe Code Auditor: the project index, masking, and the rule table.

Read-only. Secret files (.env, keys, credentials) are never opened: only their names are noted.
"""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "1.0.0"  # Ship It

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next", ".nuxt",
             "site-packages", ".tox", ".mypy_cache", ".pytest_cache", "coverage", ".turbo", "out", ".cache",
             "vendor", ".vercel", ".output", ".svelte-kit", "bower_components", ".idea", ".vscode", "target",
             ".expo", "android", "ios", ".parcel-cache", "storybook-static", "htmlcov", ".ruff_cache", ".gradle"}
# real secret files: never opened. Example files (.env.example and friends) are read for variable NAMES only.
ENV_EXAMPLE = re.compile(r"^\.env([.\-_][\w-]+)*[.\-_](example|sample|template|dist|defaults|tmpl|tpl)$|^(example|sample|template)\.env$|\.env\.example$", re.I)
SECRET_FILE = re.compile(r"(^\.env($|\.)|^\.env$|\.pem$|\.key$|\.p12$|\.pfx$|\.jks$|\.keystore$|^id_(rsa|ed25519|ecdsa)"
                         r"|secret|credential|\.netrc$|\.npmrc$|\.pypirc$|service[-_]?account.*\.json$)", re.I)
PY_EXT = {".py"}
JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
WEB_EXT = {".vue", ".svelte", ".astro", ".html", ".htm"}
TEMPLATE_EXT = {".html", ".htm", ".jinja", ".jinja2", ".j2", ".hbs", ".ejs"}
MAX_FILE_BYTES = 1_500_000

# ----------------------------------------------------------------------------- masking

KEY_PATTERNS = [
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}")),
    ("OpenRouter key", re.compile(r"sk-or-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI key", re.compile(r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}")),
    ("Stripe secret key", re.compile(r"\b[rs]k_live_[A-Za-z0-9]{16,}")),
    ("Stripe test key", re.compile(r"\b[rs]k_test_[A-Za-z0-9]{16,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
    ("Groq key", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{20,}")),
    ("AWS access key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}")),
    ("SendGrid key", re.compile(r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}")),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("Database URL with password", re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s:/@'\"`]+:[^\s@'\"`]{3,}@[^\s'\"`]+")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}")),
    ("Bearer token", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{24,}")),
]
GENERIC_SECRET = re.compile(
    r"""(?ix)\b([a-z0-9_]*(?:secret|passw(?:or)?d|pwd|api[_-]?key|apikey|access[_-]?token|auth[_-]?token|private[_-]?key|
    client[_-]?secret|token)[a-z0-9_]*)\b["']?\s*(?:=|:|=>)\s*["'`]([^"'`\s]{8,})["'`]""")
PLACEHOLDER_VALUE = re.compile(
    r"(?i)^(your[-_ ]|<|\{|\$\{|xxx|\*\*\*|changeme|change[-_]me|example|sample|placeholder|dummy|test|fake|todo|"
    r"replace|insert|enter[-_]|put[-_]|none$|null$|undefined$|false$|true$|secret$|password$|process\.env|os\.environ|"
    r"env\(|getenv)|^[x*.\-_]+$|^(sk|pk)[-_](test|live)?[-_]?x+")


def mask(text):
    if not isinstance(text, str):
        return text
    for _, pat in KEY_PATTERNS:
        text = pat.sub("[KEY MASKED]", text)
    text = GENERIC_SECRET.sub(lambda m: m.group(0).replace(m.group(2), "[MASKED]")
                              if not PLACEHOLDER_VALUE.search(m.group(2)) else m.group(0), text)
    return text


def entropy(s: str) -> float:
    import math
    if not s:
        return 0.0
    counts = {c: s.count(c) for c in set(s)}
    return -sum(n / len(s) * math.log2(n / len(s)) for n in counts.values())

# ----------------------------------------------------------------------------- comment / string blanking


def blank_js(src: str, keep_strings=False) -> str:
    """Replace JS/TS comments (and string contents unless keep_strings) with spaces, keeping offsets and newlines."""
    out, i, n = list(src), 0, len(src)
    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
        elif c == "/" and _regex_can_start(src, i):
            # a regex literal: skip to its closing slash (respecting escapes and [...] classes) so quotes inside it
            # are not taken for strings
            j, in_class = i + 1, False
            while j < n and src[j] != "\n":
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                j += 1
            if j < n and src[j] == "/":
                if not keep_strings:
                    for k in range(i + 1, j):
                        out[k] = " "
                i = j + 1
                while i < n and src[i].isalpha():
                    i += 1
            else:
                i += 1
        elif c in "'\"`":
            j, depth = i + 1, 0
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if c == "`" and src[j] == "$" and j + 1 < n and src[j + 1] == "{":
                    depth += 1
                    j += 2
                    continue
                if c == "`" and depth and src[j] == "}":
                    depth -= 1
                    j += 1
                    continue
                if src[j] == c and not depth:
                    break
                if src[j] == "\n" and c != "`":
                    break
                j += 1
            if not keep_strings:
                for k in range(i + 1, min(j, n)):
                    if out[k] != "\n":
                        out[k] = " "
            i = j + 1
        else:
            i += 1
    return "".join(out)


_REGEX_PREV_KW = ("return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw", "yield", "await")


def _regex_can_start(src: str, i: int) -> bool:
    """Is the '/' at i the start of a regex literal (not division)? Decided by what comes before it."""
    if i + 1 < len(src) and src[i + 1] in "/*":
        return False
    k = i - 1
    while k >= 0 and src[k] in " \t":
        k -= 1
    if k < 0 or src[k] == "\n":
        return True
    prev = src[k]
    if prev in "(,=:[!&|?{};+-*%<>~^":
        return True
    if prev.isalpha() or prev == "_":
        w = k
        while w >= 0 and (src[w].isalnum() or src[w] in "_$"):
            w -= 1
        return src[w + 1:k + 1] in _REGEX_PREV_KW
    return False


def blank_js_comments(src: str) -> str:
    return blank_js(src, keep_strings=True)


def blank_py_comments(src: str) -> str:
    """Remove # comments (outside strings) keeping offsets. Good enough for line scans."""
    out = []
    for line in src.split("\n"):
        q, res = None, line
        for i, ch in enumerate(line):
            if q:
                if ch == q:
                    q = None
            elif ch in "'\"":
                q = ch
            elif ch == "#":
                res = line[:i] + " " * (len(line) - i)
                break
        out.append(res)
    return "\n".join(out)


def line_of(src: str, pos: int) -> int:
    return src.count("\n", 0, pos) + 1


def match_close(s: str, open_pos: int) -> int:
    pairs = {"(": ")", "[": "]", "{": "}"}
    o = s[open_pos]
    c, depth = pairs[o], 0
    for i in range(open_pos, len(s)):
        if s[i] == o:
            depth += 1
        elif s[i] == c:
            depth -= 1
            if depth == 0:
                return i
    return len(s) - 1

# ----------------------------------------------------------------------------- project index


@dataclass
class SrcFile:
    rel: str
    path: Path
    ext: str
    text: str
    lines: list = field(default_factory=list)
    _blank: str | None = None
    _blank_c: str | None = None

    @property
    def is_py(self):
        return self.ext in PY_EXT

    @property
    def is_js(self):
        return self.ext in JS_EXT or self.ext in {".vue", ".svelte", ".astro"}

    @property
    def blank(self) -> str:
        """Code with comments and string contents blanked (JS) or comments blanked (Python)."""
        if self._blank is None:
            self._blank = blank_js(self.text) if self.is_js else blank_py_comments(self.text)
        return self._blank

    @property
    def nocomment(self) -> str:
        """Code with comments blanked but strings kept."""
        if self._blank_c is None:
            self._blank_c = blank_js_comments(self.text) if self.is_js else blank_py_comments(self.text)
        return self._blank_c

    @property
    def is_test(self) -> bool:
        r = self.rel.replace("\\", "/").lower()
        return bool(re.search(r"(^|/)(tests?|__tests__|spec|e2e|cypress|playwright|fixtures?|mocks?|__mocks__|"
                              r"stories|storybook|examples?|scripts?/seed|seeds?)(/|$)|\.(test|spec|stories)\.\w+$|"
                              r"(^|/)test_[^/]*\.py$|_test\.py$|conftest\.py$|\.(mock|mocks|fixture|fixtures)\.\w+$", r))

    @property
    def is_generated(self) -> bool:
        r = self.rel.replace("\\", "/").lower()
        if re.search(r"\.(gen|generated|g|pb|pb2)\.\w+$|_pb2\.py$|(^|/)(__generated__|generated|gen|codegen|alembic/versions|migrations)(/|$)|\.min\.js$", r):
            return True
        head = self.text[:600]
        return bool(re.search(r"(?i)(auto-?generated|@generated|do not edit|generated by|this file was generated|code generated)", head))

    @property
    def skip(self) -> bool:
        """Tests and generated code: only scanned for secrets."""
        return self.is_test or self.is_generated

    @property
    def is_client(self) -> bool:
        """Code that ends up in the browser."""
        return self._client

    _client: bool = False


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.files: list[SrcFile] = []
        self.secret_files: list[str] = []      # names only, never opened
        self.env_examples: list[str] = []
        self.all_paths: set[str] = set()       # every path (files + dirs), relative, posix
        self.configs: dict[str, str] = {}      # small config / doc files: rel -> text
        self.package_jsons: dict[str, dict] = {}
        self.parse_errors: list[str] = []
        self.git = (root / ".git").exists()
        self._walk()
        self._mark_client()

    def _walk(self):
        import json
        root = self.root
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not (d.startswith(".") and d not in {".github"}))
            rd = Path(dirpath).relative_to(root).as_posix()
            if rd != ".":
                self.all_paths.add(rd)
            for f in sorted(filenames):
                p = Path(dirpath) / f
                rel = p.relative_to(root).as_posix()
                self.all_paths.add(rel)
                if ENV_EXAMPLE.search(f):
                    self.env_examples.append(rel)
                    continue
                if SECRET_FILE.search(f):
                    self.secret_files.append(rel)
                    continue
                ext = p.suffix.lower()
                try:
                    size = p.stat().st_size
                except OSError:
                    continue
                if size > MAX_FILE_BYTES:
                    continue
                low = f.lower()
                is_code = ext in PY_EXT or ext in JS_EXT or ext in WEB_EXT or ext in TEMPLATE_EXT
                is_cfg = (low in {"package.json", "requirements.txt", "pyproject.toml", "pipfile", "setup.py", "setup.cfg",
                                  "tsconfig.json", "jsconfig.json", "vercel.json", "netlify.toml", "dockerfile",
                                  "docker-compose.yml", "docker-compose.yaml", "procfile", ".gitignore", "license",
                                  "license.md", "license.txt", "manage.py", "next.config.js", "next.config.mjs",
                                  "next.config.ts", "vite.config.ts", "vite.config.js", "nuxt.config.ts", "makefile",
                                  "environment.yml", "runtime.txt", ".python-version", "app.json", "render.yaml",
                                  "fly.toml", "railway.json", "requirements-dev.txt", ".nvmrc"}
                          or re.match(r"requirements[-_.\w]*\.txt$", low) or low.startswith("readme")
                          or re.search(r"\.(config|rc)\.(c|m)?(js|ts|json)$", low) or low.startswith(".eslintrc")
                          or low.startswith(".prettierrc") or low.startswith("babel.config") or ext in {".md", ".mdx", ".toml", ".yml", ".yaml", ".prisma", ".css", ".scss", ".sass", ".less"})
                if not (is_code or is_cfg):
                    continue
                try:
                    text = p.read_text(errors="replace")
                except OSError:
                    continue
                if is_cfg and not is_code:
                    if ext in {".md", ".mdx"} and not low.startswith("readme") and "/" in rel and size > 200_000:
                        continue
                    self.configs[rel] = text
                    if low == "package.json":
                        try:
                            self.package_jsons[rel] = json.loads(text)
                        except ValueError:
                            self.parse_errors.append(f"{rel}: not valid JSON")
                    if ext not in {".js", ".ts", ".mjs", ".cjs"}:
                        continue
                sf = SrcFile(rel, p, ext, text, text.split("\n"))
                self.files.append(sf)

    # which JS files run in the browser
    def _mark_client(self):
        has_next = any("next" in (pj.get("dependencies") or {}) for pj in self.package_jsons.values())
        for f in self.files:
            if not f.is_js:
                continue
            r = f.rel
            head = f.text[:400]
            server_path = re.search(r"(^|/)(api|server|backend|routes|controllers|middleware|functions|lambda|workers?|"
                                    r"lib/server|server-only|scripts|bin)(/|$)|(^|/)route\.(t|j)sx?$|\.server\.\w+$|"
                                    r"(^|/)(server|app|index|main)\.(c|m)?(j|t)s$|(^|/)middleware\.(t|j)s$", r)
            if re.search(r"""^\s*['"]use client['"]""", head, re.M):
                f._client = True
            elif re.search(r"""^\s*['"]use server['"]""", head, re.M) or re.search(r"""import\s+['"]server-only['"]""", f.text):
                f._client = False
            elif has_next and re.search(r"(^|/)(app|pages)/", r) and not re.search(r"(^|/)pages/api/|(^|/)route\.(t|j)sx?$", r):
                # Next: pages/ and components that import hooks are client; plain app/ server components are not
                f._client = bool(re.search(r"(^|/)pages/", r) or re.search(r"\buse(State|Effect|Ref|Reducer|Context)\s*\(", f.text))
            elif f.ext in {".jsx", ".tsx", ".vue", ".svelte"} and not server_path:
                f._client = True
            elif re.search(r"(^|/)(src|client|frontend|web|public|static|components|hooks|pages|views)(/|$)", r) and not server_path \
                    and not re.search(r"\brequire\(\s*['\"](express|fs|http|path)['\"]|from\s+['\"](express|fs|node:)", f.text):
                f._client = True
            browser_dir = re.search(r"(^|/)(static|public|client|frontend|web|www|assets|js)(/|$)", r)
            node_only = re.search(r"\brequire\(\s*['\"](express|fs|http|path|child_process)['\"]|from\s+['\"](express|fs|node:|child_process)", f.text)
            if re.search(r"\bdocument\.|\bwindow\.|localStorage|addEventListener\(", f.blank) and (not server_path or browser_dir) and not node_only:
                f._client = True

    # helpers
    def exists(self, rel: str) -> bool:
        return rel.strip("/") in self.all_paths

    def find_files(self, pattern: str) -> list[str]:
        return [p for p in self.all_paths if fnmatch.fnmatch(p, pattern)]

    def py(self):
        return [f for f in self.files if f.is_py]

    def js(self):
        return [f for f in self.files if f.is_js]

    def readme(self) -> tuple[str, str] | None:
        cands = sorted((r for r in self.configs if re.match(r"readme(\.\w+)?$", Path(r).name, re.I)),
                       key=lambda r: (r.count("/"), len(r)))
        return (cands[0], self.configs[cands[0]]) if cands else None

    def gitignore_patterns(self) -> list[str]:
        pats = []
        for rel, text in self.configs.items():
            if Path(rel).name == ".gitignore":
                base = str(Path(rel).parent.as_posix())
                for ln in text.splitlines():
                    ln = ln.strip()
                    if ln and not ln.startswith("#"):
                        pats.append((base, ln))
        return pats

    def is_ignored(self, rel: str) -> bool:
        """Approximate .gitignore check (last match wins, ! negates)."""
        name = Path(rel).name
        ignored = False
        for base, pat in self.gitignore_patterns():
            neg = pat.startswith("!")
            p = pat[1:] if neg else pat
            p = p.rstrip("/")
            target = rel if base == "." else (rel[len(base) + 1:] if rel.startswith(base + "/") else None)
            if target is None:
                continue
            if p.startswith("/"):
                hit = fnmatch.fnmatch(target, p[1:])
            elif "/" in p:
                hit = fnmatch.fnmatch(target, p) or fnmatch.fnmatch(target, "*/" + p)
            else:
                hit = fnmatch.fnmatch(name, p) or any(fnmatch.fnmatch(part, p) for part in target.split("/")[:-1])
            if hit:
                ignored = not neg
        return ignored

    def git_tracked(self, rel: str) -> bool | None:
        if not self.git:
            return None
        try:
            r = subprocess.run(["git", "-C", str(self.root), "ls-files", "--error-unmatch", rel],
                               capture_output=True, text=True, timeout=15)
            return r.returncode == 0
        except Exception:
            return None

    def git_ever_committed(self, rel: str) -> bool | None:
        if not self.git:
            return None
        try:
            r = subprocess.run(["git", "-C", str(self.root), "log", "--all", "--format=%h", "-1", "--", rel],
                               capture_output=True, text=True, timeout=30)
            return bool(r.stdout.strip()) if r.returncode == 0 else None
        except Exception:
            return None

# ----------------------------------------------------------------------------- findings

AREAS = {
    "security": ("Security", 3),
    "packages": ("Fake packages", 3),
    "logic": ("Logic and flow", 3),
    "completeness": ("Completeness", 3),
    "ai": ("AI-call safety", 3),
    "deps": ("Dependencies and config", 2),
    "docs": ("README and docs", 2),
    "quality": ("Code quality", 1),
}
SEV = {"critical": "🔴", "warn": "🟡", "polish": "🟢"}
AUDIENCES = ("demo", "real", "sensitive")


class Findings:
    def __init__(self, audience: str):
        assert audience in AUDIENCES
        self.audience = audience
        self.items: list[dict] = []
        self._seen = set()

    def add(self, rule: str, area: str, sev, file: str | None, line: int | None, title: str, why: str, fix: str,
            evidence: str | None = None, confidence: str = "sure", fixable: str | None = None, key=None, **extra):
        """sev: one severity, or a dict {demo, real, sensitive}."""
        if isinstance(sev, dict):
            sev = sev[self.audience]
        if sev is None:
            return None
        k = key or (rule, file, line)
        if k in self._seen:
            return None
        self._seen.add(k)
        item = {"id": None, "rule": rule, "area": area, "severity": sev, "file": file, "line": line,
                "title": mask(title), "why": mask(why), "fix": mask(fix),
                "evidence": mask(evidence.strip()[:200]) if evidence else None,
                "confidence": confidence, "fixable": fixable}
        item.update({k2: (mask(v) if isinstance(v, str) else v) for k2, v in extra.items()})
        self.items.append(item)
        return item

    def finalize(self):
        order = {"critical": 0, "warn": 1, "polish": 2}
        area_order = list(AREAS)
        self.items.sort(key=lambda f: (order[f["severity"]], area_order.index(f["area"]), f["file"] or "", f["line"] or 0))
        for i, f in enumerate(self.items, 1):
            f["id"] = f"F{i}"
        return self.items


def S(demo, real, sensitive=None):
    """Severity by audience."""
    return {"demo": demo, "real": real, "sensitive": sensitive if sensitive is not None else real}
