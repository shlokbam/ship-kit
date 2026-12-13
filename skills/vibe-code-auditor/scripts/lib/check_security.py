"""Area 1: Security."""
from __future__ import annotations

import re
from pathlib import Path

from .common import KEY_PATTERNS, GENERIC_SECRET, PLACEHOLDER_VALUE, S, entropy, line_of, match_close, mask
from .inventory import AUTH_HINT, PUBLIC_ROUTE, global_auth

A = "security"
PUBLIC_KEY_KINDS = {"Stripe test key"}
PUBLIC_ENV_PREFIX = re.compile(r"^(NEXT_PUBLIC_|VITE_|REACT_APP_|EXPO_PUBLIC_|PUBLIC_|NUXT_PUBLIC_|GATSBY_|VUE_APP_)")
# clearly secret: these never belong in the browser
SECRETISH = re.compile(r"(SECRET|PRIVATE|SERVICE_ROLE|SERVICE_KEY|PASSWORD|PASSWD|CREDENTIAL|DATABASE_URL|DB_URL|CONNECTION_STRING|"
                       r"(OPENAI|ANTHROPIC|CLAUDE|GROQ|GEMINI|MISTRAL|COHERE|OPENROUTER|HUGGING_?FACE|HF|REPLICATE|PERPLEXITY|TOGETHER|"
                       r"DEEPSEEK|XAI|RESEND|SENDGRID|TWILIO|PINECONE|STRIPE|AWS|ELEVENLABS|ASSEMBLYAI|DEEPGRAM|FIRECRAWL|TAVILY|SERP\w*)"
                       r"_\w*(KEY|TOKEN))", re.I)
# might be secret: a generic key/token name; depends on what it is
MAYBE_SECRET = re.compile(r"(API_?KEY|ACCESS_?KEY|AUTH_?TOKEN|ACCESS_?TOKEN|_TOKEN$|_KEY$)", re.I)
PUBLISHABLE = re.compile(r"(PUBLISHABLE|ANON|PUBLIC_KEY|_PK\b|MAPS|MEASUREMENT|FIREBASE_API_KEY|FIREBASE_\w*|SENTRY_DSN|"
                         r"POSTHOG|CLERK_PUBLISHABLE|GA_|ANALYTICS|RECAPTCHA_SITE|SITE_KEY|PROJECT_ID|APP_ID|AUTH_DOMAIN|MAPBOX|ALGOLIA_SEARCH|"
                         r"WEB3FORMS|FORMSPREE|EMAILJS|GETFORM|BASIN|TURNSTILE|HCAPTCHA|CLARITY|GTAG|GTM|PLAUSIBLE|UMAMI|"
                         r"SEARCH_(API_)?KEY|PUSHER_KEY|VAPID_PUBLIC|STRIPE_PK|ORGANI[SZ]ATION|ORG_ID|_ID$|_URL$|_ENDPOINT$|_MODEL$|_REGION$|"
                         r"STORAGE_BUCKET|MESSAGING_SENDER|DOMAIN)", re.I)
LLM_SDK = re.compile(r"""from\s+['"](openai|@anthropic-ai/sdk|groq-sdk|@google/generative-ai|@google/genai|@mistralai/mistralai|cohere-ai|together-ai|replicate)['"]|require\(\s*['"](openai|@anthropic-ai/sdk|groq-sdk)['"]\s*\)""")


def _in_firebase_config(text, pos):
    """Firebase web config keys are public by design (access is controlled by security rules)."""
    window = text[max(0, pos - 600):pos + 600]
    return bool(re.search(r"(firebaseConfig|initializeApp\s*\(|authDomain\s*:)", window)) and "authDomain" in window


def _expr_end(b, start):
    """End of an assignment expression (top-level ';' or a newline not followed by an operator)."""
    depth, i, tmpl = 0, start, False
    while i < len(b):
        c = b[i]
        if c == "`":
            tmpl = not tmpl
        elif tmpl:
            pass  # inside a template literal: newlines and braces don't end anything
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif c == ";" and depth == 0:
            return i
        elif c == "\n" and depth == 0 and b[start:i].strip():
            rest = b[i:].lstrip()
            if not rest.startswith(("+", "?", ":", ".", "||", "&&")) and not b[start:i].rstrip().endswith(("+", "=", "?", ":", "(", ",")):
                return i
        i += 1
    return i


SAFE_INTERP = re.compile(r"(?i)^\s*(\w*(escape|sanitize|purify|encode)\w*\s*\(.*\)|Number\(.*\)|String\(\s*\w*(id|count|index|i|n|num|total|length)\s*\)|"
                         r"[\w.]*\b(id|idx|index|i|j|n|count|total|length|size|num\w*|page|percent\w*|width|height|\w*Id)\s*|"
                         r"[\w.]+\.(toFixed|toLocaleString)\(.*\)|\d+)\s*$")


def _html_is_safe(expr, raw):
    """True when HTML is built only from literals, escaped values and numbers/ids."""
    if not expr.strip():
        return True
    if re.search(r"(?i)sanitize|purify", expr):
        return True
    interps = re.findall(r"\$\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", raw)
    # pieces outside string literals (blanked) that are code: identifiers joined with +
    code = re.sub(r"(['\"`])\s*\1", "", re.sub(r"\$\{[^}]*\}", "", expr))
    bare = [t for t in re.findall(r"[A-Za-z_$][\w$.]*(?:\([^)]*\))?", code) if t not in ("", "true", "false", "null")]
    return all(SAFE_INTERP.match(x) for x in interps) and all(SAFE_INTERP.match(x) for x in bare)


def placeholder_db_url(url):
    m = re.match(r"\w[\w+]*://([^:/@]+):([^@]*)@([^/:?]+)", url)
    if not m:
        return False
    user, pw, host = m.groups()
    return bool(re.match(r"(?i)^(pass(word)?|pwd|postgres|root|secret|example|changeme|admin|test|user|\*+|<[^>]*>|\$\{[^}]*\}|\{[^}]*\}|x+)$", pw)
                or re.match(r"(?i)^(localhost|127\.0\.0\.1|0\.0\.0\.0|db|postgres|mysql|mongo|redis|host|hostname|example\.com)$", host))


def hardcoded_secrets(pr, fs):
    for f in pr.files:
        sev = S("critical", "critical") if not f.is_test else S("warn", "critical")
        for i, line in enumerate(f.lines, 1):
            if len(line) > 3000:
                continue
            hit, skip = None, False
            for kind, pat in KEY_PATTERNS:
                m = pat.search(line)
                if m and re.search(r"""(?i)\bplaceholder\s*[=:]\s*\{?\s*['"`][^'"`]*$""", line[:m.start()]):
                    skip = True  # an example shown in an input box
                    break
                if m:
                    if kind == "Google API key" and f.is_js and _in_firebase_config(f.text, sum(len(l) + 1 for l in f.lines[:i - 1]) + len(line)):
                        skip = True
                        break
                    if kind == "JWT" and re.search(r"(?i)anon|example|sample|test", line):
                        skip = True
                        break
                    if kind == "Database URL with password" and placeholder_db_url(m.group(0)):
                        skip = True
                        break
                    hit = kind
                    break
            if not hit and not skip:
                for m in GENERIC_SECRET.finditer(line):
                    name, val = m.group(1), m.group(2)
                    if PLACEHOLDER_VALUE.search(val) or re.search(r"(?i)(_url|_uri|endpoint|header|_name|_id|_type|label|"
                                                                    r"field|path|key_?name|token_?type|token_?url|placeholder|"
                                                                    r"input|length|count|max|min|limit|ttl|expir|algorithm)$", name):
                        continue
                    if re.search(r"^[a-z]+(\.[a-z]+)+$|^/|^https?:|\s", val) or len(val) < 12:
                        continue
                    if entropy(val) >= 3.3 and re.search(r"[0-9]", val) and re.search(r"[A-Za-z]", val):
                        hit = f"Secret-looking value in `{name}`"
                        break
            if hit:
                fs.add("SEC_HARDCODED_SECRET", A, sev, f.rel, i, f"{hit} written in the code",
                       "Anyone who sees the repo (or the browser bundle) can use it. Bots scan GitHub for keys within minutes "
                       "of a push, and deleting it later doesn't remove it from git history.",
                       "Move it to an environment variable (.env locally, your host's settings in production), then rotate the "
                       "key in the provider's dashboard because the old one is already exposed.",
                       evidence=mask(line), key=("SEC_HARDCODED_SECRET", f.rel, i))
    for rel in pr.secret_files:
        name = Path(rel).name
        if name in (".npmrc", ".pypirc"):
            continue
        if not re.match(r"^\.env($|\.)", name) and not re.search(r"\.(pem|key|p12|pfx)$|^id_|service[-_]?account", name, re.I):
            continue
        tracked = pr.git_tracked(rel)
        ignored = pr.is_ignored(rel)
        if tracked:
            fs.add("SEC_ENV_COMMITTED", A, "critical", rel, None, f"`{rel}` is committed to git",
                   "Everything in it (keys, passwords) is in the repo history, visible to anyone with access, and public if the repo is.",
                   "Run `git rm --cached " + rel + "` and add it to .gitignore. If it holds real keys (not placeholders), rotate them: they're in the history.",
                   fixable="gitignore_env" if not ignored else None)
        elif not ignored:
            fs.add("SEC_ENV_NOT_IGNORED", A, S("warn", "critical"), rel, None, f"`{rel}` is not in .gitignore",
                   "The next `git add .` puts your keys in the repo." + (" This project isn't a git repo here, so I can't tell if it was already committed." if not pr.git else ""),
                   "Add it to .gitignore before your next commit." + (" If it was ever committed, rotate the keys in it." if not pr.git else ""),
                   fixable="gitignore_env")
    if pr.git:
        for pat in (".env", ".env.local", ".env.production"):
            if pat not in pr.secret_files and pr.git_ever_committed(pat):
                fs.add("SEC_ENV_IN_HISTORY", A, "critical", pat, None, f"`{pat}` was committed in the past",
                       "It's deleted now, but git history still holds it, and anyone who clones the repo can read it.",
                       "Rotate every key that was in it. Rewriting history (git filter-repo) only helps if nobody cloned it yet.")


def secrets_in_frontend(pr, fs, env):
    for name, uses in env.items():
        if not PUBLIC_ENV_PREFIX.match(name) or PUBLISHABLE.search(name[PUBLIC_ENV_PREFIX.match(name).end():]):
            continue
        sure = bool(SECRETISH.search(name))
        if sure or MAYBE_SECRET.search(name):
            rel, ln = uses[0]
            fs.add("SEC_SECRET_PUBLIC_ENV", A, "critical" if sure else S("polish", "warn"), rel, ln,
                   f"`{name}` is {'a secret' if sure else 'a key'} in a browser-visible variable",
                   f"Variables starting with `{PUBLIC_ENV_PREFIX.match(name).group(1)}` are copied into the JavaScript bundle "
                   "that every visitor downloads, so the value is public.",
                   "Use it only on the server (an API route or server action) under a name without the public prefix, "
                   "and rotate the key." if sure else "Fine if it's a public/publishable key meant for the browser; if it "
                   "unlocks anything paid or private, move it server-side and rotate it.", confidence="sure" if sure else "check")
    for f in pr.js():
        if not f._client:
            continue
        m = LLM_SDK.search(f.nocomment)
        m2 = re.search(r"dangerouslyAllowBrowser\s*:\s*true", f.nocomment)
        m3 = re.search(r"""['"`]https://(api\.openai\.com|api\.anthropic\.com|api\.groq\.com|generativelanguage\.googleapis\.com|api\.mistral\.ai|openrouter\.ai)""", f.nocomment)
        hit = m2 or m3 or m
        if hit and (m2 or m3 or re.search(r"\bnew\s+(OpenAI|Anthropic|Groq|GoogleGenerativeAI|Mistral)\s*\(", f.nocomment)):
            fs.add("SEC_LLM_KEY_IN_BROWSER", A, "critical", f.rel, line_of(f.text, hit.start()),
                   "The AI provider is called straight from browser code",
                   "The API key has to be in the page for this to work, so any visitor can copy it from DevTools and run up your bill.",
                   "Move the call to a server route (e.g. /api/chat) that holds the key, and have the page call your route.")


CORS_PY = re.compile(r"""allow_origins\s*=\s*\[\s*['"]\*['"]\s*\]""")


def cors(pr, fs):
    # credentials only matter if the app has something to steal: cookies, sessions or logins
    uses_auth = any(re.search(r"(?i)set_cookie|set-cookie|cookies?\.(set|get)|request\.cookies|req\.cookies|session\[|SessionMiddleware|"
                              r"express-session|next-auth|getServerSession|jwt|OAuth2PasswordBearer|HTTPBearer|login_required|"
                              r"current_user|supabase\.auth|clerk|passport|withCredentials|credentials\s*:\s*['\"]include", f.text)
                    for f in pr.files if not f.skip)
    for f in pr.files:
        if f.skip:
            continue
        t = f.nocomment
        for m in CORS_PY.finditer(t):
            creds = re.search(r"allow_credentials\s*=\s*True", t[max(0, m.start() - 400):m.end() + 400]) and uses_auth
            fs.add("SEC_CORS_ANY", A, S("polish", "critical" if creds else "warn"), f.rel, line_of(f.text, m.start()),
                   "CORS allows every website" + (" with credentials" if creds else ""),
                   "Any site can call your API from a visitor's browser" + (", using their cookies" if creds else "") + ".",
                   "List your real front-end origin(s) instead of \"*\" (e.g. allow_origins=[\"https://yourapp.com\"]).",
                   evidence=f.lines[line_of(f.text, m.start()) - 1])
        if f.is_py:
            for m in re.finditer(r"\bCORS\(\s*app\s*\)", t):
                fs.add("SEC_CORS_ANY", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()), "CORS allows every website",
                       "flask-cors with no options lets any site call your API from a visitor's browser.",
                       "Pass origins=[\"https://yourapp.com\"] to CORS().")
        if f.is_js and not f._client:
            for m in re.finditer(r"""\bcors\(\s*\)|origin\s*:\s*(['"]\*['"]|true)|Access-Control-Allow-Origin['"]\s*,\s*['"]\*""", t):
                fs.add("SEC_CORS_ANY", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()), "CORS allows every website",
                       "Any site can call your API from a visitor's browser.",
                       "Set origin to your real front-end URL(s), e.g. cors({ origin: \"https://yourapp.com\" }).")


SQL_KW = r"(?i)\b(select|insert\s+into|update\s+\w+\s+set|delete\s+from|where|drop\s+table|create\s+table)\b"


def injections(pr, fs):
    for f in pr.files:
        if f.skip:
            continue
        t = f.nocomment
        if f.is_py:
            # SQL built from strings
            for m in re.finditer(r"""\.(execute|executemany|executescript|raw|exec_driver_sql|text|read_sql(?:_query)?)\(\s*(f['"]|['"][^'"]*['"]\s*(%|\.format|\+)|[A-Za-z_]\w*\s*(\+|%)\s*)""", t):
                seg = t[m.start(): match_close(t, t.find("(", m.start()))]
                interps = re.findall(r"\{([^{}]+)\}", seg)
                has_params = re.search(r"""['"]\s*,\s*[\(\[\w{]""", seg)
                safe_names = r"(?i)^\s*(placeholders?|ph|qmarks?|markers?|param_?style|params?_?marks?|cols?|columns?|fields|table(_name)?|schema|"
                safe_names += r"order_?by|sort|direction|limit|offset|where_clause|set_clause|in_clause|\w*placeholders?\w*)\s*$"
                if interps and has_params and all(re.match(safe_names, x) for x in interps):
                    continue  # only a placeholder or identifier is pasted in; the values go as parameters
                if re.search(SQL_KW, seg) and (re.search(r"\{[^}]+\}", seg) or re.search(r"%\s*\(|%\s*\w|\+\s*\w|\.format", seg)):
                    if re.search(r"""f['"][^'"]*\{\s*(table|col|column|field|schema|order_by|sort)\w*\s*\}""", seg) and "where" not in seg.lower():
                        continue
                    fs.add("SEC_SQL_INJECTION", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()),
                           "SQL built by pasting values into the query string",
                           "If any of those values come from a user, they can rewrite the query (SQL injection): read other "
                           "users' data or delete tables.",
                           "Use parameters: cursor.execute(\"... WHERE id = %s\", (user_id,)) or the ORM's filters.",
                           evidence=f.lines[line_of(f.text, m.start()) - 1])
            for m in re.finditer(r"""\b(eval|exec)\(\s*(?!['"])""", t):
                if re.search(r"\.\s*$", t[max(0, m.start() - 1):m.start()]):  # obj.eval(...), e.g. model.eval()
                    continue
                arg = t[m.end():m.end() + 80]
                if re.match(r"\s*\)", arg) or re.match(r"(compile\(|['\"])", arg):
                    continue
                fs.add("SEC_EVAL", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()),
                       f"`{m.group(1)}()` runs a string as Python code",
                       "If the string can contain user input (or model output), anyone can run any code on your server.",
                       "Parse the data instead (json.loads, ast.literal_eval for literals), or map allowed names to functions.",
                       evidence=f.lines[line_of(f.text, m.start()) - 1], confidence="check")
            for m in re.finditer(r"""\b(subprocess\.(run|call|Popen|check_output|check_call)\([^)]*shell\s*=\s*True|os\.system\(\s*(f['"]|\w)|os\.popen\(\s*(f['"]|\w))""", t):
                seg = f.lines[line_of(f.text, m.start()) - 1]
                if re.search(r"""\(\s*['"][^'"{]*['"]\s*,""", seg) and "f'" not in seg and 'f"' not in seg:
                    continue
                fs.add("SEC_SHELL", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()), "Shell command built from a variable",
                       "A value with `;` or `&&` in it runs extra commands on your server.",
                       "Pass a list without shell=True: subprocess.run([\"cmd\", arg]).", evidence=seg, confidence="check")
            for m in re.finditer(r"""render_template_string\(\s*(?!['"])""", t):
                fs.add("SEC_TEMPLATE_INJECTION", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()),
                       "Template built from a variable (render_template_string)",
                       "User text inside a Jinja template string can run code on the server (template injection).",
                       "Use a template file with render_template and pass the value as a variable.", confidence="check")
            for m in re.finditer(r"""\b(pickle|cPickle|dill)\.loads?\(|yaml\.load\((?![^)]*Loader\s*=\s*yaml\.(Safe|CSafe)Loader)""", t):
                arg = t[m.end():match_close(t, m.end() - 1)]
                from_request = re.search(r"\b(request|req)\.|\b(body|upload|file|payload|data)\b", arg)
                fs.add("SEC_UNSAFE_DESERIALIZE", A, S("warn", "critical") if from_request else S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                       "Untrusted data loaded with " + ("pickle" if "pickle" in m.group(0) or "dill" in m.group(0) else "yaml.load"),
                       ("It loads data sent by the user, and" if from_request else "If the data can come from outside,") +
                       " pickle / yaml.load can run any code while loading it.",
                       "Use json (or yaml.safe_load) for anything that comes from outside.", confidence="sure" if from_request else "check")
            prod_server = any(re.search(r"\b(gunicorn|uvicorn|waitress|hypercorn|daphne)\b", t2) for r2, t2 in pr.configs.items()
                              if re.search(r"(?i)(procfile|dockerfile|requirements|render\.yaml|fly\.toml|railway|pyproject|\.ya?ml$)", r2))
            for m in re.finditer(r"""(\bapp\.run\([^)]*debug\s*=\s*True|^\s*DEBUG\s*=\s*True\b)""", t, re.M):
                under_main = "app.run" in m.group(0) and re.search(r"if\s+__name__\s*==\s*['\"]__main__['\"]\s*:", t[:m.start()])
                fs.add("SEC_DEBUG_ON", A, "polish" if (under_main and prod_server) else S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                       "Debug mode is switched on in code" + (" (local runs only)" if under_main and prod_server else ""),
                       "Debug pages show your code, settings and sometimes an interactive console to anyone who triggers an error.",
                       "Read it from an environment variable that is off in production (DEBUG=os.getenv(\"DEBUG\") == \"1\").")
        if f.is_js:
            b = f.nocomment
            for m in re.finditer(r"""\b(query|execute|raw|\$queryRawUnsafe|\$executeRawUnsafe|unsafe)\s*\(\s*(`[^`]*\$\{|['"][^'"]*['"]\s*\+)""", b):
                seg = b[m.start(): match_close(b, b.find("(", m.start()))]
                if re.search(SQL_KW, seg):
                    fs.add("SEC_SQL_INJECTION", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()),
                           "SQL built by pasting values into the query string",
                           "If any value comes from a request, the caller can rewrite the query (SQL injection).",
                           "Use placeholders (db.query(\"... WHERE id = $1\", [id])) or the ORM / tagged-template API ($queryRaw`...${id}`).",
                           evidence=f.lines[line_of(f.text, m.start()) - 1])
            for m in re.finditer(r"""(?<![\w.])(eval|new\s+Function)\s*\(\s*(?!['"`])""", f.blank):
                fs.add("SEC_EVAL", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()),
                       f"`{m.group(1)}` runs a string as code", "If the string can contain user or model text, anyone can run code there.",
                       "Parse data with JSON.parse, or look the action up in a fixed map.", confidence="check")
            for m in re.finditer(r"""\b(exec|execSync)\s*\(\s*(`[^`]*\$\{|\w+\s*\+|[A-Za-z_$][\w$]*\s*[,)])""", b):
                if not re.search(r"child_process|from\s+['\"]node:child_process|require\(\s*['\"]child_process", f.text):
                    continue
                fs.add("SEC_SHELL", A, S("warn", "critical"), f.rel, line_of(f.text, m.start()), "Shell command built from a variable",
                       "A value with `;` or `&&` in it runs extra commands on your server.",
                       "Use execFile/spawn with an argument array.", confidence="check")
            for m in re.finditer(r"""dangerouslySetInnerHTML\s*=\s*\{\{\s*__html\s*:\s*([^}]+)\}""", b):
                val = m.group(1).strip().rstrip(",")
                if re.search(r"(?i)sanitize|dompurify|purify|xss|escape", val + f.text[:2000]) or re.match(r"\s*['\"`][^$]*['\"`]\s*$", val):
                    continue
                if re.fullmatch(r"[A-Z][A-Z0-9_]+", val) or re.search(rf"""\bconst\s+{re.escape(val)}\s*=\s*(['"`])[^$]*?\1""", f.text, re.S):
                    continue  # a constant string written in the code
                fs.add("SEC_XSS", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()),
                       "Raw HTML inserted into the page (dangerouslySetInnerHTML)",
                       "If the HTML includes user or AI text, a `<script>` or `onerror=` in it runs in your visitors' browsers.",
                       "Render as text, or sanitize first: DOMPurify.sanitize(html).", confidence="check",
                       evidence=f.lines[line_of(f.text, m.start()) - 1])
            for m in re.finditer(r"""\.(innerHTML|outerHTML)\s*\+?=""", f.blank):
                end = _expr_end(f.blank, m.end())
                expr = f.blank[m.end():end]
                raw = f.nocomment[m.end():end]
                if _html_is_safe(expr, raw):
                    continue
                fs.add("SEC_XSS", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()), "Text inserted as HTML (innerHTML)",
                       "If it includes user or AI text, scripts in it run in the visitor's browser.",
                       "Use textContent, or sanitize with DOMPurify.", confidence="check",
                       evidence=f.lines[line_of(f.text, m.start()) - 1])
        if f.ext in (".html", ".jinja", ".jinja2", ".j2") or (f.is_py and "Markup(" in f.text):
            for m in re.finditer(r"\|\s*safe\b|\bMarkup\(\s*(?!['\"])", f.text):
                fs.add("SEC_XSS", A, S("polish", "warn"), f.rel, line_of(f.text, m.start()), "Autoescaping turned off (`|safe` / Markup)",
                       "User or AI text shown this way can run scripts in visitors' browsers.",
                       "Remove |safe, or sanitize the HTML (bleach) before marking it safe.", confidence="check")


MUTATING = {"POST", "PUT", "PATCH", "DELETE", "ANY"}
LLM_CALL_TEXT = re.compile(r"[\w.]*(chat\.completions|completions|messages|responses|embeddings)\.create\([^)]*\)?|generate(Text|Object)\(|stream(Text|Object)\(")
DATA_WRITE = re.compile(r"(?i)\b(insert|update|delete|create|save|commit|upsert|destroy|remove|\.add\(|executemany|"
                        r"prisma\.\w+\.(create|update|delete|upsert)|\.from\(['\"]\w+['\"]\)\.(insert|update|delete|upsert)|"
                        r"collection\(|\.set\(|send(Mail|Email)|stripe\.|charge|refund|transfer|upload|unlink|rmtree|"
                        r"os\.remove|fs\.(unlink|rm))")


def auth(pr, fs, routes):
    if not routes:
        return
    has_global = global_auth(pr)
    authed = [r for r in routes if AUTH_HINT.search(r["source"])]
    any_auth_in_project = has_global or authed or any(AUTH_HINT.search(f.text) for f in pr.files if not f.skip and not f._client)
    # a route whose method is unknown ("ANY") only counts if its code visibly writes something
    routes = [r for r in routes if r["methods"] != ["ANY"] or DATA_WRITE.search(LLM_CALL_TEXT.sub(" ", r["source"] or ""))]
    open_routes = [r for r in routes if (set(r["methods"]) & MUTATING) and not AUTH_HINT.search(r["source"])
                   and not PUBLIC_ROUTE.search(r["path"]) and not (r.get("handler") and PUBLIC_ROUTE.search(r["handler"] or ""))]
    # an LLM call is not "changing data" (AI-call safety reports open LLM routes separately)
    candidates = [r for r in open_routes if DATA_WRITE.search(LLM_CALL_TEXT.sub(" ", r["source"]))]
    if has_global or not open_routes:
        return
    if not any_auth_in_project:
        candidates = [r for r in open_routes if DATA_WRITE.search(LLM_CALL_TEXT.sub(" ", r["source"])) or
                      not re.search(r"(chat\.completions|messages\.create|responses\.create|generateText|streamText|\.invoke\(|generate_content)", r["source"])]
        if not candidates:
            return
        r0 = candidates[0]
        names = ", ".join(f"{'/'.join(r['methods'])} {r['path']}" for r in candidates[:5]) + (" …" if len(candidates) > 5 else "")
        fs.add("SEC_NO_AUTH", A, S("warn", "critical"), r0["file"], r0["line"],
               f"No login check anywhere: {len(candidates)} route(s) that take actions are open to anyone",
               f"Anyone who finds the URL can call {names} — change or delete data, or spend your API credit.",
               "Add authentication (e.g. a session/JWT check, Clerk, Supabase Auth, NextAuth) and require it on these "
               "routes. Fine for a local demo; not for real users.", confidence="check", routes=[f"{r['file']}:{r['line']}" for r in candidates])
        return
    for r in candidates:
        fs.add("SEC_ROUTE_NO_AUTH", A, S("polish", "warn", "critical"), r["file"], r["line"],
               f"`{'/'.join(r['methods'])} {r['path']}` changes data without a login check",
               "Other routes in this app check the user, but this one doesn't, so anyone can call it.",
               "Add the same auth check the other routes use, or confirm it's meant to be public.", confidence="check")


def run(pr, fs, env, routes):
    hardcoded_secrets(pr, fs)
    secrets_in_frontend(pr, fs, env)
    cors(pr, fs)
    injections(pr, fs)
    auth(pr, fs, routes)
