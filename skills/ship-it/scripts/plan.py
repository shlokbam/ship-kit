#!/usr/bin/env python3
"""Ship It: compare hosts for each part of the project, price them at the user's traffic, recommend one setup,
and write the reply (found · options · recommendation · guide · checklists).

Usage:
    python3 plan.py <work>/detect.json --answers <work>/answers.json --prices <work>/prices.json [--out <work>]

answers.json: {"budget": "free|small|any", "traffic": "demo|some|growing", "users": "india|us|europe|...",
               "commercial": true|false, "prefer": ["render"], "avoid": [], "domain": "example.com" | null}
prices.json:  looked up live by Claude on the day (see references/pricing-sources.md); "checked" must be today.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLATFORMS = json.loads((HERE.parent / "references" / "platforms.json").read_text())
VERSION = "1.0.0"
FOOTER = f"<sub>— Ship It v{VERSION} · Ship Kit · shlokbam.in</sub>"
SEV = {"critical": "🔴", "warn": "🟡", "polish": "🟢"}
TRAFFIC_REQ = {"demo": 5_000, "some": 150_000, "growing": 2_000_000}  # requests per month (assumption shown in the report)
TRAFFIC_LABEL = {"demo": "just you or a demo", "some": "some real users", "growing": "growing traffic"}

ORDER = {
    "static": ["vercel", "netlify", "cloudflare", "render", "github_pages"],
    "ssr:Next.js": ["vercel", "netlify", "render", "railway"],
    "ssr": ["netlify", "vercel", "cloudflare", "render"],
    "python-api": ["render", "railway", "fly", "cloudrun", "vercel"],
    "python-web": ["render", "railway", "fly", "cloudrun"],
    "node-api": ["render", "railway", "fly", "cloudrun", "vercel"],
    "python-ui:Streamlit": ["streamlit_cloud", "hf_spaces", "render", "railway"],
    "python-ui:Gradio": ["hf_spaces", "render", "railway"],
    "python-ui": ["render", "railway", "hf_spaces"],
    "worker": ["railway", "render", "fly"],
    "script": ["github_actions", "render", "railway"],
}
DEPLOYED_HINT = {"onrender.com": "render", "vercel.app": "vercel", "netlify.app": "netlify", "fly.dev": "fly", "railway.app": "railway",
                 "up.railway.app": "railway", "run.app": "cloudrun", "pages.dev": "cloudflare", "workers.dev": "cloudflare",
                 "hf.space": "hf_spaces", "streamlit.app": "streamlit_cloud", "github.io": "github_pages"}
CONFIG_HINT = {"vercel.json": "vercel", "netlify.toml": "netlify", "_redirects": "netlify", "render.yaml": "render", "fly.toml": "fly",
               "railway.json": "railway", "railway.toml": "railway", "wrangler.toml": "cloudflare", "app.yaml": "cloudrun"}

# ----------------------------------------------------------------------------- prices


def load_prices(path, allow_stale=False):
    p = json.loads(Path(path).read_text())
    checked = p.get("checked")
    stale = checked != date.today().isoformat()
    if stale and not allow_stale:
        sys.exit(f"prices.json was checked on {checked}, not today ({date.today()}). Look the prices up again "
                 "(references/pricing-sources.md) or pass --allow-stale for a test run.")
    p["_stale"] = stale
    return p


def usd_inr(prices):
    r = prices.get("usd_inr") or {}
    return r.get("rate") if isinstance(r, dict) else r


def fmt_money(usd, prices):
    if usd is None:
        return "—"
    rate = usd_inr(prices)
    if usd == 0:
        return "$0"
    s = f"${usd:,.2f}".replace(".00", "")
    return s + (f" (₹{usd * rate:,.0f})" if rate else "")


def cloudrun_cost(prices, traffic):
    u = (prices["platforms"].get("cloudrun") or {}).get("usage") or {}
    if not u:
        return None
    req = TRAFFIC_REQ[traffic]
    vcpu_s = req * 0.4 * 1.0      # 0.4 s per request on 1 vCPU (assumption)
    gib_s = req * 0.4 * 0.5       # 512 MiB
    cost = max(0, vcpu_s - u.get("free_vcpu_s", 0)) * u.get("usd_per_vcpu_s", 0) + \
        max(0, gib_s - u.get("free_gib_s", 0)) * u.get("usd_per_gib_s", 0) + \
        max(0, req / 1e6 - u.get("free_requests_m", 0)) * u.get("usd_per_m_req", 0)
    return round(cost, 2)


def pick_plan(pid, prices, budget, traffic, commercial, need_always_on):
    """Cheapest plan that fits the traffic, budget and use. Returns (plan dict, note) or (None, reason)."""
    if pid == "cloudrun":
        c = cloudrun_cost(prices, traffic)
        if c is None:
            return None, "no live price"
        return {"name": "Pay per request", "usd": c, "always_on": False}, None
    plans = ((prices["platforms"].get(pid) or {}).get("plans")) or []
    if not plans:
        return None, "no live price"
    ok = []
    for p in plans:
        if commercial and p.get("commercial") is False:
            continue
        if need_always_on and p.get("always_on") is False:
            continue
        ok.append(p)
    if not ok:
        return None, "no plan fits (commercial use or always-on needed)"
    ok.sort(key=lambda p: p.get("usd", 0))
    best = ok[0]
    if budget == "free" and best.get("usd", 0) > 0:
        free = [p for p in plans if p.get("usd", 0) == 0 and not (commercial and p.get("commercial") is False)]
        if free:
            return free[0], "free plan, with its limits"
        return None, "no free plan"
    return best, None

# ----------------------------------------------------------------------------- fit


def fit(pid, svc, detect, answers, prices):
    """-> {pid, name, ok, reason, catches[(sev,text)], plan, usd, score}"""
    P = PLATFORMS["compute"][pid]
    n = svc["needs"]
    kind, fw = svc["kind"], svc["framework"]
    catches = []
    res = {"pid": pid, "name": P["name"], "ok": True, "reason": None, "catches": catches}
    if kind not in P["kinds"] and not (kind == "script" and "cron" in P["kinds"]):
        if not (kind == "python-ui" and fw in P.get("frameworks", [])):
            res.update(ok=False, reason=f"doesn't run {fw}")
            return res
    if P.get("frameworks") and fw not in P["frameworks"]:
        res.update(ok=False, reason=f"only runs {', '.join(P['frameworks'])}")
        return res
    if kind in ("python-api", "python-web") and pid in ("netlify", "cloudflare"):
        res.update(ok=False, reason="no Python server support")
        return res
    if n["websockets"] and P.get("websockets") is not True:
        res.update(ok=False, reason="no websockets")
        return res
    serverless = P.get("model") in ("serverless", "edge")
    if n["heavy_deps"] and serverless:
        res.update(ok=False, reason=f"{', '.join(n['heavy_deps'])} won't fit the function size limit")
        return res
    if n["queue"] and serverless:
        res.update(ok=False, reason="needs a worker process for the job queue")
        return res
    need_always_on = answers["traffic"] in ("some", "growing") and answers["budget"] != "free" and P.get("model") in ("server",) and kind != "static"
    if n["scheduler"] and P.get("model") in ("server",):
        need_always_on = need_always_on or answers["budget"] != "free"
    plan, note = pick_plan(pid, prices, answers["budget"], answers["traffic"], answers.get("commercial"), need_always_on)
    if plan is None:
        res.update(ok=False, reason=note)
        return res
    res["plan"] = plan
    res["usd"] = plan.get("usd", 0)
    # --- catches
    sleeps = P.get("sleeps_free") and not plan.get("always_on", True) and kind != "static"
    if sleeps:
        catches.append(("warn" if answers["traffic"] != "demo" else "polish", f"{plan['name']} sleeps when idle ({P['sleeps_free']})"))
    if n["scheduler"] and (serverless or sleeps or P.get("model") == "container-serverless"):
        catches.append(("critical", "the in-app scheduler won't run while the app sleeps",
                        "Jobs scheduled inside the web app only run while it's awake; on this host it sleeps or stops between requests, so they're skipped.",
                        "Move the job to a scheduled job (GitHub Actions schedule, the host's cron jobs) that calls a script or an endpoint."))
    if n["llm_routes"] and serverless and P.get("max_request_s", 0) < 120:
        catches.append(("warn", f"requests are cut off after {P['max_request_s']} s; long AI answers can take longer"))
    ephemeral = P.get("ephemeral_fs") or serverless or P.get("model") == "container-serverless"
    sqlite = next((d for d in n["databases"] if d["kind"] == "sqlite"), None)
    if ephemeral and sqlite and not sqlite.get("fallback"):
        catches.append(("critical", "SQLite data is lost on every deploy or restart",
                        f"SQLite keeps everything in a file, and {P['name']} wipes local files on every deploy or restart.",
                        "Use a hosted Postgres database (see Data below) and set DATABASE_URL."))
    if ephemeral and sqlite and sqlite.get("fallback"):
        catches.append(("warn", "falls back to SQLite if DATABASE_URL isn't set",
                        f"The code uses SQLite when DATABASE_URL is missing, and {P['name']} wipes local files on every deploy or restart, so that data would vanish.",
                        "Set DATABASE_URL to the hosted database before the first deploy."))
    if ephemeral and (n["local_files"] or n["local_index"]):
        what = "Uploaded files" if n["local_files"] else "The saved vector index"
        catches.append(("critical", f"{what.lower()} are lost on every deploy or restart",
                        f"{what} {'are' if n['local_files'] else 'is'} saved to local disk ({(n['local_files'] or n['local_index'])[0]}), and {P['name']} wipes it on every deploy or restart.",
                        "Save them to object storage (see Data and files below)" + (" or attach a volume" if P.get("persistent_disk") in ("volumes", "paid instances only") else "") + "."))
    if n["heavy_deps"] and (P.get("free_ram_mb") or 9999) <= 512 and plan.get("usd", 0) == 0:
        catches.append(("warn", f"{', '.join(n['heavy_deps'])} usually need more than 512 MB of RAM (a larger, paid instance)"))
    if P.get("free_commercial_use") is False and not answers.get("commercial") and plan.get("usd", 0) == 0:
        catches.append(("polish", f"the free {P.get('free_plan', 'plan')} is for personal, non-commercial use"))
    if P.get("needs_dockerfile") is True and not any(Path(f).name.lower() == "dockerfile" for f in detect["existing_deploy_files"]):
        catches.append(("polish", "needs a Dockerfile (I can write one)"))
    if pid == "cloudrun":
        catches.append(("polish", "needs a Google Cloud billing account (card) even inside the free tier"))
    if pid == "github_actions":
        catches.append(("polish", "scheduled runs can start several minutes late"))
    # --- score: lower is better
    key = f"{kind}:{fw}" if f"{kind}:{fw}" in ORDER else kind
    order = ORDER.get(key, [])
    score = order.index(pid) * 10 if pid in order else 50
    score += sum({"critical": 40, "warn": 12, "polish": 2}[c[0]] for c in catches)
    score += min(30, (plan.get("usd", 0) or 0) * 1.5)
    if pid in svc.get("_already_on", set()):
        score -= 35
        res["already"] = True
    if pid in (answers.get("prefer") or []):
        score -= 25
    if pid in (answers.get("avoid") or []):
        score += 200
    res["score"] = score
    return res


def already_on(detect, svc, root_text):
    on = set()
    for f in detect["existing_deploy_files"]:
        name = Path(f).name.lower()
        base = str(Path(f).parent.as_posix())
        if name in CONFIG_HINT and (base == svc["root"] or (base == "." and svc["root"] == ".")):
            on.add(CONFIG_HINT[name])
    # a host URL in the code means "the API runs there": it only says where a backend is, not where the front end is
    if svc["kind"] in ("python-api", "python-web", "node-api", "python-ui", "worker"):
        for host, pid in DEPLOYED_HINT.items():
            if re.search(r"https?://[\w.-]*" + re.escape(host), root_text.get(svc["root"], "")):
                on.add(pid)
    return on


def database_choice(svc_list, chosen, answers, prices):
    dbs = []
    kinds = {d["kind"]: d for s in svc_list for d in s["needs"]["databases"]}
    backend_pid = next((chosen[s["root"]]["pid"] for s in svc_list if s["kind"] in ("python-api", "python-web", "node-api", "python-ui", "ssr")
                        and s["root"] in chosen), None)
    region = answers.get("users", "india")
    for k, d in kinds.items():
        if k == "supabase":
            dbs.append(("supabase", "Supabase", "your code already uses Supabase"))
        elif k == "firebase":
            dbs.append((None, "Firebase", "your code already uses Firebase: keep it"))
        elif k in ("postgres",) or (k == "sqlite" and not d.get("fallback")):
            if "supabase" in kinds:
                continue
            pid = "railway_db" if backend_pid == "railway" else "neon"
            why = ("one bill with the app" if pid == "railway_db" else "the free plan doesn't expire and wakes in under a second") + \
                  (" (move off SQLite: hosts wipe local files)" if k == "sqlite" else "")
            dbs.append((pid, PLATFORMS["databases"][pid]["name"] + " (Postgres)", why))
        elif k == "sqlite" and d.get("fallback"):
            if not any(x in kinds for x in ("postgres", "mysql")):
                dbs.append(("neon", "Neon (Postgres)", "set DATABASE_URL so the app doesn't fall back to SQLite"))
        elif k == "mysql":
            pid = "railway_db" if backend_pid == "railway" else "aiven_mysql"
            dbs.append((pid, PLATFORMS["databases"][pid]["name"] + " (MySQL)", "hosted MySQL; the app's code expects MySQL"))
        elif k == "mongodb":
            dbs.append(("mongodb_atlas", "MongoDB Atlas", "free M0 cluster, Mumbai region available"))
        elif k == "redis":
            dbs.append(("upstash_redis", "Upstash Redis", "free tier, pay per request after"))
    out, seen = [], set()
    for pid, name, why in dbs:
        if name in seen:
            continue
        seen.add(name)
        plans = ((prices["platforms"].get(pid) or {}).get("plans")) or [] if pid else []
        need_paid = answers["traffic"] == "growing" and answers["budget"] != "free"
        plan = None
        if plans:
            cands = sorted(plans, key=lambda p: p.get("usd", 0))
            plan = next((p for p in cands if not need_paid or p.get("usd", 0) > 0), cands[-1]) if need_paid else cands[0]
        info = PLATFORMS["databases"].get(pid, {}) if pid else {}
        out.append({"pid": pid, "name": name, "why": why, "plan": plan, "usd": plan.get("usd", 0) if plan else None,
                    "region": (info.get("regions_near") or {}).get(region), "pauses": info.get("pauses"), "source": info.get("source")})
    return out


def storage_choice(svc_list, chosen):
    for s in svc_list:
        n = s["needs"]
        if (n["local_files"] or n["local_index"]) and s["root"] in chosen:
            P = PLATFORMS["compute"][chosen[s["root"]]["pid"]]
            if any("supabase" == d["kind"] for d in n["databases"]):
                return {"name": "Supabase Storage", "why": "you already use Supabase"}
            if P.get("persistent_disk") == "volumes":
                return {"name": f"a {P['name']} volume", "why": "simplest: a disk that survives deploys (small extra cost)"}
            return {"name": "Cloudflare R2", "why": "free tier and no download fees; S3-compatible, so boto3 / the AWS SDK works"}
    return None

# ----------------------------------------------------------------------------- report


def env_table(svc, chosen_name):
    rows = []
    for name, v in svc["env"].items():
        where = "build settings (needed at build time)" if v["build_time"] else "environment variables"
        rows.append(f"| `{name}` | {'yes' if v['required'] else 'optional'} | {chosen_name} → {where} |")
    return rows


def guide(detect, services, chosen, dbs, storage, answers):
    steps, n = [], 1
    order = sorted([s for s in services if s["root"] in chosen], key=lambda s: 0 if s["kind"] in ("python-api", "python-web", "node-api", "worker") else 1)
    if dbs:
        names = ", ".join(d["name"] for d in dbs if d["pid"])
        if names:
            region = next((d["region"] for d in dbs if d["region"]), None)
            steps.append(f"{n}. **Create the database** on {names}" + (f" (region: {region})" if region else "") +
                         ". Copy its connection string; you'll paste it as `DATABASE_URL` below. "
                         "If your tables are created by migrations, run them once against the new database.")
            n += 1
    if storage:
        steps.append(f"{n}. **Set up file storage** on {storage['name']} for uploads and saved files, and change the code that writes to "
                     "local disk to upload there instead.")
        n += 1
    for s in order:
        c = chosen[s["root"]]
        P = PLATFORMS["compute"][c["pid"]]
        cmds = s["commands"]
        label = f"`{s['root']}`" if s["root"] != "." else "the app"
        lines = [f"{n}. **Deploy {label} on {P['name']}** ({c['plan']['name']}"
                 + (f", region {P['regions_near'].get(answers.get('users', 'india'))}" if P.get("regions_near", {}).get(answers.get("users", "india")) else "") + ")"]
        if c["pid"] == "github_actions":
            lines.append("   - It already runs from `.github/workflows/`; add each secret under the repo's Settings → Secrets and variables → Actions.")
        else:
            rootdir = f", root directory `{s['root']}`" if s["root"] != "." else ""
            lines.append(f"   - New project from your GitHub repo{rootdir}.")
            if s["kind"] in ("static", "ssr"):
                if cmds.get("build"):
                    lines.append(f"   - Build command `{cmds['build']}`" + (f", output folder `{cmds['output_dir']}`" if cmds.get("output_dir") else "") + ".")
            else:
                if cmds.get("install"):
                    lines.append(f"   - Build command `{cmds['install']}`" + (f" then `{cmds['build']}`" if cmds.get("build") and s["language"] != "Python" else "") + ".")
                if cmds.get("start"):
                    lines.append(f"   - Start command `{cmds['start']}`.")
            ver = s.get("versions") or {}
            if ver:
                lines.append("   - Runtime: " + ", ".join(f"{k.title()} {v}" for k, v in ver.items()) + ".")
            if s["needs"]["health_route"]:
                lines.append(f"   - Health check path `{s['needs']['health_route']}`.")
        if s["env"]:
            lines.append(f"   - Add these environment variables (values from your local `.env`; never commit them):")
            lines.append("")
            lines.append("     | Variable | Needed | Where |")
            lines.append("     | --- | --- | --- |")
            lines += ["     " + r for r in env_table(s, P["name"])]
            lines.append("")
        steps.append("\n".join(lines))
        n += 1
    fe = [s for s in order if s["kind"] in ("static", "ssr")]
    be = [s for s in order if s["kind"] in ("python-api", "python-web", "node-api")]
    if fe and be:
        steps.append(f"{n}. **Connect them**: set the front end's API URL variable to the backend's public URL, and add the front end's "
                     "URL to the backend's allowed CORS origins. Redeploy the front end so the new value is built in.")
        n += 1
    steps.append(f"{n}. **Domain and HTTPS**: " + (f"add `{answers['domain']}` in the host's domain settings and create the DNS records it shows; "
                                                     if answers.get("domain") else "add your domain in the host's settings and create the DNS records it shows; ")
                 + "HTTPS certificates are issued automatically.")
    n += 1
    steps.append(f"{n}. **Auto-deploy**: leave \"deploy on push\" on for your main branch, so every push to GitHub ships.")
    return steps


def build_report(detect, answers, prices, plan):
    services, chosen = detect["services"], plan["chosen"]
    out = ["### Recommendation", ""]
    if not chosen:
        found = [f"`{s['root']}`: {s['framework']} ({s['kind']})" for s in services]
        out += ["**Nothing here runs as a website, API or scheduled job, so there's nothing to deploy.**", "",
                ("Found: " + "; ".join(found) + "." if found else "No web framework, server, static site or scheduled job was found.")
                + " If one of these should be online, tell me which file starts it.", "", FOOTER]
        return "\n".join(out)
    total = plan["total_usd"]
    parts = [f"{('`' + r + '`') if r != '.' else 'App'} → **{c['name']}**" for r, c in chosen.items()]
    parts += [f"Database → **{d['name']}**" for d in plan["databases"] if d["pid"]]
    if plan["storage"]:
        parts.append(f"Files → **{plan['storage']['name']}**")
    out.append(" · ".join(parts))
    out.append("")
    out.append(f"**{fmt_money(total, prices)} a month** at {TRAFFIC_LABEL[answers['traffic']]} · budget: {answers['budget']}"
               + (f" · region: {plan['region']}" if plan.get("region") else ""))
    out += ["", "{{WHY}}", ""]
    crit = [b for b in plan["blockers"] if b["severity"] == "critical"]
    warn = [b for b in plan["blockers"] if b["severity"] == "warn"]
    pol = [b for b in plan["blockers"] if b["severity"] == "polish"]
    out += ["**A. What I found**", ""]
    for s in services:
        if s["kind"] in ("mobile", "desktop"):
            out.append(f"- `{s['root']}`: {s['framework']} ({s['kind']} app): not a web deploy, so it's left out.")
            continue
        n = s["needs"]
        bits = [x for x in [", ".join(d["kind"] + (" (fallback)" if d.get("fallback") else "") for d in n["databases"]),
                            "file uploads to disk" if n["local_files"] else "", "local vector index" if n["local_index"] else "",
                            "websockets" if n["websockets"] else "", "in-app scheduler" if n["scheduler"] else "",
                            "LLM calls" if n["llm_routes"] else "", ("heavy ML libraries: " + ", ".join(n["heavy_deps"])) if n["heavy_deps"] else ""] if x]
        out.append(f"- `{s['root']}`: **{s['framework']}** ({ {'static': 'static site', 'ssr': 'server-rendered site', 'python-api': 'API', 'python-web': 'web app', 'node-api': 'API', 'python-ui': 'Python UI', 'worker': 'worker', 'script': 'scripts'}.get(s['kind'], s['kind'])})"
                   + (f" · {'; '.join(bits)}" if bits else "") + (f" · {len(s['env'])} env vars" if s["env"] else ""))
    for j in detect.get("scheduled_jobs") or []:
        out.append(f"- Scheduled job in `{j['file']}` ({', '.join(j['cron'])}), runs on GitHub Actions.")
    out.append("")
    if crit or warn:
        out.append("Fix before deploying:" if crit else "Worth fixing first:")
        out.append("")
        for i, b in enumerate(crit + warn, 1):
            loc = f" — `{b['file']}:{b['line']}`" if b.get("line") else (f" — `{b['file']}`" if b.get("file") else "")
            out.append(f"{i}. {SEV[b['severity']]} **{b['title']}**{loc}  \n   {b['why']} **Fix:** {b['fix']}")
        out.append("")
    elif not pol:
        out += ["No deploy blockers found.", ""]
    if pol:
        out.append("Small things: " + "; ".join(b["title"] for b in pol) + ".")
        out.append("")
    out += ["**B. Options compared**", ""]
    for r, opts in plan["options"].items():
        s = next(x for x in services if x["root"] == r)
        out.append(f"*{('`' + r + '`') if r != '.' else 'The app'} ({s['framework']})*")
        out.append("")
        out += ["| Option | Plan | Cost / month | The catch |", "| --- | --- | --- | --- |"]
        for o in opts:
            mark = " ✓" if chosen.get(r, {}).get("pid") == o["pid"] else ""
            catch = "; ".join(c[1] for c in sorted(o["catches"], key=lambda c: ["critical", "warn", "polish"].index(c[0]))) or "—"
            if o.get("already"):
                catch = "already set up here · " + catch if catch != "—" else "already set up here"
            out.append(f"| **{o['name']}**{mark} | {o['plan']['name']} | {fmt_money(o['usd'], prices)} | {catch} |")
        rejected = plan["rejected"].get(r) or []
        if rejected:
            out.append("")
            out.append("Not a fit: " + "; ".join(f"{x['name']} ({x['reason']})" for x in rejected[:4]) + ".")
        out.append("")
    if plan["databases"] or plan["storage"]:
        out += ["| Data and files | Plan | Cost / month | Note |", "| --- | --- | --- | --- |"]
        for d in plan["databases"]:
            out.append(f"| **{d['name']}** | {d['plan']['name'] if d['plan'] else '—'} | {fmt_money(d['usd'], prices)} | {d['why']}"
                       + (f"; {d['pauses']}" if d.get("pauses") and d["pauses"] != "no" else "") + " |")
        if plan["storage"]:
            out.append(f"| **Files: {plan['storage']['name']}** | free tier | $0 | {plan['storage']['why']} |")
        out.append("")
    out += ["**C. Why this setup**", "", "{{WHY_DETAIL}}", ""]
    out += ["**D. Step by step**", ""] + plan["guide"] + [""]
    if plan["config_files"]:
        out.append("Files I can write for you (each shown as a diff first): " + ", ".join(f"`{c}`" for c in plan["config_files"]) + ".")
        out.append("")
    out += ["**E. Checklists**", "", "Before launch:", ""]
    before = ["Every environment variable above is set on the host (not just in your local `.env`)",
              "`.env` is in `.gitignore` and was never committed",
              "The production build works locally (`" + (next((s["commands"]["build"] for s in services if s["commands"].get("build")), None) or "your start command") + "`)"]
    if any(s["kind"] in ("python-api", "python-web", "node-api") for s in services) and any(s["kind"] in ("static", "ssr") for s in services):
        before.append("CORS on the backend allows the front end's production URL")
    if plan["databases"]:
        before.append("The database is created, `DATABASE_URL` is set, and tables/migrations are in place")
    out += [f"- [ ] {x}" for x in before]
    out += ["", "After launch:", ""]
    after = ["Open the live URL and run the main flow end to end (sign up, the core action, the result)",
             "Check the host's logs for errors in the first hour"]
    if any(s["needs"]["health_route"] for s in services):
        after.append("The health check is green on the host's dashboard")
    if any(PLATFORMS["compute"][c["pid"]].get("sleeps_free") and not c["plan"].get("always_on", True) for c in chosen.values()):
        after.append("Open the app after 20 quiet minutes to see the wake-up delay your visitors will get")
    after.append("For a full check of the live site (speed, SEO, broken links), run Website Auditor")
    out += [f"- [ ] {x}" for x in after]
    out += ["", f"<sub>Prices checked {prices['checked']} on the official pages"
            + (" · ⚠️ not checked today" if prices.get("_stale") else "")
            + (f" · ₹ at {usd_inr(prices)} per $" if usd_inr(prices) else "")
            + f" · traffic assumed ≈{TRAFFIC_REQ[answers['traffic']]:,} requests/month</sub>", "", FOOTER]
    return "\n".join(out)


def plan(detect, answers, prices, project_texts):
    services = [s for s in detect["services"] if s["kind"] not in ("mobile", "desktop")]
    options, rejected, chosen = {}, {}, {}
    for s in services:
        s["_already_on"] = already_on(detect, s, project_texts)
        key = f"{s['kind']}:{s['framework']}" if f"{s['kind']}:{s['framework']}" in ORDER else s["kind"]
        if s["kind"] == "script" and not detect.get("scheduled_jobs") and not s["needs"]["scheduler"]:
            continue  # a folder of scripts, nothing to host
        if s["kind"] == "script" and detect.get("scheduled_jobs"):
            s["_already_on"].add("github_actions")
        results = [fit(pid, s, detect, answers, prices) for pid in PLATFORMS["compute"] if pid in ORDER.get(key, PLATFORMS["compute"])]
        good = sorted([r for r in results if r["ok"]], key=lambda r: r["score"])[:4]
        rejected[s["root"]] = [r for r in results if not r["ok"]]
        if good:
            options[s["root"]] = good
            chosen[s["root"]] = good[0]
    dbs = database_choice(services, chosen, answers, prices)
    storage = storage_choice(services, chosen)
    total = sum(c.get("usd", 0) or 0 for c in chosen.values()) + sum(d["usd"] or 0 for d in dbs)
    region = None
    for c in chosen.values():
        r = PLATFORMS["compute"][c["pid"]].get("regions_near", {}).get(answers.get("users", "india"))
        if r and c["pid"] in ("render", "railway", "fly", "cloudrun", "vercel"):
            region = r
            break
    # blockers: from detect, plus host-specific ones for the chosen setup
    blockers = list(detect["blockers"])
    for r, c in chosen.items():
        for cat in c["catches"]:
            if cat[0] in ("critical", "warn") and len(cat) == 4:
                blockers.append({"rule": "HOST_" + c["pid"].upper(), "severity": cat[0], "service": r, "file": None, "line": None,
                                 "title": cat[1][:1].upper() + cat[1][1:] + f" on {c['name']}", "why": cat[2], "fix": cat[3]})
    order = {"critical": 0, "warn": 1, "polish": 2}
    blockers.sort(key=lambda b: order[b["severity"]])
    cfgs = []
    for r, c in chosen.items():
        s = next(x for x in services if x["root"] == r)
        pfx = "" if r == "." else r + "/"
        existing = {Path(f).name.lower() for f in detect["existing_deploy_files"] if (str(Path(f).parent.as_posix()) == r or (r == "." and "/" not in f))}
        if c["pid"] == "vercel" and s["kind"] == "static" and any(b["rule"] == "SPA_REFRESH_404" and b["service"] == r for b in blockers) and "vercel.json" not in existing:
            cfgs.append(pfx + "vercel.json")
        if c["pid"] == "netlify" and s["kind"] == "static" and "netlify.toml" not in existing:
            cfgs.append(pfx + "netlify.toml")
        if c["pid"] == "render" and "render.yaml" not in {Path(f).name.lower() for f in detect["existing_deploy_files"]}:
            cfgs.append("render.yaml")
        if c["pid"] in ("fly", "cloudrun") and "dockerfile" not in existing:
            cfgs.append(pfx + "Dockerfile")
        if c["pid"] == "fly" and "fly.toml" not in existing:
            cfgs.append(pfx + "fly.toml")
        if s["language"] == "Python" and "python" not in (s.get("versions") or {}):
            cfgs.append(pfx + ".python-version")
    cfgs = sorted(set(cfgs))
    result = {"chosen": {r: {k: v for k, v in c.items()} for r, c in chosen.items()}, "options": options, "rejected": rejected,
              "databases": dbs, "storage": storage, "total_usd": round(total, 2), "region": region, "blockers": blockers,
              "config_files": cfgs}
    result["guide"] = guide(detect, services, chosen, dbs, storage, answers)
    return result


def project_texts(detect_path, detect):
    """Text of each service's code, to spot URLs of hosts the app already runs on (read from the project, not secrets)."""
    root = Path(detect.get("_root", ""))
    out = {}
    if not root.is_dir():
        return out
    sys.path.insert(0, str(HERE))
    from lib.common import Project
    pr = Project(root)
    for s in detect["services"]:
        out[s["root"]] = "\n".join(f.text for f in pr.files if s["root"] == "." or f.rel.startswith(s["root"] + "/"))
    # front-end code pointing at a backend host counts for the backend too
    allt = "\n".join(f.text for f in pr.files)
    for s in detect["services"]:
        if s["kind"] in ("python-api", "python-web", "node-api"):
            out[s["root"]] = out.get(s["root"], "") + "\n" + allt
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("detect")
    ap.add_argument("--answers", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--project", help="project folder (to spot hosts it already runs on)")
    ap.add_argument("--out")
    ap.add_argument("--allow-stale", action="store_true", help="tests only: accept prices not checked today")
    a = ap.parse_args()
    detect = json.loads(Path(a.detect).read_text())
    if a.project:
        detect["_root"] = str(Path(a.project).resolve())
    answers = {"budget": "small", "traffic": "some", "users": "india", "commercial": False, "prefer": [], "avoid": [], "domain": None}
    answers.update(json.loads(Path(a.answers).read_text()))
    for k, allowed in (("budget", ("free", "small", "any")), ("traffic", ("demo", "some", "growing"))):
        if answers[k] not in allowed:
            sys.exit(f"answers.{k} must be one of {allowed}")
    prices = load_prices(a.prices, a.allow_stale)
    p = plan(detect, answers, prices, project_texts(a.detect, detect))
    out = Path(a.out or Path(a.detect).parent)
    (out / "plan.json").write_text(json.dumps(p, indent=1, ensure_ascii=False, default=list))
    report = build_report(detect, answers, prices, p)
    (out / "report.md").write_text(report)
    picks = ", ".join(f"{r}: {c['name']} ({c['plan']['name']})" for r, c in p["chosen"].items()) or "nothing to deploy"
    print(f"Recommended: {picks} · data: {', '.join(d['name'] for d in p['databases']) or 'none'} · "
          f"{fmt_money(p['total_usd'], prices)}/month · blockers 🔴 {sum(b['severity'] == 'critical' for b in p['blockers'])} "
          f"🟡 {sum(b['severity'] == 'warn' for b in p['blockers'])}")
    print(f"Wrote {out / 'report.md'} and plan.json" + (" (fill {{WHY}} and {{WHY_DETAIL}})" if p["chosen"] else " (nothing to deploy)"))


if __name__ == "__main__":
    main()
