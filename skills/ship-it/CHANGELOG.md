# Changelog

## 1.0.0 — unreleased

First version.

- Detects deployable parts (static sites, SSR, Python/Node APIs, Streamlit/Gradio, workers, scheduled jobs), commands, runtimes, needs and env vars.
- Deploy blockers: local data and uploads on hosts that wipe files, localhost URLs, host/port binding, CORS, in-app schedulers, serverless limits, SPA rewrites, build/start scripts, Django and Next.js specifics.
- Compares 11 hosts and 7 data services with live, dated prices (USD + INR); prefers hosts the project already uses; region advice.
- Guide for the project, launch checklists, and config files (render.yaml, vercel.json, netlify.toml, Dockerfile, fly.toml) written only after a diff and a yes.
- Test suite: 281 checks on 11 sample projects, mutation-tested.
