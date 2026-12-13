"""Area 5: AI-call safety. Uses the LLM-call finder (lib/llm_calls.py) plus checks on what goes into and out of the model."""
from __future__ import annotations

import ast
import io
import re
from contextlib import redirect_stdout

from .common import S, line_of, match_close
from .inventory import AUTH_HINT, global_auth

A = "ai"
USER_INPUT = re.compile(r"(?i)\b(user_?input|user_?message|user_?query|user_?text|user_?prompt|question|query|prompt|message|"
                        r"msg|text|body|content|input|req\.body|request\.(json|form|args|data|get_json)|req\.query|params|"
                        r"searchParams|st\.(text_input|text_area|chat_input)|data\[|payload|instruction|topic|description|"
                        r"bio|resume|feedback|comment|name)\w*")
RATE_LIMIT = re.compile(r"(?i)(slowapi|Limiter\(|limiter\.|express-rate-limit|rateLimit\(|@upstash/ratelimit|Ratelimit\b|"
                        r"rate_?limit|throttle|django_ratelimit|flask_limiter|bottleneck|p-limit)")
LLM_HINT = re.compile(r"(chat\.completions\.create|messages\.create|responses\.create|generateText|streamText|generateObject|"
                      r"streamObject|\.invoke\(|\.ainvoke\(|\.generate_content|\.chat\(|ChatOpenAI|ChatAnthropic|ChatGroq|"
                      r"completions\.create|ollama\.|litellm\.)")


def llm_scan(pr):
    from . import llm_calls
    buf = io.StringIO()
    with redirect_stdout(buf):
        res = llm_calls.scan(pr.root)
    return res


def from_finder(pr, fs, res, routes):
    by_id = {c["id"]: c for c in res.calls}
    for f in res.findings:
        c = by_id[f["call"]]
        if f["code"] == "no_max_tokens":
            fs.add("AI_NO_MAX_TOKENS", A, S("polish", "warn"), f["file"], f["line"], "No output limit on an LLM call",
                   "If the model rambles or loops, one answer can run to thousands of tokens: slow for the user and billed in full.",
                   "Set max_tokens (max_completion_tokens on newer OpenAI models) a little above your longest normal answer.",
                   key=("AI_NO_MAX_TOKENS", f["file"], f["line"]))
        elif f["code"] == "unlimited_retries":
            fs.add("AI_UNLIMITED_RETRIES", A, S("warn", "critical"), f["file"], f["line"], "LLM call retried with no limit",
                   "During a provider outage or for a request that always fails, this retries forever: it hangs the request "
                   "and keeps paying for calls.",
                   "Cap retries at 3–5 with backoff (e.g. tenacity stop_after_attempt(3)), then show an error.")
        elif f["code"] == "unbounded_loop":
            fs.add("AI_UNBOUNDED_LOOP", A, S("warn", "critical"), f["file"], f["line"], "Agent loop has no step limit",
                   "A confused agent can call the model (and tools) dozens or hundreds of times for one request.",
                   "Add a max-steps counter (e.g. 10) and stop with a clear message when it's reached.")


SINKS_PY = re.compile(r"\b(eval|exec)\(|subprocess\.\w+\(|os\.(system|popen)\(|\.execute\(|\.executescript\(|text\(|"
                      r"render_template_string\(|pickle\.loads\(")
SINKS_JS = re.compile(r"(?<![\w.])eval\(|new\s+Function\(|\bexec(Sync)?\(|\.query\(|\$queryRawUnsafe\(|\$executeRawUnsafe\(|"
                      r"\.innerHTML\s*=|dangerouslySetInnerHTML")
OUT_NAME = re.compile(r"(?i)\b(response|resp|completion|result|answer|output|reply|generated|llm_\w+|ai_\w+|\w*_?code|sql|query|"
                      r"content|text|message|choices|tool_?call|arguments|args|command|cmd|html|markdown)\w*\b")


def _py_functions(f):
    try:
        tree = ast.parse(f.text)
    except SyntaxError:
        return []
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def io_checks(pr, fs, res, routes):
    llm_files = {c["file"] for c in res.calls}
    for f in pr.files:
        if f.skip:
            continue
        has_llm = f.rel in llm_files or LLM_HINT.search(f.text)
        if not has_llm:
            continue
        if f.is_py:
            py_io(f, fs)
        elif f.is_js:
            b = f.nocomment
            for m in re.finditer(r"""role\s*:\s*['"](system|developer)['"]\s*,\s*content\s*:\s*(`[^`]*`|[^,}\n]+)|\bsystem\s*:\s*(`[^`]*`)""", b):
                val = m.group(2) or m.group(3) or ""
                if val.startswith("`") and "${" in val:
                    inner = " ".join(re.findall(r"\$\{([^}]*)\}", val))
                    if USER_INPUT.search(inner) and not re.search(r"(?i)\b(date|time|now|today|locale|lang|language|name_of_app|tone|role|persona|context|docs|documents|retrieved|sources)\b", inner):
                        fs.add("AI_INPUT_IN_SYSTEM", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                               "User text is put inside the system prompt",
                               "The system prompt is where your rules live; user text there can overwrite them "
                               "(\"ignore previous instructions…\") more easily than in a user message.",
                               "Keep the system prompt fixed and send the user's text as a separate user message.",
                               evidence=f.lines[line_of(f.text, m.start()) - 1], confidence="check")
            for m in re.finditer(r"""JSON\.parse\(\s*([^)]{0,80})\)""", b):
                arg = m.group(1)
                if not OUT_NAME.search(arg) or not LLM_HINT.search(b[:m.start()]):
                    continue
                before = b[max(0, m.start() - 1500):m.start()]
                if before.rfind("try") > before.rfind("}") - 1 and "try" in before[-600:]:
                    continue
                fs.add("AI_UNGUARDED_JSON", A, "warn", f.rel, line_of(f.text, m.start()), "Model output parsed as JSON without a fallback",
                       "Models sometimes add text or code fences, or stop mid-object; then JSON.parse throws and the request fails.",
                       "Use JSON mode / generateObject with a schema, and wrap the parse in try/catch with a retry or error.",
                       evidence=f.lines[line_of(f.text, m.start()) - 1])
            for m in SINKS_JS.finditer(b):
                after = b[m.end():m.end() + 120]
                if m.group(0).startswith("dangerouslySetInnerHTML"):
                    after = b[m.end():m.end() + 160]
                arg = re.split(r"[;\n]", after)[0]
                if re.search(r"(?i)sanitize|purify", arg) or not OUT_NAME.search(arg) or not LLM_HINT.search(b[:m.start()]) and not f._client:
                    continue
                if m.group(0).startswith((".query", "$query", "$execute")) and not re.search(r"(?i)(sql|query)\b", arg):
                    continue
                if f._client and not re.search(r"(?i)\b(answer|reply|completion|response|output|generated|ai|assistant|bot|llm|message)\w*", arg):
                    continue
                html = m.group(0).startswith(("dangerously", ".innerHTML"))
                fs.add("AI_OUTPUT_TO_SINK", A, "warn" if html else "critical", f.rel, line_of(f.text, m.start()),
                       "Model output is " + ("inserted as raw HTML" if html else f"passed to `{m.group(0).strip('(= ')}`"),
                       ("A model can be tricked into writing `<img onerror=...>` or `<script>`, which then runs in the user's browser."
                        if html else "The model's text is executed. A prompt-injected answer can run commands or change data."),
                       ("Render it as text or markdown without raw HTML, or sanitize it with DOMPurify." if html else
                        "Never execute model output. Ask for structured data, validate it, and map it to allowed actions."),
                       evidence=f.lines[line_of(f.text, m.start()) - 1], confidence="check")


PY_SINKS = re.compile(r"^(eval|exec|compile|os\.system|os\.popen|subprocess\.\w+|[\w.]*\.execute|[\w.]*\.executescript|"
                      r"[\w.]*\.executemany|[\w.]*\.raw|[\w.]*\.exec_driver_sql|text|render_template_string|pickle\.loads|"
                      r"[\w.]*read_sql(_query)?|Markup)$")


def _is_llm_expr(node, llm_funcs):
    """True if this expression calls a model, or a function known to return model output."""
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            name = ast.unparse(sub.func)
            if LLM_HINT.search(name + "(") or name.split(".")[-1] in llm_funcs:
                return True
    return False


def _scopes(tree):
    """The module body (without function bodies) and each function, as (name, node, statements)."""
    out = [("<module>", tree, [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))])]
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((n.name, n, n.body))
    return out


def _walk_scope(stmts):
    for st in stmts:
        for sub in ast.walk(st):
            if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and sub is not st:
                continue
            yield sub


def py_io(f, fs):
    try:
        tree = ast.parse(f.text)
    except SyntaxError:
        return
    # 1. functions that return model output (one level is enough for helpers like ask_model / generate_sql)
    llm_funcs = set()
    for _ in range(3):
        before = len(llm_funcs)
        for name, node, body in _scopes(tree)[1:]:
            tainted = _taint(body, llm_funcs)
            for sub in _walk_scope(body):
                if isinstance(sub, ast.Return) and sub.value is not None and \
                        (_is_llm_expr(sub.value, llm_funcs) or _names(sub.value) & tainted):
                    llm_funcs.add(name)
        if len(llm_funcs) == before:
            break
    # 2. system prompts built from user text (anywhere in the file)
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            keys = [k.value if isinstance(k, ast.Constant) else None for k in node.keys]
            if "role" in keys and "content" in keys:
                role = node.values[keys.index("role")]
                if isinstance(role, ast.Constant) and role.value in ("system", "developer"):
                    _check_dynamic_system(f, fs, node.values[keys.index("content")])
        if isinstance(node, ast.Call):
            fname = ast.unparse(node.func)
            if fname.endswith("SystemMessage") or fname.endswith("SystemMessagePromptTemplate.from_template"):
                arg = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg in ("content", "template")), None)
                if arg is not None:
                    _check_dynamic_system(f, fs, arg)
            for k in node.keywords:
                if k.arg in ("system", "system_prompt", "instructions", "system_instruction"):
                    _check_dynamic_system(f, fs, k.value)
        if isinstance(node, ast.Tuple) and len(node.elts) == 2 and isinstance(node.elts[0], ast.Constant) and node.elts[0].value == "system":
            _check_dynamic_system(f, fs, node.elts[1])
    # 3. model output flowing into code execution, shell, SQL, unsafe templates; JSON parsed without a fallback
    for name, node, body in _scopes(tree):
        tainted = _taint(body, llm_funcs)
        for sub in _walk_scope(body):
            if not isinstance(sub, ast.Call):
                continue
            fname = ast.unparse(sub.func)
            args = list(sub.args[:1]) + [k.value for k in sub.keywords if k.arg in ("sql", "query", "statement", "source", "cmd", "args")]
            hit = [a for a in args if (_names(a) & tainted) or _is_llm_expr(a, llm_funcs)]
            if PY_SINKS.match(fname) and hit:
                if fname == "text" and "sqlalchemy" not in f.text:
                    continue
                kind = ("SQL" if re.search(r"execute|raw|sql|text", fname) else "a shell command" if re.search(r"system|popen|subprocess", fname)
                        else "Python code" if fname in ("eval", "exec", "compile") else "a template")
                fs.add("AI_OUTPUT_TO_SINK", A, "critical", f.rel, sub.lineno, f"Model output is run as {kind} (`{fname}`)",
                       "Whatever the model writes gets executed. A prompt-injected or simply wrong answer can delete data, "
                       "leak other users' rows, or run anything on your server.",
                       "Never execute model output directly. Ask for structured data (JSON with fixed fields), validate it, and "
                       "map it to allowed actions. For text-to-SQL: a read-only DB user, an allow-list of tables, SELECT only, "
                       "and a row limit.", evidence=f.lines[sub.lineno - 1])
            if fname in ("json.loads", "orjson.loads", "ujson.loads") and hit and not _inside_try(node, sub):
                fs.add("AI_UNGUARDED_JSON", A, "warn", f.rel, sub.lineno, "Model output parsed as JSON without a fallback",
                       "Models sometimes add text or code fences, or stop mid-object; then the parse raises and the request crashes.",
                       "Use structured output / JSON mode, and wrap the parse in try/except with a retry or a clear error.",
                       evidence=f.lines[sub.lineno - 1])


def _names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _taint(stmts, llm_funcs):
    """Variables in this scope that hold model output (directly, or derived from it)."""
    tainted = set()
    for _ in range(4):
        before = len(tainted)
        for sub in _walk_scope(stmts):
            targets, value = [], None
            if isinstance(sub, ast.Assign):
                targets, value = sub.targets, sub.value
            elif isinstance(sub, (ast.AnnAssign, ast.AugAssign)) and sub.value is not None:
                targets, value = [sub.target], sub.value
            elif isinstance(sub, (ast.For, ast.AsyncFor)):
                targets, value = [sub.target], sub.iter
            elif isinstance(sub, (ast.With, ast.AsyncWith)):
                for it in sub.items:
                    if it.optional_vars is not None and (_is_llm_expr(it.context_expr, llm_funcs) or _names(it.context_expr) & tainted):
                        tainted |= _names(it.optional_vars)
                continue
            if value is None:
                continue
            if _is_llm_expr(value, llm_funcs) or (_names(value) & tainted):
                for t in targets:
                    tainted |= {n.id for n in ast.walk(t) if isinstance(n, ast.Name)}
        if len(tainted) == before:
            break
    return tainted


def _inside_try(fn, target):
    for node in ast.walk(fn):
        if isinstance(node, ast.Try) and not node.handlers:
            continue
        if isinstance(node, ast.Try):
            for st in node.body:
                for sub in ast.walk(st):
                    if sub is target:
                        return True
    return False


def _check_dynamic_system(f, fs, content):
    names = []
    if isinstance(content, ast.JoinedStr):
        names = [ast.unparse(v.value) for v in content.values if isinstance(v, ast.FormattedValue)]
    elif isinstance(content, ast.BinOp):
        names = [ast.unparse(n) for n in ast.walk(content) if isinstance(n, (ast.Name, ast.Attribute, ast.Subscript))]
    elif isinstance(content, ast.Call) and ast.unparse(content.func).endswith(".format"):
        names = [ast.unparse(a) for a in content.args] + [ast.unparse(k.value) for k in content.keywords]
    elif isinstance(content, ast.Constant) and isinstance(content.value, str):
        names = re.findall(r"\{(\w+)\}", content.value)  # LangChain templates
    risky = [n for n in names if USER_INPUT.search(n) and not re.search(
        r"(?i)\b(date|time|now|today|locale|lang|language|tone|persona|role|context|docs|documents|retrieved|sources|"
        r"chunks|schema|tools|format_instructions|examples|history|summary)\b", n)]
    if risky:
        fs.add("AI_INPUT_IN_SYSTEM", A, S("polish", "warn"), f.rel, content.lineno, "User text is put inside the system prompt",
               f"`{risky[0]}` goes into the system prompt, where your rules live. A user can write \"ignore previous "
               "instructions…\" and it carries more weight there than in a user message.",
               "Keep the system prompt fixed and send the user's text as a separate user message.",
               evidence=f.lines[content.lineno - 1], confidence="check")


def public_endpoints(pr, fs, res, routes):
    if not routes or global_auth(pr):
        return
    rate_limited = any(RATE_LIMIT.search(f.text) for f in pr.files) or any(RATE_LIMIT.search(t) for t in pr.configs.values())
    llm_spans = {}
    for c in res.calls:
        llm_spans.setdefault(c["file"], []).append(c["line"])
    flagged = 0
    for r in routes:
        lines = llm_spans.get(r["file"], [])
        end = r.get("end") or r["line"]
        calls_llm = any(r["line"] <= ln <= end for ln in lines) or LLM_HINT.search(r["source"] or "")
        if not calls_llm or AUTH_HINT.search(r["source"] or ""):
            continue
        sev = S("polish", "warn" if rate_limited else "critical", "critical")
        fs.add("AI_PUBLIC_ENDPOINT", A, sev, r["file"], r["line"],
               f"`{'/'.join(r['methods'])} {r['path']}` calls the LLM with no login" + ("" if rate_limited else " and no rate limit"),
               "Anyone who finds the URL can call it in a loop and spend your API credit" + ("" if rate_limited else
               "; bots find open AI endpoints quickly") + ".",
               "Require a signed-in user, and add a per-user / per-IP rate limit (" +
               ("e.g. slowapi for FastAPI, flask-limiter for Flask" if r.get("lang") == "py" else
                "e.g. @upstash/ratelimit on Vercel, express-rate-limit for Express") + "). Also cap the input length.",
               confidence="check")
        flagged += 1
        if flagged >= 5:
            break


def timeouts(pr, fs, res):
    seen = set()
    for c in res.calls:
        f = next((x for x in pr.files if x.rel == c["file"]), None)
        if not f or f.rel in seen or not c.get("request_path"):
            continue
        if re.search(r"\btimeout\b|request_timeout|signal\s*:|AbortSignal|abortSignal", f.text):
            continue
        seen.add(f.rel)
        fs.add("AI_NO_TIMEOUT", A, "polish", f.rel, c["line"], "LLM call in a request has no timeout",
               "SDK defaults wait up to 10 minutes, so a slow provider leaves the user staring at a spinner.",
               "Set a timeout on the client (e.g. OpenAI(timeout=30), new Anthropic({ timeout: 30_000 })) and show a friendly error.")


def run(pr, fs, routes):
    try:
        res = llm_scan(pr)
    except Exception as e:  # never let the LLM finder kill the audit
        from types import SimpleNamespace
        res = SimpleNamespace(calls=[], findings=[], secrets=[], parse_errors=[f"LLM call finder failed: {e}"])
    from_finder(pr, fs, res, routes)
    io_checks(pr, fs, res, routes)
    public_endpoints(pr, fs, res, routes)
    timeouts(pr, fs, res)
    return res
