# Rules

Every rule `scan.py` can report, by area. Severity changes with the audience (demo · real users · payments/personal data) for rules marked *by audience*. "Confirm" says what to look at before keeping a *to confirm* finding.

## 1. Security (weight 3)

| Rule | Catches | Confirm / dismiss when |
| --- | --- | --- |
| SEC_HARDCODED_SECRET | A known key format (OpenAI, Anthropic, Stripe, AWS, GitHub, Slack, Google, Groq, HF, private keys, DB URLs with passwords, JWTs) or a high-entropy value assigned to a secret-named variable | Dismiss only if the value is clearly fake or public by design (Firebase web config is already skipped). Never print the value. |
| SEC_ENV_COMMITTED / SEC_ENV_IN_HISTORY | A `.env`-style file tracked by git, or one that was committed in the past | Never open the file. Say "if it holds real keys, rotate them". |
| SEC_ENV_NOT_IGNORED | A secret file present but not covered by `.gitignore` | Fixable: `gitignore_env`. |
| SEC_KEY_IN_ENV_EXAMPLE | A real-looking key inside `.env.example` | Placeholder DB URLs (user:password@localhost) are already skipped. |
| SEC_SECRET_PUBLIC_ENV | A secret in a browser-visible variable (`NEXT_PUBLIC_`, `VITE_`, `REACT_APP_`, `EXPO_PUBLIC_`…) | Generic `*_KEY` names are *to confirm*: fine if it's a publishable key. |
| SEC_LLM_KEY_IN_BROWSER | An LLM SDK or provider URL called from browser code (`dangerouslyAllowBrowser`, client components) | Confirm the file really ships to the browser. |
| SEC_CORS_ANY | CORS open to every origin (*by audience*; 🔴 with credentials) | Fine for a truly public, read-only API. |
| SEC_SQL_INJECTION | SQL built with f-strings, `%`, `+` or template literals | Dismiss if every interpolated value is a constant or an allow-listed identifier. |
| SEC_EVAL / SEC_SHELL / SEC_TEMPLATE_INJECTION | `eval`/`exec`/`new Function`, shell commands built from variables, `render_template_string` with variables | Dismiss if the input can never come from a user or a model. |
| SEC_XSS | `dangerouslySetInnerHTML`, `innerHTML =`, Jinja `|safe` / `Markup` without sanitising | Dismiss for constant strings or content you control fully. |
| SEC_UNSAFE_DESERIALIZE | `pickle`/`yaml.load` (🔴 when the data comes from a request) | `yaml.safe_load` and trusted local files are fine. |
| SEC_DEBUG_ON | `debug=True` / `DEBUG = True` in code | Fine if it only runs locally (behind `if __name__ == "__main__"` in a dev-only script). |
| SEC_NO_AUTH | No authentication anywhere, and routes that take actions (*by audience*) | For a local demo say so plainly; never 🔴 for `demo`. |
| SEC_ROUTE_NO_AUTH | Other routes check the user; this one changes data without a check | Dismiss for routes that are public on purpose (signup, webhooks with signature checks). |

## 2. Fake packages (weight 3)

| Rule | Catches | Confirm / dismiss when |
| --- | --- | --- |
| PKG_FAKE | A dependency that doesn't exist on PyPI/npm (AI-invented, "slopsquatting") | Never install it. Suggest the real package if `typo` is set. |
| PKG_NOT_ON_REGISTRY | Missing from the public registry, but the project uses a private registry | Ask whether it comes from their private registry. |
| PKG_IMPORT_UNKNOWN | A Python import with no matching PyPI package and not declared | Often a package whose import name differs (e.g. `cv2` → opencv-python). Find the real one or confirm it's invented. |
| PKG_TYPO | Exists, but one edit away from a popular package, and young or barely released | Check the registry page; keep if it's not what they meant. |
| PKG_VERY_NEW | First published under 60 days ago with ≤5 releases | Check it's the intended package. |
| PKG_DEPRECATED / PKG_YANKED | The author deprecated it / yanked the latest release (counted under Dependencies) | — |

## 3. Logic and flow (weight 3)

| Rule | Catches | Confirm / dismiss when |
| --- | --- | --- |
| LOG_NOT_AWAITED | Python: an `async def` called without `await` (🔴, the code never runs). JS: an async call nobody waits for (server 🟡, browser 🟢) | JS: dismiss if errors are handled inside and running in the background is intended. |
| LOG_FOREACH_ASYNC | `forEach(async …)` | — |
| LOG_BLOCKING_IN_ASYNC | `time.sleep` / `requests` inside `async def` | — |
| LOG_SWALLOWED_ERROR / LOG_BARE_EXCEPT | Errors caught and ignored (commented catches are skipped) | Dismiss if ignoring is clearly correct. |
| LOG_NO_TIMEOUT | `requests` without `timeout` (🟡 in request handlers) | — |
| LOG_FETCH_NO_STATUS | A `fetch` result read without checking `ok`/status | — |
| LOG_MISSING_ENDPOINT / LOG_WRONG_METHOD | The front end calls an API path or method that no route in the repo serves | Dismiss if a proxy/rewrite or another service serves it. |
| LOG_UNUSED_ROUTE | An `/api` route the front end never calls | Dismiss if mobile apps, cron or other services call it. |
| LOG_SYNTAX_ERROR | A file that doesn't parse with the Python the audit ran on | Check the project's Python version first. |

The scanner can't judge business logic. Trace the main flows yourself (`review.md`).

## 4. Completeness (weight 3)

| Rule | Catches | Confirm / dismiss when |
| --- | --- | --- |
| CMP_NOT_IMPLEMENTED / CMP_EMPTY_FUNCTION | `NotImplementedError`, "not implemented" throws, `pass`-only bodies (🔴 in routes) | Abstract methods, protocols, CLI groups and hooks are skipped. |
| CMP_FAKE_DATA / CMP_SIMULATED_API | Hard-coded data returned as if real; `setTimeout` pretending to be an API | Dismiss seed data used only in tests or docs. |
| CMP_DEAD_HANDLER | Buttons/forms that do nothing, buttons with no handler outside a form | Dismiss trigger buttons wrapped by a parent component. |
| CMP_MISSING_PAGE / CMP_DEAD_LINK | Links to pages that don't exist; `href="#"` | — |
| CMP_PLACEHOLDER_TEXT / CMP_PLACEHOLDER_IMAGE | Lorem ipsum, "Your Company Name", "coming soon", placeholder image services | — |
| CMP_NO_LOADING_STATE / CMP_NO_ERROR_STATE | A component that loads data but shows no loading or error state (skipped when errors are shown centrally) | — |
| CMP_TODO | TODO/FIXME notes (🟡 when about auth, validation, payments, DB…) | — |

## 5. AI-call safety (weight 3)

| Rule | Catches | Confirm / dismiss when |
| --- | --- | --- |
| AI_OUTPUT_TO_SINK | Model output that reaches `eval`/`exec`, shell, SQL, templates (tracked through variables and helper functions) or raw HTML | 🔴. Dismiss only if the output is validated against a strict allow-list before use. |
| AI_PUBLIC_ENDPOINT | A route that calls the LLM with no login (and no rate limit) | Dismiss if a gateway or middleware outside the repo protects it. |
| AI_UNLIMITED_RETRIES / AI_UNBOUNDED_LOOP | Retries with no cap; agent loops with no step limit | — |
| AI_INPUT_IN_SYSTEM | User text placed inside the system prompt | Retrieved context and dates are skipped; dismiss if the value is not user-controlled. |
| AI_UNGUARDED_JSON | Model output parsed as JSON without try/except | Fine if a schema/structured-output API guarantees JSON *and* errors are handled upstream. |
| AI_NO_MAX_TOKENS | No output limit | — |
| AI_NO_TIMEOUT | LLM call inside a request handler with no client timeout | — |

## 6. Dependencies and config (weight 2)

| Rule | Catches |
| --- | --- |
| DEP_NO_MANIFEST | Third-party imports but no requirements.txt / pyproject.toml / package.json |
| DEP_UNDECLARED | Imported but not listed (packages that come with a listed one, like SQLAlchemy with SQLModel, are skipped) |
| DEP_UNPINNED | Python packages without exact versions and no lockfile; npm `*`/`latest` |
| DEP_NO_LOCKFILE / DEP_TWO_LOCKFILES | No npm/yarn/pnpm lockfile; two of them |
| DEP_UNUSED | Listed but never imported (tools used without imports, and `pip freeze` lists, are skipped) |

## 7. README and docs (weight 2)

| Rule | Catches |
| --- | --- |
| DOC_NO_README / DOC_TEMPLATE_README / DOC_THIN_README | Missing, still the framework template, or a line or two |
| DOC_NO_SETUP | No install/run command in the README or linked setup docs |
| DOC_WRONG_COMMAND | README commands that don't match the project (missing scripts or files) |
| DOC_NO_ENV_EXAMPLE / DOC_ENV_UNDOCUMENTED | Env vars the code (or an SDK by default, e.g. `OPENAI_API_KEY`) reads but nobody documents. Fixable: `env_example` |
| DOC_ENV_STALE | `.env.example` lists variables nothing reads |
| DOC_NO_LICENSE | No LICENSE file. Fixable: `license` |

## 8. Code quality (weight 1)

| Rule | Catches |
| --- | --- |
| QLT_DUPLICATE_FUNCTION | The same function body in several places |
| QLT_UNUSED_IMPORT | Unused imports (Python fixable: `unused_imports`) |
| QLT_GIANT_FILE | Over 800 lines of logic (type-only files skipped) |
| QLT_COMMENTED_CODE / QLT_DEBUG_LOGS | Blocks of commented-out code; 15+ `console.log` calls |

Tests, mocks, fixtures and generated code (`*.gen.ts`, migrations, "do not edit" headers) are only checked for secrets.
