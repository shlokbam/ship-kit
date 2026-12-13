### Verdict

🔴 **Not ready** · **44/100** · audited as an app with real users

Not safe to put online yet: the OpenAI key is exposed in the browser, every visitor can read every user's notes, and three of the four main actions call routes that don't exist. Fix those and the remaining items are ordinary cleanup.

<sub>TypeScript, Next.js, React, Supabase, OpenAI · 10 code files · 151 lines · 4 routes · 2 LLM calls</sub>

**Scores by area**

| Area | Score | 🔴 | 🟡 | 🟢 |
| --- | --- | --- | --- | --- |
| Security | 0 | 4 | 2 | · |
| Fake packages | 49 | 1 | · | · |
| Logic and flow | 22 | 3 | 1 | · |
| Completeness | 46 | · | 5 | 2 |
| AI-call safety | 36 | 1 | 4 | 1 |
| Dependencies and config | 88 | · | 1 | 1 |
| README and docs | 78 | · | 2 | 1 |
| Code quality | 98 | · | · | 1 |

**🔴 Must fix before shipping (9)**

1. **`.env.local` is not in .gitignore** — `.env.local`
   The next `git add .` puts your keys in the repo. This project isn't a git repo here, so I can't tell if it was already committed.
   **Fix:** Add it to .gitignore before your next commit. If it was ever committed, rotate the keys in it. *(I can apply this: `gitignore_env`)*
2. **`NEXT_PUBLIC_OPENAI_API_KEY` is a secret in a browser-visible variable** — `components/AskAI.tsx:5`
   Variables starting with `NEXT_PUBLIC_` are copied into the JavaScript bundle that every visitor downloads, so the value is public.
   **Fix:** Use it only on the server (an API route or server action) under a name without the public prefix, and rotate the key.
3. **The AI provider is called straight from browser code** — `components/AskAI.tsx:5`
   The API key has to be in the page for this to work, so any visitor can copy it from DevTools and run up your bill.
   **Fix:** Move the call to a server route (e.g. /api/chat) that holds the key, and have the page call your route.
4. **`react-supabase-auth-helpers-pro` doesn't exist on npm** — `package.json:12`
   It is listed in your dependencies, but no such package exists. AI tools often invent package names; attackers register those names with malware inside ("slopsquatting"), so a later install could run their code.
   **Fix:** Replace it with the real package or remove the import, and don't install it.
5. **Calls `DELETE /api/notes/${id}`, which doesn't exist** — `app/page.tsx:14`
   No route in this project serves that path, so this request always fails (404).
   **Fix:** Point it at the right route, or add the missing route.
6. **Sends POST to `/api/profile`, which only accepts PUT** — `app/page.tsx:18`
   The request fails with 405 Method Not Allowed.
   **Fix:** Use PUT, or add a POST handler.
7. **Calls `POST /api/note`, which doesn't exist** — `app/page.tsx:23`
   No route in this project serves that path, so this request always fails (404).
   **Fix:** Point it at the right route, or add the missing route.
8. **`POST /api/summarize` calls the LLM with no login and no rate limit** — `app/api/summarize/route.ts:6`
   Anyone who finds the URL can call it in a loop and spend your API credit; bots find open AI endpoints quickly.
   **Fix:** Require a signed-in user, and add a per-user / per-IP rate limit (e.g. slowapi, express-rate-limit, @upstash/ratelimit). Also cap the input length.
9. **Everyone's notes are returned to everyone** — `app/api/notes/route.ts:5`
   GET /api/notes selects every row from `notes` with no user filter and no login check, so any visitor sees all users' notes.
   **Fix:** Get the user from the session and filter: .select("*").eq("user_id", user.id). Turn on Row Level Security in Supabase as a second guard.

**🟡 Should fix (15)**

1. **`POST /api/notes` changes data without a login check** — `app/api/notes/route.ts:10`
   Add the same auth check the other routes use, or confirm it's meant to be public.
2. **Raw HTML inserted into the page (dangerouslySetInnerHTML)** — `components/NoteCard.tsx:19`
   Render as text, or sanitize first: DOMPurify.sanitize(html).
3. **`forEach(async ...)` doesn't wait** — `app/page.tsx:22`
   Use `for (const x of items) { await ... }`, or `await Promise.all(items.map(async ...))`.
4. **TODO: add auth check before launch** — `app/api/notes/route.ts:9`
   Finish it or remove the note; if it's for later, move it to an issue.
5. **Link to `/pricing`, a page that doesn't exist** — `app/page.tsx:29`
   Create the page or fix the link.
6. **Placeholder text left in: "Lorem ipsum"** — `app/settings/page.tsx:2`
   Replace it with the real content.
7. **Button does nothing when used** — `components/NoteCard.tsx:18`
   Wire it to the real action, or hide the control until it works.
8. **Hard-coded `mockUsers` is used as the data source** — `lib/mock.ts:1`
   Load it from the real API or database.
9. **No output limit on an LLM call** — `app/api/summarize/route.ts:8`
   Set max_tokens (max_completion_tokens on newer OpenAI models) a little above your longest normal answer.
10. **User text is put inside the system prompt** — `app/api/summarize/route.ts:11`
   Keep the system prompt fixed and send the user's text as a separate user message.
11. **Model output parsed as JSON without a fallback** — `app/api/summarize/route.ts:15`
   Use JSON mode / generateObject with a schema, and wrap the parse in try/catch with a retry or error.
12. **No output limit on an LLM call** — `components/AskAI.tsx:11`
   Set max_tokens (max_completion_tokens on newer OpenAI models) a little above your longest normal answer.
13. **No lockfile (package-lock.json / yarn.lock / pnpm-lock.yaml)** — `package.json`
   Run `npm install` and commit the package-lock.json it creates.
14. **README is still the framework's template** — `README.md:1`
   Replace it with what your app does, how to run it, and its environment variables.
15. **No .env.example: the code needs 4 environment variable(s)** — `components/AskAI.tsx:5`
   Add a .env.example with every variable name and an empty or dummy value (never real keys). *(I can apply this: `env_example`)*

**🟢 Polish (6)**

- No loading state while data loads (`app/page.tsx:10`)
- No error state if the request fails (`app/page.tsx:10`)
- LLM call in a request has no timeout (`app/api/summarize/route.ts:8`)
- `date-fns` is in dependencies but never imported (`package.json:13`)
- No LICENSE file (project)
- `formatDate()` is duplicated 2 times (`components/NoteCard.tsx:4`)

**Flows traced**

| Flow | Result | Note |
| --- | --- | --- |
| Open the app → see my notes | 🔴 | shows every user's notes |
| Delete a note | 🔴 | calls /api/notes/:id, which doesn't exist |
| Sync notes | 🔴 | posts to /api/note (typo) and doesn't wait |
| Ask AI | 🟡 | works, but the OpenAI key ships to the browser |

**Safe fixes I can apply** (one at a time, each shown as a diff first):

- `env_example`: write a `.env.example` with every variable name the code reads (names only)
- `gitignore_env`: add `.env` files to `.gitignore`
- `license`: add an MIT LICENSE file

**Notes**

- Secret files seen but never opened: .env.local.

<sub>— Vibe Code Auditor v1.0.0 · Ship Kit · shlokbam.in</sub>