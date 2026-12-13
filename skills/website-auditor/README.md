# Website Auditor

**Is your site ready to share?** Give it a URL. It looks at the site three ways: what Google and LinkedIn see in the raw HTML, what people see in a real browser on desktop and phone, and what Lighthouse measures. Then it judges the story the way a stranger would. You get one report: a verdict, a **Technical** score and a **Story** score out of 100, screenshots, every problem ranked 🔴 must fix, 🟡 should fix or 🟢 polish with the exact page and element, rewrites for weak lines, and the card people see when the link is shared.

![version](https://img.shields.io/badge/version-1.0.0-FF5A1F?style=flat-square&labelColor=0B0B0A) ![stage](https://img.shields.io/badge/Ship_Kit-stage_3_·_after_launch-F2EFE7?style=flat-square&labelColor=0B0B0A) ![tests](https://img.shields.io/badge/tests-87%2F87_passing-5CCB8A?style=flat-square&labelColor=0B0B0A) ![runs in](https://img.shields.io/badge/runs_in-Claude_Code_·_Claude_app-F2EFE7?style=flat-square&labelColor=0B0B0A)

## What it checks

| Looking at | It catches |
| --- | --- |
| **Raw HTML** (what Google and link previews see) | Missing or duplicate titles and descriptions, noindex by mistake, robots.txt blocking everything, no sitemap, no viewport, a JavaScript-only empty page, broken internal and outside links, broken or heavy images, missing alt text, an incomplete or tiny share image, HTTP not redirecting, mixed content, security headers, soft 404s, a stale © year |
| **A real browser** (1440×900 and 390×844) | Sideways scrolling on phones and the element causing it, text under 12 px, low contrast (WCAG ratio), tap targets too small and too close (WCAG 2.5.8), JavaScript errors, files that fail to load, stretched images, layout shift, slow main content, too many fonts |
| **Lighthouse** | Performance, accessibility, best practices and SEO for phone and desktop, with the biggest savings; real-user Chrome data when the site has enough traffic |
| **Claude's review** | The first screen (who/what/for whom in 5 seconds), proof, credibility, the next step, freshness and consistency, scored against a rubric for portfolios, products or other sites, plus visual bugs only a human eye catches in the screenshots |

## Example

A planted-problems sample site ([full report](./evals/runs/sample-broken.md)):

> **🔴 Fix before sharing** · Technical **69/100** · Story **18/100**
>
> 🔴 **No mobile viewport tag** · Phones show the desktop page zoomed out, tiny and hard to use.
>
> 🟡 **The page scrolls sideways on phones (700 px wide on a 390 px screen)** — /wide.html `div`

## Safe by default

- **Read-only.** Page views and GET/HEAD requests only. It never submits forms, clicks buttons, logs in or reads cookies.
- **Polite.** Obeys robots.txt and its Crawl-delay, one request at a time, 30 pages by default, an honest User-Agent.
- **Honest about blind spots.** Links and files it can't reach from its machine are listed as unverified, not as broken.
- **Keys stay out of the chat.** An optional PageSpeed key is read from `PAGESPEED_API_KEY`, never printed.

## Install

**Claude Code:**

```bash
cp -r skills/website-auditor ~/.claude/skills/
pip install playwright && python -m playwright install chromium     # or use your Chrome
```

Then: *"audit my site https://…"* or *"is my portfolio ready to share?"*. Node is used for a local Lighthouse run when PageSpeed's free quota is used up.

**Claude app:** upload `dist/website-auditor.zip` in the app's skills settings. Allow your site's domain in the app's network settings for the full audit; without it, you get a light audit from the page HTML.

**Other agents:** any agent with a shell that supports the open [Agent Skills](https://agentskills.io) standard. Python 3.10+.

## Tested

- **3 sample sites** served locally: a clean site (no false alarms), a site with planted problems (every check fires where it should), and a JavaScript-only single-page app.
- **Safety**: robots.txt rules and the page cap are obeyed, the key never appears in output, and the code has no form submits, clicks or cookie reads. Mutation-tested: each rule broken on purpose is caught.
- **5 real sites**, each report checked by hand against the screenshots: GOV.UK (server-rendered, cookie banner), the FastAPI docs, WordPress.org, a React portfolio and a React single-page app. Every false alarm they surfaced became a general rule with its own test.

Run it: `python3 evals/run_checks.py` (add `--speed` for Lighthouse).

## Limits

- Public pages only; pages behind a login aren't audited.
- Opens 5 pages in the browser by default (`--max` for more); the crawl covers 30.
- Lighthouse lab scores vary from run to run by a few points.
- Story scores are Claude's judgement, always with quoted evidence; treat them as a second opinion.

## Inside the folder

```
website-auditor/
├── SKILL.md                    when to use it + the method
├── intake.md                   the questions it may ask
├── scripts/
│   ├── crawl.py                polite crawler + raw-HTML checks
│   ├── render.py               real-browser checks + screenshots
│   ├── speed.py                PageSpeed / local Lighthouse
│   └── score.py                review brief, scores, report (md + html)
├── references/
│   ├── checks.md               every rule, threshold and how scores work
│   ├── story.md                story rubric and rewrite rules
│   └── review.md               how Claude fills review.json
└── evals/                      sample sites, tests, example report
```

---

Part of **[Ship Kit](../../README.md)** · MIT · by [Shlok Bam](https://shlokbam.in)
