# Checks

Every rule the scripts can report. Severity can depend on the page (home page vs others) or on how widespread the problem is.

| Rule | Severity | Area | What it reports | Script |
|---|---|---|---|---|
| `NO_HTTPS` | 🔴 | security | The site doesn't use HTTPS | crawl (raw HTML) |
| `HTTP_NOT_REDIRECTED` | 🟡 | security | http:// doesn't redirect to https:// | crawl (raw HTML) |
| `MIXED_CONTENT` | 🟡 | security | … resource(s) load over http:// | crawl (raw HTML) |
| `NO_HSTS` | 🟢 | security | No HSTS header | crawl (raw HTML) |
| `SECURITY_HEADERS` | 🟢 | security | Missing security headers: … | crawl (raw HTML) |
| `ROBOTS_BLOCKS_ALL` | 🔴 | seo | robots.txt blocks all search engines | crawl (raw HTML) |
| `NOINDEX` | 🔴 / 🟡 | seo | Page is marked noindex | crawl (raw HTML) |
| `NO_ROBOTS` | 🟢 | seo | No robots.txt | crawl (raw HTML) |
| `NO_SITEMAP` | 🟡 / 🟢 | seo | No sitemap.xml | crawl (raw HTML) |
| `SOFT_404` | 🟢 | seo | Missing pages return 200 instead of 404 | crawl (raw HTML) |
| `CSR_EMPTY_SHELL` | 🟡 | seo | The HTML is an almost empty shell (the page is built by JavaScript) | crawl (raw HTML) |
| `NO_TITLE` | 🔴 / 🟡 | seo | Missing <title> | crawl (raw HTML) |
| `LONG_TITLE` | 🟢 | seo | Title is … characters | crawl (raw HTML) |
| `NO_DESCRIPTION` | 🟡 / 🟢 | seo | Missing meta description | crawl (raw HTML) |
| `DESCRIPTION_LENGTH` | 🟢 | seo | Meta description is … characters | crawl (raw HTML) |
| `NO_H1` | 🟡 / 🟢 | seo | No <h1> heading | crawl (raw HTML) |
| `MANY_H1` | 🟢 | seo | … <h1> headings | crawl (raw HTML) |
| `NO_LANG` | 🟢 | accessibility | No lang attribute on <html> | crawl (raw HTML) |
| `NO_VIEWPORT` | 🔴 | mobile | No mobile viewport tag | crawl (raw HTML) |
| `DUPLICATE_TITLE` | 🟢 | seo | … pages share the title \ | crawl (raw HTML) |
| `NO_FAVICON` | 🟡 | brand | No favicon | crawl (raw HTML) |
| `OG_TEXT_MISSING` | 🟢 | share | No … tag | crawl (raw HTML) |
| `OG_MISSING` | 🟡 | share | Link preview is incomplete: no … | crawl (raw HTML) |
| `OG_IMAGE_RELATIVE` | 🟡 | share | og:image is a relative path | crawl (raw HTML) |
| `OG_IMAGE_BROKEN` | 🔴 | share | The share image doesn't load | crawl (raw HTML) |
| `OG_IMAGE_SMALL` | 🟢 | share | Share image is …×… | crawl (raw HTML) |
| `OG_IMAGE_HEAVY` | 🟢 | share | Share image is over 5 MB | crawl (raw HTML) |
| `BROKEN_INTERNAL` | 🔴 / 🟡 | links | Broken link to … (…) | crawl (raw HTML) |
| `BROKEN_EXTERNAL` | 🟡 | links | Broken outside link (…) | crawl (raw HTML) |
| `IMG_NO_ALT` | 🟡 | accessibility | … image(s) without alt text | crawl (raw HTML) |
| `HEAVY_IMAGES` | 🟡 / 🟢 | speed | … image(s) over 400 KB (largest … KB) | crawl (raw HTML) |
| `IMG_NO_DIMENSIONS` | 🟢 | speed | … images without width/height | crawl (raw HTML) |
| `SLOW_SERVER` | 🟡 | speed | The home page took … s to arrive | crawl (raw HTML) |
| `STALE_COPYRIGHT` | 🟢 | story | Footer says © … | crawl (raw HTML) |
| `REDIRECT_CHAIN` | 🟢 | speed | … redirects before the home page | crawl (raw HTML) |
| `PAGE_FAILED` | 🔴 | reliability | Page didn't load on … | render (browser) |
| `MOBILE_OVERFLOW` | 🟡 | mobile | The page scrolls sideways on phones (… px wide on a … px screen) | render (browser) |
| `TINY_TEXT` | 🟡 / 🟢 | readability | … text blocks under 12 px on phones | render (browser) |
| `LOW_CONTRAST` | 🟡 / 🟢 | readability | … text block(s) with low contrast | render (browser) |
| `SMALL_TAP_TARGETS` | 🟡 / 🟢 | mobile | … buttons/links smaller than 24×24 px on phones | render (browser) |
| `JS_ERRORS` | 🟡 | reliability | … JavaScript error(s) in the console | render (browser) |
| `FAILED_RESOURCES` | 🟡 | reliability | … of the site's own file(s) fail to load | render (browser) |
| `FAILED_THIRD_PARTY` | 🟢 | reliability | … file(s) from other services fail to load | render (browser) |
| `BROKEN_IMAGES` | 🔴 | visual | … image(s) don't load | render (browser) |
| `STRETCHED_IMAGES` | 🟢 | visual | … image(s) look stretched or squashed | render (browser) |
| `OVERSIZED_IMAGES` | 🟢 | speed | … image(s) far bigger than shown | render (browser) |
| `LAYOUT_SHIFT` | 🟡 | speed | Content jumps while loading on phones (CLS …) | render (browser) |
| `SLOW_MAIN_CONTENT` | 🟡 | speed | Main content appears after … s on a phone | render (browser) |
| `MANY_FONTS` | 🟢 | visual | … different fonts in use | render (browser) |
| `JS_ONLY_LINKS` | 🟡 | seo | … internal link(s) only exist after JavaScript runs | render (browser) |
| `LH_PERFORMANCE` | 🟡 | speed | Lighthouse performance …/100 on … | speed (Lighthouse) |
| `LH_OPPORTUNITY` | 🟢 | speed | … (saves ~… ms…) | speed (Lighthouse) |
| `LH_ACCESSIBILITY` | 🟡 / 🟢 | accessibility | Lighthouse accessibility …/100 | speed (Lighthouse) |
| `FIELD_SLOW` | 🟡 | speed | Real Chrome users find the site slow (…) | speed (Lighthouse) |

## Not reported as the site's fault

- Links or files this machine can't reach (proxy, firewall, rate limits, LinkedIn's 999): listed in Notes as unverifiable.
- Analytics and tag scripts (Google Analytics/Tag Manager, Clarity, Hotjar, Vercel Insights…) failing to load.
- HTTPS and HSTS on local addresses (localhost, *.test, 192.168.x).
- Images on other sites that refuse the checker (401/403/429), and images or styles from hosts this machine can't reach.
- Sideways scrolling caused only by images that couldn't load here; layout checks (scrolling, text size, tap targets, contrast) on pages whose main styles couldn't load here.
- Text that is visually hidden for screen readers.
- Small links inside a sentence, and small targets with enough space around them (WCAG 2.5.8 exceptions).

## Thresholds

- Title > 65 characters; description outside 50–170; share image under 1200×600 or over 5 MB.
- Image > 400 KB (🟡 when > 1 MB); 3+ images without width/height.
- Empty shell: an app mount div (`#root`, `#app`, `#__next`…) with < 250 characters of text, or < 80 characters with scripts.
- Home page response > 2.5 s; more than 2 redirects.
- Text < 12 px (🟡 when > 15% of text blocks); contrast below 4.5:1 (3:1 for large text; 🟡 at 5+ blocks); tap targets < 24×24 px too close to another (🟡 at 8+).
- CLS > 0.1 🟢, > 0.25 🟡; LCP on a phone > 4 s 🟡; Lighthouse performance < 80 🟢, < 50 🟡; accessibility < 90 🟢, < 75 🟡.

## Scoring

Technical: each area starts at 100; −30 per 🔴, −10 per 🟡, −3 per 🟢 (🟢 capped at −10); repeats of a rule count a quarter; an area with a 🔴 is capped at 49; weighted average (Security 3, SEO 3, Speed 3, Link preview 2, Links 2, Mobile 2, Accessibility 2, Readability 1, Reliability 1, Visual 1); any 🔴 caps the total at 69.
Broken internal links are 🔴 when the home page links to them or there are 3+, otherwise 🟡. A missing og:title/og:description is 🟢 when the page has a title and description to fall back on.

Story: the average of the rubric items (0–10 each) × 10.
Verdict: any 🔴 → Fix before sharing; Technical < 80, Story < 60 or 5+ 🟡 → Good base, a few fixes; otherwise Ready to share.
