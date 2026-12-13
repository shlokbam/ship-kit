# Story rubric

Score each item 0–10. Quote the site as evidence (a few words is enough) and give one concrete fix. Judge what a stranger sees, not what the owner meant. The rubric used depends on `site_type` (see `scripts/score.py` → `RUBRICS`).

## Anchors (all items)

| Score | Means |
| --- | --- |
| 0–2 | Missing, or actively hurts (placeholder text, broken, contradicts itself). |
| 3–4 | Present but vague or buried: you have to scroll, click or guess. |
| 5–6 | Clear but generic: could be anyone's site; no specifics. |
| 7–8 | Clear and specific; small gaps (one weak line, one missing link). |
| 9–10 | Specific, believable, easy to act on; nothing to add. Rare. |

## Item notes

**First screen (all types).** In 5 seconds on a phone, without scrolling: who/what is this, what do they do, for whom, and what makes it different? A big name with no role caps at 4. A role with no specifics ("passionate developer") caps at 6. A line a stranger could repeat back ("builds data pipelines for finance teams; cut reporting from 3 days to 40 minutes") scores 8+.

**Proof (portfolio).** Projects with outcomes: users, numbers, before/after, live links, code. A tech-stack list alone is 3–4. Live demos that don't load count against it (check the screenshots and the crawl's broken links).

**Credibility (portfolio, other).** Where they work(ed), studied, awards, patents, testimonials, recognisable names, a real photo or face. Claims without anything to back them cap at 5.

**Next step (all).** One obvious action (hire / email / résumé / book / sign up) on the first screen *and* at the end of long pages. Only a contact page in the menu is 4–5. A form that's the only way in, with no email shown, loses a point.

**Freshness (portfolio, other).** "Currently", roles, dates, © year, "latest" posts. Anything older than the page claims, a status that has changed, or "coming soon" that never came: 3–5. Use today's date. If the owner's situation is known from the conversation (e.g. a new job), check the site says it.

**Consistency (all).** Same name, role, numbers and tone across pages, titles and the share preview; one visual system (fonts, buttons, spacing). Two different counts of the same thing, or a page that looks like another site: 4–6.

**Value (product).** Benefits in the customer's words, tied to outcomes; not a feature list.

**Social proof (product).** Logos, numbers, reviews, case studies; real and specific.

**Pricing clarity (product).** Price, or how pricing works, reachable in one click; no "contact us" wall for a self-serve product.

**Clarity (other).** Plain language; each page has one job; headings alone tell the story.

## Rewrites

- Keep the owner's voice (casual stays casual) and only facts the site already states.
- Hero: who + what + for whom + one proof point, under ~20 words.
- CTA: a verb and an outcome ("See the projects", "Email me about a role"), not "Click here".
- Meta description: 120–160 characters, the hero sentence plus the strongest proof.
- og:title: under ~60 characters; the name and role, or the product and promise.
