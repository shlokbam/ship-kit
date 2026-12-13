# Filling review.json

`score.py <dir>` writes a skeleton. Fill it, then run `score.py <dir> --review <dir>/review.json`.

```json
{
  "site_type": "portfolio",
  "first_impression": {
    "desktop": "Big name and a clear role line; the stats card on the right shows dashes until it loads.",
    "mobile": "Name fills the screen; the role sentence and both buttons fit above the fold."
  },
  "story": {
    "items": [
      {"id": "first_screen", "name": "First screen", "score": 8, "evidence": "\"AI / Generative AI engineer. I ship agentic … systems to production\"", "fix": "Add who you build for."}
    ],
    "summary": ""
  },
  "findings": {
    "confirm": ["NO_SITEMAP"],
    "dismiss": [{"id": "TINY_TEXT", "reason": "10 px labels are decorative captions under large numbers"}],
    "change":  [{"id": "SOFT_404", "severity": "warn", "reason": "Every typo URL shows the home page, so broken links look like they work"}],
    "add": [
      {"severity": "warn", "area": "visual", "title": "Stats card shows '--' on first load", "where": "https://example.com/ (Coding profiles card)",
       "why": "Visitors see empty numbers for the first seconds, and forever if the API is down.", "fix": "Render cached numbers in the HTML and update them after load."}
    ]
  },
  "rewrites": [
    {"where": "Home hero", "before": "…", "after": "…", "why": "…"}
  ],
  "top3": ["…", "…", "…"],
  "summary": "Two sentences: the overall state and the one thing that would change it most."
}
```

## Rules

- **ids** come from section 5 of `review-brief.md` (e.g. `LH_OPPORTUNITY#2`). Unknown ids are ignored.
- **dismiss** only with a site-specific reason. Valid reasons: the check misread the page (a false alarm), or the thing is intentional and harmless. "Minor" is not a reason: use `change` to lower it to 🟢.
- **change** can set `severity`, `title`, `why`, `fix`, `where`, `evidence`, `area`; always give a `reason`.
- **add** needs `severity` (`critical` / `warn` / `polish`), `title`, `why`, `fix`; give `where` and `area` (security, seo, share, links, mobile, speed, accessibility, readability, reliability, visual, story). Findings with area `story` don't change the Technical score but appear in the fix list. Incomplete additions are dropped.
- 🔴 means a visitor or search engine hits it right away and it costs the site (broken page, unreadable on phones, invisible to Google, broken share preview). 🟡 means it noticeably weakens the site. 🟢 is polish.
- Things this machine couldn't load (listed in Notes) are not findings unless you saw the effect another way.
- Look at the screenshots before scoring. The report will show them; a finding that contradicts them loses the reader's trust.
