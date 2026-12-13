# Ship It

**Where should this go live, what will it cost, and what breaks first?** Point it at your project and it gives one reply: the setup to use (host for each part, database, file storage) with its monthly cost in USD and INR, 3–4 options compared at your traffic, the deploy blockers, a step-by-step guide for *this* project, and launch checklists. Then it can write the config files.

![version](https://img.shields.io/badge/version-1.0.0-FF5A1F?style=flat-square&labelColor=0B0B0A) ![stage](https://img.shields.io/badge/Ship_Kit-stage_2_·_going_live-F2EFE7?style=flat-square&labelColor=0B0B0A) ![tests](https://img.shields.io/badge/tests-281%2F281_passing-5CCB8A?style=flat-square&labelColor=0B0B0A) ![runs in](https://img.shields.io/badge/runs_in-Claude_Code_·_Claude_app-F2EFE7?style=flat-square&labelColor=0B0B0A)

## What it catches before you deploy

| Problem | What happens on the host |
| --- | --- |
| SQLite, uploads or a saved vector index on local disk | Wiped on every deploy or restart: data gone |
| `http://localhost:8000` in browser code | Every API call fails for real visitors |
| Server bound to 127.0.0.1, or a fixed port | The host can't reach the app; deploy marked failed |
| CORS that only allows localhost | The live front end gets CORS errors |
| A scheduler inside the web app | Never runs while the app sleeps or between requests |
| Long AI calls on serverless | Cut off at the function time limit |
| Websockets, PyTorch, job queues | Ruled out on hosts that can't run them |
| Client-side routing with no rewrite | Refreshing any page but home shows 404 |
| No build/start script, dev server as start, empty Django `ALLOWED_HOSTS`, Next.js export with API routes | Build or start fails |
| Env vars read without a default | The app crashes on boot until they're set |

## How it works

1. **Detects** each deployable part (front end, API, Streamlit app, worker, scheduled job), its framework, build and start commands, runtime, what it needs, every env var, and any deploy setup you already have.
2. **Asks once** (at most 3 quick questions): budget, expected traffic, a host or domain you already have.
3. **Looks up prices live** on the hosts' own pages, every run, with the date. It refuses prices that weren't checked today.
4. **Compares** Vercel, Netlify, Cloudflare, Render, Railway, Fly.io, Cloud Run, Streamlit Cloud and Hugging Face Spaces for each part, plus Neon, Supabase, MongoDB Atlas, Upstash or Aiven for data, and picks the closest region (Mumbai or Singapore for India). A host you already run on is preferred.
5. **Gives one reply** with the guide for this project and checklists, and **writes config files** (`render.yaml`, `vercel.json`, `netlify.toml`, Dockerfile, `fly.toml`) only after you see the diff.

## Example

DailyDiff (FastAPI + Vite + scheduled agents on GitHub Actions), small budget, some real users ([full reply](./evals/runs/dailydiff.md)):

> `backend` → **Render** · `frontend` → **Vercel** · Database → **Neon (Postgres)**
>
> **$7 (₹647) a month** at some real users · budget: small · region: Singapore
>
> 🟡 **Falls back to SQLite if DATABASE_URL isn't set on Render.** Set DATABASE_URL to the hosted database before the first deploy.

## Safe by default

- **Never deploys, logs in or spends.** No deploy commands, no accounts created; the guide tells you each step.
- **Never opens `.env`** (only its name is noted). Env vars go into the guide and config files as names only; values are set in the host's dashboard.
- **Never installs or runs your code.** Detection is static.
- **Never overwrites** a config file you already have.

## Install

**Claude Code:**

```bash
cp -r skills/ship-it ~/.claude/skills/
```

Then, in your project: *"how should I deploy this?"* or *"ship it"*.

**Claude app:** upload `dist/ship-it.zip` in the app's skills settings, then attach your project as a ZIP (or paste a public GitHub link).

**Other agents:** any agent with a shell that supports the open [Agent Skills](https://agentskills.io) standard. Python 3.11+, standard library only.

## Tested

- **11 sample projects** with expected detection and recommendations: static Next.js, FastAPI + Postgres, Express + Mongo with a fixed port, a Streamlit AI app, Flask + SQLite (the planted trap), a Vite SPA with a localhost URL and no rewrite, FastAPI with websockets + uploads + a scheduler + PyTorch, Next.js export with API routes, Django with empty `ALLOWED_HOSTS`, an SQLite fallback, and an app that's already deployed.
- **Safety**: secret files never opened (checked with a file-open spy), config files carry no values, dry runs write nothing, existing files never overwritten, stale prices refused. Mutation-tested.
- **12 real projects**, including Vercel's AI chatbot, chatbot-ui, the FastAPI full-stack template, Flask microblog and six of the author's own apps: every recommendation matched how a careful engineer would deploy them.

Run it: `python3 evals/run_checks.py`

## Limits

- Python and JavaScript/TypeScript web apps. Mobile and desktop apps are left out.
- Costs are estimates at a stated traffic level (demo ≈ 5k, some ≈ 150k, growing ≈ 2M requests a month); usage-based hosts can differ.
- AWS is mentioned as the "when you outgrow these" option, not compared in detail.

## Inside the folder

```
ship-it/
├── SKILL.md                    when to use it + the method
├── intake.md                   the questions it may ask
├── scripts/
│   ├── detect.py               parts, commands, needs, env vars, blockers
│   ├── plan.py                 fit + live prices → recommendation, guide, report
│   ├── configs.py              config files, diff first
│   └── lib/                    project reader (shared with Vibe Code Auditor)
├── references/
│   ├── platforms.json          what each host can run, with sources
│   └── pricing-sources.md      where prices are looked up, prices.json format
└── evals/                      test suite, sample projects, example run
```

Part of [**Ship Kit**](../../README.md) · [SHIP THE SKILL.](https://shlokbam.in) · MIT
