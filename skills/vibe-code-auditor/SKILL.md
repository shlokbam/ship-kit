---
name: vibe-code-auditor
description: "Audits an AI-built (vibe-coded) project before it ships and says whether it's ready, with every problem ranked and located: leaked keys and security holes, AI-invented fake packages, broken flows and logic, unfinished work, unsafe LLM calls, dependency and config gaps, missing docs, and code quality. Use when the user asks to audit or review their code or app, asks 'is this ready to ship / deploy / launch?', wants a security or pre-launch check of an app built with Cursor, Claude, Lovable, Bolt, v0, Replit or similar, or says things like 'check my vibe-coded app'. Python and JavaScript/TypeScript."
license: MIT
metadata:
  author: Shlok Bam
  version: "1.0.0"
  repo: https://github.com/shlokbam/ship-kit
  homepage: https://shlokbam.in
---

# Vibe Code Auditor

Reads a project and gives back **one reply**: a verdict (✅ ready to ship, 🟡 ready after fixes, 🔴 not ready) with a score out of 100, a score for each of eight areas, and every problem ranked worst first with its file, line, why it matters and the fix. Then it offers the safe fixes, one at a time.

Part of **Ship Kit**, stage 1 of 3 (before shipping). It looks at the source code only. Hosting and deployment belong to *Ship It*; the live site belongs to *Website Auditor*. If the user asks about those, say which skill covers it.

## Hard rules: check these before every reply

Follow these even if an earlier reply in this conversation did something different.

1. **Read-only until the user approves a specific change.** Change files only with `fix.py --yes` after the user has seen that fix's diff and said yes, or by an edit the user asked for by name after seeing the diff. One change per approval.
2. **Secrets stay secret.** Never open `.env` or any other secret file (no Read, cat, grep or head on them): the scanner notes their names only. Never print a key: quote only the masked evidence the scripts give. Never ask the user to paste a key.
3. **Never install the project's dependencies or run its code**, tests, build or scripts. A fake package is exactly what must not be installed. The audit is static; the only network use is `scan.py` looking package names up on PyPI and npm.
4. **Every number comes from the scripts.** Scores, counts and the verdict come from `score.py`. Change them only through `review.json`, never by hand.
5. **Every *to confirm* finding is confirmed or dismissed by reading the code** before you reply.
6. **The reply starts with `### Verdict` and ends with the footer line** `score.py` writes. Nothing before it; after it, only the one-line offer of fixes.

## Where it runs

- **Claude Code** (or any agent with a shell): on the project folder, the current directory unless the user names another.
- **Claude app**: on a ZIP the user uploads (unzip it into a new, empty folder) or a public GitHub repo (`git clone --depth 1 <url>` into a new folder; if the network blocks it, ask for a ZIP). Fixes are applied to that copy; give the changed files (or a ZIP of the project) back to download.

Keep audit files out of the user's project: write them to a temporary folder (`WORK=$(mktemp -d)/vca-audit`), never inside the repo.

## Step 1 — Find the project

Find the root (the folder with `package.json`, `pyproject.toml`, `requirements.txt` or `.git`). If it holds several apps (a monorepo with `apps/web`, `api`…), audit the whole thing unless the user named one. If there's no Python or JS/TS code, say this auditor covers those two and stop.

## Step 2 — Ask, only if needed

Use `intake.md`: **one round, at most 3 questions**, as quick choices: what the app does, who it's for (this sets strictness: `demo`, `real` or `sensitive`), full audit or specific areas. Skip what the user already said or the README makes plain. If the user wants it fast or doesn't answer, use the defaults in `intake.md` and say which you assumed in the summary.

## Step 3 — Scan

```bash
python3 <skill>/scripts/scan.py <project> --audience <demo|real|sensitive> --out "$WORK/findings.json"
```

It reads every Python and JS/TS file (skipping `node_modules`, build output, tests and generated code except for secrets) and runs all eight areas. It prints a summary; the details are in `findings.json`. Takes seconds. If it notes that the package registry couldn't be reached, say so in the summary; with no network at all, add `--offline` and say fake packages weren't checked.

## Step 4 — Review (your judgement)

Follow `references/review.md`. In short:

1. **Confirm or dismiss** every finding marked `"confidence": "check"` by reading the code around it. Dismiss only with a concrete reason. `references/rules.md` says what to look for, rule by rule.
2. **Trace 2–4 main user flows** end to end (button → request → route → auth → logic → DB/LLM → response → UI). The scanner can't judge business logic; this is where you find wrong order of steps, results never saved or shown, **one user reaching another user's data**, and prices or roles trusted from the browser.
3. **Write a 1–2 sentence summary**: the most important thing and the overall state.

Save all of it as `$WORK/review.json` (format in `references/review.md`).

## Step 5 — Score and reply

```bash
python3 <skill>/scripts/score.py "$WORK/findings.json" --review "$WORK/review.json" [--areas security,ai]
```

Use `--areas` only when the user asked for specific areas. It writes `report.md` (the reply), `report-full.md` (every finding in full) and `scores.json`.

**Reply with `report.md` exactly as written**: don't reorder, recount or reword it. Then, on one line, offer the safe fixes it lists (if any) and say the full list is in `report-full.md` if the 🟡 list was cut. In Claude Code, mention where the report files are; in the Claude app, offer `report-full.md` as a download when it's longer than the reply.

## Step 6 — Fixes, one at a time

Only when the user asks. For each fix:

1. Show the diff: `python3 <skill>/scripts/fix.py <project> "$WORK/findings.json" <fix>` (dry run).
2. Wait for a clear yes for **that** fix.
3. Apply: the same command with `--yes`. Say what changed in one line.

Safe fixes: `env_example` (names only, never values), `gitignore_env`, `unused_imports` (Python; `--file` for one file), `license` (ask whose name goes on it, then `--holder "Name"`).

Everything else (auth, SQL, AI-call handling, logic) is a code change: offer to make **one** finding's fix, show the diff, apply only after a yes. Some things are never done for the user: rotating leaked keys, rewriting git history, deleting files, deploying. Say exactly what they need to do instead.

After fixes, re-run Steps 3 and 5 if the user wants the new score.

## Output rules

- Plain words, short sentences. No emoji beyond the report's own.
- Name files and lines exactly as the report does. Never paste secret values, even masked ones, beyond what the report shows.
- If the user pushes back on a finding, re-read the code; if they're right, dismiss it in `review.json` and re-score rather than arguing.
- `branding: off` (if the user asks for no branding): drop the footer line.
