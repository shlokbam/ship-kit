"""Area 3: Logic and flow (the mechanical parts). Claude traces the main user flows by reading the code."""
from __future__ import annotations

import ast
import re
import sys

from .common import S, line_of, match_close
from .inventory import path_match

A = "logic"

# ----------------------------------------------------------------------------- Python


class _AsyncVisitor(ast.NodeVisitor):
    def __init__(self, f, fs, async_names, routes_by_line):
        self.f, self.fs, self.async_names = f, fs, async_names
        self.stack = []
        self.routes_by_line = routes_by_line

    def visit_AsyncFunctionDef(self, node):
        self.stack.append(node)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node):
        self.stack.append(node)
        self.generic_visit(node)
        self.stack.pop()

    def visit_Expr(self, node):
        v = node.value
        if isinstance(v, ast.Call):
            name = v.func.attr if isinstance(v.func, ast.Attribute) else getattr(v.func, "id", None)
            full = ast.unparse(v.func)
            in_async = self.stack and isinstance(self.stack[-1], ast.AsyncFunctionDef)
            if name in self.async_names and not full.startswith(("asyncio.", "loop.", "self.loop")) and \
                    (in_async or isinstance(v.func, ast.Name)):
                self.fs.add("LOG_NOT_AWAITED", A, "critical", self.f.rel, node.lineno,
                            f"`{full}()` is async but isn't awaited",
                            "Calling an async function without `await` only creates a coroutine; the code inside never runs "
                            "(Python prints \"coroutine was never awaited\").",
                            f"Write `await {full}(...)`, or schedule it with asyncio.create_task(...) if it should run in the background.",
                            evidence=self.f.lines[node.lineno - 1])
            if full in ("asyncio.sleep",) and in_async:
                self.fs.add("LOG_NOT_AWAITED", A, "warn", self.f.rel, node.lineno, "`asyncio.sleep()` isn't awaited",
                            "Without await it doesn't wait at all.", "Write `await asyncio.sleep(...)`.")
        self.generic_visit(node)

    def visit_Call(self, node):
        if self.stack and isinstance(self.stack[-1], ast.AsyncFunctionDef):
            full = ast.unparse(node.func)
            if full == "time.sleep":
                self.fs.add("LOG_BLOCKING_IN_ASYNC", A, "warn", self.f.rel, node.lineno, "`time.sleep()` inside an async function",
                            "It freezes the whole server for that long, so every other request waits too.",
                            "Use `await asyncio.sleep(...)`.")
            elif re.match(r"^requests\.(get|post|put|patch|delete|request)$", full):
                self.fs.add("LOG_BLOCKING_IN_ASYNC", A, "warn", self.f.rel, node.lineno, f"`{full}()` inside an async function",
                            "`requests` blocks, so while it waits the whole server stops answering other requests.",
                            "Use httpx.AsyncClient (await client.get(...)), or make the route a plain `def` so it runs in a thread.")
        self.generic_visit(node)


def required_python(pr):
    for rel, t in pr.configs.items():
        m = re.search(r"""requires-python\s*=\s*["'][^"']*?>=?\s*(\d+)\.(\d+)""", t) if rel.endswith("pyproject.toml") else None
        if m:
            return int(m.group(1)), int(m.group(2))
        if rel.endswith((".python-version", "runtime.txt")):
            m = re.search(r"(\d+)\.(\d+)", t)
            if m:
                return int(m.group(1)), int(m.group(2))
    return None


def python(pr, fs, routes, notes=None):
    async_names = set()
    trees = {}
    newer = []
    for f in pr.py():
        try:
            trees[f.rel] = ast.parse(f.text)
        except SyntaxError as e:
            need = required_python(pr)
            here = sys.version_info[:2]
            if need and need > here:
                newer.append(f.rel)
                continue
            fs.add("LOG_SYNTAX_ERROR", A, "warn", f.rel, e.lineno, "File doesn't parse",
                   f"Python {here[0]}.{here[1]} (the version this audit used) can't read it: {e.msg}. If your project runs on a "
                   "newer Python that allows this syntax it's fine; otherwise the file can't run at all.",
                   "Check which Python the project targets; fix the syntax if it's older.", confidence="check")
            continue
        for node in ast.walk(trees[f.rel]):
            if isinstance(node, ast.AsyncFunctionDef):
                async_names.add(node.name)
    # names also defined as plain def somewhere are ambiguous: skip them
    for t in trees.values():
        for node in ast.walk(t):
            if isinstance(node, ast.FunctionDef) and node.name in async_names:
                async_names.discard(node.name)
    if newer and notes is not None:
        need = required_python(pr)
        notes.append(f"{len(newer)} Python file(s) use syntax newer than the Python this audit ran on (project needs "
                     f"{need[0]}.{need[1]}+), so their code checks were skipped: {', '.join(newer[:4])}.")
    for f in pr.py():
        if f.rel not in trees or f.skip:
            continue
        tree = trees[f.rel]
        _AsyncVisitor(f, fs, async_names, {}).visit(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                body = node.body
                swallow = len(body) == 1 and (isinstance(body[0], ast.Pass) or
                                              (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)) or
                                              isinstance(body[0], ast.Continue))
                broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException"))
                if swallow and broad:
                    fallback = isinstance(body[0], ast.Continue)  # try the next option in a loop: deliberate
                    fs.add("LOG_SWALLOWED_ERROR", A, "polish" if fallback else "warn", f.rel, node.lineno,
                           "Errors are skipped in a loop without a log" if fallback else "Errors are caught and silently ignored",
                           "When something fails here nothing is logged and nothing tells the user, so bugs look like "
                           "\"it just doesn't work\".",
                           "Log the error (logger.exception(...)) and return or raise something the caller can handle.",
                           evidence=f.lines[node.lineno - 1])
                elif node.type is None and not swallow:
                    fs.add("LOG_BARE_EXCEPT", A, "polish", f.rel, node.lineno, "Bare `except:` catches everything",
                           "It also catches Ctrl+C and system exits, and hides the real error type.",
                           "Catch `Exception` (or the specific error) instead.")
            if isinstance(node, ast.Call):
                full = ast.unparse(node.func)
                if re.match(r"^requests\.(get|post|put|patch|delete|head|request)$", full) and \
                        not any(k.arg == "timeout" for k in node.keywords) and not any(isinstance(k, ast.keyword) and k.arg is None for k in node.keywords):
                    fs.add("LOG_NO_TIMEOUT", A, "warn" if f.rel in {r["file"] for r in routes} else "polish", f.rel, node.lineno,
                           f"`{full}()` has no timeout",
                           "`requests` waits forever by default; if the other server hangs, this request (and the user) hangs too.",
                           "Add timeout=10 (seconds) or whatever fits.", evidence=f.lines[node.lineno - 1])

# ----------------------------------------------------------------------------- JavaScript

ASYNC_DEF = re.compile(r"""\basync\s+function\s*\*?\s*([A-Za-z_$][\w$]*)|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*async\b|^\s*(?:static\s+|public\s+|private\s+)?async\s+([A-Za-z_$][\w$]*)\s*\(""", re.M)
SYNC_DEF = re.compile(r"""(?<!async\s)\bfunction\s+([A-Za-z_$][\w$]*)|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?!async\b)(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>""")
KNOWN_ASYNC_CALL = r"(?:fetch|axios(?:\.\w+)?|prisma\.\w+\.\w+|supabase\.from\([^)]*\)\.\w+|db\.\w+|\w+\.save|mongoose\.connect|\w+Model\.\w+)"


def js(pr, fs):
    async_names, sync_names, self_handled = set(), set(), set()
    for f in pr.js():
        if f.skip:
            continue
        for m in ASYNC_DEF.finditer(f.blank):
            name = next(g for g in m.groups() if g)
            async_names.add(name)
            brace = f.blank.find("{", m.end())
            if 0 <= brace < m.end() + 300:
                body = f.blank[brace:match_close(f.blank, brace)]
                if re.search(r"\btry\s*\{|\.catch\(", body):
                    self_handled.add(name)
        for m in SYNC_DEF.finditer(f.blank):
            sync_names.add(next(g for g in m.groups() if g))
    async_names -= sync_names
    async_names -= {"main", "handler", "GET", "POST", "PUT", "PATCH", "DELETE", "middleware", "default", "load", "action",
                    "loader", "generateMetadata", "generateStaticParams", "getServerSideProps", "getStaticProps", "bootstrap", "start", "run", "init"}
    for f in pr.js():
        if f.skip:
            continue
        b = f.blank
        # names this file gets from somewhere else (destructured params/values, package imports) are not our async defs
        local_async = {next(g for g in m.groups() if g) for m in ASYNC_DEF.finditer(b)}
        bound = set()
        for m in re.finditer(r"\{([^{}]*)\}\s*(?:\)|=|:)", b):
            bound |= {x.split(":")[-1].split("=")[0].strip() for x in m.group(1).split(",")}
        for m in re.finditer(r"""import\s*\{([^}]*)\}\s*from\s*['"](?![./@]/|\.)([^'"]+)['"]""", f.nocomment):
            bound |= {x.split(" as ")[-1].strip() for x in m.group(1).split(",")}
        file_async = (async_names - bound) | local_async
        # un-awaited calls of async functions used as statements
        if file_async:
            pat = re.compile(r"(^|[;{}]\s*|\n\s*)((?:this\.|[A-Za-z_$][\w$]*\.)?(" + "|".join(map(re.escape, sorted(file_async))) + r"))\s*\(", re.M)
            for m in pat.finditer(b):
                start = m.start(2)
                pre = b[max(0, start - 30):start]
                if re.search(r"(await|return|yield|=|=>|\(|,|\?|:|&&|\|\||void|new|export|function|async)\s*$", pre):
                    continue
                close = match_close(b, b.find("(", start))
                after = b[close + 1:close + 40]
                if re.match(r"\s*\.(then|catch|finally)\b", after) or re.match(r"\s*(\{|=>)", after):
                    continue
                # in browser code, firing an async call from a handler is normal if the function handles its own errors
                if f._client and m.group(3) in self_handled:
                    continue
                # a top-level call that starts a script (main(); run();) is how scripts start
                if b[:start].count("{") - b[:start].count("}") <= 0:
                    continue
                fs.add("LOG_NOT_AWAITED", A, "polish" if f._client else "warn", f.rel, line_of(f.text, start),
                       f"`{m.group(2)}()` is async but nothing waits for it",
                       "The next lines run before it finishes, and if it fails the error is lost (an unhandled rejection).",
                       f"Add `await` (inside an async function), or `.catch(...)` if it should run in the background.",
                       evidence=f.lines[line_of(f.text, start) - 1], confidence="check")
        for m in re.finditer(r"\.forEach\s*\(\s*async\b", b):
            fs.add("LOG_FOREACH_ASYNC", A, "warn", f.rel, line_of(f.text, m.start()), "`forEach(async ...)` doesn't wait",
                   "forEach ignores the promises, so the code after it runs before any item is done, and errors are lost.",
                   "Use `for (const x of items) { await ... }`, or `await Promise.all(items.map(async ...))`.",
                   evidence=f.lines[line_of(f.text, m.start()) - 1])
        for m in re.finditer(r"\bcatch\s*(\(\s*[\w$]*\s*\))?\s*\{", b):
            body_end = match_close(b, b.find("{", m.start()))
            body = b[b.find("{", m.start()) + 1:body_end].strip()
            if re.search(r"//|/\*", f.text[b.find("{", m.start()):body_end]):
                continue  # a comment in the catch means it's ignored on purpose
            if body == "" or re.fullmatch(r"(console\.(log|error|warn)\([^;]*\);?\s*)", body):
                # what was tried? Swallowing a failed save or request matters; a failed analytics ping doesn't
                try_at = b.rfind("try", 0, m.start())
                tried = b[try_at:m.start()] if try_at >= 0 and m.start() - try_at < 3000 else ""
                data_op = re.search(r"\b(await|fetch|axios|query|save|insert|update|delete|post|put|set[A-Z]\w*|JSON\.parse|localStorage|supabase|prisma|db\.)", tried)
                fs.add("LOG_SWALLOWED_ERROR", A, "warn" if body == "" and data_op else "polish", f.rel, line_of(f.text, m.start()),
                       "Error caught and " + ("ignored" if body == "" else "only logged to the console"),
                       "The user gets no message and the app carries on as if it worked.",
                       "Show an error state or message, and/or rethrow so the caller knows.",
                       evidence=f.lines[line_of(f.text, m.start()) - 1])
        # fetch response used without checking ok/status
        for m in re.finditer(r"\bawait\s+fetch\s*\(", b):
            close = match_close(b, b.find("(", m.start() + 5))
            seg_end = min(len(b), close + 600)
            seg = b[close:seg_end]
            fn_rest = seg.split("\n}\n")[0]
            if re.search(r"\.json\(\)", fn_rest) and not re.search(r"\b(ok|status|statusText)\b|raise_for_status|throwOnError|!res|!response", fn_rest):
                fs.add("LOG_FETCH_NO_STATUS", A, "polish", f.rel, line_of(f.text, m.start()),
                       "The response is used without checking it succeeded",
                       "A 404 or 500 is treated like success, so the page shows wrong data or crashes on `.json()`.",
                       "Check `if (!res.ok) throw new Error(...)` before reading the body, and show an error state.",
                       evidence=f.lines[line_of(f.text, m.start()) - 1])


def endpoints(pr, fs, routes, calls):
    """Front-end calls to API paths that no route serves (only when the repo contains the API)."""
    if not routes or not calls:
        return
    api_prefixes = {"/" + r["norm"].strip("/").split("/")[0] for r in routes if r["norm"] != "/"}
    has_proxy = any(re.search(r"\b(rewrites|proxy)\b", t) for rel, t in pr.configs.items() if re.search(r"(next|vite|vue|nuxt)\.config|vercel\.json|netlify\.toml|package\.json", rel))
    used = set()
    for c in calls:
        matches = [r for r in routes if path_match(r["norm"], c["norm"])]
        if not matches:
            first = "/" + c["norm"].strip("/").split("/")[0]
            if first not in api_prefixes and has_proxy:
                continue
            if first not in api_prefixes and not c["norm"].startswith("/api"):
                continue
            fs.add("LOG_MISSING_ENDPOINT", A, "critical", c["file"], c["line"], f"Calls `{c['method']} {c['path']}`, which doesn't exist",
                   "No route in this project serves that path, so this request always fails (404).",
                   "Point it at the right route, or add the missing route.", confidence="check")
            continue
        ok = [r for r in matches if c["method"] in r["methods"] or "ANY" in r["methods"] or (c["method"] == "HEAD" and "GET" in r["methods"])]
        for r in matches:
            used.add((r["file"], r["line"]))
        if not ok:
            have = sorted({m for r in matches for m in r["methods"]})
            fs.add("LOG_WRONG_METHOD", A, "critical", c["file"], c["line"],
                   f"Sends {c['method']} to `{c['path']}`, which only accepts {', '.join(have)}",
                   "The request fails with 405 Method Not Allowed.", f"Use {have[0]}, or add a {c['method']} handler.", confidence="check")
    dynamic = sum(len(re.findall(r"""\b(?:fetch|axios(?:\.\w+)?|ky(?:\.\w+)?)\s*\(\s*(?![\'"]|`/)""", f.blank)) for f in pr.js() if not f.skip)
    if any(r["norm"].startswith("/api") for r in routes) and calls and not dynamic:
        for r in routes:
            if (r["file"], r["line"]) in used or not r["norm"].startswith("/api") or r.get("router") == "app" and r["norm"] == "/":
                continue
            if re.search(r"(?i)webhook|cron|health|auth|callback|stripe|og|sitemap|robots|docs", r["path"]):
                continue
            fs.add("LOG_UNUSED_ROUTE", A, "polish", r["file"], r["line"], f"`{'/'.join(r['methods'])} {r['path']}` is never called by the front end",
                   "Unused endpoints are extra attack surface and extra code to keep working.",
                   "Remove it if nothing outside this repo calls it.", confidence="check")


def run(pr, fs, routes, calls, notes=None):
    python(pr, fs, routes, notes)
    js(pr, fs)
    endpoints(pr, fs, routes, calls)
