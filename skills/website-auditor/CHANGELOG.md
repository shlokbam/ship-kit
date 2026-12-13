# Changelog

## 1.0.0 — unreleased

First version.

- Polite crawler (robots.txt, Crawl-delay, page cap, honest User-Agent) with raw-HTML checks: titles, descriptions, headings, canonical, noindex, viewport, favicon, Open Graph and share-image size, sitemap and robots, broken links and images, heavy images, alt text, HTTPS, mixed content, security headers, soft 404s, JavaScript-only pages.
- Real-browser pass on desktop and phone: screenshots (first screen and full page, scroll-revealed content included), sideways scrolling with the culprit element, small text, WCAG contrast, WCAG 2.5.8 tap targets, console errors, failed files, stretched images, layout shift, main-content time, font count. Links added by JavaScript are followed.
- Lighthouse via PageSpeed Insights (optional key from the environment) with a local fallback.
- Claude review: story rubric for portfolios, products and other sites, visual bugs from screenshots, rewrites; Technical and Story scores, verdict, Markdown and HTML reports, link-preview card.
- Network blocks on the auditing machine are reported as unverified, not as the site's fault.
- Test suite: 87 checks on 3 local sample sites, mutation-tested; checked on 5 real sites (GOV.UK, FastAPI docs, WordPress.org, a portfolio, a single-page app).
