"""Area 4: Completeness. Unfinished work the AI left behind."""
from __future__ import annotations

import ast
import re

from .common import S, line_of, match_close
from .inventory import path_match

A = "completeness"

TODO = re.compile(r"(?:#|//|/\*|\*|<!--|\{/\*)\s*(TODO|FIXME|XXX|HACK)\b[:\s-]*(.{0,90})")
PLACEHOLDER_TEXT = re.compile(
    r"(?i)\b(lorem ipsum|dolor sit amet|your (company|name|business|brand|app) (name|here)|company name here|"
    r"john doe|jane doe|acme (inc|corp)|coming soon|under construction|insert (text|content) here|"
    r"replace (this|me)|placeholder text|sample text|test@test\.com|example@example\.com|you@example\.com|"
    r"123[- .]456[- .]7890|\(555\) ?555-?\d{4}|123 main st(reet)?)\b")
PLACEHOLDER_IMG = re.compile(r"(via\.placeholder\.com|placehold\.(co|it)|placekitten|picsum\.photos|dummyimage\.com|"
                             r"source\.unsplash\.com/random|loremflickr|fakeimg\.pl)")
FAKE_NAME = re.compile(r"\b(mock|fake|dummy|sample|placeholder|hardcoded|stub)(_?[A-Z]?\w*)?\b", re.I)


def todos(pr, fs):
    for f in pr.files:
        if f.skip:
            continue
        for i, line in enumerate(f.lines, 1):
            m = TODO.search(line)
            if m and not re.search(r"['\"`][^'\"`]*TODO", line[:m.start()]):
                text = m.group(2).strip()
                serious = re.search(r"(?i)\b(auth|secur|validat|password|payment|implement|real|actual|connect|replace|"
                                    r"permission|sanitiz|escape|rate.?limit|error handling|db|database|api)\b", text)
                fs.add("CMP_TODO", A, "warn" if serious else "polish", f.rel, i,
                       f"{m.group(1)}: {text or '(no text)'}",
                       "Left-over note that something is unfinished" + (" — and it's about something that matters." if serious else "."),
                       "Finish it or remove the note; if it's for later, move it to an issue.",
                       evidence=line)


def stubs_python(pr, fs):
    for f in pr.py():
        if f.skip:
            continue
        try:
            tree = ast.parse(f.text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = [b for b in node.body if not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) and isinstance(b.value.value, str))]
            decorated_abstract = any(re.search(r"abstract|overload|group|callback|fixture|hookimpl|hookspec|property\b|\.setter",
                                               ast.unparse(d)) for d in node.decorator_list)
            if decorated_abstract or node.name.startswith("__"):
                continue
            if any(isinstance(b, ast.Raise) and "NotImplementedError" in ast.unparse(b) for b in body[:1]):
                fs.add("CMP_NOT_IMPLEMENTED", A, "critical" if _is_route(node) else "warn", f.rel, node.lineno,
                       f"`{node.name}()` isn't implemented (raises NotImplementedError)",
                       "Anything that calls it crashes.", "Write the function, or remove the code path that uses it.")
            elif len(body) == 1 and (isinstance(body[0], ast.Pass) or (isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and body[0].value.value is Ellipsis)):
                if any(isinstance(p, ast.ClassDef) and any("Protocol" in ast.unparse(b) or "ABC" in ast.unparse(b) for b in p.bases) for p in ast.walk(tree) if node in getattr(p, "body", [])):
                    continue
                fs.add("CMP_EMPTY_FUNCTION", A, "critical" if _is_route(node) else "warn", f.rel, node.lineno,
                       f"`{node.name}()` has an empty body",
                       "It does nothing, so whatever relies on it silently doesn't happen.", "Implement it or remove it.")
            if _is_route(node) or re.search(r"(?i)^(get|fetch|load|list|search|query)_", node.name):
                rets = [r for r in ast.walk(node) if isinstance(r, ast.Return) and r.value is not None]
                lit = [r for r in rets if isinstance(r.value, (ast.List, ast.Dict)) and _is_fake_literal(r.value)]
                names = [r for r in rets if isinstance(r.value, ast.Name) and FAKE_NAME.search(r.value.id)]
                touches_data = re.search(r"\b(query|select|session|db|cursor|execute|find|filter|objects|collection|requests|httpx|fetch|client|open\(|read)", ast.get_source_segment(f.text, node) or "")
                if (lit and not touches_data) or names:
                    r0 = (lit or names)[0]
                    fs.add("CMP_FAKE_DATA", A, S("polish", "warn"), f.rel, r0.lineno,
                           f"`{node.name}()` returns hard-coded data",
                           "It looks like real data in the UI, but it never changes and isn't saved anywhere.",
                           "Read it from the database or API it's meant to come from.", confidence="check")


def _is_route(node):
    return any(re.search(r"\.(get|post|put|patch|delete|route|api_route)\(", ast.unparse(d)) for d in node.decorator_list)


def _is_fake_literal(v):
    if isinstance(v, ast.List):
        return len(v.elts) >= 2 and all(isinstance(e, ast.Dict) for e in v.elts)
    if isinstance(v, ast.Dict):
        vals = [ast.unparse(x) for x in v.values]
        return len(vals) >= 3 and sum(1 for x in vals if re.match(r"^['\"\d\[\{]", x)) >= 3 and \
            not any(re.match(r"^['\"](ok|success|error|healthy|alive)['\"]$", x, re.I) for x in vals)
    return False


def stubs_js(pr, fs):
    for f in pr.js():
        if f.skip:
            continue
        b = f.blank
        for m in re.finditer(r"""throw\s+new\s+Error\(\s*(['"`])(not implemented|todo|implement me|unimplemented)""", f.nocomment, re.I):
            fs.add("CMP_NOT_IMPLEMENTED", A, "warn", f.rel, line_of(f.text, m.start()), "Code path throws \"not implemented\"",
                   "Anything that reaches it crashes.", "Implement it or remove the path.")
        # mock data used as the real source
        for m in re.finditer(r"""\b(?:const|let|var|export\s+const)\s+((?:mock|fake|dummy|sample|placeholder|hardcoded|stub)\w*|\w*(?:Mock|Fake|Dummy|Sample|Placeholder)\w*)\s*(?::[^=]+)?=\s*[\[{]""", b):
            name = m.group(1)
            uses = len(re.findall(rf"\b{re.escape(name)}\b", b))
            if uses >= 2 or re.search(r"export", m.group(0)):
                fs.add("CMP_FAKE_DATA", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                       f"Hard-coded `{name}` is used as the data source",
                       "It looks real in the UI but never changes and isn't saved.", "Load it from the real API or database.",
                       confidence="check")
        for m in re.finditer(r"""new\s+Promise\s*\(\s*\(?\s*(resolve|res)\b[^)]*\)?\s*=>\s*setTimeout\s*\(\s*\(\s*\)\s*=>\s*(resolve|res)\s*\(""", b):
            fs.add("CMP_SIMULATED_API", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                   "A fake delay stands in for a real request",
                   "The data comes back after a timer instead of from a server, so nothing is really loaded or saved.",
                   "Replace it with the real request.", confidence="check")
        # buttons and forms that do nothing
        for m in re.finditer(r"""\bon(Click|Press|Submit)\s*=\s*\{\s*(\(\s*\w*\s*\)|\w+)\s*=>\s*(\{\s*\}|\{\s*console\.log\([^)]*\)\s*;?\s*\}|console\.log\([^)]*\)|\{\s*(\w+\.)?preventDefault\(\)\s*;?\s*\}|\w+\.preventDefault\(\))\s*\}""", f.nocomment):
            fs.add("CMP_DEAD_HANDLER", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                   f"{'Form' if m.group(1) == 'Submit' else 'Button'} does nothing when used",
                   "The handler is empty (or only logs), so the user clicks and nothing happens.",
                   "Wire it to the real action, or hide the control until it works.", evidence=f.lines[line_of(f.text, m.start()) - 1])
        component = f.ext in (".jsx", ".tsx", ".vue", ".svelte") or re.search(r"return\s*\(\s*<|=>\s*\(?\s*<[A-Z]", f.blank)
        tags = f.nocomment.replace("=>", "=_").replace(">=", "_=").replace("->", "-_")  # arrows inside attributes aren't tag ends
        for m in ([] if not component else re.finditer(r"""<button\b(?![^>]*\b(on[A-Za-z]\w*\s*=|@click|v-on:|type\s*=\s*['"{]?\s*['"]?(submit|reset)|disabled|\{\s*\.\.\.)[^>]*)[^>]*>""", tags)):
            tag_start = m.start()
            # inside a <form> with onSubmit, a default button submits it
            before = tags[max(0, tag_start - 3000):tag_start]
            if before.rfind("<form") > before.rfind("</form>") or re.search(r"asChild|<DialogTrigger|<SheetTrigger|<PopoverTrigger|<DropdownMenuTrigger|Trigger\b[^>]*>\s*$", before[-200:]):
                continue
            fs.add("CMP_DEAD_HANDLER", A, S("polish", "warn"), f.rel, line_of(f.text, tag_start), "Button with no click handler",
                   "It isn't in a form and has no onClick, so clicking it does nothing.", "Add the action, or remove the button.",
                   evidence=f.lines[line_of(f.text, tag_start) - 1], confidence="check")
        for m in re.finditer(r"""<form\b(?![^>]*\b(onSubmit|action)\b)[^>]*>""", f.nocomment):
            if f.ext in (".html", ".htm"):
                continue
            fs.add("CMP_DEAD_HANDLER", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()), "Form with no submit handler",
                   "Submitting it reloads the page and sends the data nowhere.", "Add onSubmit (or a server action).",
                   confidence="check")


def placeholders(pr, fs):
    for f in pr.files:
        if f.skip or f.is_py and not re.search(r"(streamlit|gradio|render_template|HTMLResponse|st\.)", f.text):
            continue
        visible = f.nocomment.split("\n") if (f.is_js or f.is_py) else f.lines
        for i, line in enumerate(visible, 1):
            m = PLACEHOLDER_TEXT.search(line)
            if m and not re.search(r"placeholder\s*=\s*['\"{]", line[:m.start()]) and not re.search(r"(?i)placeholder", line[max(0, m.start() - 20):m.start()]):
                # "coming soon" is often a deliberate teaser; template text like lorem ipsum never is
                soft = bool(re.match(r"(?i)(coming soon|under construction)", m.group(0)))
                fs.add("CMP_PLACEHOLDER_TEXT", A, "polish" if soft else S("polish", "warn"), f.rel, i, f"Placeholder text left in: \"{m.group(0)}\"",
                       "Visitors see template text, which makes the app look unfinished.", "Replace it with the real content.",
                       evidence=line, key=("CMP_PLACEHOLDER_TEXT", f.rel, m.group(0).lower()), confidence="check" if soft else "sure")
            m = PLACEHOLDER_IMG.search(line)
            if m:
                fs.add("CMP_PLACEHOLDER_IMAGE", A, S("polish", "warn"), f.rel, i, f"Placeholder image ({m.group(0)})",
                       "Stock placeholder images look unfinished, and the service can go away.", "Use your real images, stored in the project.",
                       key=("CMP_PLACEHOLDER_IMAGE", f.rel))
        if f.is_js or f.ext in (".html", ".htm"):
            for m in re.finditer(r"""<a\b[^>]*\bhref\s*=\s*['"]#['"]""", f.nocomment):
                fs.add("CMP_DEAD_LINK", A, "polish", f.rel, line_of(f.text, m.start()), "Link goes nowhere (href=\"#\")",
                       "Clicking it just jumps to the top of the page.", "Point it at the real page, or use a button if it runs an action.",
                       key=("CMP_DEAD_LINK", f.rel))


def ui_states(pr, fs):
    # apps that report failures centrally (toasts, error boundary) don't need an error view in every component
    central = any(re.search(r"toast\.error\(|toast\(\s*\{[^}]*(destructive|error)|ErrorBoundary|errorElement|"
                            r"enqueueSnackbar\([^)]*error|notifications\.show\([^)]*red|message\.error\(", f.text)
                  for f in pr.js() if not f.skip)
    for f in pr.js():
        if f.skip or not f._client or f.ext not in (".jsx", ".tsx", ".vue", ".svelte", ".js"):
            continue
        if f.ext == ".js" and not re.search(r"return\s*\(\s*<|=>\s*\(?\s*<[A-Za-z]", f.blank):
            continue  # plain browser JS / services: no component to show states in
        b = f.nocomment
        fetches = re.search(r"\b(fetch\(|axios\.|useEffect\s*\([^)]*?(fetch|axios|load|get)\w*\(|\$fetch|ky\.)", b)
        if not fetches or not re.search(r"(<\w|return\s*\(|template>)", b):
            continue
        if re.search(r"\b(useQuery|useSWR|useFetch|useAsyncData|createResource|useMutation|useSuspenseQuery|useLoaderData)\b", b):
            continue
        if not re.search(r"(?i)\b(loading|isLoading|pending|isPending|spinner|skeleton|Suspense|submitting|isSubmitting|busy|fetching|saving|isSaving|disabled=\{)", b):
            fs.add("CMP_NO_LOADING_STATE", A, "polish", f.rel, line_of(f.text, fetches.start()), "No loading state while data loads",
                   "The screen sits blank or stale with no sign anything is happening, so people click again or leave.",
                   "Track a `loading` flag and show a spinner or skeleton until the data arrives.", confidence="check")
        # an error *state* is something shown to the user, not just a catch block
        if not central and not re.search(r"\bset[A-Z]?[Ee]rr\w*\s*\(|\bisError\b|\berror\w*\s*(&&|\?)|\{\s*error\w*\s*\}|toast\.error|"
                         r"role=['\"]alert|ErrorBoundary|errorElement|onError|\$error|v-if=['\"]error|\{#if\s+error", b):
            fs.add("CMP_NO_ERROR_STATE", A, "polish", f.rel, line_of(f.text, fetches.start()), "No error state if the request fails",
                   "If the request fails the user sees nothing, or a broken screen.",
                   "Catch the failure and show a short message with a retry.", confidence="check")


def missing_pages(pr, fs, links, pages):
    if pages is None:
        return
    public_files = {p for p in pr.all_paths if p.startswith(("public/", "static/"))}
    for l in links:
        if l["norm"].startswith("/api") or re.search(r"\.\w{2,4}$", l["norm"]):
            continue
        if any(path_match(p, l["norm"]) for p in pages):
            continue
        if any(p.endswith(l["norm"].lstrip("/")) for p in public_files):
            continue
        fs.add("CMP_MISSING_PAGE", A, "warn", l["file"], l["line"], f"Link to `{l['path']}`, a page that doesn't exist",
               "Users who click it land on a 404.", "Create the page or fix the link.", key=("CMP_MISSING_PAGE", l["norm"]))


def run(pr, fs, links, pages):
    todos(pr, fs)
    stubs_python(pr, fs)
    stubs_js(pr, fs)
    placeholders(pr, fs)
    ui_states(pr, fs)
    missing_pages(pr, fs, links, pages)
