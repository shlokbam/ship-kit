### Recommendation

`backend` → **Render** · `frontend` → **Vercel** · Database → **Neon (Postgres)**

**$7 (₹647) a month** at some real users · budget: small · region: Singapore

Your API already runs on Render and the scheduled agents run on GitHub Actions, so this keeps both and only makes the API always-on ($7): the 1-minute wake-up on the free plan would greet most visitors to a site posting thrice a week. The one thing to set is `DATABASE_URL`, or the API falls back to SQLite and loses subscribers on every restart.

**A. What I found**

- `backend`: **FastAPI** (API) · sqlite (fallback), postgres; LLM calls · 24 env vars
- `frontend`: **Vite** (static site)
- Scheduled job in `.github/workflows/thrice_weekly_brief.yml` (30 3 * * 1,3,5, 30 5 * * 1,3,5, 30 7 * * 1,3,5), runs on GitHub Actions.

Worth fixing first:

1. 🟡 **Falls back to SQLite if DATABASE_URL isn't set on Render**  
   The code uses SQLite when DATABASE_URL is missing, and Render wipes local files on every deploy or restart, so that data would vanish. **Fix:** Set DATABASE_URL to the hosted database before the first deploy.

**B. Options compared**

*`backend` (FastAPI)*

| Option | Plan | Cost / month | The catch |
| --- | --- | --- | --- |
| **Render** ✓ | Starter | $7 (₹647) | already set up here · falls back to SQLite if DATABASE_URL isn't set |
| **Railway** | Hobby ($5 usage included) | $5 (₹462) | falls back to SQLite if DATABASE_URL isn't set |
| **Fly.io** | Free plan ($5 usage) | $0 | falls back to SQLite if DATABASE_URL isn't set; needs a Dockerfile (I can write one) |
| **Vercel** | Hobby | $0 | falls back to SQLite if DATABASE_URL isn't set; the free Hobby is for personal, non-commercial use |

*`frontend` (Vite)*

| Option | Plan | Cost / month | The catch |
| --- | --- | --- | --- |
| **Vercel** ✓ | Hobby | $0 | the free Hobby is for personal, non-commercial use |
| **Netlify** | Free (300 credits) | $0 | — |
| **Cloudflare Pages / Workers** | Free | $0 | — |
| **Render** | Free | $0 | — |

| Data and files | Plan | Cost / month | Note |
| --- | --- | --- | --- |
| **Neon (Postgres)** | Free | $0 | the free plan doesn't expire and wakes in under a second; scales to zero after 5 min (sub-second wake) |

**C. Why this setup**

- **Render over Railway** for the API: it's where the API already runs, so nothing moves; Railway Hobby is $2 cheaper but means re-creating the service.
- **Starter over Free**: Free sleeps after 15 minutes; with briefs three times a week, most visits land on a sleeping API.
- **Vercel for the front end**: a static Vite build; Hobby is free. If DailyDiff starts making money, Hobby's terms need Pro (or move to Netlify/Cloudflare, both free for commercial use).
- **Neon for the database**: the free plan doesn't expire (Render's free Postgres expires after 30 days), and a Singapore region keeps it close to the Singapore API.
- **The agents stay on GitHub Actions**: free for a public repo, and they already run there.

**D. Step by step**

1. **Create the database** on Neon (Postgres) (region: Singapore (AWS ap-southeast-1)). Copy its connection string; you'll paste it as `DATABASE_URL` below. If your tables are created by migrations, run them once against the new database.
2. **Deploy `backend` on Render** (Starter, region Singapore)
   - New project from your GitHub repo, root directory `backend`.
   - Build command `pip install -r requirements.txt`.
   - Start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
   - Runtime: Python 3.12.
   - Health check path `/api/status`.
   - Add these environment variables (values from your local `.env`; never commit them):

     | Variable | Needed | Where |
     | --- | --- | --- |
     | `BACKEND_API_URL` | optional | Render → environment variables |
     | `BREVO_API_KEY` | optional | Render → environment variables |
     | `DATABASE_URL` | optional | Render → environment variables |
     | `EDITION_DATE` | optional | Render → environment variables |
     | `GITHUB_TOKEN` | optional | Render → environment variables |
     | `GROQ_API_KEY` | optional | Render → environment variables |
     | `GROQ_MODEL` | optional | Render → environment variables |
     | `LANGCHAIN_API_KEY` | optional | Render → environment variables |
     | `LANGCHAIN_ENDPOINT` | optional | Render → environment variables |
     | `LANGCHAIN_PROJECT` | optional | Render → environment variables |
     | `LANGCHAIN_TRACING_V2` | optional | Render → environment variables |
     | `LANGSMITH_API_KEY` | optional | Render → environment variables |
     | `LANGSMITH_ENDPOINT` | optional | Render → environment variables |
     | `LANGSMITH_PROJECT` | optional | Render → environment variables |
     | `LANGSMITH_TRACING` | optional | Render → environment variables |
     | `MIN_BRIEFS` | optional | Render → environment variables |
     | `MISTRAL_API_KEY` | optional | Render → environment variables |
     | `MISTRAL_MODEL` | optional | Render → environment variables |
     | `NOTIFY_SECRET_TOKEN` | optional | Render → environment variables |
     | `RESEND_API_KEY` | optional | Render → environment variables |
     | `SHOW_CONFIDENCE` | optional | Render → environment variables |
     | `SKIP_PIPELINE_PAUSE` | optional | Render → environment variables |
     | `SMTP_EMAIL` | optional | Render → environment variables |
     | `SMTP_PASSWORD` | optional | Render → environment variables |

3. **Deploy `frontend` on Vercel** (Hobby, region bom1 (Mumbai))
   - New project from your GitHub repo, root directory `frontend`.
   - Build command `npm run build`, output folder `dist`.
4. **Connect them**: set the front end's API URL variable to the backend's public URL, and add the front end's URL to the backend's allowed CORS origins. Redeploy the front end so the new value is built in.
5. **Domain and HTTPS**: add your domain in the host's settings and create the DNS records it shows; HTTPS certificates are issued automatically.
6. **Auto-deploy**: leave "deploy on push" on for your main branch, so every push to GitHub ships.

Files I can write for you (each shown as a diff first): `render.yaml`.

**E. Checklists**

Before launch:

- [ ] Every environment variable above is set on the host (not just in your local `.env`)
- [ ] `.env` is in `.gitignore` and was never committed
- [ ] The production build works locally (`npm run build`)
- [ ] CORS on the backend allows the front end's production URL
- [ ] The database is created, `DATABASE_URL` is set, and tables/migrations are in place

After launch:

- [ ] Open the live URL and run the main flow end to end (sign up, the core action, the result)
- [ ] Check the host's logs for errors in the first hour
- [ ] The health check is green on the host's dashboard
- [ ] For a full check of the live site (speed, SEO, broken links), run Website Auditor

<sub>Prices checked 2026-12-13 on the official pages · ₹ at 92.38 per $ · traffic assumed ≈150,000 requests/month</sub>

<sub>— Ship It v1.0.0 · Ship Kit · shlokbam.in</sub>