# Website audit — the sample site /

**🔴 Fix before sharing** · Technical **69/100** · Story **18/100**

3 problem(s) visitors or search engines will hit right away.

A planted-problems sample: most checks fire. Use it to see what each finding looks like.

**Do these first:**

1. Add the viewport tag so phones show the page properly.
2. Fix the broken link and the missing image.
3. Rewrite the first screen to say who you are and how to reach you.

## A. Scores

| Area | Score | 🔴 | 🟡 | 🟢 |
|---|---|---|---|---|
| Security | 87 |  | 1 | 1 |
| Search (SEO) | 51 |  | 4 | 3 |
| Link preview | 90 |  | 1 |  |
| Links | 49 | 1 |  |  |
| Mobile | 49 | 1 | 1 | 1 |
| Speed | 87 |  | 1 | 1 |
| Accessibility | 87 |  | 1 | 1 |
| Readability | 87 |  | 1 | 1 |
| Reliability | 77 |  | 2 | 1 |
| Visual polish | 49 | 1 | 1 | 2 |

| Story | Score | Why |
|---|---|---|
| First screen | 1/10 | "Welcome to my site" |
| Proof | 2/10 | "Projects" heading followed by "Stuff" |
| Credibility | 2/10 | No name anywhere on the home page |
| Next step | 1/10 | No contact link or email |
| Freshness | 2/10 | "© 2021", "Last updated sometime" |
| Consistency | 3/10 | Two pages titled "Home"; five fonts |

## B. First impression

**Desktop:** A grey bar says 'Welcome to my site', then faint text and a huge noisy image. Nothing says who this is or what they do.

**Phone:** Shown zoomed out like a desktop page; text is unreadable without pinching.


## C. What to fix

### 🔴 Must fix (3)

- **Broken link to /old-page.html (404)** — / `the sample site /old-page.html`
  - Why: Visitors who click it hit an error page.
  - Fix: Fix or remove the link.
- **No mobile viewport tag** — /
  - Why: Phones show the desktop page zoomed out, tiny and hard to use.
  - Fix: Add <meta name="viewport" content="width=device-width, initial-scale=1">.
- **1 image(s) don't load** — / `the sample site /img/missing.png`
  - Why: Visitors see an empty box or a broken-image icon.
  - Fix: Fix the image paths (check capitals and the folder), or remove the images.

### 🟡 Should fix (14)

- **3 image(s) without alt text** — / `the sample site /img/hero.png`
  - Why: Screen readers say nothing useful, and search engines can't tell what the images show.
  - Fix: Add alt text describing each image (alt="" for purely decorative ones).
- **No favicon** — whole site
  - Why: Browser tabs and bookmarks show a blank icon, which looks unfinished.
  - Fix: Add a favicon (and an apple-touch-icon) and link it in <head>.
- **The page scrolls sideways on phones (700 px wide on a 390 px screen)** — /wide.html `div`
  - Why: The layout wobbles left and right while scrolling, which feels broken.
  - Fix: Find the element wider than the screen and give it max-width: 100% (or overflow-wrap: anywhere for long words/URLs).
- **4 text blocks under 12 px on phones** — / `Last updated sometime`
  - Why: Small text is hard to read without zooming.
  - Fix: Use at least 14–16 px for body text and 12 px for labels.
- **1 JavaScript error(s) in the console** — / `undefinedFunctionCall is not defined`
  - Why: Something on the page is failing, and parts may not work.
  - Fix: Open DevTools → Console on this page and fix the errors shown.
- **1 of the site's own file(s) fail to load** — / `404 the sample site /img/missing.png`
  - Why: Missing scripts, styles, images or API calls break parts of the page.
  - Fix: Fix or remove those references.
- **1 resource(s) load over http://** — / `http://cdn.example.com/lib.js`
  - Why: Browsers block or warn about insecure files on a secure page.
  - Fix: Change them to https://.
- **Page is marked noindex** — /about.html
  - Why: Search engines are told not to list it.
  - Fix: Remove the noindex robots meta tag if the page should be found.
- **Missing meta description (on 3 pages)** — /, /about.html, /blog.html
  - Why: Google writes its own snippet from random page text, and link previews have no summary.
  - Fix: Add <meta name="description"> with one or two sentences (120–160 characters).
- **No <h1> heading (on 2 pages)** — /, /about.html
  - Why: Search engines and screen readers use it to know what the page is about.
  - Fix: Give the page one <h1> with its main topic.
- **Missing <title>** — /about.html
  - Why: Search results and browser tabs show the bare URL.
  - Fix: Add a title: who/what + a short promise, under 60 characters.
- **Link preview is incomplete: no og:title, og:description, og:image** — whole site
  - Why: When you share the link on LinkedIn, WhatsApp or Slack, it shows no image, so fewer people click.
  - Fix: Add og:title, og:description and a 1200×627 og:image (absolute https URL) to the home page's <head>.
- **1 image(s) over 400 KB (largest 3693 KB)** — / `the sample site /img/hero.png`
  - Why: Large images are the most common reason pages load slowly on phones.
  - Fix: Resize to the size shown and convert to WebP/AVIF (e.g. squoosh.app); lazy-load images below the first screen.
- **The home page never says who you are** — / (first screen)
  - Why: Visitors leave before finding out.
  - Fix: Put your name and role in an <h1> at the top.

### 🟢 Polish (12)

- **No lang attribute on <html>** — /. Add <html lang="en">.
- **4 buttons/links smaller than 24×24 px on phones** — / `gh (16×16)`. Give icons and small links padding so the tap area is at least 24×24 (ideally 44×44).
- **1 text block(s) with low contrast** — / `"Welcome to my personal website where I post about " — rgb(187, 187, 187) on rgb(255, 255, 255), ratio 1.92`. Darken the text or lighten the background to reach a 4.5:1 ratio (3:1 for large headings).
- **1 file(s) from other services fail to load** — / `net::ERR_NAME_NOT_RESOLVED http://cdn.example.com/lib.js`. Open DevTools → Network on this page to confirm; remove or replace the reference if it fails for you too.
- **Missing security headers: X-Content-Type-Options, Referrer-Policy, X-Frame-Options (or CSP frame-ancestors)** — whole site. Add them in your host's headers config (vercel.json headers, netlify _headers…).
- **No sitemap.xml** — whole site. Generate /sitemap.xml (most frameworks have a plugin) and list it in robots.txt.
- **2 pages share the title "Home"** — /. Give each page its own title.
- **2 <h1> headings** — /blog.html. Keep one <h1>; make the others <h2>.
- **3 images without width/height** — whole site. Set width and height (or a CSS aspect-ratio) on images.
- **Footer says © 2021** — whole site. Show the current year (or generate it).
- **1 image(s) look stretched or squashed** — / `the sample site /img/logo.png`. Keep the image's proportions (object-fit: cover, or set only width or height).
- **5 different fonts in use** — / `Arial, Comic Sans MS, Courier, Impact, Verdana`. Stick to one or two families.

### ✍️ Suggested rewrites

**Home first line**
- Now: Welcome to my site
- Try: Hi, I'm Asha. I build data pipelines that cut reporting time from days to minutes.
- Why: Who, what, and one result in one line (example wording: use your own facts).

## D. Link preview (LinkedIn, WhatsApp, Slack)

> **Home**  
>   
> localhost:8702

Image: none
After changing it, re-scrape with LinkedIn's Post Inspector (linkedin.com/post-inspector) so old previews refresh.

## E. Notes

- robots.txt asks crawlers to skip 1 page(s); skipped.
- This is a local address, so HTTPS and HSTS checks were skipped. Run the audit again on the live URL.

<sub>— Website Auditor v1.0.0 · Ship Kit · shlokbam.in</sub>
