# Vibe Code Auditor

**Is your AI-built app ready to ship? Find out before your users do.** It reads your project and gives one reply: a verdict, a score out of 100, and every problem ranked worst first, with the file, the line, why it matters and the fix.

![version](https://img.shields.io/badge/version-1.0.0-FF5A1F?style=flat-square&labelColor=0B0B0A) ![stage](https://img.shields.io/badge/Ship_Kit-stage_1_·_before_shipping-F2EFE7?style=flat-square&labelColor=0B0B0A) ![tests](https://img.shields.io/badge/tests-320%2F320_passing-5CCB8A?style=flat-square&labelColor=0B0B0A) ![runs in](https://img.shields.io/badge/runs_in-Claude_Code_·_Claude_app-F2EFE7?style=flat-square&labelColor=0B0B0A)

## What it checks

| Area | What it catches |
| --- | --- |
| **Security** | Keys written in code, `.env` committed or not ignored, secrets in `NEXT_PUBLIC_`/`VITE_` variables, AI keys shipped to the browser, open CORS, SQL/shell/template injection, `eval`, raw HTML, debug mode, routes with no login |
| **Fake packages** | Every dependency and import looked up on the real PyPI and npm: names that don't exist (AI-invented, the "slopsquatting" risk), typos of popular packages, brand-new look-alikes |
| **Logic and flow** | Async calls never awaited, `forEach(async …)`, blocking calls in async code, swallowed errors, front-end calls to API routes or methods that don't exist, requests with no timeout. Plus the main user flows traced by reading the code |
| **Completeness** | TODOs about things that matter, unimplemented and empty functions, hard-coded fake data, buttons and forms that do nothing, links to missing pages, lorem ipsum, no loading or error states |
| **AI-call safety** | Model output run as code, SQL or shell (followed through variables and helper functions), open LLM endpoints anyone can spend your credit on, retries and agent loops with no limit, user text in system prompts, JSON parsed without a fallback, no `max_tokens`, no timeout |
| **Dependencies and config** | No requirements file, imports not declared, unpinned versions, no lockfile, unused packages |
| **README and docs** | No README or still the template, no setup steps, README commands that don't match the code, environment variables nobody documents, no license |
| **Code quality** | Duplicated functions, unused imports, giant files, commented-out code (low weight: polish can't make the verdict red) |

**How strict** depends on who the app is for: a demo or portfolio, real users, or payments and personal data. Open CORS is polish on a demo and a blocker on a payments app.

## How it works

1. **Asks once** (at most 3 quick questions): what the app does, who it's for, full audit or specific areas.
2. **Scans** with scripts: 74 rules across the eight areas, in seconds. Package names are checked live on PyPI and npm.
3. **Reviews like an engineer**: Claude confirms or dismisses every pattern match by reading the code, then traces your main user flows end to end, looking for what patterns can't see (one user reading another's data, prices trusted from the browser, results never saved).
4. **Scores** with a script, so the numbers are exact and repeatable.
5. **Offers safe fixes one at a time**, each shown as a diff first: `.env.example`, `.gitignore`, unused imports, a license. Anything touching logic is your call, one fix at a time.

## Example

A Next.js + Supabase + OpenAI notes app built with an AI tool ([full reply](./evals/runs/next-saas.md)):

> 🔴 **Not ready** · **44/100** · audited as an app with real users
>
> Not safe to put online yet: the OpenAI key is exposed in the browser, every visitor can read every user's notes, and three of the four main actions call routes that don't exist. Fix those and the remaining items are ordinary cleanup.

| Area | Score | 🔴 | 🟡 | 🟢 |
| --- | --- | --- | --- | --- |
| Security | 0 | 4 | 2 | · |
| Fake packages | 49 | 1 | · | · |
| Logic and flow | 22 | 3 | 1 | · |
| AI-call safety | 36 | 1 | 4 | 1 |

## Safe by default

- **Read-only** until you approve a specific fix.
- **Never opens `.env`** or other secret files (only their names are noted) and never prints a key: everything it shows is masked.
- **Never installs your dependencies or runs your code.** That matters here: a fake package is exactly what you must not install.
- Audit files go to a temporary folder, not into your repo.

## Install

**Claude Code:**

```bash
cp -r skills/vibe-code-auditor ~/.claude/skills/
```

Then, in your project: *"audit my code"* or *"is this ready to ship?"*

**Claude app:** upload `dist/vibe-code-auditor.zip` in the app's skills settings. Then attach your project as a ZIP (or paste a public GitHub link) and ask the same thing.

**Other agents:** any agent that supports the open [Agent Skills](https://agentskills.io) standard and has a shell can load the folder. Python 3.11+, standard library only.

## Tested

- **11 sample apps**: 6 in different stacks (Next.js + Supabase, FastAPI + OpenAI, Flask shop, Express + Vite, Streamlit RAG, Django) with problems planted on purpose, every one of which must be caught; 3 clean apps that must get no 🔴 or 🟡; and 2 "traps" apps full of code that looks risky but isn't (Firebase web keys, parameterised SQL, escaped HTML, regex literals with backticks, public login routes).
- **Safety checks**: a spy proves secret files are never opened; planted key values must never appear in any output.
- **Mutation tests**: breaking masking, secret-file handling or the package check makes the suite fail.
- **Real open-source projects** (Vercel's AI chatbot, chatbot-ui, the FastAPI full-stack template, OpenAI's Node quickstart, Streamlit LLM examples, Flask microblog) plus six of the author's own apps: false alarms found there were fixed in general, not per project.

Run it yourself: `python3 evals/run_checks.py`

## Limits

- Python and JavaScript/TypeScript only (React, Next.js, Vite, Vue/Svelte files, Express, FastAPI, Flask, Django, Streamlit).
- It reads code; it doesn't run your app. How the site looks and performs live is **Website Auditor**'s job; hosting is **Ship It**'s.
- Pattern checks can miss things or flag safe code; that's why Claude confirms each one by reading the code, and the report lists what it dismissed and why.

## Inside the folder

```
vibe-code-auditor/
├── SKILL.md                 when to use it + the method
├── intake.md                the questions it may ask
├── scripts/
│   ├── scan.py              runs every check → findings.json
│   ├── score.py             findings + review → verdict, scores, report
│   ├── fix.py               safe fixes, diff first
│   └── lib/                 the checks, one file per area
├── references/
│   ├── rules.md             all 74 rules and how to confirm each
│   └── review.md            how to confirm findings and trace flows
└── evals/                   test suite, sample apps, fake registry, example run
```

Part of [**Ship Kit**](../../README.md) · [SHIP THE SKILL.](https://shlokbam.in) · MIT
