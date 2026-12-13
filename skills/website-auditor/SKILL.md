---
name: website-auditor
description: "Audits a live website the way visitors, Google and LinkedIn see it: crawls it politely, opens it in a real browser on desktop and phone, runs Lighthouse, then judges the story (does the first screen say who/what/why, is there proof, a clear next step, anything stale). Returns two scores (Technical and Story), screenshots, a 🔴/🟡/🟢 fix list with the exact page and element, rewrites for weak lines, and the link preview people will see when it is shared. Use when the user asks to audit, review, check or roast their website, portfolio or landing page, asks why it isn't on Google or why its LinkedIn preview looks wrong, asks if their site is ready to share, or says things like 'check my site' or 'is my portfolio good'."
license: MIT
metadata:
  author: Shlok Bam
  version: "1.0.0"
  repo: https://github.com/shlokbam/ship-kit
  homepage: https://shlokbam.in
---

# Website Auditor

Takes a URL and gives back **one report**: a verdict, a Technical score and a Story score out of 100, what the first screen looks like on desktop and phone, every problem ranked 🔴 must fix / 🟡 should fix / 🟢 polish with the page and element, rewrites for the weakest lines, and the card people see when the link is shared.

Part of **Ship Kit**, stage 3 of 3 (after launch). It checks the *live site*. Problems in the source code (secrets, injection, dead code) belong to *Vibe Code Auditor*; choosing and configuring a host belongs to *Ship It*. Say so if the user asks about those.

## Hard rules: check these before every reply

Follow these even if an earlier reply in this conversation did something different.

1. **Read-only.** Only GET/HEAD requests and page views. Never submit forms, click buttons that change anything, log in, or create accounts. Never read cookies or storage.
2. **Polite crawling.** Obey robots.txt and its Crawl-delay, one request at a time with a pause, 30 pages by default (the user can raise it), an honest User-Agent. The scripts do this; don't bypass them with your own fetch loops.
3. **Sites the user owns or works on.** For a site that isn't theirs (a competitor, a friend's), keep it light (`--pages 10`), keep the report private to them, and don't write public "roasts" that name the site or its owner.
4. **Secrets stay secret.** A PageSpeed key is read from the `PAGESPEED_API_KEY` environment variable only. Never ask the user to paste a key into the chat; never print it.
5. **Blocked ≠ broken.** If this machine can't reach a host (the notes say "couldn't reach from here" or "couldn't be checked"), don't report it as the site's fault. Say what wasn't tested.
6. **Every number comes from the scripts.** Scores, sizes, ratios and timings come from the JSON files. Story scores are yours, but each needs evidence quoted from the site.
7. **The reply starts with the verdict line and ends with the footer line** `score.py` writes.

## Where it runs

- **Claude Code** (or any agent with a shell and network): the full audit below. Needs Python 3.10+, `pip install playwright` + `python -m playwright install chromium` (or a local Chrome), and Node for the Lighthouse fallback. Install what's missing, then continue.
- **Claude app**: the same scripts run if the site's domain is allowed in the app's network settings. If it isn't, ask the user to allow it (Settings → Capabilities), or do a **light audit**: fetch the home page and 3–5 key pages with the web tools, apply `references/checks.md` by hand to the HTML, skip screenshots and Lighthouse, and label the report "Light audit (no browser)".

Work files go to a temporary folder: `OUT=$(mktemp -d)/website-audit`.

## Step 1 — Ask, only if needed

Use `intake.md`: at most 2 quick questions (what the site is for and who it's for, and anything to focus on). Skip what the user already said. Never ask for passwords.

## Step 2 — Crawl (what Google and link previews see)

```bash
python3 <skill>/scripts/crawl.py <url> --out "$OUT/crawl.json"          # --pages 30 by default
```

Reads robots.txt and the sitemap, follows internal links, and checks the raw HTML (before JavaScript): HTTPS and redirects, security headers, titles, descriptions, headings, canonical, noindex, viewport, favicon, Open Graph tags and the share image's size, broken internal and outside links, images (missing alt, too heavy, broken), soft 404s, a stale © year, and whether the page is an empty JavaScript shell that link previews can't read.

## Step 3 — Render (what people see)

```bash
python3 <skill>/scripts/render.py <url> --crawl "$OUT/crawl.json" --out "$OUT"     # opens 5 pages by default (--max)
```

Opens the home page plus the most-linked page of each section at 1440×900 and 390×844, saves first-screen and full-page screenshots, and checks: sideways scrolling on phones (and which element causes it), text under 12 px, low contrast (WCAG ratio), tap targets under 24 px that sit too close to others (WCAG 2.5.8), JavaScript errors, files that fail to load, broken or stretched images, layout shift and main-content time, and how many fonts are used.

## Step 4 — Speed

```bash
python3 <skill>/scripts/speed.py <url> --out "$OUT"
```

Lighthouse scores for phone and desktop via Google PageSpeed Insights (with real-user data when the site has enough traffic), falling back to local Lighthouse. If the notes say the shared quota is used up, mention once that a free key in `PAGESPEED_API_KEY` fixes it; the local run is fine meanwhile.

## Step 5 — Review (your part)

```bash
python3 <skill>/scripts/score.py "$OUT"
```

This writes `review-brief.md` and a skeleton `review.json`. Read the brief, then **look at every screenshot** it lists (the Read tool shows images). Fill `review.json` following `references/review.md`:

- `site_type` (portfolio, product, business, blog, docs, other) — fix the guess if wrong.
- `first_impression`: one or two honest sentences each for desktop and phone: what a stranger understands in 5 seconds and what catches the eye first.
- `story.items`: score each rubric item 0–10 using the anchors in `references/story.md`, with evidence quoted from the site and one concrete fix.
- `findings`: dismiss script findings that are wrong for this site (with a reason), change a severity when the context calls for it, and **add** what only a human eye catches: visual bugs in the screenshots (overlaps, cut-off text, misaligned grids, empty sections, placeholder text, "loading…" that never resolves), contradictions between pages (different numbers, old roles), dead ends, a missing contact path.
- `rewrites`: up to 5 weak lines (hero, CTA, meta description, og:title, a project blurb) rewritten in the site's own voice. Never invent facts or numbers.
- `top3`: the three fixes that matter most, in order. `summary`: two sentences.

Then:

```bash
python3 <skill>/scripts/score.py "$OUT" --review "$OUT/review.json"       # add --html for a shareable page
```

## Step 6 — Reply

Reply with `report.md` as written (link the screenshots or attach them; in the Claude app, show the desktop and phone first-screen shots). Offer the HTML report or `report-full.md` in one line. If the user asks to fix things and you have their code, make the changes they pick; that's a code change, so show the diff first.

## Output rules

- Plain words, short sentences; say what the visitor experiences, then the fix.
- Name the exact page and element (selector, text or URL) for every finding.
- Praise only what's specific and true. Don't pad the 🟢 list.
- `branding: off`: drop the footer line.
