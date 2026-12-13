# Review: the judgement part

The scanner finds patterns. You decide what's real and find what patterns can't. Everything you decide goes into `review.json`; `score.py` turns it into the numbers.

## 1. Confirm or dismiss every *to confirm* finding

For each finding with `"confidence": "check"`, read the code at `file:line` (about 30 lines around it, plus whatever it calls). Then:

- **confirm** it (`"confirm": ["F7"]`) if the problem is real, or
- **dismiss** it with a concrete reason (`"dismiss": {"F12": "signup route, public on purpose"}`), or
- **change** its severity with a note when the scanner's level is wrong for this app (`"change": {"F9": {"severity": "polish", "note": "admin-only script"}}`).

Reasons must be specific to the code, never "probably fine". When unsure, keep it. Dismissed findings still appear in the report's notes, so the user sees what you set aside.

Do not open secret files to confirm anything. A committed `.env` stays a finding; say "if it holds real keys, rotate them".

## 2. Trace the main flows

Use what the user said the app does (or the README). Pick 2–4 flows that matter most: sign-up/login, the core action (create a note, place an order, ask the AI), anything with money or personal data.

For each flow, follow it in the code end to end:

```
UI control (button/form) → handler → request (path, method, body)
→ route → auth check → validation → business logic → DB / LLM / payment
→ response → UI update (success, loading, error, empty)
```

Look for:
- steps in the wrong order (charging before validating, saving before checking ownership)
- a request whose body doesn't match what the route reads
- a result that's never awaited, never saved, or never shown
- state that isn't updated after a change (list doesn't refresh, optimistic update never rolled back)
- errors that disappear (caught and ignored, no message to the user)
- **authorization**: the route checks that someone is logged in but not that the record belongs to them (user A can read or edit user B's data by changing an id)
- **trusting the client**: prices, amounts, roles or user ids taken from the request body
- missing input limits on anything sent to an LLM or stored

Record each flow in `"flows"` with `ok`, `partial` or `broken` and a one-line note. Add every problem you find to `"add"` with area, severity, file, line, title, why and fix, in the same plain style as the scanner's findings.

## 3. Severity

| Severity | Means |
| --- | --- |
| `critical` 🔴 | Leaks secrets or data, lets strangers act as users or spend money, or a core flow is broken. Must fix before shipping. |
| `warn` 🟡 | Will cause bugs, outages, cost or support pain with real users. Should fix. |
| `polish` 🟢 | Tidiness and good practice. |

Scale with the audience the user chose: a missing login on a local portfolio demo is 🟡 with a plain note; on an app with payments it's 🔴.

## 4. Summary

One or two sentences for the top of the report: the single most important thing, and the overall state. Plain words, no hedging, no praise padding.

> Two leaked keys and an open AI endpoint make this unsafe to deploy today; fix those three and the rest is routine cleanup.

## review.json

```json
{
  "confirm": ["F4", "F9"],
  "dismiss": {"F12": "signup route, public on purpose"},
  "change": {"F7": {"severity": "polish", "note": "only used by the admin seed script"}},
  "add": [{"area": "security", "severity": "critical", "file": "app/api/orders/[id]/route.ts", "line": 12,
           "title": "Any signed-in user can read any order",
           "why": "The route checks the session but loads the order by id alone, so changing the id in the URL shows other people's orders.",
           "fix": "Load with both conditions: where: { id, userId: session.user.id }."}],
  "flows": [{"name": "Sign up → first note", "status": "ok", "note": ""},
            {"name": "Checkout", "status": "broken", "note": "amount comes from the browser"}],
  "summary": "…"
}
```

Areas: `security`, `packages`, `logic`, `completeness`, `ai`, `deps`, `docs`, `quality`.
