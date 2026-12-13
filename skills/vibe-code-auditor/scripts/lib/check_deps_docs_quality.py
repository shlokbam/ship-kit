"""Areas 6–8: Dependencies and config, README and docs, Code quality."""
from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path

from .common import S, line_of, match_close
from .inventory import JS_USED_WITHOUT_IMPORT, PY_USED_WITHOUT_IMPORT, norm_dist

# ============================================================================= 6. dependencies and config
D = "deps"
LOCKFILES_JS = ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock", "npm-shrinkwrap.json")
LOCKFILES_PY = ("poetry.lock", "uv.lock", "Pipfile.lock", "pdm.lock", "requirements.lock", "conda-lock.yml")


def deps_checks(pr, fs, deps, py_imp, npm_imp, pkg_results):
    py_deps = [d for d in deps if d["eco"] == "pypi"]
    npm_deps = [d for d in deps if d["eco"] == "npm"]
    has_py_manifest = bool(py_deps) or any(Path(r).name.lower() in ("requirements.txt", "pyproject.toml", "pipfile", "setup.py", "environment.yml") or re.match(r"requirements.*\.txt$", Path(r).name.lower()) for r in pr.configs)
    if py_imp and not has_py_manifest:
        first = next(iter(py_imp.values()))[0]
        fs.add("DEP_NO_MANIFEST", D, S("warn", "critical"), first[0], first[1], "Python packages are used but there's no requirements.txt or pyproject.toml",
               f"The code imports {len(py_imp)} third-party package(s) ({', '.join(sorted(py_imp)[:5])}), but nothing lists them, "
               "so a fresh install or a deploy fails.",
               "Create requirements.txt listing each package with its version (pip freeze shows what you have installed).")
    if npm_imp and not pr.package_jsons:
        first = next(iter(npm_imp.values()))[0]
        fs.add("DEP_NO_MANIFEST", D, S("warn", "critical"), first[0], first[1], "npm packages are imported but there's no package.json",
               "Nothing records the dependencies, so nobody else can install and run this.", "Run `npm init -y` and `npm install` each package.")
    # undeclared imports (only when a manifest exists)
    declared_py = {norm_dist(d["name"]) for d in py_deps} | {norm_dist(x) for d in py_deps for x in d.get("extras", [])}
    skip_files = {f.rel for f in pr.files if f.skip}
    if has_py_manifest:
        for dist, uses in sorted(py_imp.items()):
            uses = [u for u in uses if u[0] not in skip_files]
            if not uses:
                continue
            if dist in declared_py or any(dist.startswith(x + "-") or x.startswith(dist + "-") for x in declared_py):
                continue
            from .inventory import PROVIDED_BY
            if PROVIDED_BY.get(dist, set()) & declared_py:
                continue
            r = pkg_results.get(f"pypi:{dist}", {})
            if r.get("status") == "missing":
                continue  # reported by the package check
            f0 = uses[0]
            fs.add("DEP_UNDECLARED", D, S("polish", "warn"), f0[0], f0[1], f"`{f0[2]}` is imported but not in your dependencies",
                   "It works on your machine because it happens to be installed; a fresh install or deploy crashes with ModuleNotFoundError.",
                   f"Add `{dist}` (with a version) to requirements.txt / pyproject.toml.", key=("DEP_UNDECLARED", "py", dist))
    for rel, pj in pr.package_jsons.items():
        base = str(Path(rel).parent.as_posix())
        declared = set((pj.get("dependencies") or {})) | set((pj.get("devDependencies") or {})) | set((pj.get("peerDependencies") or {})) | set((pj.get("optionalDependencies") or {}))
        workspace = bool(pj.get("workspaces"))
        skip_files = {f.rel for f in pr.files if f.skip}
        for pkg, uses in sorted(npm_imp.items()):
            local_uses = [u for u in uses if (base == "." or u[0].startswith(base + "/")) and u[0] not in skip_files]
            if not local_uses or pkg in declared:
                continue
            if workspace or any(pkg in (p2.get("dependencies") or {}) or pkg in (p2.get("devDependencies") or {}) for r2, p2 in pr.package_jsons.items() if base != "." and r2 == "package.json"):
                continue
            if pkg_results.get(f"npm:{pkg}", {}).get("status") == "missing":
                continue
            if any(pkg == (p2.get("name")) for p2 in pr.package_jsons.values()):
                continue
            u = local_uses[0]
            fs.add("DEP_UNDECLARED", D, S("polish", "warn"), u[0], u[1], f"`{pkg}` is imported but not in package.json",
                   "It only works because something else pulled it in; a clean install or a deploy can break.",
                   f"Run `npm install {pkg}` so it's listed.", key=("DEP_UNDECLARED", "npm", pkg))
        # lockfile
        prod = pj.get("dependencies") or {}
        if (prod or pj.get("devDependencies")) and not any(pr.exists((base + "/" if base != "." else "") + lf) or pr.exists(lf) for lf in LOCKFILES_JS):
            fs.add("DEP_NO_LOCKFILE", D, "warn", rel, None, "No lockfile (package-lock.json / yarn.lock / pnpm-lock.yaml)",
                   "Without it every install can pull newer versions than you tested, so the deploy may not match your machine.",
                   "Run `npm install` and commit the package-lock.json it creates.")
        loose = [n for n, v in {**prod, **(pj.get("devDependencies") or {})}.items() if isinstance(v, str) and v.strip() in ("*", "latest", "", "x", "next")]
        if loose:
            fs.add("DEP_UNPINNED", D, "warn", rel, None, f"{len(loose)} package(s) use \"*\" or \"latest\": {', '.join(loose[:6])}",
                   "Any future major version, with breaking changes, gets installed automatically.",
                   "Replace them with the version you use now (e.g. \"^4.2.0\").")
        locks = [lf for lf in LOCKFILES_JS if pr.exists((base + "/" if base != "." else "") + lf)]
        if len(locks) > 1:
            fs.add("DEP_TWO_LOCKFILES", D, "polish", rel, None, f"Two lockfiles: {', '.join(locks)}",
                   "Different tools can install different versions.", "Keep the one for the package manager you use; delete the other.")
    # Python pinning
    if py_deps:
        has_lock = any(pr.exists(lf) or any(p.endswith("/" + lf) for p in pr.all_paths) for lf in LOCKFILES_PY)
        unpinned = [d for d in py_deps if not d["pinned"] and not d["dev"] and Path(d["file"]).name.lower().endswith(".txt")]
        if unpinned and not has_lock:
            names = ", ".join(d["name"] for d in unpinned[:8]) + (" …" if len(unpinned) > 8 else "")
            fs.add("DEP_UNPINNED", D, S("polish", "warn"), unpinned[0]["file"], unpinned[0]["line"],
                   f"{len(unpinned)} of {len([d for d in py_deps if not d['dev']])} Python packages have no exact version",
                   f"Unpinned: {names}. Each deploy installs whatever is newest, so code that works today can break "
                   "tomorrow without any change on your side (LangChain and OpenAI SDKs change often).",
                   "Pin exact versions (package==1.2.3). `pip freeze` shows the versions you're running now.")
    # unused dependencies
    used_text = "\n".join(t for r, t in pr.configs.items() if not Path(r).name.lower().startswith("readme")
                           and Path(r).name.lower() not in ("package.json", "package-lock.json", "requirements.txt", "pyproject.toml"))
    scripts_text = " ".join(" ".join((pj.get("scripts") or {}).values()) for pj in pr.package_jsons.values())
    frozen = set()
    for f in {d["file"] for d in py_deps}:
        rows = [d for d in py_deps if d["file"] == f]
        if f.lower().endswith(".txt") and len(rows) >= 15 and sum(d["pinned"] for d in rows) / len(rows) >= 0.8:
            frozen.add(f)  # a `pip freeze` list: most entries are dependencies of dependencies
    for d in deps:
        if d.get("local") or d["file"] in frozen:
            continue
        reg = pkg_results.get(f"{d['eco']}:{norm_dist(d['name']) if d['eco'] == 'pypi' else d['name']}", {})
        if reg.get("status") == "missing":
            continue  # reported as a fake package
        if d["eco"] == "pypi":
            n = norm_dist(d["name"])
            if n in py_imp or PY_USED_WITHOUT_IMPORT.match(n) or d["dev"]:
                continue
            import_name = n.replace("-", "_")
            if any(re.search(rf"\b(import|from)\s+{re.escape(import_name)}\b", f.text) for f in pr.py()):
                continue
            if re.search(rf"\b{re.escape(d['name'])}\b", scripts_text + "\n".join(t for r, t in pr.configs.items() if re.search(r"(dockerfile|procfile|makefile|\.ya?ml|\.toml)$", r.lower()) and not r.lower().endswith("pyproject.toml"))):
                continue
            fs.add("DEP_UNUSED", D, "polish", d["file"], d["line"], f"`{d['name']}` is listed but never imported",
                   "Unused packages make installs slower and bigger, and each one is extra attack surface.",
                   "Remove it if nothing uses it (some tools are used without an import; keep those).", confidence="check",
                   key=("DEP_UNUSED", d["name"]))
        else:
            n = d.get("alias") or d["name"]
            if n in npm_imp or JS_USED_WITHOUT_IMPORT.match(n) or d["dev"]:
                continue
            if re.search(rf"""['"`]{re.escape(n)}(/[^'"`]*)?['"`]""", used_text) or re.search(rf"\b{re.escape(n)}\b", scripts_text):
                continue
            if any(re.search(rf"""['"]{re.escape(n)}(/[^'"]*)?['"]""", f.text) for f in pr.files if f.is_js or f.ext in (".html", ".css")):
                continue
            if any(n in t for r, t in pr.configs.items() if r.endswith((".css", ".scss"))):
                continue
            fs.add("DEP_UNUSED", D, "polish", d["file"], d["line"], f"`{n}` is in dependencies but never imported",
                   "It's installed (and shipped) for nothing.", "Remove it if nothing uses it.", confidence="check",
                   key=("DEP_UNUSED", n))

# ============================================================================= 7. README and docs
O = "docs"
TEMPLATE_README = re.compile(r"(This is a \[Next\.js\]\(https://nextjs\.org\) project bootstrapped|# React \+ (TypeScript \+ )?Vite|"
                             r"Getting Started with Create React App|This template provides a minimal setup|"
                             r"# Vue 3 \+ (TypeScript \+ )?Vite|This is a new \[\*\*React Native\*\*\]|"
                             r"Welcome to your new TanStack app|# create-svelte|Everything you need to build a Svelte project)", re.I)
RUN_CMD = re.compile(r"(?i)(npm (i|install|run|start)|pnpm|yarn|bun (i|install|run|dev)|pip3? install|poetry (install|run)|uv (sync|run|pip)|"
                     r"docker( compose|-compose)? (up|run|build)|python3? \S+\.py|python3? -m|streamlit run|uvicorn|flask run|"
                     r"gunicorn|manage\.py runserver|make \w+|npx |node \S+\.(c|m)?js|conda (env|install)|deno (run|task))")


def docs_checks(pr, fs, env, env_example, real_in_example, sdk_env=None):
    rm = pr.readme()
    lic = any(re.match(r"(license|licence|copying)([-.]\w+)*$", Path(p).name, re.I) for p in pr.all_paths if "/" not in p)
    if not rm:
        fs.add("DOC_NO_README", O, "warn", None, None, "No README",
               "Nobody (including a recruiter or future you) can tell what this is, how to run it, or what it needs.",
               "Add a README: one paragraph on what it does, how to install and run it, and the environment variables it needs.")
    else:
        rel, text = rm
        body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        if TEMPLATE_README.search(body):
            fs.add("DOC_TEMPLATE_README", O, "warn", rel, 1, "README is still the framework's template",
                   "It describes the starter template, not your app.",
                   "Replace it with what your app does, how to run it, and its environment variables.")
        elif not RUN_CMD.search(body) and not any(RUN_CMD.search(t) for r, t in pr.configs.items()
                                                  if r.lower().endswith((".md", ".mdx")) and r != rel and
                                                  re.search(r"(?i)(develop|contribut|setup|install|getting.?started|readme|docs/)", r)):
            fs.add("DOC_NO_SETUP", O, "warn", rel, None, "README doesn't say how to run the project",
                   "There's no install or start command, so someone cloning it has to guess.",
                   "Add a Setup section with the exact commands (install, set env vars, start).")
        if len(body.strip()) < 120 and not TEMPLATE_README.search(body):
            fs.add("DOC_THIN_README", O, "polish", rel, 1, "README is only a line or two",
                   "It doesn't explain what the project does or how to use it.", "Add a short description, setup steps and a screenshot.")
        # commands in README that don't match the project
        scripts = {}
        for pj in pr.package_jsons.values():
            scripts.update(pj.get("scripts") or {})
        for m in re.finditer(r"(?m)(?:npm run|pnpm(?: run)?|yarn(?: run)?|bun run)\s+([\w:\-]+)", body):
            s = m.group(1)
            if s in ("install", "add", "i", "dlx", "create", "exec", "test", "start") and s not in scripts:
                if s != "start" or not pr.package_jsons:
                    continue
                if any("main" in pj or "server.js" in str(pj) for pj in pr.package_jsons.values()):
                    continue
            if pr.package_jsons and s not in scripts and s not in ("install", "add", "i", "dlx", "create", "exec"):
                fs.add("DOC_WRONG_COMMAND", O, "warn", rel, line_of(text, m.start()), f"README says `{m.group(0)}`, but there's no `{s}` script",
                       "Following the README fails at that step.", f"Fix the command or add a \"{s}\" script to package.json.",
                       key=("DOC_WRONG_COMMAND", s))
        for m in re.finditer(r"(?m)\b(?:python3?|streamlit run|flask --app|gunicorn|uvicorn|node|nodemon)\s+([\w./\-]+\.(?:py|js|mjs|cjs|ts))\b", body):
            p = m.group(1).lstrip("./")
            if re.search(r"(?i)path/to|your[_-]|my[_-]?(script|file|app)|example|<|\{|\.\.\.", p):
                continue
            if not pr.exists(p) and not any(x.endswith("/" + p) for x in pr.all_paths):
                fs.add("DOC_WRONG_COMMAND", O, "warn", rel, line_of(text, m.start()), f"README runs `{m.group(1)}`, which doesn't exist",
                       "Following the README fails at that step.", "Update the command to the real entry file.", key=("DOC_WRONG_COMMAND", p))
        for m in re.finditer(r"(?m)\buvicorn\s+([\w.]+):(\w+)", body):
            mod = m.group(1).replace(".", "/") + ".py"
            if not pr.exists(mod) and not any(x.endswith("/" + mod) for x in pr.all_paths):
                fs.add("DOC_WRONG_COMMAND", O, "warn", rel, line_of(text, m.start()), f"README starts `{m.group(1)}:{m.group(2)}`, but `{mod}` doesn't exist",
                       "Following the README fails at that step.", "Update the module path.", key=("DOC_WRONG_COMMAND", mod))
        for m in re.finditer(r"(?m)-r\s+([\w.\-/]+\.txt)", body):
            if not pr.exists(m.group(1)) and not any(x.endswith("/" + m.group(1)) for x in pr.all_paths):
                fs.add("DOC_WRONG_COMMAND", O, "warn", rel, line_of(text, m.start()), f"README installs from `{m.group(1)}`, which doesn't exist",
                       "Following the README fails at that step.", "Create the file or fix the name.", key=("DOC_WRONG_COMMAND", m.group(1)))
    # environment variables
    needed = {k: v for k, v in env.items()}
    sdk_env = sdk_env or {}
    alt_groups = [set(names.split("|")) for _, names in __import__("lib.inventory", fromlist=["SDK_ENV"]).SDK_ENV]
    for k, v in sdk_env.items():
        group = next((g for g in alt_groups if k in g), {k})
        if not (group & set(needed)):
            needed[sorted(group)[0] if len(group) > 1 and not (group & set(env_example)) else (next(iter(group & set(env_example)), k))] = v
    if needed:
        documented = set(env_example) | (set(re.findall(r"\b([A-Z][A-Z0-9_]{2,})\b", rm[1])) if rm else set())
        missing = sorted(k for k in needed if k not in documented)
        if not pr.env_examples and missing:
            rel0, ln0 = needed[missing[0]][0]
            fs.add("DOC_NO_ENV_EXAMPLE", O, "warn", rel0, ln0,
                   f"No .env.example: the code needs {len(needed)} environment variable(s)" + (f", {len(missing)} not mentioned anywhere" if len(missing) < len(needed) else ""),
                   f"Needed: {', '.join(sorted(needed)[:10])}{' …' if len(needed) > 10 else ''}. Without a list, anyone running it "
                   "(or your host) gets crashes or silent failures until they guess every name.",
                   "Add a .env.example with every variable name and an empty or dummy value (never real keys).",
                   fixable="env_example", names=sorted(needed))
        elif missing:
            rel0, ln0 = needed[missing[0]][0]
            fs.add("DOC_ENV_UNDOCUMENTED", O, "warn", rel0, ln0, f"{len(missing)} environment variable(s) missing from .env.example: {', '.join(missing[:8])}",
                   "Whoever sets up the app won't know to set them, so those features break.",
                   "Add them to .env.example (names only).", fixable="env_example", names=missing)
        implicit = set(sdk_env)
        stale = sorted(k for k in env_example if k not in needed and k not in implicit
                       and not re.match(r"^(NODE_ENV|PORT|HOST|DEBUG|LOG_LEVEL|TZ|NEXTAUTH_URL|AUTH_\w+)$", k))
        if stale and pr.env_examples:
            fs.add("DOC_ENV_STALE", O, "polish", pr.env_examples[0], None, f".env.example lists {len(stale)} variable(s) the code never reads: {', '.join(stale[:6])}",
                   "People set values that do nothing, or think a feature exists that doesn't.",
                   "Remove them, or check whether the code should be reading them.", confidence="check")
    for rel, ln, kind in real_in_example:
        fs.add("SEC_KEY_IN_ENV_EXAMPLE", "security", "critical", rel, ln, f"`{rel}` holds what looks like a real key ({kind})",
               "Example files are committed and shared, so the key is public.",
               "Replace the value with a placeholder and rotate the key.")
    if not lic:
        fs.add("DOC_NO_LICENSE", O, "polish", None, None, "No LICENSE file",
               "Without one, nobody may legally reuse the code, which matters if it's public or in a portfolio.",
               "Add a LICENSE (MIT is the common choice for portfolio projects).", fixable="license")

# ============================================================================= 8. code quality
Q = "quality"


def _norm_py_body(fn):
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return ast.dump(ast.Module(body=body, type_ignores=[]), annotate_fields=False, include_attributes=False)


def quality_checks(pr, fs):
    bodies = {}
    for f in pr.py():
        if f.skip:
            continue
        try:
            tree = ast.parse(f.text)
        except SyntaxError:
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and (fn.end_lineno or fn.lineno) - fn.lineno >= 5:
                h = hashlib.sha1(_norm_py_body(fn).encode()).hexdigest()
                bodies.setdefault(h, []).append((f.rel, fn.lineno, fn.name))
        unused_imports_py(f, tree, fs)
    for f in pr.js():
        if f.skip:
            continue
        b = f.blank
        for m in re.finditer(r"(?:function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*(?::[^{]+)?\{|(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]*\)\s*(?::[^=]+)?=>\s*\{)", b):
            o = b.find("{", m.end() - 1)
            c = match_close(b, o)
            body = re.sub(r"\s+", " ", f.nocomment[o:c + 1])
            if body.count(";") + body.count("\n") >= 4 and len(body) >= 160:
                h = hashlib.sha1(body.encode()).hexdigest()
                bodies.setdefault(h, []).append((f.rel, line_of(f.text, m.start()), m.group(1) or m.group(2)))
        unused_imports_js(f, fs)
    for h, locs in bodies.items():
        if len(locs) >= 2:
            first = locs[0]
            others = ", ".join(f"{r}:{l} ({n})" for r, l, n in locs[1:4])
            fs.add("QLT_DUPLICATE_FUNCTION", Q, "warn" if len(locs) >= 3 else "polish", first[0], first[1],
                   f"`{first[2]}()` is duplicated {len(locs)} times",
                   f"Same code also at {others}. A fix in one copy is easily missed in the others.",
                   "Keep one copy and import it where needed.", confidence="check", key=("QLT_DUPLICATE_FUNCTION", h))
    for f in pr.files:
        if f.skip or f.ext not in (".py", ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte"):
            continue
        n = len(f.lines)
        has_logic = re.search(r"\bfunction\b|=>|\bclass\s|\bdef\s|\bif\s*\(|\bfor\s*\(", f.blank)
        if n > 800 and has_logic:
            fs.add("QLT_GIANT_FILE", Q, "warn" if n > 1500 else "polish", f.rel, None, f"{n} lines in one file",
                   "Very long files are hard to change safely, and AI tools lose track of them too.",
                   "Split it by responsibility (routes, data access, UI components).")
        commented = 0
        for i, line in enumerate(f.lines, 1):
            s = line.strip()
            m = re.match(r"^(#|//)\s?(.*)$", s)
            body = m.group(2) if m else ""
            is_code_comment = bool(m) and bool(body.strip()) and (
                bool(re.match(r"\s*(import |from \S+ import|def |class |const |let |var |function |return\b|if |elif |else\b|for |while |"
                              r"await |async |print\(|console\.|try\b|except\b|with |\}|\{)", body))
                or bool(re.search(r"(^\s*[\w.\[\]'\"]+\s*(=|\+=|-=)\s*\S|\w\([^)]*\)\s*;?\s*$|:\s*$|;\s*$)", body)))
            is_code_comment = is_code_comment and not re.match(r"^\s*[A-Z][a-z]+(\s+[a-z,']+){4,}[.!?]?\s*$", body)
            commented = commented + 1 if is_code_comment else 0
            if commented == 5:
                fs.add("QLT_COMMENTED_CODE", Q, "polish", f.rel, i - 4, "Block of commented-out code",
                       "Dead code that looks alive confuses readers; git already keeps old versions.", "Delete it.",
                       key=("QLT_COMMENTED_CODE", f.rel))
    logs = [(f.rel, len(re.findall(r"\bconsole\.log\(", f.blank))) for f in pr.js() if not f.skip]
    total = sum(n for _, n in logs)
    if total >= 15:
        top = max(logs, key=lambda x: x[1])
        fs.add("QLT_DEBUG_LOGS", Q, "polish", top[0], None, f"{total} console.log calls left in the code",
               "They leak internal data into the browser console and clutter real errors.",
               "Remove debug logs or use a logger that's off in production.")


def unused_imports_py(f, tree, fs):
    if Path(f.rel).name == "__init__.py" or "__all__" in f.text:
        return
    imported = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                imported.append(((a.asname or a.name).split(".")[0], node.lineno, a.asname or a.name))
        elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
            for a in node.names:
                if a.name != "*":
                    imported.append((a.asname or a.name, node.lineno, a.asname or a.name))
    if not imported:
        return
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            base = node
            while isinstance(base, ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name):
                names.add(base.id)
    strings = " ".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str))
    unused = [(n, ln, full) for n, ln, full in imported if n not in names and not re.search(rf"\b{re.escape(n)}\b", strings)]
    if unused:
        fs.add("QLT_UNUSED_IMPORT", Q, "polish", f.rel, unused[0][1], f"{len(unused)} unused import(s): {', '.join(u[2] for u in unused[:6])}",
               "Clutter, and slower start-up for heavy libraries.", "Remove them.", fixable="unused_imports",
               names=[u[2] for u in unused], lines=[u[1] for u in unused], key=("QLT_UNUSED_IMPORT", f.rel))


def unused_imports_js(f, fs):
    b = f.blank
    unused = []
    for m in re.finditer(r"""^\s*import\s+(type\s+)?([^'";]+?)\s+from\s+['"][^'"]+['"]""", f.nocomment, re.M):
        clause = m.group(2)
        names = []
        dm = re.match(r"\s*([A-Za-z_$][\w$]*)\s*(,|$)", clause)
        if dm:
            names.append(dm.group(1))
        nm = re.search(r"\*\s+as\s+([A-Za-z_$][\w$]*)", clause)
        if nm:
            names.append(nm.group(1))
        bm = re.search(r"\{([^}]*)\}", clause)
        if bm:
            for part in bm.group(1).split(","):
                part = part.strip()
                if not part:
                    continue
                part = re.sub(r"^type\s+", "", part)
                names.append(part.split(" as ")[-1].strip())
        rest = b[:m.start()] + b[m.end():]
        for n in names:
            if n == "React" or not n:
                continue
            if not re.search(rf"(?<![\w$.]){re.escape(n)}(?![\w$])", rest):
                unused.append((n, line_of(f.text, m.start())))
    if unused:
        fs.add("QLT_UNUSED_IMPORT", Q, "polish", f.rel, unused[0][1], f"{len(unused)} unused import(s): {', '.join(u[0] for u in unused[:6])}",
               "Clutter; some bundlers still include them.", "Remove them.", names=[u[0] for u in unused],
               key=("QLT_UNUSED_IMPORT", f.rel))


def run(pr, fs, deps, py_imp, npm_imp, pkg_results, env, env_example, real_in_example, sdk_env=None):
    deps_checks(pr, fs, deps, py_imp, npm_imp, pkg_results)
    docs_checks(pr, fs, env, env_example, real_in_example, sdk_env)
    quality_checks(pr, fs)
