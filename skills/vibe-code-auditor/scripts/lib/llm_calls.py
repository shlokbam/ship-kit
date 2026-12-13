#!/usr/bin/env python3
"""Find every LLM call in a Python / JavaScript / TypeScript project (model, output limit, retries, loops, routes).

Adapted from the author's LLM Cost Guard scanner; Vibe Code Auditor uses it for the AI-call safety area.
Read-only. Never opens .env or other secret files, and masks anything key-like it meets. No network.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path

VERSION = "1.0.0"

# ----------------------------------------------------------------------------- files

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", ".next",
             ".nuxt", "site-packages", ".tox", ".mypy_cache", ".pytest_cache", "coverage", ".turbo",
             "out", ".cache", "vendor", "evals"}
SECRET_FILE = re.compile(r"(^\.env($|\.)|\.pem$|\.key$|\.p12$|\.pfx$|^id_rsa|secret|credential|\.netrc$|\.npmrc$|\.pypirc$)", re.I)
PY_EXT = {".py"}
JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
MAX_FILE_BYTES = 1_500_000

# ----------------------------------------------------------------------------- secrets

KEY_PATTERNS = [
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}")),
    ("OpenAI key", re.compile(r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
    ("Groq key", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
    ("OpenRouter key", re.compile(r"sk-or-[A-Za-z0-9_\-]{20,}")),
    ("Hugging Face token", re.compile(r"hf_[A-Za-z0-9]{20,}")),
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Bearer token", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{20,}")),
]


def mask(text: str) -> str:
    """Replace anything key-like with a fixed mask. Applied to every string we output."""
    if not isinstance(text, str):
        return text
    for _, pat in KEY_PATTERNS:
        text = pat.sub("[KEY MASKED]", text)
    return text


def find_secrets(rel: str, text: str) -> list[dict]:
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        for kind, pat in KEY_PATTERNS:
            if pat.search(line):
                out.append({"file": rel, "line": i, "kind": kind})
                break
    return out

# ----------------------------------------------------------------------------- tokens

_ENC = None
TOKEN_METHOD = "estimate"


def count_tokens(text: str) -> int:
    global _ENC, TOKEN_METHOD
    if not text:
        return 0
    if _ENC is None:
        _ENC = False  # sizes are only rough here; no tokenizer download
    if _ENC:
        try:
            return len(_ENC.encode(text))
        except Exception:
            pass
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    return round(ascii_chars / 4 + (len(text) - ascii_chars) / 1.5)

# ----------------------------------------------------------------------------- model tiers

# Model names change every few months, so "expensive" is decided later from live prices (estimate_cost.py).
# Here we only skip models whose names say they are small.
SMALL_MODEL = re.compile(r"(mini|nano|haiku|flash|lite|luna|small|tiny|instant)", re.I)
SIMPLE_TASK = re.compile(
    r"\b(classif\w*|categori[sz]e|category|sentiment|yes or no|yes/no|true or false|label|route|routing|intent|spam|"
    r"one word|only the (label|intent|category)|tag the|extract the)\b", re.I)


def maybe_expensive(model: str | None) -> bool:
    return bool(model) and not SMALL_MODEL.search(model.split("/")[-1])


# ----------------------------------------------------------------------------- result model


class Result:
    def __init__(self, root: Path):
        self.root = root
        self.calls: list[dict] = []
        self.findings: list[dict] = []
        self.secrets: list[dict] = []
        self.files_scanned = 0
        self.skipped_secret_files = 0
        self.parse_errors: list[str] = []
        self.notes: list[str] = []

    def add_call(self, **kw) -> dict:
        kw["id"] = f"C{len(self.calls) + 1}"
        self.calls.append(kw)
        return kw

    def flag(self, call: dict, code: str, label: str, detail: str):
        self.findings.append({"code": code, "label": label, "call": call["id"], "file": call["file"],
                              "line": call["line"], "detail": mask(detail)})

# ============================================================================= Python


class PyConsts:
    """Module-level string constants across all Python files (resolved by name),
    plus model factories (def get_llm(): return ChatGroq(...)) and wrappers (def call(llm, p): llm.invoke(p))."""

    def __init__(self):
        self.values: dict[str, ast.AST] = {}
        # name -> list of entries; an entry carries the file it was defined in, so two files that both
        # define get_llm() never get mixed up (resolved per call site through imports)
        self.factories: dict[str, list[dict]] = {}
        self.wrappers: dict[str, list[dict]] = {}
        self.registries: dict[str, list[dict]] = {}
        self.str_funcs: dict[str, list[dict]] = {}  # functions that return built text (prompt helpers)

    def collect(self, tree: ast.Module):
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                self.values.setdefault(node.targets[0].id, node.value)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                self.values.setdefault(node.target.id, node.value)


def dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    elif isinstance(node, ast.Call):
        parts.append(dotted(node.func) + "()")
    return ".".join(reversed(parts))


class StrVal:
    """Static text of an expression plus where its dynamic parts are."""

    def __init__(self, static="", dynamic=False, first_dynamic=None, source="literal", known=True):
        self.static = static
        self.dynamic = dynamic
        self.first_dynamic = first_dynamic  # char offset in static text where first dynamic part sits
        self.source = source
        self.known = known

    def __add__(self, other: "StrVal") -> "StrVal":
        fd = self.first_dynamic
        if fd is None and other.first_dynamic is not None:
            fd = len(self.static) + other.first_dynamic
        return StrVal(self.static + other.static, self.dynamic or other.dynamic, fd,
                      self.source if self.source != "literal" else other.source, self.known and other.known)


def dyn(pos=0) -> StrVal:
    return StrVal("", True, pos, "dynamic", True)


class PyFile:
    def __init__(self, rel: str, text: str, tree: ast.Module, consts: PyConsts, res: Result):
        self.rel, self.text, self.tree, self.consts, self.res = rel, text, tree, consts, res
        self.parent: dict[ast.AST, ast.AST] = {}
        for p in ast.walk(tree):
            for c in ast.iter_child_nodes(p):
                self.parent[c] = p
        self.local_assigns: dict[ast.AST, dict[str, ast.AST]] = {}
        self.lc_objects: dict[str, dict] = {}   # langchain llm / embeddings / chain vars
        self.gemini_models: dict[str, str] = {}

    # ---- helpers
    def func_of(self, node):
        p = self.parent.get(node)
        while p is not None and not isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)):
            p = self.parent.get(p)
        return p

    def ancestors(self, node, stop_at_func=True):
        p = self.parent.get(node)
        while p is not None:
            yield p
            if stop_at_func and isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                return
            p = self.parent.get(p)

    def assigns_in(self, func) -> dict[str, ast.AST]:
        if func is None:
            return {}
        if func not in self.local_assigns:
            d = {}
            for n in ast.walk(func):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    d.setdefault(n.targets[0].id, n.value)
            self.local_assigns[func] = d
        return self.local_assigns[func]

    def resolve(self, node, func=None, depth=0) -> StrVal:
        if node is None or depth > 6:
            return StrVal("", True, 0, "unknown", False)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return StrVal(node.value)
        if isinstance(node, ast.JoinedStr):
            out = StrVal("")
            for v in node.values:
                if isinstance(v, ast.Constant):
                    out = out + StrVal(str(v.value))
                elif isinstance(v, ast.FormattedValue) and isinstance(v.value, (ast.Name, ast.Attribute)) and v.format_spec is None:
                    inner = self.resolve(v.value, func, depth + 1)  # f"...{RULES}..." with RULES a fixed string
                    out = out + (StrVal(inner.static, False, None, "constant") if inner.static and not inner.dynamic else dyn(0))
                else:
                    out = out + dyn(0)
            return out
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return self.resolve(node.left, func, depth + 1) + self.resolve(node.right, func, depth + 1)
        if isinstance(node, ast.Name):
            local = self.assigns_in(func).get(node.id)
            if local is not None and local is not node:
                return self.resolve(local, func, depth + 1)
            if node.id in self.consts.values:
                v = self.resolve(self.consts.values[node.id], None, depth + 1)
                if v.source == "literal":
                    v.source = "constant"
                return v
            return StrVal("", True, 0, "dynamic", True)
        if isinstance(node, ast.Call):
            name = dotted(node.func)
            if name in ("os.getenv", "os.environ.get", "getenv", "environ.get") and len(node.args) >= 2:
                v = self.resolve(node.args[1], func, depth + 1)
                v.source = "env default"
                return v
            if name in ("os.getenv", "os.environ.get", "getenv", "environ.get"):
                return StrVal("", True, 0, "env", False)
            if name.endswith(".format") and isinstance(node.func, ast.Attribute):
                base = self.resolve(node.func.value, func, depth + 1)
                return base + dyn(0) if not base.dynamic else base
            if name.endswith(".strip") or name.endswith(".dedent") or name == "textwrap.dedent" or name == "dedent":
                tgt = node.func.value if name.endswith(".strip") else (node.args[0] if node.args else None)
                return self.resolve(tgt, func, depth + 1)
            # a helper that builds the text: def build_prompt(x): return f"...{x}..."
            sf = self.pick(self.consts.str_funcs, name.split(".")[-1])
            if sf and depth < 4:
                out = sf["pf"].resolve(sf["expr"], sf["fn"], depth + 1)
                return StrVal(out.static, True, out.first_dynamic if out.first_dynamic is not None else len(out.static),
                              "helper", out.known)
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == "os":
            return StrVal("", True, 0, "env", False)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int):
            items = self.resolve_list(node.value, func, depth + 1)  # names[0]
            if items and -len(items) <= node.slice.value < len(items):
                return StrVal(items[node.slice.value], False, None, "constant list")
        return StrVal("", True, 0, "dynamic", True)

    def resolve_list(self, node, func=None, depth=0):
        """Strings in a list built from literals, constants, `a + b`, `[A, *B]`, list()/tuple(); None if any is unknown."""
        if node is None or depth > 6:
            return None
        if isinstance(node, ast.Name):
            local = self.assigns_in(func).get(node.id)
            if local is not None:
                return self.resolve_list(local, func, depth + 1)
            if node.id in self.consts.values:
                return self.resolve_list(self.consts.values[node.id], None, depth + 1)
            return None
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            out = []
            for x in node.elts:
                if isinstance(x, ast.Starred):
                    sub = self.resolve_list(x.value, func, depth + 1)
                    if sub is None:
                        return None
                    out += sub
                else:
                    v = self.resolve(x, func, depth + 1)
                    if not v.static or (v.dynamic and v.source != "env default"):
                        return None
                    out.append(v.static)
            return out
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self.resolve_list(node.left, func, depth + 1), self.resolve_list(node.right, func, depth + 1)
            return a + b if a is not None and b is not None else None
        if isinstance(node, ast.Call) and dotted(node.func) in ("list", "tuple") and len(node.args) == 1:
            return self.resolve_list(node.args[0], func, depth + 1)
        return None

    def kw(self, call: ast.Call, *names):
        for k in call.keywords:
            if k.arg in names:
                return k.value
        return None

    def int_of(self, node, func):
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name):
            v = self.assigns_in(func).get(node.id) or self.consts.values.get(node.id)
            if isinstance(v, ast.Constant) and isinstance(v.value, int):
                return v.value
        return None

    # ---- loops / retries
    def loop_info(self, node):
        """Return (kind, loop_node) of the innermost loop around node inside its function, or (None, None)."""
        for a in self.ancestors(node):
            if isinstance(a, (ast.For, ast.AsyncFor)):
                return "for", a
            if isinstance(a, ast.While):
                return "while", a
            if isinstance(a, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                return "comprehension", a
        return None, None

    @staticmethod
    def while_is_infinite(w: ast.While) -> bool:
        t = w.test
        return (isinstance(t, ast.Constant) and bool(t.value)) or (isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not))

    @staticmethod
    def has_counter_guard(loop: ast.AST) -> bool:
        for n in ast.walk(loop):
            if isinstance(n, ast.Compare) and any(isinstance(o, (ast.Gt, ast.GtE, ast.Lt, ast.LtE)) for o in n.ops):
                names = [x.id for x in ast.walk(n) if isinstance(x, ast.Name)]
                if any(re.search(r"step|iter|turn|count|attempt|tries|retr|max|limit", x, re.I) or x.isupper() for x in names):
                    return True
        return False

    def retry_kind(self, node, func):
        """'unlimited' if the call is retried with no cap, 'capped' if capped, None if no retry seen."""
        # tenacity / backoff decorators
        if func is not None:
            for d in func.decorator_list:
                name = dotted(d.func) if isinstance(d, ast.Call) else dotted(d)
                base = name.split(".")[-1]
                if base == "retry":
                    if isinstance(d, ast.Call) and any(k.arg == "stop" for k in d.keywords):
                        return "capped"
                    return "unlimited"
                if base == "on_exception" and "backoff" in name:
                    if isinstance(d, ast.Call) and any(k.arg in ("max_tries", "max_time") for k in d.keywords):
                        return "capped"
                    return "unlimited"
        # while True: try: call ... except: continue/pass
        in_try = None
        for a in self.ancestors(node):
            if isinstance(a, ast.Try) and in_try is None:
                in_try = a
            if isinstance(a, ast.While) and in_try is not None and self.while_is_infinite(a):
                handlers_retry = any(not any(isinstance(x, ast.Raise) for x in ast.walk(h)) for h in in_try.handlers)
                if handlers_retry:
                    return "capped" if self.has_counter_guard(a) else "unlimited"
        return None

    def in_route(self, func) -> bool:
        if func is None:
            return False
        for d in func.decorator_list:
            name = dotted(d.func) if isinstance(d, ast.Call) else dotted(d)
            if re.search(r"\.(get|post|put|patch|delete|route|websocket|api_route)$", name):
                return True
        return False

    def is_cached_func(self, func) -> bool:
        if func is None:
            return False
        for d in func.decorator_list:
            name = dotted(d.func) if isinstance(d, ast.Call) else dotted(d)
            if re.search(r"(lru_cache|cache|cached|memoize)", name, re.I):
                return True
        src = ast.get_source_segment(self.text, func) or ""
        return bool(re.search(r"\b(cache|redis|memo)\w*\b", src, re.I)) and "cache_control" not in src

    # ---- main walk
    def scan(self):
        self.collect_langchain()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call):
                self.check_call(node)

    LC_CHAT = {"ChatOpenAI", "AzureChatOpenAI", "ChatAnthropic", "ChatGoogleGenerativeAI", "ChatVertexAI",
               "ChatGroq", "ChatMistralAI", "ChatOllama", "ChatBedrock", "ChatLiteLLM", "init_chat_model", "ChatDeepSeek"}
    LC_EMB = {"OpenAIEmbeddings", "AzureOpenAIEmbeddings", "GoogleGenerativeAIEmbeddings", "VertexAIEmbeddings",
              "CohereEmbeddings", "VoyageAIEmbeddings", "MistralAIEmbeddings", "BedrockEmbeddings"}
    LC_PROV = {"OpenAI": "openai", "Anthropic": "anthropic", "Google": "google", "Vertex": "google", "Groq": "groq",
               "Mistral": "mistral", "Ollama": "local", "Bedrock": "aws", "Cohere": "cohere", "Voyage": "voyage", "DeepSeek": "deepseek"}
    INVOKE = ("invoke", "ainvoke", "stream", "astream", "batch", "abatch")

    def ctor_info(self, v, func, lineno):
        """LangChain model info from a constructor call, or None."""
        if not isinstance(v, ast.Call):
            return None
        cname = dotted(v.func).split(".")[-1]
        if cname not in self.LC_CHAT and cname not in self.LC_EMB:
            return None
        m = self.kw(v, "model", "model_name")
        if m is None and v.args:
            m = v.args[0]
        mv = self.resolve(m, func) if m is not None else StrVal("", True, 0, "unknown", False)
        provider = next((p for k, p in self.LC_PROV.items() if k in cname), "unknown")
        model = mv.static if (mv.known and not mv.dynamic) or mv.source == "env default" else None
        if cname == "init_chat_model":
            mp = self.kw(v, "model_provider")
            if mp is not None and not self.resolve(mp, func).dynamic:
                provider = self.resolve(mp, func).static
            elif model and ":" in model:
                provider, model = model.split(":", 1)
        if provider == "unknown" and model and "/" in model:
            provider = model.split("/")[0]
        return {
            "type": "embedding" if cname in self.LC_EMB else "chat", "class": cname, "provider": provider,
            "model": model, "model_source": mv.source,
            "max_tokens": self.int_of(self.kw(v, "max_tokens", "max_output_tokens", "max_completion_tokens"), func),
            "line": lineno, "file": self.rel, "system": None,
        }

    # model.with_fallbacks(...), .with_retry(), .bind_tools() ... still return the same model
    MODEL_WRAP = {"with_fallbacks", "with_retry", "bind", "bind_tools", "with_config", "with_structured_output",
                  "configurable_fields", "configurable_alternatives", "with_types"}

    # ---- where a name comes from: same file, then this file's imports, then a unique definition
    def imports(self) -> dict[str, str]:
        if not hasattr(self, "_imports"):
            imp = {}
            base = Path(self.rel).parent
            for n in ast.walk(self.tree):
                if isinstance(n, ast.ImportFrom):
                    if n.level:
                        root = base
                        for _ in range(n.level - 1):
                            root = root.parent
                        mod = (root / (n.module or "").replace(".", "/")).as_posix()
                    else:
                        mod = (n.module or "").replace(".", "/")
                    for a in n.names:
                        imp[a.asname or a.name] = mod
            self._imports = imp
        return self._imports

    def pick(self, table: dict, name: str):
        entries = table.get(name) or []
        if not entries:
            return None
        same = [x for x in entries if x["file"] == self.rel]
        if same:
            return same[0]
        mod = self.imports().get(name)
        if mod:
            m = [x for x in entries if x["file"].removesuffix(".py").removesuffix("/__init__").endswith(mod.lstrip("./"))]
            if len(m) == 1:
                return m[0]
        return entries[0] if len(entries) == 1 else None

    @staticmethod
    def call_params(fn) -> tuple[list[str], list[str]]:
        """(positional params as a caller passes them, keyword-only params). Drops self / cls on methods."""
        pos = [a.arg for a in fn.args.posonlyargs + fn.args.args]
        decos = {dotted(d) if not isinstance(d, ast.Call) else dotted(d.func) for d in fn.decorator_list}
        if pos and pos[0] in ("self", "cls") and "staticmethod" not in decos:
            pos = pos[1:]
        return pos, [a.arg for a in fn.args.kwonlyargs]

    def functions(self):
        """Module-level functions and class methods (with their class)."""
        for node in self.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield node, None
            elif isinstance(node, ast.ClassDef):
                for m in node.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        yield m, node.name

    def collect_registries(self):
        """Module-level dicts of models: MODELS = {"fast": ChatGroq(...), "smart": ChatOpenAI(...)}."""
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                    and isinstance(node.value, ast.Dict):
                reg = {}
                for k, v in zip(node.value.keys, node.value.values):
                    info = self.ctor_info(v, None, getattr(v, "lineno", node.lineno))
                    if isinstance(k, ast.Constant) and info:
                        reg[str(k.value)] = info
                if reg:
                    self.consts.registries.setdefault(node.targets[0].id, []).append({"file": self.rel, "items": reg})

    def model_roots(self, e):
        """What an expression that yields a model is built from."""
        if isinstance(e, ast.IfExp):
            return self.model_roots(e.body) + self.model_roots(e.orelse)
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr in self.MODEL_WRAP:
            return self.model_roots(e.func.value)
        if isinstance(e, ast.Subscript) and isinstance(e.value, ast.Name):
            reg = self.pick(self.consts.registries, e.value.id)
            if reg:
                return [("registry", (reg["items"], e.slice))]
            return [("name", e.value.id)]
        if isinstance(e, ast.Subscript):
            return self.model_roots(e.value)
        if isinstance(e, ast.Name):
            return [("name", e.id)]
        if isinstance(e, ast.Call):
            return [("ctor", e)]
        return []

    def branch_keys(self, n, fn, params):
        """Literal values of a parameter that lead to this return: `if p == "x"` or `if p in ("x", "y")`."""
        p = self.parent.get(n)
        while p is not None and p is not fn:
            if isinstance(p, ast.If) and any(n in ast.walk(b) for b in p.body):
                tst = p.test
                if isinstance(tst, ast.Compare) and isinstance(tst.left, ast.Name) and tst.left.id in params \
                        and len(tst.comparators) == 1:
                    cmp, op = tst.comparators[0], tst.ops[0]
                    if isinstance(op, ast.Eq) and isinstance(cmp, ast.Constant):
                        return [str(cmp.value)]
                    if isinstance(op, ast.In) and isinstance(cmp, (ast.Tuple, ast.List, ast.Set)):
                        return [str(x.value) for x in cmp.elts if isinstance(x, ast.Constant)]
            p = self.parent.get(p)
        return None

    def derived_names(self, fn, roots: set[str]) -> dict[str, str]:
        """Local names built from a model name: chain = PROMPT | llm, s = llm.with_structured_output(X)."""
        out = {r: r for r in roots}
        for _ in range(3):
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    v = n.value
                    used = [x.id for x in ast.walk(v) if isinstance(x, ast.Name) and x.id in out]
                    if used and (isinstance(v, ast.BinOp) or (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute))):
                        out.setdefault(n.targets[0].id, out[used[0]])
        return out

    def invoke_base(self, call):
        """For x.invoke(...), x.with_structured_output(S).ainvoke(...): the name x, else None."""
        if not (isinstance(call.func, ast.Attribute) and call.func.attr in self.INVOKE):
            return None
        base = call.func.value
        while isinstance(base, ast.Call) and isinstance(base.func, ast.Attribute) and base.func.attr in self.MODEL_WRAP:
            base = base.func.value
        return base.id if isinstance(base, ast.Name) else None

    def collect_factories(self):
        """Index functions (and methods) that return a LangChain model, and wrappers that invoke a model passed in."""
        for fn, cls in self.functions():
            pos, kwonly = self.call_params(fn)
            params = pos + kwonly
            held: dict[str, list] = {}
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                    v0 = n.value
                    if isinstance(v0, ast.ListComp) and isinstance(v0.elt, ast.Call) and len(v0.generators) == 1:
                        # models = [ChatGroq(model=m) for m in ORDER]
                        info = self.ctor_info(v0.elt, fn, v0.elt.lineno)
                        g = v0.generators[0]
                        names = self.resolve_list(g.iter, fn) if isinstance(g.target, ast.Name) else None
                        if info:
                            held.setdefault(n.targets[0].id, []).extend(
                                [dict(info, model=m, model_source="constant list") for m in names] if names and not info["model"] else [info])
                        continue
                    vals = v0.elts if isinstance(v0, (ast.List, ast.Tuple)) else [v0]
                    infos = [self.ctor_info(v, fn, v.lineno) for v in vals if isinstance(v, ast.Call)]
                    infos = [i for i in infos if i]
                    if infos:
                        held.setdefault(n.targets[0].id, []).extend(infos)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "insert", "extend") \
                        and isinstance(n.func.value, ast.Name) and n.args:
                    v = n.args[-1]
                    vals = v.elts if isinstance(v, (ast.List, ast.Tuple)) else [v]
                    infos = [self.ctor_info(x, fn, x.lineno) for x in vals if isinstance(x, ast.Call)]
                    infos = [i for i in infos if i]
                    loop = next((a for a in self.ancestors(n) if isinstance(a, ast.For)), None)
                    if loop is not None and isinstance(loop.target, ast.Name) and len(infos) == 1 and not infos[0]["model"]:
                        names = self.resolve_list(loop.iter, fn)  # for name in [PRIMARY] + FALLBACKS
                        if names:
                            infos = [dict(infos[0], model=m, model_source="constant list") for m in names]
                    if infos:
                        held.setdefault(n.func.value.id, []).extend(infos)
            branches, default = {}, None
            for n in ast.walk(fn):
                if not (isinstance(n, ast.Return) and n.value is not None):
                    continue
                infos, reg_branches = [], {}
                for kind, x in self.model_roots(n.value):
                    if kind == "ctor":
                        i = self.ctor_info(x, fn, x.lineno)
                        if i:
                            infos.append(i)
                    elif kind == "registry":
                        items, sl = x
                        if isinstance(sl, ast.Constant) and str(sl.value) in items:
                            infos.append(items[str(sl.value)])
                        elif isinstance(sl, ast.Name) and sl.id in params:
                            reg_branches.update(items)
                    else:
                        infos.extend(held.get(x, []))
                if reg_branches:
                    branches.update(reg_branches)
                    default = default or next(iter(reg_branches.values()))
                    defaults = fn.args.defaults
                    # def get_model(name="fast"): the default argument picks the default model
                    if defaults and isinstance(defaults[-1], ast.Constant) and str(defaults[-1].value) in reg_branches:
                        default = reg_branches[str(defaults[-1].value)]
                    continue
                if not infos:
                    continue
                infos = [i for _, i in sorted(enumerate({id(i): i for i in infos}.values()), key=lambda p: (p[1]["line"], p[0]))]
                info = dict(infos[0])
                info["fallbacks"] = [i["model"] or "(set at run time)" for i in infos[1:]]
                keys = self.branch_keys(n, fn, params)
                if keys:
                    for k in keys:
                        branches[k] = info
                else:
                    default = info
            if branches or default:
                self.consts.factories.setdefault(fn.name, []).append(
                    {"file": self.rel, "cls": cls, "default": default or next(iter(branches.values())), "branches": branches})
            rets = [n.value for n in ast.walk(fn) if isinstance(n, ast.Return) and n.value is not None]
            if len(rets) == 1 and isinstance(rets[0], (ast.JoinedStr, ast.BinOp, ast.Constant, ast.Call)) and \
                    not self.ctor_info(rets[0], fn, 0) and len(self.resolve(rets[0], fn).static) >= 40:
                self.consts.str_funcs.setdefault(fn.name, []).append({"file": self.rel, "pf": self, "fn": fn, "expr": rets[0]})
            derived = self.derived_names(fn, set(params))
            for n in ast.walk(fn):
                if isinstance(n, ast.Call):
                    b = self.invoke_base(n)
                    if b in derived:
                        pname = derived[b]
                        first = n.args[0] if n.args else None
                        pslot = first.id if isinstance(first, ast.Name) and first.id in params else None
                        self.consts.wrappers.setdefault(fn.name, []).append(
                            {"file": self.rel, "idx": pos.index(pname) if pname in pos else None, "pname": pname,
                             "pidx": pos.index(pslot) if pslot in pos else None, "pslot": pslot})
                        break

    def wrapper_arg(self, call, w):
        """The argument a call passes in a wrapper's model slot."""
        if w["idx"] is not None and w["idx"] < len(call.args) and not isinstance(call.args[w["idx"]], ast.Starred):
            return call.args[w["idx"]]
        return self.kw(call, w["pname"])

    def prompt_arg(self, call, w):
        """The argument a call passes in a wrapper's prompt slot (falls back to the last positional)."""
        if w.get("pidx") is not None and w["pidx"] < len(call.args):
            return call.args[w["pidx"]]
        if w.get("pslot"):
            k = self.kw(call, w["pslot"])
            if k is not None:
                return k
        return call.args[-1] if call.args else self.kw(call, "prompt", "messages", "input")

    def collect_wrappers_transitive(self) -> bool:
        """A function that passes its model parameter into a known wrapper is a wrapper too
        (invoke_json -> invoke_llm -> llm.invoke). Returns True if it found a new one."""
        changed = False
        for fn, cls in self.functions():
            if any(x["file"] == self.rel for x in self.consts.wrappers.get(fn.name, [])):
                continue
            pos, kwonly = self.call_params(fn)
            derived = self.derived_names(fn, set(pos + kwonly))
            for n in ast.walk(fn):
                if not isinstance(n, ast.Call):
                    continue
                name = dotted(n.func).split(".")[-1]
                if name == fn.name:
                    continue
                w = self.pick(self.consts.wrappers, name)
                if not w:
                    continue
                arg = self.wrapper_arg(n, w)
                if isinstance(arg, ast.Name) and arg.id in derived:
                    pname = derived[arg.id]
                    parg = self.prompt_arg(n, w)
                    pslot = parg.id if isinstance(parg, ast.Name) and parg.id in pos + kwonly else None
                    self.consts.wrappers.setdefault(fn.name, []).append(
                        {"file": self.rel, "idx": pos.index(pname) if pname in pos else None, "pname": pname,
                         "pidx": pos.index(pslot) if pslot in pos else None, "pslot": pslot})
                    changed = True
                    break
        return changed

    def from_factory(self, call):
        """Model info for get_llm(...) style calls, picking a branch by a literal argument."""
        if not isinstance(call, ast.Call):
            return None
        f = self.pick(self.consts.factories, dotted(call.func).split(".")[-1])
        if not f:
            return None
        args = [a.value for a in call.args if isinstance(a, ast.Constant)] + \
               [k.value.value for k in call.keywords if isinstance(k.value, ast.Constant)]
        for a in args:
            if str(a) in f["branches"]:
                return f["branches"][str(a)]
        return f["default"]

    def lc_of(self, expr):
        """LangChain model info for an expression: a known variable or attribute, a registry entry,
        a factory call, or a constructor."""
        if isinstance(expr, ast.Name) and expr.id in self.lc_objects:
            return self.lc_objects[expr.id]
        if isinstance(expr, ast.Attribute) and expr.attr in self.lc_objects:  # self.llm
            return self.lc_objects[expr.attr]
        if isinstance(expr, ast.Subscript) and isinstance(expr.value, ast.Name) and isinstance(expr.slice, ast.Constant):
            reg = self.pick(self.consts.registries, expr.value.id)
            if reg:
                return reg["items"].get(str(expr.slice.value))
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr in self.MODEL_WRAP:
            return self.lc_of(expr.func.value)
        if isinstance(expr, ast.Call):
            return self.from_factory(expr) or self.ctor_info(expr, self.func_of(expr), expr.lineno)
        return None

    def collect_langchain(self):
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
                continue
            tgt = node.targets[0]
            var = tgt.id if isinstance(tgt, ast.Name) else (tgt.attr if isinstance(tgt, ast.Attribute) else None)
            if var is None:
                continue
            v = node.value
            if isinstance(v, ast.Call):
                cname = dotted(v.func).split(".")[-1]
                info = self.ctor_info(v, self.func_of(node), node.lineno) or self.from_factory(v)
                if info:
                    self.lc_objects[var] = info
                elif cname == "GenerativeModel":
                    m = self.kw(v, "model_name", "model") or (v.args[0] if v.args else None)
                    mv = self.resolve(m, self.func_of(node))
                    self.gemini_models[var] = mv.static or None
            if isinstance(v, ast.BinOp) and isinstance(v.op, ast.BitOr):
                names = [n.id for n in ast.walk(v) if isinstance(n, ast.Name)]
                llm = next((n for n in names if n in self.lc_objects and self.lc_objects[n]["type"] == "chat"), None)
                fac = next((self.from_factory(n) for n in ast.walk(v) if isinstance(n, ast.Call) and self.from_factory(n)), None)
                if llm or fac:
                    obj = dict(self.lc_objects[llm] if llm else fac)
                    obj["system"] = None
                    for n in names:  # prompt template with a system message
                        pv = self.consts.values.get(n)
                        if isinstance(pv, ast.Call) and dotted(pv.func).endswith("from_messages") and pv.args:
                            for el in getattr(pv.args[0], "elts", []):
                                if isinstance(el, ast.Tuple) and len(el.elts) == 2 and isinstance(el.elts[0], ast.Constant) \
                                        and el.elts[0].value == "system":
                                    obj["system"] = el.elts[1]
                    obj["chain_of"] = llm or "factory"
                    self.lc_objects[var] = obj

    def messages_parts(self, msgs, func):
        """From an OpenAI/Anthropic-style messages expression: (system_expr, history_name, all_static)."""
        system_expr, history, static = None, None, True
        elts = []

        def flatten(e):
            nonlocal history, static
            if isinstance(e, ast.List):
                for x in e.elts:
                    if isinstance(x, ast.Starred):
                        if isinstance(x.value, ast.Name) and (self.name_is_mutated(x.value.id, func) or self.name_is_mutated(x.value.id, None)):
                            history = x.value.id
                        static = False
                    else:
                        elts.append(x)
            elif isinstance(e, ast.BinOp) and isinstance(e.op, ast.Add):
                flatten(e.left)
                flatten(e.right)
            elif isinstance(e, ast.Name):
                local = self.assigns_in(func).get(e.id)
                if isinstance(local, (ast.List, ast.BinOp)) and not self.name_is_mutated(e.id, func):
                    flatten(local)
                elif isinstance(local, ast.Subscript) and isinstance(local.value, ast.Name) and \
                        self.name_is_mutated(local.value.id, func):
                    history = local.value.id  # e.g. recent = history[-10:]: the trim is seen on `history`
                    static = False
                else:
                    # only a list that grows (append/extend) is "history"; a trimmed copy is not
                    if self.name_is_mutated(e.id, func) or self.name_is_mutated(e.id, None):
                        history = e.id
                    static = False
            else:
                static = False

        flatten(msgs)
        for el in elts:
            if isinstance(el, ast.Dict):
                d = {k.value: v for k, v in zip(el.keys, el.values) if isinstance(k, ast.Constant)}
                role = d.get("role")
                content = d.get("content")
                if isinstance(role, ast.Constant) and role.value in ("system", "developer"):
                    system_expr = content
                elif content is not None and self.resolve(content, func).dynamic:
                    static = False
            else:
                static = False
        return system_expr, history, static

    def name_is_mutated(self, name, func) -> bool:
        scope = func if func is not None else self.tree
        for n in ast.walk(scope):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                    and n.func.value.id == name and n.func.attr in ("append", "extend", "insert"):
                return True
            if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id == name:
                return True
        return False

    def history_trimmed(self, name, func) -> bool:
        scope = func if func is not None else self.tree
        src = ast.get_source_segment(self.text, scope) if func is not None else self.text
        return history_is_trimmed(name, src or "")

    def appended_in_same_loop(self, name, loop) -> bool:
        if loop is None:
            return False
        for n in ast.walk(loop):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) \
                    and n.func.value.id == name and n.func.attr in ("append", "extend"):
                return True
        return False

    def check_call(self, node: ast.Call):
        name = dotted(node.func)
        tail = name.split(".")
        func = self.func_of(node)
        api = None
        if name.endswith("chat.completions.create") or name.endswith("chat.completions.parse"):
            api, provider, kind = "chat.completions", "openai", "chat"
        elif name.endswith("responses.create") or name.endswith("responses.parse"):
            api, provider, kind = "responses", "openai", "chat"
        elif name.endswith("messages.create") or name.endswith("messages.stream"):
            api, provider, kind = "messages", "anthropic", "chat"
        elif name.endswith("embeddings.create"):
            api, provider, kind = "embeddings", "openai", "embedding"
        elif name in ("litellm.completion", "litellm.acompletion", "completion", "acompletion") and self.kw(node, "model"):
            api, provider, kind = "litellm", "litellm", "chat"
        elif name in ("litellm.embedding", "litellm.aembedding"):
            api, provider, kind = "litellm", "litellm", "embedding"
        elif tail[-1] in ("generate_content", "generate_content_async") and len(tail) >= 2:
            api, provider, kind = "gemini", "google", "chat"
        elif tail[-1] in ("embed_content",):
            api, provider, kind = "gemini", "google", "embedding"
        elif len(tail) >= 2 and tail[-1] in self.INVOKE and tail[-2] in self.lc_objects:
            return self.check_langchain(node, self.lc_objects[tail[-2]], func)
        elif tail[-1] in self.INVOKE and isinstance(node.func, ast.Attribute) and self.lc_of(node.func.value):
            return self.check_langchain(node, self.lc_of(node.func.value), func)
        elif self.pick(self.consts.wrappers, tail[-1]) and not (func is not None and func.name == tail[-1]):
            arg = self.wrapper_arg(node, self.pick(self.consts.wrappers, tail[-1]))
            info = self.lc_of(arg) if arg is not None else None
            if info and info["type"] == "chat":
                return self.check_langchain(node, info, func, via=tail[-1])
            return
        elif len(tail) >= 2 and tail[-1] in ("embed_documents", "embed_query", "aembed_documents") and tail[-2] in self.lc_objects:
            return self.check_langchain(node, self.lc_objects[tail[-2]], func, embed_kind=tail[-1])
        elif tail[-1] in ("from_documents", "from_texts", "afrom_documents"):
            emb = None
            for a in list(node.args) + [k.value for k in node.keywords]:
                if isinstance(a, ast.Name) and a.id in self.lc_objects and self.lc_objects[a.id]["type"] == "embedding":
                    emb = self.lc_objects[a.id]
            if emb:
                return self.check_langchain(node, emb, func, embed_kind=tail[-1])
            return
        else:
            return

        # model
        m = self.kw(node, "model")
        if m is None and api == "gemini" and isinstance(node.func, ast.Attribute):
            base = node.func.value
            if isinstance(base, ast.Name) and base.id in self.gemini_models:
                model, msrc = self.gemini_models[base.id], "constructor"
            else:
                model, msrc = None, "unknown"
        else:
            mv = self.resolve(m, func) if m is not None else StrVal("", True, 0, "unknown", False)
            model = mv.static if mv.static and (not mv.dynamic or mv.source == "env default") else None
            msrc = mv.source if model else ("not found" if m is None else "dynamic")

        max_tokens = None
        mt = self.kw(node, "max_tokens", "max_completion_tokens", "max_output_tokens")
        if mt is not None:
            max_tokens = self.int_of(mt, func) or "set (not a number)"
        gc = self.kw(node, "generation_config", "config")
        if isinstance(gc, ast.Dict):
            for k, v in zip(gc.keys, gc.values):
                if isinstance(k, ast.Constant) and k.value in ("max_output_tokens", "maxOutputTokens"):
                    max_tokens = self.int_of(v, func) or "set"
        elif isinstance(gc, ast.Call) and self.kw(gc, "max_output_tokens") is not None:
            max_tokens = self.int_of(self.kw(gc, "max_output_tokens"), func) or "set"

        system_expr, history, prompt_static = None, None, True
        if api in ("chat.completions", "litellm") and kind == "chat":
            msgs = self.kw(node, "messages")
            system_expr, history, prompt_static = self.messages_parts(msgs, func) if msgs is not None else (None, None, False)
        elif api == "messages":
            system_expr = self.kw(node, "system")
            msgs = self.kw(node, "messages")
            _, history, prompt_static = self.messages_parts(msgs, func) if msgs is not None else (None, None, False)
        elif api == "responses":
            system_expr = self.kw(node, "instructions")
            inp = self.kw(node, "input")
            if isinstance(inp, ast.List):
                s2, history, prompt_static = self.messages_parts(inp, func)
                system_expr = system_expr or s2
            else:
                prompt_static = inp is not None and not self.resolve(inp, func).dynamic
        elif api == "gemini" and kind == "chat":
            contents = self.kw(node, "contents") or (node.args[0] if node.args else None)
            prompt_static = contents is not None and not self.resolve(contents, func).dynamic
        else:
            prompt_static = False

        cache_control = "cache_control" in (ast.get_source_segment(self.text, node) or "")
        if system_expr is not None and isinstance(system_expr, (ast.Name,)):
            v = self.consts.values.get(system_expr.id) or self.assigns_in(func).get(system_expr.id)
            if isinstance(v, ast.List) and "cache_control" in (ast.get_source_segment(self.text, v) or ""):
                cache_control = True
        sysv = self.resolve(system_expr, func) if system_expr is not None else StrVal("")
        if isinstance(system_expr, ast.List):
            sysv = StrVal("")
            for el in system_expr.elts:
                if isinstance(el, ast.Dict):
                    for k, v in zip(el.keys, el.values):
                        if isinstance(k, ast.Constant) and k.value == "text":
                            sysv = sysv + self.resolve(v, func)
        if sysv.dynamic and not sysv.static:
            prompt_static = False
        elif sysv.dynamic:
            prompt_static = False

        prompt_text = ""
        if kind == "chat":
            src = self.kw(node, "messages") or self.kw(node, "input") or self.kw(node, "contents") or (node.args[0] if node.args else None)
            if isinstance(src, ast.List):
                for el in src.elts:
                    if isinstance(el, ast.Dict):
                        d = {k.value: v for k, v in zip(el.keys, el.values) if isinstance(k, ast.Constant)}
                        if isinstance(d.get("role"), ast.Constant) and d["role"].value == "user" and "content" in d:
                            prompt_text += self.resolve(d["content"], func).static
            elif src is not None:
                prompt_text = self.resolve(src, func).static
        prompt_preview = prompt_text[:300]
        inp_expr = self.kw(node, "input", "contents", "content") if kind == "embedding" else None
        loop_kind, loop = self.loop_info(node)
        call = self.res.add_call(
            file=self.rel, line=node.lineno, function=func.name if func else "<module>", provider=provider, api=api,
            kind=kind, model=mask(model) if model else None, model_source=msrc, max_tokens=max_tokens,
            system_tokens=count_tokens(sysv.static), system_dynamic=sysv.dynamic,
            system_first_dynamic_token=count_tokens(sysv.static[: sysv.first_dynamic]) if sysv.first_dynamic is not None else None,
            system_preview=mask(sysv.static[:160]), prompt_fully_static=bool(prompt_static and kind == "chat"),
            history_var=history, in_loop=loop_kind, request_path=self.in_route(func), cache_control=cache_control,
            retry=self.retry_kind(node, func),
            embed_input=self.describe_embed_input(inp_expr, func) if kind == "embedding" else None,
            prompt_preview=mask(prompt_preview), prompt_static_tokens=count_tokens(prompt_text),
        )
        self.post_checks(call, node, func, loop_kind, loop, history, sysv)

    def describe_embed_input(self, expr, func):
        if expr is None:
            return "unknown"
        if isinstance(expr, ast.Name):
            if func is not None and expr.id in [a.arg for a in func.args.args]:
                return "parameter"
            if expr.id in self.consts.values:
                return "module constant"
            return "variable"
        if isinstance(expr, (ast.List, ast.Constant)):
            return "literal"
        return "expression"

    def check_langchain(self, node, obj, func, embed_kind=None, via=None):
        loop_kind, loop = self.loop_info(node)
        if obj["type"] == "embedding":
            arg = node.args[0] if node.args else None
            call = self.res.add_call(
                file=self.rel, line=node.lineno, function=func.name if func else "<module>", provider=obj["provider"],
                api=f"langchain {obj['class']}.{embed_kind}", kind="embedding", model=obj["model"],
                model_source=obj["model_source"], max_tokens=None, system_tokens=0, system_dynamic=False,
                system_first_dynamic_token=None, system_preview="", prompt_fully_static=False, history_var=None,
                in_loop=loop_kind, request_path=self.in_route(func), cache_control=False,
                retry=self.retry_kind(node, func),
                embed_input="query" if embed_kind == "embed_query" else self.describe_embed_input(arg, func),
            )
            self.post_checks(call, node, func, loop_kind, loop, None, StrVal(""))
            return
        sysv = self.resolve(obj.get("system"), None) if obj.get("system") is not None else StrVal("")
        arg = node.args[0] if node.args else None
        if via:
            arg = self.prompt_arg(node, self.pick(self.consts.wrappers, via) or {})
        history = None
        static = False
        prompt_preview = prompt_static = ""
        if isinstance(arg, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.Name, ast.Call)):
            prompt_static = self.resolve(arg, func).static
            prompt_preview = prompt_static[:300]
        if isinstance(arg, (ast.Constant, ast.JoinedStr)):
            static = not self.resolve(arg, func).dynamic and not obj.get("chain_of")
        elif isinstance(arg, ast.Name):
            history = arg.id if self.name_is_mutated(arg.id, func) else None
        call = self.res.add_call(
            file=self.rel, line=node.lineno, function=func.name if func else "<module>", provider=obj["provider"],
            api=f"langchain {obj['class']}", kind="chat", model=obj["model"], model_source=obj["model_source"],
            max_tokens=obj["max_tokens"], system_tokens=count_tokens(sysv.static), system_dynamic=sysv.dynamic,
            system_first_dynamic_token=None, system_preview=mask(sysv.static[:160]), prompt_fully_static=static,
            history_var=history, in_loop=loop_kind, request_path=self.in_route(func), cache_control=False,
            retry=self.retry_kind(node, func), embed_input=None, defined_at=obj["line"], prompt_preview=mask(prompt_preview),
            prompt_static_tokens=count_tokens(prompt_static),
            defined_in=f"{obj.get('file', self.rel)}:{obj['line']}", via=via, fallbacks=obj.get("fallbacks") or [],
        )
        self.post_checks(call, node, func, loop_kind, loop, history, sysv)

    def post_checks(self, call, node, func, loop_kind, loop, history, sysv: StrVal):
        # function-level facts
        chat_in_func = False
        if func is not None:
            for n in ast.walk(func):
                if isinstance(n, ast.Call) and n is not node:
                    nm = dotted(n.func)
                    t = nm.split(".")
                    if nm.endswith(("chat.completions.create", "messages.create", "responses.create")) or \
                            (len(t) >= 2 and t[-1] in ("invoke", "ainvoke") and t[-2] in self.lc_objects
                             and self.lc_objects[t[-2]]["type"] == "chat"):
                        chat_in_func = True
        unbounded = False
        if loop_kind == "while" and call["retry"] is not None and self.while_is_infinite(loop):
            call["in_loop"] = None  # a retry loop runs once on a normal day
            loop_kind = None
        if loop_kind == "while" and self.while_is_infinite(loop) and call["retry"] is None:
            unbounded = not self.has_counter_guard(loop)
            call["in_loop"] = "agent loop" if unbounded else "while"
        common_checks(self.res, call, chat_in_func=chat_in_func, unbounded=unbounded,
                      history_trimmed=self.history_trimmed(history, func) if history else True,
                      history_in_loop=self.appended_in_same_loop(history, loop) if history else False,
                      cached_func=self.is_cached_func(func))

# ============================================================================= JS / TS


def blank_strings_and_comments(src: str) -> str:
    """Same-length copy with comments and string contents replaced by spaces (quotes kept)."""
    out = list(src)
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            j = n if j == -1 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            j = n if j == -1 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
        elif c in "'\"`":
            q = c
            j = i + 1
            while j < n and src[j] != q:
                if src[j] == "\\":
                    j += 1
                elif q != "`" and src[j] == "\n":
                    break
                j += 1
            for k in range(i + 1, min(j, n)):
                if out[k] != "\n":
                    out[k] = " "
            i = j + 1
        else:
            i += 1
    return "".join(out)


def match_close(mask_src: str, open_pos: int) -> int:
    pairs = {"(": ")", "{": "}", "[": "]"}
    stack = []
    for i in range(open_pos, len(mask_src)):
        ch = mask_src[i]
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in ")}]":
            if stack and stack[-1] == ch:
                stack.pop()
                if not stack:
                    return i
    return len(mask_src) - 1


def match_open(mask_src: str, close_pos: int) -> int:
    pairs = {")": "(", "}": "{", "]": "["}
    depth = 0
    want = mask_src[close_pos]
    for i in range(close_pos, -1, -1):
        ch = mask_src[i]
        if ch == want:
            depth += 1
        elif ch == pairs[want]:
            depth -= 1
            if depth == 0:
                return i
    return 0


def enclosing_openers(mask_src: str, pos: int) -> list[int]:
    """Positions of every unclosed ( { [ before pos, innermost last."""
    stack = []
    for i in range(pos):
        ch = mask_src[i]
        if ch in "({[":
            stack.append(i)
        elif ch in ")}]" and stack:
            stack.pop()
    return stack


JS_STR_LIT = re.compile(r"""^\s*(`(?:[^`\\]|\\.)*`|'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""", re.S)


class JSIndex:
    """Exported / top-level string constants across all JS/TS files, plus model factories and wrappers
    (name -> entries with the file they live in, resolved per call site through imports)."""

    def __init__(self):
        self.consts: dict[str, str] = {}
        self.factories: dict[str, list[dict]] = {}
        self.wrappers: dict[str, list[dict]] = {}

    def collect(self, src: str):
        for m in re.finditer(r"(?:^|\n)\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::\s*[\w<>\[\]| ]+)?=\s*", src):
            lit = JS_STR_LIT.match(src[m.end():])
            if lit:
                self.consts.setdefault(m.group(1), lit.group(1))


def js_strval(expr: str, idx: JSIndex, depth=0) -> StrVal:
    expr = expr.strip().rstrip(",").strip()
    if depth > 5 or not expr:
        return StrVal("", True, 0, "unknown", False)
    lit = JS_STR_LIT.match(expr)
    if lit and lit.group(1) == expr:
        body = expr[1:-1]
        if expr[0] == "`":
            parts = re.split(r"\$\{[^}]*\}", body)
            out = StrVal(parts[0])
            for p in parts[1:]:
                out = out + dyn(0) + StrVal(p)
            return out
        return StrVal(body)
    m = re.fullmatch(r"process\.env\.\w+\s*(?:\?\?|\|\|)\s*(.+)", expr, re.S)
    if m:
        v = js_strval(m.group(1), idx, depth + 1)
        v.source = "env default"
        return v
    if re.fullmatch(r"[A-Za-z_$][\w$]*", expr):
        if expr in idx.consts:
            v = js_strval(idx.consts[expr], idx, depth + 1)
            if v.source == "literal":
                v.source = "constant"
            return v
        return StrVal("", True, 0, "dynamic", True)
    m = re.fullmatch(r"[\w$.]+\(\s*(['\"`][^'\"`]+['\"`])\s*\)", expr)  # openai('gpt-4o'), myProvider.languageModel('x')
    if m:
        return js_strval(m.group(1), idx, depth + 1)
    if "+" in expr:
        parts = re.split(r"\s\+\s", expr)
        if len(parts) > 1:
            out = StrVal("")
            for p in parts:
                out = out + js_strval(p, idx, depth + 1)
            return out
    return StrVal("", True, 0, "dynamic", True)


def js_prop(arg: str, arg_mask: str, *names) -> str | None:
    """Raw source of an object property value at the top level of an object literal."""
    want = 2 if arg_mask.lstrip().startswith("(") else 1
    for name in names:
        for m in re.finditer(rf"(?<![\w$.]){re.escape(name)}\s*:", arg_mask):
            # make sure it is at depth 1 of the object
            depth = 0
            for ch in arg_mask[: m.start()]:
                if ch in "({[":
                    depth += 1
                elif ch in ")}]":
                    depth -= 1
            if depth != want:
                continue
            start = m.end()
            i = start
            d = 0
            while i < len(arg_mask):
                ch = arg_mask[i]
                if ch in "({[":
                    d += 1
                elif ch in ")}]":
                    if d == 0:
                        break
                    d -= 1
                elif ch == "," and d == 0:
                    break
                i += 1
            return arg[start:i].strip()
        # shorthand property: { model, max_tokens }
        if re.search(rf"[{{,]\s*{re.escape(name)}\s*[,}}]", arg_mask):
            return name
    return None


class JSFile:
    CALL_RE = re.compile(
        r"\.(chat\.completions\.create|chat\.completions\.parse|responses\.create|messages\.create|messages\.stream|"
        r"embeddings\.create|generateContent|generateContentStream|embedContent)\s*\(|"
        r"(?<![\w$.])(generateText|streamText|generateObject|streamObject|embedMany|embed)\s*\(\s*\{")
    LC_CHAT = {"ChatOpenAI", "ChatAnthropic", "ChatGoogleGenerativeAI", "ChatGroq", "ChatMistralAI", "AzureChatOpenAI"}

    def __init__(self, rel: str, src: str, idx: JSIndex, res: Result):
        self.rel, self.src, self.idx, self.res = rel, src, idx, res
        self.mask = blank_strings_and_comments(src)
        self.lines = [0]
        for i, ch in enumerate(src):
            if ch == "\n":
                self.lines.append(i + 1)

    def line_of(self, pos: int) -> int:
        lo, hi = 0, len(self.lines) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.lines[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    def header_before(self, pos: int) -> str:
        """Code just before an opening bracket at pos, e.g. 'for (const x of y)' or '.map('."""
        j = pos - 1
        while j >= 0 and self.mask[j] in " \t\n":
            j -= 1
        if j >= 0 and self.mask[j] == ")":
            k = match_open(self.mask, j)
            word = re.search(r"([\w$.]+)\s*$", self.mask[max(0, k - 40):k])
            return (word.group(1) if word else "") + "(...)"
        if self.mask[max(0, j - 1):j + 1] == "=>":
            return "=>"
        word = re.search(r"([\w$.]+)\s*$", self.mask[max(0, j - 40):j + 1])
        return word.group(1) if word else self.mask[max(0, j - 10):j + 1]

    def context(self, pos: int):
        """(loop kind, loop open pos, func open pos, route?, retry kind)."""
        loop_kind, loop_pos, func_pos, route, retry = None, None, None, False, None
        for op in reversed(enclosing_openers(self.mask, pos)):
            ch = self.mask[op]
            head = self.header_before(op)
            if ch == "{":
                if head.startswith(("for(", "for (")) or head == "for(...)":
                    loop_kind = loop_kind or "for"
                    loop_pos = loop_pos or op
                elif head == "while(...)":
                    if loop_kind is None:
                        k = match_open(self.mask, self.mask.rfind(")", 0, op))
                        cond = self.src[k + 1:self.mask.rfind(")", 0, op)].strip()
                        loop_kind = "while-true" if cond in ("true", "1", "!done") else "while"
                        loop_pos = op
                elif head == "do":
                    loop_kind = loop_kind or "while"
                    loop_pos = loop_pos or op
                elif head == "=>" or head.startswith("function") or head.endswith("(...)") and \
                        re.match(r"(async\s+)?[\w$]+\(\.\.\.\)$", head) and not head.startswith(("if(", "switch(", "catch(")):
                    if func_pos is None and head not in ("if(...)", "switch(...)", "catch(...)", "for(...)", "while(...)"):
                        func_pos = op
            elif ch == "(":
                if re.search(r"\.(map|forEach|flatMap|filter|reduce)$", head.replace("(...)", "")) or \
                        re.search(r"\.(map|forEach|flatMap)\s*$", self.mask[max(0, op - 20):op]):
                    loop_kind = loop_kind or "map"
                    loop_pos = loop_pos or op
                pre = self.mask[max(0, op - 40):op]
                if re.search(r"\b(app|router|server|fastify)\.(get|post|put|patch|delete|all|route)\s*$", pre):
                    route = True
                if re.search(r"\b(pRetry|retry|asyncRetry|backOff)\s*$", pre):
                    close = match_close(self.mask, op)
                    opts = self.src[op:close]
                    if re.search(r"retries\s*:\s*(Infinity|\d{3,})|forever\s*:\s*true", opts):
                        retry = "unlimited"
                    else:
                        retry = retry or "capped"
        if re.search(r"export\s+(async\s+)?function\s+(GET|POST|PUT|PATCH|DELETE)\b", self.src):
            route = True
        return loop_kind, loop_pos, func_pos, route, retry

    def lc_ctor(self, cname: str, open_pos: int) -> dict:
        close = match_close(self.mask, open_pos)
        arg, am = self.src[open_pos:close + 1], self.mask[open_pos:close + 1]
        mv = js_strval(js_prop(arg, am, "model", "modelName") or "", self.idx)
        mt = js_prop(arg, am, "maxTokens", "max_tokens", "maxOutputTokens")
        return {"class": cname, "model": mv.static or None, "max_tokens": int(mt) if mt and mt.isdigit() else mt,
                "provider": next((p for k, p in (("Anthropic", "anthropic"), ("Google", "google"), ("Groq", "groq"),
                                                 ("Mistral", "mistral"), ("OpenAI", "openai")) if k in cname), "unknown"),
                "file": self.rel, "line": self.line_of(open_pos)}

    FN_RE = re.compile(r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([\w$]+)\s*(?:<[^>]*>)?\s*\(|"
                       r"(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:function\s*)?\(")

    def functions(self):
        """(name, params, body_start, body_end, def_start) for function declarations and arrow / function consts."""
        out = []
        for m in self.FN_RE.finditer(self.mask):
            name = m.group(1) or m.group(2)
            po = m.end() - 1
            pc = match_close(self.mask, po)
            params = []
            for raw in self.split_top(self.src[po + 1:pc], self.mask[po + 1:pc]):
                pm = re.match(r"\s*(?:\.\.\.)?\{?\s*([\w$]+)", raw)
                if pm:
                    params.append(pm.group(1))
            rest = self.mask[pc + 1:]
            if m.group(2) is not None:  # arrow / function expression
                am = re.match(r"\s*(?::[^=>{]+)?\s*(=>)?\s*", rest)
                start = pc + 1 + am.end()
                if self.mask[start:start + 1] == "{":
                    end = match_close(self.mask, start)
                else:  # expression body: up to the end of the statement
                    end = start
                    depth = 0
                    while end < len(self.mask):
                        ch = self.mask[end]
                        if ch in "({[":
                            depth += 1
                        elif ch in ")}]":
                            if depth == 0:
                                break
                            depth -= 1
                        elif ch in ";\n" and depth == 0:
                            break
                        end += 1
            else:
                bm = re.match(r"\s*(?::[^{]+)?\{", rest)
                if not bm:
                    continue
                start = pc + bm.end()
                end = match_close(self.mask, start)
            out.append((name, params, start, end, m.start()))
        return out

    @staticmethod
    def split_top(src: str, mask: str) -> list[str]:
        parts, depth, last = [], 0, 0
        for i, ch in enumerate(mask):
            if ch in "({[<":
                depth += 1
            elif ch in ")}]>":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append(src[last:i])
                last = i + 1
        if src[last:].strip():
            parts.append(src[last:])
        return parts

    def imports(self) -> dict[str, str]:
        if not hasattr(self, "_imports"):
            imp = {}
            base = Path(self.rel).parent
            for m in re.finditer(r"import\s*\{([^}]*)\}\s*from\s*['\"]([^'\"]+)['\"]", self.src):
                mod = m.group(2)
                path = os.path.normpath((base / mod).as_posix()) if mod.startswith(".") else mod
                for part in m.group(1).split(","):
                    bits = part.strip().split(" as ")
                    if bits[0].strip():
                        imp[bits[-1].strip()] = re.sub(r"\.(ts|tsx|js|jsx|mjs|cjs)$", "", path)
            self._imports = imp
        return self._imports

    def pick(self, table: dict, name: str):
        entries = table.get(name) or []
        if not entries:
            return None
        same = [x for x in entries if x["file"] == self.rel]
        if same:
            return same[0]
        mod = self.imports().get(name)
        if mod:
            m = [x for x in entries if re.sub(r"\.(ts|tsx|js|jsx|mjs|cjs)$", "", x["file"]).removesuffix("/index") == mod]
            if len(m) == 1:
                return m[0]
        return entries[0] if len(entries) == 1 else None

    def collect_factories(self):
        ctor = re.compile(r"new\s+(" + "|".join(self.LC_CHAT) + r")\s*\(")
        for name, params, start, end, _ in self.functions():
            body = self.mask[start:end + 1]
            m = re.search(r"(?:^|return\s+|=>\s*)" + ctor.pattern, body) or (ctor.match(body.lstrip("{ \n")) and ctor.search(body))
            if m and ("return" in body or not body.lstrip().startswith("{")):
                cm = ctor.search(body, m.start())
                self.idx.factories.setdefault(name, []).append(
                    {"file": self.rel, "info": self.lc_ctor(cm.group(1), start + cm.end() - 1)})
            for i, prm in enumerate(params):
                if re.search(rf"(?<![\w$.]){re.escape(prm)}(?:\s*\.\s*\w+\s*\([^()]*\))*\s*\.\s*(invoke|stream|batch)\s*\(", body):
                    self.idx.wrappers.setdefault(name, []).append({"file": self.rel, "idx": i})
                    break

    def collect_wrappers_transitive(self) -> bool:
        changed = False
        for name, params, start, end, _ in self.functions():
            if any(x["file"] == self.rel for x in self.idx.wrappers.get(name, [])):
                continue
            body_src, body_mask = self.src[start:end + 1], self.mask[start:end + 1]
            for m in re.finditer(r"(?<![\w$.])([\w$]+)\s*\(", body_mask):
                w = self.pick(self.idx.wrappers, m.group(1))
                if not w or m.group(1) == name:
                    continue
                po = m.end() - 1
                pc = match_close(body_mask, po)
                args = self.split_top(body_src[po + 1:pc], body_mask[po + 1:pc])
                if w["idx"] < len(args) and args[w["idx"]].strip() in params:
                    self.idx.wrappers.setdefault(name, []).append({"file": self.rel, "idx": params.index(args[w["idx"]].strip())})
                    changed = True
                    break
        return changed

    def lc_of(self, expr: str, lc_vars: dict):
        expr = expr.strip()
        if expr in lc_vars:
            return lc_vars[expr]
        m = re.fullmatch(r"(?:await\s+)?([\w$]+)\s*\([^()]*\)", expr)
        if m:
            f = self.pick(self.idx.factories, m.group(1))
            if f:
                return f["info"]
        m = re.fullmatch(r"new\s+(" + "|".join(self.LC_CHAT) + r")\s*\(.*\)", expr, re.S)
        if m:
            return {"class": m.group(1), "model": None, "max_tokens": None, "provider": "unknown", "file": self.rel, "line": 0}
        return None

    def scope_of(self, pos: int) -> tuple[int, int]:
        """Span of the innermost function around pos, or the whole file."""
        best = (0, len(self.mask))
        for _, _, s, e, _ in self._fns:
            if s <= pos <= e and (e - s) < (best[1] - best[0]):
                best = (s, e)
        return best

    def scan(self):
        self._fns = self.functions()
        lc_vars = []  # (name, info, scope)
        for m in re.finditer(r"(?:const|let|var)\s+([\w$]+)\s*=\s*new\s+(" + "|".join(self.LC_CHAT) + r")\s*\(", self.mask):
            lc_vars.append((m.group(1), self.lc_ctor(m.group(2), self.mask.find("(", m.end() - 1)), self.scope_of(m.start())))
        for m in re.finditer(r"(?:const|let|var)\s+([\w$]+)\s*=\s*(?:await\s+)?([\w$]+)\s*\(", self.mask):
            f = self.pick(self.idx.factories, m.group(2))
            if f:
                lc_vars.append((m.group(1), f["info"], self.scope_of(m.start())))

        def var_at(name, pos):
            """The model a variable holds at pos: the innermost scope that defines it and contains pos."""
            hits = [(s, e, info) for n, info, (s, e) in lc_vars if n == name and s <= pos <= e]
            return min(hits, key=lambda h: h[1] - h[0])[2] if hits else None

        for m in self.CALL_RE.finditer(self.mask):
            self.check_call(m)
        for name in {n for n, _, _ in lc_vars}:
            for m in re.finditer(rf"(?<![\w$.]){re.escape(name)}\.(invoke|stream|batch)\s*\(", self.mask):
                info = var_at(name, m.start())
                if info:
                    self.check_lc(m, info)
        for m in re.finditer(r"(?<![\w$.])([\w$]+)\s*\(\s*\)\s*\.\s*(invoke|stream|batch)\s*\(", self.mask):
            f = self.pick(self.idx.factories, m.group(1))
            if f:
                self.check_lc(m, f["info"], open_at=self.mask.find(".", m.start()))
        for m in re.finditer(r"(?<![\w$.])([\w$]+)\s*\(", self.mask):
            w = self.pick(self.idx.wrappers, m.group(1))
            if not w or re.search(r"function\s*\*?\s*$", self.mask[max(0, m.start() - 20):m.start()]):
                continue  # not a call, or the wrapper's own definition
            po = m.end() - 1
            pc = match_close(self.mask, po)
            args = self.split_top(self.src[po + 1:pc], self.mask[po + 1:pc])
            if w["idx"] >= len(args):
                continue
            a = args[w["idx"]].strip()
            info = var_at(a, m.start()) if re.fullmatch(r"[\w$]+", a) else self.lc_of(a, {})
            if info:
                self.check_lc(m, info, via=m.group(1))

    def check_call(self, m: re.Match):
        method = m.group(1) or m.group(2)
        open_pos = self.mask.find("(", m.start() if m.group(1) is None else m.start(1))
        close = match_close(self.mask, open_pos)
        arg, am = self.src[open_pos:close + 1], self.mask[open_pos:close + 1]
        if method.startswith("chat.completions"):
            api, provider, kind = "chat.completions", "openai", "chat"
        elif method.startswith("responses"):
            api, provider, kind = "responses", "openai", "chat"
        elif method.startswith("messages"):
            api, provider, kind = "messages", "anthropic", "chat"
        elif method == "embeddings.create":
            api, provider, kind = "embeddings", "openai", "embedding"
        elif method in ("generateContent", "generateContentStream"):
            api, provider, kind = "gemini", "google", "chat"
        elif method == "embedContent":
            api, provider, kind = "gemini", "google", "embedding"
        elif method in ("embed", "embedMany"):
            api, provider, kind = "ai-sdk", "ai-sdk", "embedding"
        else:
            api, provider, kind = "ai-sdk", "ai-sdk", "chat"
        model_raw = js_prop(arg, am, "model")
        mv = js_strval(model_raw or "", self.idx)
        model = mv.static if mv.static and (not mv.dynamic or mv.source == "env default") else None
        if provider == "ai-sdk" and model_raw:
            pm = re.match(r"\s*([\w$.]+)\s*\(", model_raw)
            name = pm.group(1).lower() if pm else model_raw.lower()
            for key, prov in (("anthropic", "anthropic"), ("google", "google"), ("gemini", "google"), ("openai", "openai"),
                              ("mistral", "mistral"), ("groq", "groq"), ("deepseek", "deepseek")):
                if key in name:
                    provider = prov
                    break
        if model is None and provider == "google":
            pre = self.src[max(0, open_pos - 300):open_pos]
            gm = re.findall(r"getGenerativeModel\(\s*\{\s*model\s*:\s*['\"`]([^'\"`]+)", pre)
            model = gm[-1] if gm else None
        mt_raw = js_prop(arg, am, "max_tokens", "maxTokens", "max_completion_tokens", "max_output_tokens", "maxOutputTokens")
        max_tokens = None
        if mt_raw is not None:
            max_tokens = int(mt_raw) if mt_raw.isdigit() else (int(self.idx.consts[mt_raw]) if mt_raw in self.idx.consts and self.idx.consts[mt_raw].isdigit() else "set")

        system_raw, history, static = None, None, True
        msgs_raw = js_prop(arg, am, "messages", "input", "contents")
        if kind == "chat":
            system_raw = js_prop(arg, am, "system", "instructions")
            if msgs_raw:
                sm = re.search(r"role\s*:\s*['\"](system|developer)['\"]\s*,\s*content\s*:\s*([^,}]+(?:`[^`]*`)?)", msgs_raw, re.S)
                if sm and not system_raw:
                    system_raw = sm.group(2)
                hm = re.search(r"\.\.\.\s*([\w$]+)", msgs_raw)
                if hm:
                    history, static = hm.group(1), False
                elif re.fullmatch(r"[\w$]+", msgs_raw.strip()):
                    history, static = msgs_raw.strip(), False
                for cm in re.finditer(r"content\s*:\s*([^,}\]]+)", msgs_raw):
                    val = cm.group(1).strip()
                    if system_raw and val == system_raw.strip():
                        continue
                    if js_strval(val, self.idx).dynamic:
                        static = False
            prompt_raw = js_prop(arg, am, "prompt")
            if prompt_raw is not None and js_strval(prompt_raw, self.idx).dynamic:
                static = False
            if msgs_raw is None and prompt_raw is None:
                static = False
        sysv = js_strval(system_raw, self.idx) if system_raw else StrVal("")
        if sysv.dynamic:
            static = False
        prompt_text = ""
        if kind == "chat":
            pr = js_prop(arg, am, "prompt")
            if pr:
                prompt_text = js_strval(pr, self.idx).static
            for um in re.finditer(r"role\s*:\s*['\"]user['\"]\s*,\s*content\s*:\s*(`[^`]*`|'[^']*'|\"[^\"]*\"|[\w$]+)", msgs_raw or ""):
                prompt_text += js_strval(um.group(1), self.idx).static
        prompt_preview = prompt_text[:300]
        cache_control = "cache_control" in arg or "cacheControl" in arg or "providerOptions" in arg and "cache" in arg
        loop_kind, loop_pos, func_pos, route, retry = self.context(open_pos)
        unbounded = False
        if loop_kind == "while-true":
            body = self.src[loop_pos:match_close(self.mask, loop_pos)]
            if re.search(r"\btry\s*\{", body[: max(0, open_pos - loop_pos)]) and re.search(r"catch\s*\([^)]*\)\s*\{[^}]*continue", body, re.S):
                retry = retry or "unlimited"
                loop_kind = None  # a retry loop runs once on a normal day
            else:
                unbounded = not re.search(r"(step|iter|turn|count|attempt|MAX)\w*\s*(>=|>|<|<=)", body)
                loop_kind = "agent loop" if unbounded else "while"
        func_src = self.src[func_pos:match_close(self.mask, func_pos)] if func_pos is not None else self.src
        chat_in_func = bool(re.search(r"\.(chat\.completions\.create|messages\.create|responses\.create)\s*\(|generateText\s*\(", func_src)) \
            and kind == "embedding"
        trimmed = True
        hist_in_loop = False
        if history:
            pushed = re.search(rf"\b{re.escape(history)}\.(push|unshift)\s*\(", self.src)
            trimmed = not pushed or history_is_trimmed(history, self.src)
            if loop_pos is not None and pushed:
                body = self.src[loop_pos:match_close(self.mask, loop_pos)]
                hist_in_loop = bool(re.search(rf"\b{re.escape(history)}\.push\s*\(", body))
        embed_input = None
        if kind == "embedding":
            raw = js_prop(arg, am, "input", "value", "values", "content", "contents") or ""
            r0 = raw.strip()
            if r0.startswith(("[", "'", '"', "`")):
                embed_input = "literal"
            elif r0 in self.idx.consts or re.fullmatch(r"[A-Z][A-Z0-9_]+", r0):
                embed_input = "module constant"
            elif re.fullmatch(r"[\w$.]*(query|question|message|msg|text|input|prompt|q)\b", r0, re.I):
                embed_input = "parameter"
            else:
                embed_input = "variable"
            if loop_kind == "map":
                embed_input = "loop over a list"
        call = self.res.add_call(
            file=self.rel, line=self.line_of(m.start()), function=None, provider=provider, api=api, kind=kind,
            model=mask(model) if model else None, model_source=mv.source if model else ("not found" if model_raw is None else "dynamic"),
            max_tokens=max_tokens, system_tokens=count_tokens(sysv.static), system_dynamic=sysv.dynamic,
            system_first_dynamic_token=count_tokens(sysv.static[: sysv.first_dynamic]) if sysv.first_dynamic is not None else None,
            system_preview=mask(sysv.static[:160]), prompt_fully_static=bool(static and kind == "chat"), history_var=history,
            in_loop=loop_kind, request_path=route, cache_control=cache_control, retry=retry, embed_input=embed_input,
            prompt_preview=mask(prompt_preview), prompt_static_tokens=count_tokens(prompt_text),
        )
        cached_func = bool(re.search(r"\b(cache|memo|redis|lru)\w*", func_src, re.I)) and "cache_control" not in func_src
        common_checks(self.res, call, chat_in_func=chat_in_func, unbounded=unbounded, history_trimmed=trimmed,
                      history_in_loop=hist_in_loop, cached_func=cached_func)

    def check_lc(self, m: re.Match, info: dict, via: str | None = None, open_at: int | None = None):
        open_pos = self.mask.find("(", open_at if open_at is not None else m.start())
        close = match_close(self.mask, open_pos)
        arg = self.src[open_pos + 1:close].strip()
        if via:  # the prompt is usually the wrapper's last argument
            parts = self.split_top(self.src[open_pos + 1:close], self.mask[open_pos + 1:close])
            arg = parts[-1].strip() if parts else ""
        pv = js_strval(arg, self.idx) if (JS_STR_LIT.match(arg) or re.fullmatch(r"[\w$]+", arg)) else StrVal("", True)
        static = bool(JS_STR_LIT.match(arg)) and not pv.dynamic
        prompt_text = pv.static
        prompt_preview = prompt_text[:300]
        loop_kind, loop_pos, func_pos, route, retry = self.context(open_pos)
        call = self.res.add_call(
            file=self.rel, line=self.line_of(m.start()), function=None, provider=info["provider"], api=f"langchain {info['class']}",
            kind="chat", model=info["model"], model_source="constructor", max_tokens=info["max_tokens"], system_tokens=0,
            system_dynamic=False, system_first_dynamic_token=None, system_preview="", prompt_fully_static=static,
            history_var=None, in_loop=loop_kind, request_path=route, cache_control=False, retry=retry, embed_input=None,
            prompt_preview=mask(prompt_preview), via=via, prompt_static_tokens=count_tokens(prompt_text),
            defined_in=f"{info['file']}:{info['line']}" if info.get("line") else None,
        )
        common_checks(self.res, call, chat_in_func=False, unbounded=False, history_trimmed=True, history_in_loop=False, cached_func=False)

# ============================================================================= checks shared by both languages

CACHE_MIN_TOKENS = 1024


def history_is_trimmed(h: str, src: str) -> bool:
    """True if the code visibly limits how much of the history list is sent."""
    h = re.escape(h)
    pats = [rf"\b{h}\s*\[\s*-", rf"\b{h}\.slice\(\s*-", rf"\b{h}\.(splice|shift)\(", rf"\bdel\s+{h}\s*\[",
            rf"\b{h}\.pop\(\s*0", rf"\w*(trim|truncat|summari[sz]|window|prune|compact)\w*\s*\(\s*{h}\b",
            r"\b(max_?history|MAX_HISTORY|maxHistory|history_?limit|HISTORY_LIMIT|ConversationSummary\w*|trim_messages)\b"]
    return any(re.search(p, src) for p in pats)


def common_checks(res: Result, call: dict, *, chat_in_func: bool, unbounded: bool, history_trimmed: bool,
                  history_in_loop: bool, cached_func: bool):
    kind, provider, model = call["kind"], call["provider"], call["model"] or ""
    if kind == "chat":
        if call["max_tokens"] is None and provider != "anthropic":
            res.flag(call, "no_max_tokens", "review",
                     "No output limit. One runaway answer is billed in full; set max_tokens a little above your longest normal answer.")
        if call["system_tokens"] >= CACHE_MIN_TOKENS:
            if (provider == "anthropic" or "claude" in model) and not call["cache_control"]:
                res.flag(call, "no_prompt_caching", "safe",
                         f"System prompt is ~{call['system_tokens']} fixed tokens, sent on every call with no cache_control. "
                         "Cached reads cost about a tenth of normal input.")
            if provider in ("openai", "litellm", "ai-sdk") and call["system_dynamic"] and \
                    (call["system_first_dynamic_token"] or 0) < call["system_tokens"] * 0.2:
                res.flag(call, "cache_prefix_broken", "safe",
                         f"A changing value sits at the start of a ~{call['system_tokens']}-token system prompt, so OpenAI's "
                         "automatic prompt caching never matches. Move changing values to the end.")
        if call["history_var"] and not history_trimmed and not history_in_loop:
            res.flag(call, "history_resend", "review",
                     f"`{call['history_var']}` grows every turn and is sent in full, so each message costs more than the last. "
                     "Keep the last few turns (or a summary).")
        if maybe_expensive(model) and (
                (isinstance(call["max_tokens"], int) and call["max_tokens"] <= 50) or SIMPLE_TASK.search((call["system_preview"] or "") + " " + (call.get("prompt_preview") or ""))):
            res.flag(call, "expensive_model_simple_task", "review",
                     f"{model} does a short, simple job (classify / route / yes-no). If it is a large model, a small one "
                     "usually does this well; test it first (Model Comparator). Confirmed against live prices by estimate_cost.py.")
        if call["prompt_fully_static"] and not cached_func:
            res.flag(call, "static_no_cache", "safe",
                     "The prompt never changes, so every call pays for the same answer. Cache the first result.")
    if call["retry"] == "unlimited":
        res.flag(call, "unlimited_retries", "safe",
                 "Retries have no cap. During an outage or a bad request this keeps paying (and hammering the API). Cap at 3–5 with backoff.")
    if unbounded:
        res.flag(call, "unbounded_loop", "safe",
                 "The agent loop has no step limit. A confused agent can call the model dozens of times for one task. Add a max-steps cap.")
    if kind == "embedding":
        src = call["embed_input"]
        if src in ("module constant", "literal", "loop over a list") and (call["request_path"] or chat_in_func) or \
                (src in ("variable",) and chat_in_func and "from_documents" in (call["api"] or "")):
            res.flag(call, "embeddings_recomputed", "safe",
                     "The same fixed texts are embedded again on every request. Embed them once, store the vectors, and only embed the new query.")

# ============================================================================= driver


def scan(root: Path) -> Result:
    res = Result(root)
    py_files, js_files = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for f in filenames:
            p = Path(dirpath) / f
            if SECRET_FILE.search(f):
                res.skipped_secret_files += 1
                continue
            if p.suffix in PY_EXT:
                py_files.append(p)
            elif p.suffix in JS_EXT and not f.endswith((".min.js", ".d.ts")):
                js_files.append(p)
    consts, idx = PyConsts(), JSIndex()
    parsed_py = []
    for p in sorted(py_files):
        if p.stat().st_size > MAX_FILE_BYTES:
            continue
        text = p.read_text(errors="replace")
        rel = str(p.relative_to(root))
        res.secrets += find_secrets(rel, text)
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            res.parse_errors.append(f"{rel}: {e.msg} (line {e.lineno})")
            continue
        consts.collect(tree)
        parsed_py.append((rel, text, tree))
    js_texts = []
    for p in sorted(js_files):
        if p.stat().st_size > MAX_FILE_BYTES:
            continue
        text = p.read_text(errors="replace")
        rel = str(p.relative_to(root))
        res.secrets += find_secrets(rel, text)
        idx.collect(text)
        js_texts.append((rel, text))
    pyfiles = [PyFile(rel, text, tree, consts, res) for rel, text, tree in parsed_py]
    for pf in pyfiles:  # first pass: model registries, factories and wrappers, across files
        pf.collect_registries()
    for pf in pyfiles:
        pf.collect_factories()
    for _ in range(8):  # wrappers of wrappers, until nothing new turns up
        if not any([pf.collect_wrappers_transitive() for pf in pyfiles]):
            break
    for pf in pyfiles:
        pf.scan()
    jsfiles = [JSFile(rel, text, idx, res) for rel, text in js_texts]
    for jf in jsfiles:
        jf.collect_factories()
    for _ in range(8):
        if not any([jf.collect_wrappers_transitive() for jf in jsfiles]):
            break
    for jf in jsfiles:
        jf.scan()
    res.files_scanned = len(parsed_py) + len(js_texts)
    # one retry finding per function: keep it on the chat call, which is what the fix wraps;
    # one max_tokens finding per model definition: the fix goes where the model is created
    by_id = {c["id"]: c for c in res.calls}
    seen, keep = {}, []
    for f in sorted(res.findings, key=lambda f: (by_id[f["call"]]["kind"] != "chat", int(f["call"][1:]))):
        c = by_id[f["call"]]
        if f["code"] == "unlimited_retries" and c["function"]:
            key = (f["code"], c["file"], c["function"])
        elif f["code"] == "no_max_tokens" and c.get("defined_in"):
            key = (f["code"], c["defined_in"])
        else:
            key = id(f)
        if key in seen:
            seen[key]["covers"].append(f["call"])
            continue
        if f["code"] == "no_max_tokens" and c.get("defined_in"):
            fl, ln = c["defined_in"].rsplit(":", 1)
            f["file"], f["line"] = fl, int(ln)
            f["detail"] = "No output limit where the model is created, so every call through it can run away. " \
                          "Set max_tokens there, a little above your longest normal answer."
        f["covers"] = [f["call"]]
        seen[key] = f
        keep.append(f)
    res.findings = sorted(keep, key=lambda f: int(f["call"][1:]))
    for c in res.calls:
        if not c["model"]:
            res.notes.append(f"{c['id']} {c['file']}:{c['line']}: model not found in code (set it in usage.json).")
    return res


def to_json(res: Result) -> dict:
    return {
        "scanner": f"llm-cost-guard scan_llm_calls.py {VERSION}",
        "root": str(res.root.name),
        "files_scanned": res.files_scanned,
        "secret_files_skipped": res.skipped_secret_files,
        "token_method": TOKEN_METHOD,
        "calls": res.calls,
        "findings": res.findings,
        "hardcoded_keys": res.secrets,
        "parse_errors": res.parse_errors,
        "notes": res.notes,
    }


def summary(data: dict) -> str:
    lines = [f"Scanned {data['files_scanned']} files ({data['secret_files_skipped']} secret files skipped, never opened).",
             f"LLM calls found: {len(data['calls'])}"]
    for c in data["calls"]:
        extra = []
        if c["in_loop"]:
            extra.append(f"in {c['in_loop']}")
        if c["system_tokens"]:
            extra.append(f"system ~{c['system_tokens']} tok")
        if c["max_tokens"] is not None:
            extra.append(f"max_tokens {c['max_tokens']}")
        if c.get("via"):
            extra.append(f"via {c['via']}()")
        if c.get("fallbacks"):
            extra.append("falls back to " + ", ".join(c["fallbacks"]))
        lines.append(f"  {c['id']}  {c['file']}:{c['line']}  {c['kind']:<9} {c['provider']:<9} {c['model'] or '?':<24} {', '.join(extra)}")
    lines.append(f"Findings: {len(data['findings'])}")
    for f in data["findings"]:
        lines.append(f"  [{f['label']}] {f['code']:<28} {f['call']} {f['file']}:{f['line']}")
    if data["hardcoded_keys"]:
        lines.append("Hardcoded keys (values never shown):")
        for s in data["hardcoded_keys"]:
            lines.append(f"  {s['file']}:{s['line']}  {s['kind']}")
    for n in data["notes"] + data["parse_errors"]:
        lines.append(f"Note: {n}")
    return mask("\n".join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", type=Path)
    ap.add_argument("--json", dest="json_out", help="write full JSON here ('-' for stdout)")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    if not a.root.is_dir():
        sys.exit(f"not a folder: {a.root}")
    data = to_json(scan(a.root.resolve()))
    text = mask(json.dumps(data, indent=2, ensure_ascii=False))
    if a.json_out == "-":
        print(text)
        return
    if a.json_out:
        Path(a.json_out).write_text(text)
    if not a.quiet:
        print(summary(data))


if __name__ == "__main__":
    main()
