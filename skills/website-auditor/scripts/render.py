#!/usr/bin/env python3
"""Website Auditor: open pages in a real browser (desktop + phone) and check what people see.

Takes first-screen and full-page screenshots, reads the rendered text (for the story review), and checks:
console errors, failed requests, sideways scrolling on phones, tiny text, small tap targets, low contrast,
images missing or distorted, layout shift, load timing. Read-only: no clicks on buttons, no forms.

Usage:
    python3 render.py https://example.com [--pages url2 url3 ...] [--crawl crawl.json] [--max 5] [--out <dir>]
Needs: pip install playwright && python -m playwright install chromium   (or a local Chrome via --chrome)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.parse

VERSION = "1.0.0"
UA_SUFFIX = f" WebsiteAuditor/{VERSION} (+https://shlokbam.in)"
VIEWS = {"desktop": {"width": 1440, "height": 900, "mobile": False, "scale": 1},
         "mobile": {"width": 390, "height": 844, "mobile": True, "scale": 2}}

# Runs in the page after load. Returns numbers + a few examples; never reads cookies/storage/forms.
PROBE = r"""
() => {
  const vw = document.documentElement.clientWidth, vh = window.innerHeight;
  const visible = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && parseFloat(s.opacity) > 0.05; };
  const label = el => (el.innerText || el.getAttribute('aria-label') || el.getAttribute('alt') || el.tagName).trim().replace(/\s+/g,' ').slice(0,60);
  const sel = el => { let s = el.tagName.toLowerCase(); if (el.id) s += '#' + el.id; else if (el.classList.length) s += '.' + [...el.classList].slice(0,2).join('.'); return s; };
  // sideways overflow
  const sw = document.documentElement.scrollWidth;
  const wide = [];
  if (sw > vw + 2) for (const el of document.body.querySelectorAll('*')) {
    const r = el.getBoundingClientRect(); if (r.right > vw + 2 && r.width > 0 && visible(el) && getComputedStyle(el).position !== 'fixed') {
      if (!wide.some(w => w.el.contains(el))) wide.push({el, right: Math.round(r.right)}); if (wide.length > 30) break; } }
  // colours
  const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    return {r:p[0], g:p[1], b:p[2], a: p.length > 3 ? p[3] : 1}; };
  const lum = c => { const f = v => { v/=255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }; return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const bgOf = el => { let e = el; while (e) { const s = getComputedStyle(e); if (s.backgroundImage && s.backgroundImage !== 'none') return null;
      const c = parse(s.backgroundColor); if (c && c.a > 0.9) return c; e = e.parentElement; } return {r:255,g:255,b:255,a:1}; };
  const lowContrast = [], tiny = []; let textEls = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const t = walker.currentNode; if (!t.textContent.trim() || t.textContent.trim().length < 2) continue;
    const el = t.parentElement; if (!el || seen.has(el) || !visible(el)) continue;
    const rg = document.createRange(); rg.selectNodeContents(t); const tr = rg.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (tr.width < 2 || tr.height < 2 || tr.right < 0 || tr.left > document.documentElement.scrollWidth || (cs.clip && cs.clip.startsWith('rect(0')) || cs.clipPath === 'inset(50%)') continue;  // visually hidden
    seen.add(el); textEls++;
    const s = getComputedStyle(el); const fs = parseFloat(s.fontSize);
    if (fs < 12 && t.textContent.trim().length > 3 && !['SUP','SUB'].includes(el.tagName)) tiny.push({sel: sel(el), text: t.textContent.trim().slice(0,50), px: fs});
    const fg = parse(s.color), bg = bgOf(el);
    if (fg && bg && fg.a > 0.5) { const L1 = lum(fg), L2 = lum(bg); const ratio = (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05);
      const large = fs >= 24 || (fs >= 18.66 && parseInt(s.fontWeight) >= 700);
      if (ratio < (large ? 3 : 4.5)) lowContrast.push({sel: sel(el), text: t.textContent.trim().slice(0,50), ratio: Math.round(ratio*100)/100, px: fs,
         fg: s.color, bg: `rgb(${bg.r}, ${bg.g}, ${bg.b})`}); }
    if (seen.size > 1500) break;
  }
  // tap targets (only meaningful on phones; reported for both)
  // WCAG 2.5.8: a target under 24x24 is fine if a 24 px circle on its centre doesn't touch another target,
  // and links inside a sentence are exempt.
  const small = [];
  const targets = [...document.querySelectorAll('a[href], button, [role=button], input:not([type=hidden]):not([type=range]), select, summary')]
    .filter(visible).map(el => ({el, r: el.getBoundingClientRect()}));
  const near = (a, b) => { const cx = a.r.left + a.r.width/2, cy = a.r.top + a.r.height/2;
    const dx = Math.max(b.r.left - cx, 0, cx - b.r.right), dy = Math.max(b.r.top - cy, 0, cy - b.r.bottom); return Math.hypot(dx, dy) < 12; };
  for (const t of targets) {
    const {el, r} = t; if (r.width >= 24 && r.height >= 24) continue;
    const parentText = (el.parentElement && el.parentElement.innerText || '').trim().length, ownText = (el.innerText || '').trim().length;
    if (el.tagName === 'A' && getComputedStyle(el).display === 'inline' && parentText > ownText + 20) continue;  // link inside a sentence
    if (!targets.some(o => o !== t && !o.el.contains(el) && !el.contains(o.el) && near(t, o))) continue;      // enough space around it
    small.push({sel: sel(el), text: label(el), w: Math.round(r.width), h: Math.round(r.height)});
  }
  // images
  const imgs = [...document.images];
  const broken = imgs.filter(i => i.complete && i.naturalWidth === 0 && i.currentSrc).map(i => i.currentSrc).slice(0,10);
  const stretched = imgs.filter(i => { if (!i.naturalWidth || !visible(i)) return false; const r = i.getBoundingClientRect();
    const fit = getComputedStyle(i).objectFit; if (fit === 'cover' || fit === 'contain') return false;
    const a = i.naturalWidth / i.naturalHeight, b = r.width / r.height; return Math.abs(a - b) / a > 0.12 && r.width > 40; }).map(i => i.currentSrc).slice(0,10);
  const oversized = imgs.filter(i => { const r = i.getBoundingClientRect(); return visible(i) && r.width > 0 && i.naturalWidth > r.width * window.devicePixelRatio * 2.5 && i.naturalWidth > 1000; })
    .map(i => ({src: i.currentSrc, natural: i.naturalWidth, shown: Math.round(i.getBoundingClientRect().width)})).slice(0,10);
  // first screen
  const h1 = [...document.querySelectorAll('h1')].filter(visible).map(e => e.innerText.trim()).slice(0,3);
  const ctas = [...document.querySelectorAll('a[href], button')].filter(e => { const r = e.getBoundingClientRect(); return visible(e) && r.top < vh && r.bottom > 0; })
    .map(e => label(e)).filter(Boolean).slice(0,15);
  const firstText = (() => { const out = []; const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) { const el = w.currentNode.parentElement; const t = w.currentNode.textContent.trim(); if (!t || !el || !visible(el)) continue;
      const r = el.getBoundingClientRect(); if (r.top < vh && r.bottom > 0) out.push(t); if (out.join(' ').length > 1200) break; } return out.join(' ').replace(/\s+/g,' '); })();
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const lcp = (window.__wa_lcp || 0), cls = (window.__wa_cls || 0);
  const fonts = [...new Set([...document.querySelectorAll('body, h1, h2, p, a, button')].slice(0,300).map(e => getComputedStyle(e).fontFamily.split(',')[0].replace(/["']/g,'').trim()))];
  const internal = [...new Set([...document.querySelectorAll('a[href]')].map(a => a.href.split('#')[0])
    .filter(h => { try { const u = new URL(h); return u.origin === location.origin; } catch (e) { return false; } }))].slice(0, 100);
  return {
    title: document.title, vw, internal, scrollWidth: sw, height: document.documentElement.scrollHeight,
    wide: wide.slice(0,8).map(w => ({sel: sel(w.el), right: w.right,
      failedImgs: [...w.el.querySelectorAll('img')].concat(w.el.tagName === 'IMG' ? [w.el] : []).filter(i => i.complete && i.naturalWidth === 0).map(i => i.currentSrc || i.src).slice(0,3)})),
    tiny: tiny.slice(0,12), tinyCount: tiny.length, lowContrast: lowContrast.slice(0,12), lowContrastCount: lowContrast.length, textEls,
    smallTargets: small.slice(0,12), smallTargetCount: small.length,
    brokenImages: broken, stretched, oversized, h1, ctas, firstText,
    text: document.body.innerText.replace(/\n{3,}/g, '\n\n').slice(0, 12000),
    fonts: fonts.slice(0,8),
    timing: {ttfb: Math.round(nav.responseStart || 0), dcl: Math.round(nav.domContentLoadedEventEnd || 0), load: Math.round(nav.loadEventEnd || 0), lcp: Math.round(lcp), cls: Math.round(cls*1000)/1000},
  };
}
"""

OBSERVERS = """
window.__wa_lcp = 0; window.__wa_cls = 0;
try { new PerformanceObserver(l => { for (const e of l.getEntries()) window.__wa_lcp = e.startTime; }).observe({type: 'largest-contentful-paint', buffered: true}); } catch (e) {}
try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__wa_cls += e.value; }).observe({type: 'layout-shift', buffered: true}); } catch (e) {}
"""


def find_chrome(given=None):
    for c in [given, os.environ.get("WA_CHROME"), shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("chromium-browser"),
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"]:
        if c and os.path.exists(c):
            return c
    return None


def slug(url):
    p = urllib.parse.urlsplit(url)
    s = (p.path.strip("/") or "home").replace("/", "_")
    return re.sub(r"[^\w.-]", "_", s)[:60]


def render(urls, out, chrome=None, full=True):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"fatal": "Playwright isn't installed. Run: pip install playwright && python -m playwright install chromium"}
    os.makedirs(out, exist_ok=True)
    res = {"tool": f"website-auditor render.py {VERSION}", "pages": []}
    with sync_playwright() as pw:
        kw = {"headless": True}
        exe = find_chrome(chrome)
        if exe:
            kw["executable_path"] = exe
        try:
            browser = pw.chromium.launch(**kw)
        except Exception as e:
            return {"fatal": f"Couldn't start a browser: {str(e)[:200]}. Run: python -m playwright install chromium"}
        for url in urls:
            page_res = {"url": url, "views": {}}
            for name, v in VIEWS.items():
                ctx = browser.new_context(viewport={"width": v["width"], "height": v["height"]}, device_scale_factor=v["scale"],
                                          is_mobile=v["mobile"], has_touch=v["mobile"], ignore_https_errors=False,
                                          user_agent=None if not v["mobile"] else
                                          "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1" + UA_SUFFIX)
                ctx.add_init_script(OBSERVERS)
                pg = ctx.new_page()
                console, failed = [], []
                pg.on("console", lambda m: console.append({"type": m.type, "text": m.text[:300]}) if m.type in ("error",) else None)
                pg.on("pageerror", lambda e: console.append({"type": "exception", "text": str(e)[:300]}))
                pg.on("requestfailed", lambda r: failed.append({"url": r.url[:200], "error": (r.failure or "")[:80], "type": r.resource_type}))
                bad, css_ok = [], []
                pg.on("response", lambda r: bad.append({"url": r.url[:200], "status": r.status}) if r.status >= 400 else None)
                pg.on("response", lambda r: css_ok.append(r.url) if r.request.resource_type == "stylesheet" and r.status < 400 else None)
                t0 = time.time()
                err = None
                try:
                    pg.goto(url, wait_until="load", timeout=45000)
                    try:
                        pg.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    pg.wait_for_timeout(800)
                except Exception as e:
                    err = str(e).split("\n")[0][:200]
                v_res = {"error": err, "seconds": round(time.time() - t0, 2)}
                if not err:
                    try:
                        v_res.update(pg.evaluate(PROBE))
                    except Exception as e:
                        v_res["probe_error"] = str(e)[:200]
                    shot = os.path.join(out, f"{slug(url)}-{name}.png")
                    pg.screenshot(path=shot, full_page=False)
                    v_res["screenshot"] = shot
                    if full:
                        # Scroll-triggered content (reveal-on-scroll, lazy images) only appears once scrolled into view.
                        try:
                            pg.emulate_media(reduced_motion="reduce")
                            pg.evaluate("""async () => { const h = () => document.documentElement.scrollHeight;
                              for (let y = 0, i = 0; y < h() && i < 80; y += Math.round(innerHeight * 0.8), i++) { scrollTo(0, y); await new Promise(r => setTimeout(r, 250)); }
                              scrollTo(0, 0); }""")
                            pg.wait_for_timeout(600)
                        except Exception:
                            pass
                        fshot = os.path.join(out, f"{slug(url)}-{name}-full.jpg")
                        try:
                            pg.screenshot(path=fshot, full_page=True, type="jpeg", quality=60)
                            v_res["screenshot_full"] = fshot
                        except Exception:
                            pass
                ignore = re.compile(r"google-analytics|googletagmanager|doubleclick|facebook\.net|hotjar|clarity\.ms|vercel-insights|/_vercel/insights|plausible|segment", re.I)
                # Failures caused by the auditing machine's network (proxy, firewall, ad-blocker) say nothing about the site.
                env = re.compile(r"ERR_TUNNEL_CONNECTION_FAILED|ERR_PROXY|ERR_BLOCKED_BY_CLIENT|ERR_BLOCKED_BY_ADMINISTRATOR|ERR_INTERNET_DISCONNECTED|ERR_BLOCKED_BY_ORB", re.I)
                # (ORB: the browser got an unexpected response, e.g. a proxy or firewall page, so it can't be judged from here.)
                v_res["unreachable_from_here"] = sorted({urllib.parse.urlsplit(f["url"]).netloc for f in failed if env.search(f["error"])})
                # Without its styles the page lays out wrongly, so layout checks on it would be about this machine, not the site.
                fontcss = re.compile(r"fonts\.googleapis|typekit|font", re.I)  # font-only CSS barely changes layout
                missing_css = sorted({f["url"] for f in failed if env.search(f["error"]) and f.get("type") == "stylesheet" and not fontcss.search(f["url"])})
                # Only when the blocked styles outweigh the ones that loaded is the layout unreliable.
                v_res["styles_missing_here"] = missing_css if len(missing_css) >= max(1, len(css_ok)) else []
                # "Failed to load resource" console lines repeat the request failures; keep the request list instead.
                v_res["console_errors"] = [c for c in console if not ignore.search(c["text"]) and not c["text"].startswith("Failed to load resource")][:15]
                v_res["failed_requests"] = [f for f in failed if not ignore.search(f["url"]) and not env.search(f["error"]) and "ERR_ABORTED" not in f["error"]][:15]
                v_res["bad_responses"] = [b for b in bad if not ignore.search(b["url"])][:15]
                page_res["views"][name] = v_res
                ctx.close()
            res["pages"].append(page_res)
        browser.close()
    res["findings"] = checks(res)
    hosts = sorted({h for p in res["pages"] for v in p["views"].values() for h in v.get("unreachable_from_here", [])})
    res.setdefault("notes", [])
    if hosts:
        res["notes"].insert(0, f"Couldn't reach {', '.join(hosts)} from this machine (network block here, not necessarily on the site). "
                               "Parts of the page that load from there weren't tested.")
    nostyle = [p["url"] for p in res["pages"] if any(v.get("styles_missing_here") for v in p["views"].values())]
    if nostyle:
        res["notes"].append(f"Styles for {len(nostyle)} page(s) couldn't load from here, so sideways-scrolling, text-size, tap-target and contrast checks "
                            f"were skipped on them ({', '.join(nostyle[:3])}). Check the screenshots with that in mind.")
    return res


def F(rule, sev, area, title, why, fix, where=None, **extra):
    d = {"rule": rule, "severity": sev, "area": area, "title": title, "why": why, "fix": fix, "where": where}
    d.update(extra)
    return d


def checks(r):
    f = []
    for p in r["pages"]:
        url = p["url"]
        d, m = p["views"].get("desktop", {}), p["views"].get("mobile", {})
        if d.get("styles_missing_here") or m.get("styles_missing_here"):
            # Layout checks are meaningless without the CSS; keep the rest (errors, own files).
            m = {k: v for k, v in m.items() if k not in ("scrollWidth", "tinyCount", "smallTargetCount", "lowContrastCount")}
            d = {k: v for k, v in d.items() if k not in ("lowContrastCount",)}
        blocked_hosts = set(d.get("unreachable_from_here", [])) | set(m.get("unreachable_from_here", []))
        for name, v in (("desktop", d), ("mobile", m)):
            if v.get("error"):
                f.append(F("PAGE_FAILED", "critical", "reliability", f"Page didn't load on {name}", "Visitors see an error or a blank page.",
                           "Open it yourself; check the host logs.", where=url, evidence=v["error"]))
        # vw ≥ 900 on a phone means the page has no viewport tag; crawl.py reports that (NO_VIEWPORT) instead.
        wide = m.get("wide") or []
        # Overflow caused only by images that couldn't load from here (no size known yet) isn't the site's fault.
        blocked_only = wide and all(w.get("failedImgs") and all(urllib.parse.urlsplit(u).netloc in blocked_hosts for u in w["failedImgs"]) for w in wide)
        if blocked_only and m.get("scrollWidth", 0) > m.get("vw", 0) + 2:
            r.setdefault("notes", []).append(f"Sideways scrolling on {url} came from images that couldn't load here; check it on a real phone.")
        elif m.get("scrollWidth") and m.get("vw", 0) < 900 and m["scrollWidth"] > m["vw"] + 2:
            culprit = (m.get("wide") or [{}])[0].get("sel")
            f.append(F("MOBILE_OVERFLOW", "warn", "mobile", f"The page scrolls sideways on phones ({m['scrollWidth']} px wide on a {m['vw']} px screen)",
                       "The layout wobbles left and right while scrolling, which feels broken.",
                       "Find the element wider than the screen and give it max-width: 100% (or overflow-wrap: anywhere for long words/URLs).",
                       where=url, evidence=culprit))
        if m.get("tinyCount", 0) >= 3:
            share = m["tinyCount"] / max(m.get("textEls", 1), 1)
            f.append(F("TINY_TEXT", "warn" if share > 0.15 else "polish", "readability", f"{m['tinyCount']} text blocks under 12 px on phones",
                       "Small text is hard to read without zooming.", "Use at least 14–16 px for body text and 12 px for labels.", where=url,
                       evidence=(m.get("tiny") or [{}])[0].get("text")))
        lc = max(d.get("lowContrastCount", 0), m.get("lowContrastCount", 0))
        if lc:
            ex = (d.get("lowContrast") or m.get("lowContrast") or [{}])[0]
            f.append(F("LOW_CONTRAST", "warn" if lc >= 5 else "polish", "readability", f"{lc} text block(s) with low contrast",
                       "Light-on-light or dark-on-dark text is hard to read, especially on phones outdoors.",
                       "Darken the text or lighten the background to reach a 4.5:1 ratio (3:1 for large headings).", where=url,
                       evidence=f"\"{ex.get('text')}\" — {ex.get('fg')} on {ex.get('bg')}, ratio {ex.get('ratio')}"))
        if m.get("smallTargetCount", 0) >= 3:
            ex = (m.get("smallTargets") or [{}])[0]
            f.append(F("SMALL_TAP_TARGETS", "warn" if m["smallTargetCount"] >= 8 else "polish", "mobile", f"{m['smallTargetCount']} buttons/links smaller than 24×24 px on phones",
                       "People mis-tap small links and icons.", "Give icons and small links padding so the tap area is at least 24×24 (ideally 44×44).",
                       where=url, evidence=f"{ex.get('text')} ({ex.get('w')}×{ex.get('h')})"))
        errs = d.get("console_errors", []) + [c for c in m.get("console_errors", []) if c not in d.get("console_errors", [])]
        if errs:
            f.append(F("JS_ERRORS", "warn", "reliability", f"{len(errs)} JavaScript error(s) in the console", "Something on the page is failing, and parts may not work.",
                       "Open DevTools → Console on this page and fix the errors shown.", where=url, evidence=errs[0]["text"]))
        bad = [b for b in d.get("bad_responses", []) if not b["url"].endswith("favicon.ico")]
        bad += [{"status": f["error"], "url": f["url"]} for f in d.get("failed_requests", [])]
        site = (urllib.parse.urlsplit(url).netloc or "").removeprefix("www.")
        own = [b for b in bad if (urllib.parse.urlsplit(b["url"]).netloc or "").removeprefix("www.").endswith(site)]
        other = [b for b in bad if b not in own]
        if own:
            f.append(F("FAILED_RESOURCES", "warn", "reliability", f"{len(own)} of the site's own file(s) fail to load", "Missing scripts, styles, images or API calls break parts of the page.",
                       "Fix or remove those references.", where=url, evidence=f"{own[0]['status']} {own[0]['url']}"))
        if other:
            f.append(F("FAILED_THIRD_PARTY", "polish", "reliability", f"{len(other)} file(s) from other services fail to load", "Usually a font, widget or API; the page may look or work slightly differently.",
                       "Open DevTools → Network on this page to confirm; remove or replace the reference if it fails for you too.", where=url,
                       evidence=f"{other[0]['status']} {other[0]['url']}"))
        broken = {u for u in d.get("brokenImages", []) + m.get("brokenImages", []) if urllib.parse.urlsplit(u).netloc not in blocked_hosts}
        if broken:
            f.append(F("BROKEN_IMAGES", "critical", "visual", f"{len(broken)} image(s) don't load", "Visitors see an empty box or broken icon.", "Fix the image paths.",
                       where=url, evidence=sorted(broken)[0]))
        st = set(d.get("stretched", []) + m.get("stretched", []))
        if st:
            f.append(F("STRETCHED_IMAGES", "polish", "visual", f"{len(st)} image(s) look stretched or squashed", "Distorted photos and logos look careless.",
                       "Keep the image's proportions (object-fit: cover, or set only width or height).", where=url, evidence=sorted(st)[0]))
        ov = d.get("oversized", [])
        if ov:
            f.append(F("OVERSIZED_IMAGES", "polish", "speed", f"{len(ov)} image(s) far bigger than shown", "The browser downloads pixels nobody sees.",
                       "Resize to about 2× the displayed width; use srcset for different screens.", where=url,
                       evidence=f"{ov[0]['src']} is {ov[0]['natural']} px, shown at {ov[0]['shown']} px"))
        t = m.get("timing") or {}
        if t.get("cls", 0) > 0.25:
            f.append(F("LAYOUT_SHIFT", "warn", "speed", f"Content jumps while loading on phones (CLS {t['cls']})", "Visitors lose their place or tap the wrong thing.",
                       "Set width/height on images and embeds; reserve space for banners and fonts.", where=url))
        elif t.get("cls", 0) > 0.1:
            f.append(F("LAYOUT_SHIFT", "polish", "speed", f"Some content jumps while loading (CLS {t['cls']})", "Small jumps feel unpolished.",
                       "Set width/height on images and embeds.", where=url))
        if t.get("lcp", 0) > 4000:
            f.append(F("SLOW_MAIN_CONTENT", "warn", "speed", f"Main content appears after {t['lcp'] / 1000:.1f} s on a phone", "Many people leave before it shows.",
                       "Shrink the hero image, preload it, and cut render-blocking scripts and fonts.", where=url))
        if not (d.get("h1") or m.get("h1")) and (d.get("text") or "").strip():
            pass  # the raw-HTML h1 check in crawl.py covers this
        fonts = set(d.get("fonts") or [])
        if len(fonts) > 4:
            f.append(F("MANY_FONTS", "polish", "visual", f"{len(fonts)} different fonts in use", "Many typefaces make a page look less consistent.",
                       "Stick to one or two families.", where=url, evidence=", ".join(sorted(fonts))))
    # consistency across pages: the same rule on every page → one finding
    rank = {"critical": 0, "warn": 1, "polish": 2}
    seen, out = {}, []
    for x in sorted(f, key=lambda x: rank[x["severity"]]):
        k = x["rule"]
        if k in seen:
            seen[k].setdefault("pages", [seen[k]["where"]]).append(x["where"])
            continue
        seen[k] = x
        out.append(x)
    for x in out:
        if x.get("pages"):
            x["title"] += f" (on {len(x['pages'])} pages)"
    order = {"critical": 0, "warn": 1, "polish": 2}
    return sorted(out, key=lambda x: order[x["severity"]])


def pick_pages(crawl, start, n):
    """Home first, then the most-linked distinct page types (one per top-level section)."""
    if not crawl:
        return [start]
    pages = [p for p in crawl.get("pages", []) if p.get("status") == 200 and p.get("title") is not None]
    if not pages:
        return [start]
    links = crawl.get("links", {}).get("internal", {})
    score = {p["url"]: len(links.get(p["url"], {}).get("from", [])) for p in pages}
    chosen, sections = [pages[0]["url"]], set()
    for p in sorted(pages[1:], key=lambda p: -score.get(p["url"], 0)):
        sec = (urllib.parse.urlsplit(p["url"]).path.strip("/").split("/") or [""])[0]
        if sec in sections or p["url"] in chosen:
            continue
        sections.add(sec)
        chosen.append(p["url"])
        if len(chosen) >= n:
            break
    return chosen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--pages", nargs="*", default=[])
    ap.add_argument("--crawl", help="crawl.json from crawl.py; picks the pages to open")
    ap.add_argument("--max", type=int, default=5, help="pages to open (default 5)")
    ap.add_argument("--chrome")
    ap.add_argument("--no-full", action="store_true", help="skip full-page screenshots")
    ap.add_argument("--out")
    a = ap.parse_args()
    url = a.url if "://" in a.url else "https://" + a.url
    host = re.sub(r"[^\w.-]", "_", urllib.parse.urlsplit(url).netloc)
    out = a.out or os.path.join(tempfile.gettempdir(), f"website-audit-{host}")
    crawl = None
    if a.crawl and os.path.exists(a.crawl):
        crawl = json.load(open(a.crawl))
    urls = a.pages or pick_pages(crawl, (crawl or {}).get("final_url", url), a.max)
    shots = os.path.join(out, "screenshots")
    r = render(urls, shots, chrome=a.chrome, full=not a.no_full)
    # Links added by JavaScript: the raw-HTML crawl couldn't follow them, so open the main ones here.
    if not a.pages and not r.get("fatal") and len(urls) < a.max:
        found = []
        for p in r["pages"]:
            for h in p["views"].get("desktop", {}).get("internal", []):
                h = h.rstrip("/") or h
                if h not in found and all(h != u.rstrip("/") for u in urls) and not re.search(r"\.(pdf|png|jpe?g|svg|zip|xml|txt)$", h, re.I):
                    found.append(h)
        sections, extra = set(), []
        for h in found:
            sec = (urllib.parse.urlsplit(h).path.strip("/").split("/") or [""])[0]
            if sec and sec not in sections:
                sections.add(sec)
                extra.append(h)
        extra = extra[: a.max - len(urls)]
        if extra:
            more = render(extra, shots, chrome=a.chrome, full=not a.no_full)
            if not more.get("fatal"):
                r["pages"] += more["pages"]
                r["findings"] = checks(r)
                r["notes"] = list(dict.fromkeys(r.get("notes", []) + more.get("notes", [])))
                crawled = len((crawl or {}).get("pages", []))
                if crawl is not None and crawled <= 1:
                    r["findings"].append(F("JS_ONLY_LINKS", "warn", "seo", f"{len(found)} internal link(s) only exist after JavaScript runs",
                        "The raw HTML has no links to your other pages, so crawlers that don't run JavaScript (and some that do, slowly) can't find them.",
                        "Pre-render the pages, or at least add a sitemap.xml listing every page and plain <a href> links in the HTML.",
                        where=urls[0], evidence=", ".join(urllib.parse.urlsplit(x).path for x in found[:5])))
    with open(os.path.join(out, "render.json"), "w") as fh:
        json.dump(r, fh, indent=1, ensure_ascii=False)
    if r.get("fatal"):
        print(r["fatal"])
        sys.exit(2)
    for p in r["pages"]:
        d, m = p["views"]["desktop"], p["views"]["mobile"]
        print(f"{p['url']}\n  desktop {d.get('seconds')} s · mobile LCP {m.get('timing', {}).get('lcp')} ms · CLS {m.get('timing', {}).get('cls')}"
              f" · width {m.get('scrollWidth')}/{m.get('vw')} · h1 {d.get('h1')}")
    r["notes"] = list(dict.fromkeys(r.get("notes", [])))
    with open(os.path.join(out, "render.json"), "w") as fh:
        json.dump(r, fh, indent=1, ensure_ascii=False)
    for n in r.get("notes", []):
        print("Note:", n)
    print(f"Findings: {len(r['findings'])}")
    for x in r["findings"]:
        print(f"  {'🔴' if x['severity'] == 'critical' else '🟡' if x['severity'] == 'warn' else '🟢'} {x['area']:<12} {x['title'][:100]}")
    print(f"\nScreenshots in {shots}\nWrote {os.path.join(out, 'render.json')}")


if __name__ == "__main__":
    main()
