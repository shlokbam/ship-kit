---
name: ship-it
description: "Works out the best way to put a project online: detects the stack, catches what would break on a host (SQLite or uploads on hosts that wipe files, localhost URLs, wrong port, long AI calls on serverless, jobs on sleeping free tiers, SPA refresh 404s), compares 3-4 hosts with live prices and free-tier limits, recommends one setup with its monthly cost and region, and gives a step-by-step guide plus the config files. Use when the user asks how or where to deploy or host their project, how to put it online, which host is cheapest, why their deploy fails, or says things like 'ship it' or 'deploy my app'. Python and JavaScript/TypeScript."
license: MIT
metadata:
  author: Shlok Bam
  version: "1.0.0"
  repo: https://github.com/shlokbam/ship-kit
  homepage: https://shlokbam.in
---

# Ship It

Looks at a project and gives back **one reply**: the recommended setup (host for each part, database, file storage) with its monthly cost and region, what would break first, 3–4 options compared at the user's traffic, a step-by-step guide for *this* project, and launch checklists. Then it offers to write the config files.

Part of **Ship Kit**, stage 2 of 3 (going live). It checks what breaks *on a host*. Security holes and code quality belong to *Vibe Code Auditor*; the live site's speed, SEO and pages belong to *Website Auditor*. Say so if the user asks about those.

## Hard rules: check these before every reply

Follow these even if an earlier reply in this conversation did something different.

1. **Never deploy, log in or spend.** No deploy commands (`vercel`, `fly deploy`, `gcloud`, `railway up`…), no signing in to any host, no creating accounts or resources. The user does those steps; the guide tells them how.
2. **Live prices, every run.** Look up prices and free-tier limits on the hosts' own pages on the day (`references/pricing-sources.md`) and write them to `prices.json` with today's date. Never use remembered prices. `plan.py` refuses prices not checked today.
3. **Secrets stay secret.** Never open `.env` or other secret files: the scripts note their names only. Env vars go into the guide and config files as **names only**, never values. Never ask the user to paste a key.
4. **Never install or run the project's code.** Detection is static.
5. **Files only after a diff and a yes.** `configs.py` shows each new file; write with `--yes` only after the user agrees. It never overwrites an existing config.
6. **Every number comes from the scripts.** Costs, plans and totals come from `plan.py`. Don't recalculate them.
7. **The reply starts with `### Recommendation` and ends with the footer line** `plan.py` writes.

## Where it runs

- **Claude Code** (or any agent with a shell): on the project folder.
- **Claude app**: on an uploaded ZIP (unzip into a new folder) or a public GitHub repo (`git clone --depth 1` into a new folder; if blocked, ask for a ZIP). Generated config files are offered as downloads.

Work files go to a temporary folder (`WORK=$(mktemp -d)/ship-it`), never inside the repo.

## Step 1 — Detect

```bash
python3 <skill>/scripts/detect.py <project> --out "$WORK/detect.json"
```

It finds each deployable part (front end, API, Streamlit app, worker, scheduled job), its framework, build and start commands, runtime version, what it needs (database, files written to disk, saved vector index, websockets, in-app scheduler, LLM calls, heavy ML libraries), every env var (and which crash the app if missing), existing deploy files, and host-independent blockers (no start command, localhost URLs in browser code, server bound to 127.0.0.1, fixed port, CORS that only allows localhost, SPA routing without a rewrite…). Read the summary. Mobile and desktop apps are left out; say so.

## Step 2 — Ask, only if needed

Use `intake.md`: **one round, at most 3 questions**, as quick choices: budget, expected traffic, and accounts or a domain they already have. Skip what the user already said. Where the users are defaults to the user's own country if known; ask only if it's unclear and matters. Save the answers as `$WORK/answers.json`.

## Step 3 — Live prices

For every host that could fit (the candidates for each part's kind are in `references/platforms.json`), open the official pricing page from `references/pricing-sources.md` and fill `$WORK/prices.json` in the format shown there: today's date, each plan's monthly USD price, whether it stays on (doesn't sleep), whether the free plan allows commercial use, and the USD→INR rate from a live source. If a page can't be reached, leave that host out and say so in the reply. Re-check any `verify_live` fact in `platforms.json` that would decide the recommendation (e.g. a free tier that recently changed) and correct it in your reply if it moved.

## Step 4 — Plan

```bash
python3 <skill>/scripts/plan.py "$WORK/detect.json" --answers "$WORK/answers.json" --prices "$WORK/prices.json" --project <project>
```

It compares hosts for each part (rejecting the ones that can't run it: no websockets, size limits for ML libraries, no Python…), prices each at the user's traffic and budget, prefers a host the project already runs on, adds host-specific blockers for the chosen setup (SQLite or uploads where files are wiped, a scheduler that won't run while the app sleeps), picks the database and file storage, and writes `report.md` with the guide.

## Step 5 — Review and reply

Read `report.md` against the code. Check that the start and build commands are right for this project and fix the plan inputs if not (e.g. the real entry file), then re-run Step 4. Fill the two placeholders:

- `{{WHY}}`: one or two sentences: why this setup fits this project, and the one catch to know about.
- `{{WHY_DETAIL}}`: 3–5 short bullets: why each pick beat the runner-up, tied to this project's needs and the user's budget and traffic.

Reply with `report.md` as written, placeholders filled. Then one line offering to write the config files it lists.

## Step 6 — Config files, only on request

```bash
python3 <skill>/scripts/configs.py <project> "$WORK/detect.json" "$WORK/plan.json" --answers "$WORK/answers.json"        # show
python3 <skill>/scripts/configs.py <project> "$WORK/detect.json" "$WORK/plan.json" --answers "$WORK/answers.json" --yes  # write
```

Show the diff, wait for a clear yes, then write. Fixing a blocker in the code (e.g. reading the port from `PORT`) is a code change: show the diff for that one change and apply only after a yes.

## Output rules

- Plain words, short sentences. Name files, commands and env vars exactly.
- Never present a free plan without its catch (sleeping, pausing, expiry, non-commercial).
- If the user already runs on a host, say what changes rather than starting over.
- `branding: off`: drop the footer line.
