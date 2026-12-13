#!/usr/bin/env python3
"""Website Auditor: crawl a live site politely and check what search engines and link previews see (raw HTML).

Polite: reads robots.txt and obeys it (and its Crawl-delay), one request at a time with a pause, a page cap,
an honest User-Agent. Read-only: GET/HEAD only, never submits forms, never logs in.

Usage:
    python3 crawl.py https://example.com [--pages 30] [--delay 0.6] [--out <dir>/crawl.json]
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import ssl
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from collections import deque
from datetime import date
from html.parser import HTMLParser

VERSION = "1.0.0"
UA = f"WebsiteAuditor/{VERSION} (+https://shlokbam.in; polite audit requested by the site owner)"
TIMEOUT = 20
MAX_BYTES = 3_000_000

# ----------------------------------------------------------------------------- HTTP


def _ctx():
    ca = os.environ.get("SSL_CERT_FILE") or os.path.expanduser("~/.ccr/ca-bundle.crt")
    if os.path.exists(ca):
        return ssl.create_default_context(cafile=ca)
    return ssl.create_default_context()


class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        self.chain = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.chain.append((code, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, method="GET", read=True, max_bytes=MAX_BYTES):
    """-> dict(status, url, headers, body, chain, seconds, error)"""
    red = _Redirects()
    opener = urllib.request.build_opener(red, urllib.request.HTTPSHandler(context=_ctx()))
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                                                              "Accept-Encoding": "gzip, deflate", "Accept-Language": "en"})
    t0 = time.time()
    try:
        with opener.open(req, timeout=TIMEOUT) as r:
            body = b""
            if read and method != "HEAD":
                body = r.read(max_bytes + 1)
                enc = (r.headers.get("Content-Encoding") or "").lower()
                if enc == "gzip":
                    try:
                        body = gzip.decompress(body)
                    except OSError:
                        pass
                elif enc == "deflate":
                    try:
                        body = zlib.decompress(body)
                    except zlib.error:
                        pass
            return {"status": r.status, "url": r.url, "headers": {k.lower(): v for k, v in r.headers.items()}, "body": body,
                    "chain": red.chain, "seconds": round(time.time() - t0, 2), "error": None}
    except urllib.error.HTTPError as e:
        try:
            body = e.read(200_000) if read else b""
        except Exception:
            body = b""
        return {"status": e.code, "url": e.url or url, "headers": {k.lower(): v for k, v in (e.headers or {}).items()}, "body": body,
                "chain": red.chain, "seconds": round(time.time() - t0, 2), "error": None}
    except Exception as e:  # DNS, TLS, timeout, blocked
        return {"status": None, "url": url, "headers": {}, "body": b"", "chain": red.chain, "seconds": round(time.time() - t0, 2),
                "error": str(e)[:160]}


def fetch_checked(url, method="HEAD"):
    """HEAD, falling back to GET; for http:// links with a DNS error, also try https:// (some networks only route https)."""
    r = fetch(url, method=method, read=False)
    if r["status"] in (405, 403, 400, 501, 429, 999) or r["status"] is None:
        r2 = fetch(url, read=False)
        if r2["status"]:
            r = r2
    if r["status"] is None and url.startswith("http://") and re.search(r"Name or service not known|nodename nor servname|getaddrinfo", r["error"] or "", re.I):
        r3 = fetch("https://" + url[7:], method="HEAD", read=False)
        if r3["status"] or not re.search(r"Name or service not known|nodename nor servname|getaddrinfo", r3["error"] or "", re.I):
            r = {**r3, "error": r3["error"] or None} if r3["status"] else {**r, "error": "unverified: " + (r3["error"] or "")}
    return r


def decode(body, headers):
    m = re.search(r"charset=([\w-]+)", headers.get("content-type", ""))
    for enc in ([m.group(1)] if m else []) + ["utf-8", "latin-1"]:
        try:
            return body.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", "replace")

# ----------------------------------------------------------------------------- HTML


class Page(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.title = None
        self.meta = {}          # name/property -> content (first wins)
        self.links = []         # (href, text, rel)
        self.images = []        # dict(src, alt, width, height, loading)
        self.icons = []
        self.canonical = None
        self.lang = None
        self.headings = []      # (level, text)
        self.scripts = 0
        self.styles = 0
        self.mixed = []         # http:// resources
        self.forms = 0
        self.text = []
        self._stack = []
        self._in_title = False
        self._skip = 0
        self._a = None
        self._h = None
        self.root_ids = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag in ("script", "style", "noscript", "template", "svg"):
            self._skip += 1
            if tag == "script":
                self.scripts += 1
                if a.get("src", "").startswith("http://"):
                    self.mixed.append(a["src"])
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title" and not self._skip and self.title is None:  # SVG icons have their own <title>
            self._in_title = True
        elif tag == "meta":
            key = (a.get("name") or a.get("property") or a.get("http-equiv") or "").lower()
            if key and key not in self.meta:
                self.meta[key] = a.get("content", "")
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if "canonical" in rel:
                self.canonical = a.get("href")
            if "icon" in rel:
                self.icons.append(a.get("href"))
            if "stylesheet" in rel:
                self.styles += 1
                if a.get("href", "").startswith("http://"):
                    self.mixed.append(a["href"])
        elif tag == "a":
            self._a = [a.get("href"), [], a.get("rel", "")]
        elif tag == "img":
            src = a.get("src") or a.get("data-src") or ""
            self.images.append({"src": src, "alt": a.get("alt") if "alt" in a else None, "width": a.get("width"),
                                "height": a.get("height"), "loading": a.get("loading")})
            if src.startswith("http://"):
                self.mixed.append(src)
            if self._a is not None and a.get("alt"):
                self._a[1].append(a["alt"])
        elif tag in ("h1", "h2", "h3"):
            self._h = [int(tag[1]), []]
        elif tag == "form":
            self.forms += 1
        elif tag == "div" and a.get("id") in ("root", "app", "__next", "svelte", "__nuxt"):
            self.root_ids.append(a["id"])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "template", "svg") and self._skip:
            self._skip -= 1
        if tag == "title" and self._in_title:
            self._in_title = False
            self.title = self.title or ""
        elif tag == "a" and self._a is not None:
            self.links.append((self._a[0], " ".join(self._a[1]).strip(), self._a[2]))
            self._a = None
        elif tag in ("h1", "h2", "h3") and self._h is not None:
            self.headings.append((self._h[0], " ".join(self._h[1]).strip()))
            self._h = None

    def handle_data(self, data):
        if self._in_title:
            self.title = ((self.title or "") + data).strip()
            return
        if self._skip:
            return
        t = data.strip()
        if not t:
            return
        self.text.append(t)
        if self._a is not None:
            self._a[1].append(t)
        if self._h is not None:
            self._h[1].append(t)


def parse(html, base):
    p = Page(base)
    try:
        p.feed(html)
    except Exception:
        pass
    return p


def norm_url(u, base):
    if not u:
        return None
    u = u.strip()
    if u.startswith(("mailto:", "tel:", "javascript:", "data:", "#", "sms:", "whatsapp:")):
        return None
    full = urllib.parse.urljoin(base, u)
    full, _ = urllib.parse.urldefrag(full)
    p = urllib.parse.urlsplit(full)
    if p.scheme not in ("http", "https"):
        return None
    path = p.path or "/"
    return urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), path, p.query, ""))


def site_key(host):
    return (host or "").lower().removeprefix("www.")


def image_dims(data):
    """(w, h) for PNG/JPEG/GIF/WebP from the first bytes, else None."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            if data[12:16] == b"VP8X":
                return (int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1)
            if data[12:16] == b"VP8 ":
                return struct.unpack("<HH", data[26:30])[0] & 0x3FFF, struct.unpack("<HH", data[26:30])[1] & 0x3FFF
        if data[:2] == b"\xff\xd8":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return (w, h)
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seg
    except Exception:
        return None
    return None

# ----------------------------------------------------------------------------- crawl


def crawl(start, max_pages=30, delay=0.6, check_external=True, max_external=60, max_images=40):
    if not re.match(r"https?://", start):
        start = "https://" + start
    home = fetch(start)
    if home["error"] and start.startswith("https://"):
        alt = fetch("http://" + start[8:])
        if not alt["error"]:
            home = alt
    out = {"tool": f"website-auditor crawl.py {VERSION}", "start": start, "date": date.today().isoformat(), "pages": [],
           "notes": [], "findings": []}
    if home["error"] or home["status"] is None:
        out["fatal"] = f"Couldn't reach {start}: {home['error']}"
        return out
    final = norm_url(home["url"], home["url"]) or home["url"]
    host = urllib.parse.urlsplit(final).netloc.lower()
    scheme = urllib.parse.urlsplit(final).scheme
    origin = f"{scheme}://{host}"
    out["final_url"], out["host"], out["redirects"] = final, host, home["chain"]
    # robots.txt and sitemap
    robots = fetch(origin + "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    robots_text = decode(robots["body"], robots["headers"]) if robots["status"] == 200 else ""
    is_robots = robots["status"] == 200 and not re.search(r"<html|<!doctype", robots_text[:500], re.I)
    rp.parse(robots_text.splitlines() if is_robots else [])
    crawl_delay = None
    try:
        crawl_delay = rp.crawl_delay(UA) or rp.crawl_delay("*")
    except Exception:
        pass
    delay = max(delay, float(crawl_delay or 0))
    out["robots"] = {"present": is_robots, "disallow_all": (not rp.can_fetch("Googlebot", origin + "/") or not rp.can_fetch("*", origin + "/")) if is_robots else False,
                     "sitemaps": re.findall(r"(?mi)^sitemap:\s*(\S+)", robots_text) if is_robots else [], "crawl_delay": crawl_delay}
    sm_urls, sitemap_found = [], None
    for sm in (out["robots"]["sitemaps"] or [origin + "/sitemap.xml"])[:3]:
        r = fetch(sm)
        if r["status"] == 200 and re.search(r"<(urlset|sitemapindex)", decode(r["body"][:5000], r["headers"]), re.I):
            sitemap_found = sm
            sm_urls += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", decode(r["body"], r["headers"]))
            break
    out["sitemap"] = {"url": sitemap_found, "urls": len(sm_urls)}
    # http -> https
    if scheme == "https":
        r = fetch("http://" + host + "/", read=False)
        out["http_redirects_to_https"] = bool(r["url"] and r["url"].startswith("https://")) if not r["error"] else None
    else:
        out["http_redirects_to_https"] = False
    # BFS over HTML pages
    seen, queue = set(), deque([final])
    for u in sm_urls[:max_pages]:
        nu = norm_url(u, final)
        if nu and site_key(urllib.parse.urlsplit(nu).netloc) == site_key(host):
            queue.append(nu)
    internal_links, external_links, images = {}, {}, {}
    blocked = []
    first = True
    while queue and len(out["pages"]) < max_pages:
        url = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        if is_robots and not rp.can_fetch(UA, url):
            blocked.append(url)
            continue
        if not first:
            time.sleep(delay)
        r = home if first and url == final else fetch(url)
        first = False
        ctype = r["headers"].get("content-type", "")
        page = {"url": url, "final": r["url"], "status": r["status"], "seconds": r["seconds"], "bytes": len(r["body"]),
                "content_type": ctype, "error": r["error"]}
        if r["status"] and r["status"] < 400 and "html" in ctype:
            html = decode(r["body"], r["headers"])
            p = parse(html, r["url"])
            text = " ".join(p.text)
            page.update({
                "title": p.title, "description": p.meta.get("description"), "canonical": p.canonical, "lang": p.lang,
                "viewport": p.meta.get("viewport"), "robots_meta": p.meta.get("robots"),
                "og": {k: v for k, v in p.meta.items() if k.startswith("og:") or k.startswith("twitter:")},
                "icons": p.icons, "h": p.headings[:30], "images": p.images[:200], "mixed": p.mixed[:10],
                "scripts": p.scripts, "styles": p.styles, "forms": p.forms, "text_chars": len(text), "text_sample": text[:1500],
                "root_ids": p.root_ids, "years": sorted({int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", html, re.I)}),
                "mailto": len(re.findall(r'href=["\']mailto:', html, re.I)), "tel": len(re.findall(r'href=["\']tel:', html, re.I)),
            })
            for href, txt, rel in p.links:
                nu = norm_url(href, r["url"])
                if not nu:
                    continue
                if site_key(urllib.parse.urlsplit(nu).netloc) == site_key(host):
                    internal_links.setdefault(nu, []).append(url)
                    if nu not in seen and re.search(r"(\.html?|/[^./]*)$", urllib.parse.urlsplit(nu).path or "/"):
                        queue.append(nu)
                else:
                    external_links.setdefault(nu, []).append(url)
            for img in p.images:
                nu = norm_url(img["src"], r["url"])
                if nu:
                    images.setdefault(nu, {"pages": [], "alt": img["alt"], "width": img["width"], "height": img["height"]})["pages"].append(url)
        out["pages"].append(page)
    if blocked:
        out["notes"].append(f"robots.txt asks crawlers to skip {len(blocked)} page(s); skipped.")
    if queue:
        out["notes"].append(f"Stopped at {max_pages} pages (more links were found). Raise --pages to check more.")
    # links not crawled as pages: check status
    crawled = {p["url"]: p for p in out["pages"]}
    link_results = {}
    to_check = [u for u in internal_links if u not in crawled][:100]
    for u in to_check:
        if is_robots and not rp.can_fetch(UA, u):
            continue
        time.sleep(delay / 2)
        r = fetch(u, method="HEAD", read=False)
        if r["status"] in (405, 403, 501) or r["status"] is None:
            r = fetch(u, read=False)
        link_results[u] = {"status": r["status"], "error": r["error"]}
    for u, p in crawled.items():
        link_results[u] = {"status": p["status"], "error": p["error"]}
    ext_results = {}
    if check_external:
        for u in list(external_links)[:max_external]:
            r = fetch_checked(u)
            ext_results[u] = {"status": r["status"], "error": r["error"]}
            time.sleep(0.2)
    # images: size and, for the share image, dimensions
    img_results = {}
    for u in list(images)[:max_images]:
        r = fetch_checked(u)
        size = r["headers"].get("content-length")
        img_results[u] = {"status": r["status"], "bytes": int(size) if size and size.isdigit() else None,
                          "type": r["headers"].get("content-type")}
        time.sleep(0.1)
    out["links"] = {"internal": {u: {"from": v[:3], **link_results.get(u, {})} for u, v in internal_links.items()},
                    "external": {u: {"from": v[:3], **ext_results.get(u, {"status": "not checked"})} for u, v in external_links.items()}}
    out["images"] = {u: {**v, **img_results.get(u, {})} for u, v in images.items()}
    # share image
    og_img = (out["pages"][0].get("og") or {}).get("og:image") if out["pages"] else None
    if og_img:
        full = urllib.parse.urljoin(final, og_img)
        r = fetch(full, max_bytes=200_000)
        out["og_image"] = {"url": full, "given": og_img, "status": r["status"], "dims": image_dims(r["body"][:200_000]) if r["body"] else None,
                           "bytes": int(r["headers"].get("content-length", 0) or 0) or len(r["body"]), "type": r["headers"].get("content-type")}
    # soft 404
    probe = fetch(origin + "/this-page-should-not-exist-wa-404", read=True, max_bytes=100_000)
    out["not_found_status"] = probe["status"]
    out["security_headers"] = {k: home["headers"].get(k) for k in ("strict-transport-security", "content-security-policy", "x-content-type-options",
                                                                    "x-frame-options", "referrer-policy", "permissions-policy")}
    out["server"] = home["headers"].get("server")
    out["home_seconds"] = home["seconds"]
    out["findings"] = checks(out)
    return out

# ----------------------------------------------------------------------------- checks

def is_local(host):
    h = (host or "").split(":")[0].strip("[]").lower()
    return h in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or h.endswith((".localhost", ".test", ".local")) or h.startswith(("192.168.", "10."))


SEV = {"critical": "🔴", "warn": "🟡", "polish": "🟢"}


def F(rule, sev, area, title, why, fix, where=None, **extra):
    d = {"rule": rule, "severity": sev, "area": area, "title": title, "why": why, "fix": fix, "where": where}
    d.update(extra)
    return d


def checks(c):
    f = []
    pages = [p for p in c["pages"] if p.get("title") is not None or p.get("text_chars") is not None]
    home = pages[0] if pages else {}
    host = c.get("host", "")
    # --- HTTPS and headers (a local dev server is plain http by design)
    local = is_local(host)
    if local:
        c.setdefault("notes", []).append("This is a local address, so HTTPS and HSTS checks were skipped. Run the audit again on the live URL.")
    elif c.get("final_url", "").startswith("http://"):
        f.append(F("NO_HTTPS", "critical", "security", "The site doesn't use HTTPS",
                   "Browsers mark it \"Not secure\", and forms or logins on it can be read in transit.", "Turn on HTTPS at your host (free on all modern hosts)."))
    elif c.get("http_redirects_to_https") is False:
        f.append(F("HTTP_NOT_REDIRECTED", "warn", "security", "http:// doesn't redirect to https://",
                   "People who type the address without https land on an insecure copy.", "Enable \"force HTTPS\" / redirect HTTP to HTTPS in the host settings."))
    mixed = sorted({m for p in pages for m in p.get("mixed", [])})
    if mixed:
        first_page = next(p["url"] for p in pages if p.get("mixed"))
        f.append(F("MIXED_CONTENT", "warn", "security", f"{len(mixed)} resource(s) load over http://", "Browsers block or warn about insecure files on a secure page.",
                   "Change them to https://.", where=first_page, evidence=mixed[0]))
    h = c.get("security_headers") or {}
    if not local and c.get("final_url", "").startswith("https://") and not h.get("strict-transport-security"):
        f.append(F("NO_HSTS", "polish", "security", "No HSTS header", "Browsers may still try plain http first, which can be intercepted.",
                   "Add Strict-Transport-Security: max-age=31536000 (most hosts have a setting or a headers file)."))
    missing = [n for n, k in (("X-Content-Type-Options", "x-content-type-options"), ("Referrer-Policy", "referrer-policy")) if not h.get(k)]
    if not h.get("x-frame-options") and not re.search(r"frame-ancestors", h.get("content-security-policy") or ""):
        missing.append("X-Frame-Options (or CSP frame-ancestors)")
    if missing:
        f.append(F("SECURITY_HEADERS", "polish", "security", f"Missing security headers: {', '.join(missing)}",
                   "They stop other sites from framing yours and browsers from guessing file types.", "Add them in your host's headers config (vercel.json headers, netlify _headers…)."))
    # --- crawlability
    r = c.get("robots") or {}
    if r.get("disallow_all"):
        f.append(F("ROBOTS_BLOCKS_ALL", "critical", "seo", "robots.txt blocks all search engines", "Google won't index any page, so the site can't be found by search.",
                   "Remove `Disallow: /` for User-agent: * (unless the site is meant to be private)."))
    for p in pages:
        if re.search(r"noindex", p.get("robots_meta") or "", re.I):
            f.append(F("NOINDEX", "critical" if p is home else "warn", "seo", "Page is marked noindex", "Search engines are told not to list it.",
                       "Remove the noindex robots meta tag if the page should be found.", where=p["url"]))
    if not r.get("present"):
        f.append(F("NO_ROBOTS", "polish", "seo", "No robots.txt", "Crawlers fall back to defaults and can't find your sitemap.",
                   "Add /robots.txt with `User-agent: *`, `Allow: /` and a `Sitemap:` line."))
    if not (c.get("sitemap") or {}).get("url"):
        f.append(F("NO_SITEMAP", "warn" if len(pages) > 5 else "polish", "seo", "No sitemap.xml", "Search engines discover pages more slowly without one.",
                   "Generate /sitemap.xml (most frameworks have a plugin) and list it in robots.txt."))
    if c.get("not_found_status") == 200:
        f.append(F("SOFT_404", "polish", "seo", "Missing pages return 200 instead of 404", "Search engines may index error pages as real content.",
                   "Return a real 404 status for unknown paths (SPAs: a 404 route plus the host's 404 rewrite)."))
    # --- empty shell (client-side rendered)
    # An app mount point (<div id="root"> etc.) with little text, or almost no text at all while scripts are present.
    if home and ((home.get("root_ids") and home.get("text_chars", 0) < 250) or (home.get("text_chars", 0) < 80 and home.get("scripts", 0) >= 1)):
        og_ok = all((home.get("og") or {}).get(k) for k in ("og:title", "og:description"))
        why = (f"Before JavaScript runs, the home page has only {home.get('text_chars', 0)} characters of text. "
               + ("Link previews still work because the title, description and Open Graph tags are in the HTML, but search engines and AI crawlers "
                  "that don't run JavaScript see no content, and Google indexes it later and less reliably." if og_ok else
                  "Link previews (LinkedIn, WhatsApp, Slack) never run JavaScript and some crawlers don't either, so they see a blank page."))
        fix = ("Pre-render the pages (vite-plugin-prerender / react-snap, or a framework with static generation like Next.js or Astro)"
               + ("." if og_ok else ", and at least put the title, description and Open Graph tags in index.html."))
        f.append(F("CSR_EMPTY_SHELL", "warn", "seo", "The HTML is an almost empty shell (the page is built by JavaScript)", why, fix, where=home["url"]))
    # --- per-page meta
    titles = {}
    for p in pages:
        if p.get("status") and p["status"] >= 400:
            continue
        t = (p.get("title") or "").strip()
        if not t:
            f.append(F("NO_TITLE", "critical" if p is home else "warn", "seo", "Missing <title>", "Search results and browser tabs show the bare URL.",
                       "Add a title: who/what + a short promise, under 60 characters.", where=p["url"]))
        else:
            titles.setdefault(t, []).append(p["url"])
            if len(t) > 65:
                f.append(F("LONG_TITLE", "polish", "seo", f"Title is {len(t)} characters", "Google cuts titles after about 60 characters.",
                           "Shorten it, keeping the important words first.", where=p["url"], evidence=t))
        d = (p.get("description") or "").strip()
        if not d:
            f.append(F("NO_DESCRIPTION", "warn" if p is home else "polish", "seo", "Missing meta description",
                       "Google writes its own snippet from random page text, and link previews have no summary.",
                       "Add <meta name=\"description\"> with one or two sentences (120–160 characters).", where=p["url"]))
        elif len(d) < 50 or len(d) > 170:
            f.append(F("DESCRIPTION_LENGTH", "polish", "seo", f"Meta description is {len(d)} characters", "Too short says little; too long gets cut off.",
                       "Aim for 120–160 characters.", where=p["url"], evidence=d))
        h1 = [t for lvl, t in (p.get("h") or []) if lvl == 1]
        if p.get("text_chars", 0) >= 250:
            if not h1:
                f.append(F("NO_H1", "polish" if p is not home else "warn", "seo", "No <h1> heading", "Search engines and screen readers use it to know what the page is about.",
                           "Give the page one <h1> with its main topic.", where=p["url"]))
            elif len(h1) > 1:
                f.append(F("MANY_H1", "polish", "seo", f"{len(h1)} <h1> headings", "One main heading per page is clearer for search and screen readers.",
                           "Keep one <h1>; make the others <h2>.", where=p["url"]))
        if not p.get("lang") and p is home:
            f.append(F("NO_LANG", "polish", "accessibility", "No lang attribute on <html>", "Screen readers may read the page in the wrong accent.",
                       "Add <html lang=\"en\">.", where=p["url"]))
        if not p.get("viewport") and p is home:
            f.append(F("NO_VIEWPORT", "critical", "mobile", "No mobile viewport tag", "Phones show the desktop page zoomed out, tiny and hard to use.",
                       "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.", where=p["url"]))
    for t, urls in titles.items():
        if len(urls) > 1 and len(pages) > 1:
            f.append(F("DUPLICATE_TITLE", "polish", "seo", f"{len(urls)} pages share the title \"{t[:60]}\"", "Search results can't tell the pages apart.",
                       "Give each page its own title.", where=urls[0]))
    if home and not home.get("icons"):
        fav = fetch(c["final_url"].split("/", 3)[0] + "//" + c["host"] + "/favicon.ico", method="HEAD", read=False)
        if not (fav["status"] and fav["status"] < 400):
            f.append(F("NO_FAVICON", "warn", "brand", "No favicon", "Browser tabs and bookmarks show a blank icon, which looks unfinished.",
                       "Add a favicon (and an apple-touch-icon) and link it in <head>."))
    # --- share preview (what LinkedIn sees: raw HTML only)
    og = (home.get("og") or {}) if home else {}
    miss = [k for k in ("og:title", "og:description", "og:image") if not og.get(k)]
    has_fallback = home and home.get("title") and home.get("description")
    if miss and "og:image" not in miss and has_fallback:
        f.append(F("OG_TEXT_MISSING", "polish", "share", f"No {' or '.join(miss)} tag", "Previews fall back to the page title and description, which usually works but can't be tuned for sharing.",
                   "Add og:title and og:description written for a link preview."))
        miss = []
    if miss:
        f.append(F("OG_MISSING", "warn", "share", f"Link preview is incomplete: no {', '.join(miss)}",
                   "When you share the link on LinkedIn, WhatsApp or Slack, it shows " + ("no image" if "og:image" in miss else "a weak card") + ", so fewer people click.",
                   "Add og:title, og:description and a 1200×627 og:image (absolute https URL) to the home page's <head>."))
    oi = c.get("og_image")
    if oi:
        if not re.match(r"https?://", oi["given"] or ""):
            f.append(F("OG_IMAGE_RELATIVE", "warn", "share", "og:image is a relative path", "Some apps (LinkedIn included) need a full https:// URL and show no image otherwise.",
                       "Use the absolute URL, e.g. https://yoursite.com/og.png.", evidence=oi["given"]))
        if not oi["status"] or oi["status"] >= 400:
            f.append(F("OG_IMAGE_BROKEN", "critical", "share", "The share image doesn't load", "Shared links show no image.", "Fix the og:image URL.", evidence=oi["url"]))
        elif oi.get("dims") and (oi["dims"][0] < 1200 or oi["dims"][1] < 600):
            f.append(F("OG_IMAGE_SMALL", "polish", "share", f"Share image is {oi['dims'][0]}×{oi['dims'][1]}", "LinkedIn shows small images as a thumbnail instead of a big card.",
                       "Use 1200×627 (or 1200×630)."))
        if (oi.get("bytes") or 0) > 5_000_000:
            f.append(F("OG_IMAGE_HEAVY", "polish", "share", "Share image is over 5 MB", "LinkedIn skips images over 5 MB.", "Compress it (under 1 MB is plenty)."))
    # --- links
    broken_int = [(u, v) for u, v in (c.get("links") or {}).get("internal", {}).items() if isinstance(v.get("status"), int) and v["status"] >= 400]
    home_url = home.get("url") if home else None
    for u, v in broken_int[:15]:
        # 🔴 when the home page links to it or the problem is widespread; one deep link is 🟡.
        sev = "critical" if (home_url in (v.get("from") or []) or len(broken_int) >= 3) else "warn"
        f.append(F("BROKEN_INTERNAL", sev, "links", f"Broken link to {urllib.parse.urlsplit(u).path or '/'} ({v['status']})",
                   "Visitors who click it hit an error page.", "Fix or remove the link.", where=(v.get("from") or [None])[0], evidence=u))
    dead_dns = re.compile(r"Name or service not known|nodename nor servname|getaddrinfo failed|No address associated|NXDOMAIN", re.I)
    broken_ext, unverifiable = [], []
    for u, v in (c.get("links") or {}).get("external", {}).items():
        st, err = v.get("status"), v.get("error") or ""
        if isinstance(st, int) and st in (404, 410):
            broken_ext.append((u, v, str(st)))
        elif isinstance(st, int) and st >= 500:
            broken_ext.append((u, v, f"{st}, server error"))
        elif st is None and dead_dns.search(err):
            broken_ext.append((u, v, "domain doesn't exist"))
        elif st is None and err:
            unverifiable.append(u)
    for u, v, why in broken_ext[:15]:
        f.append(F("BROKEN_EXTERNAL", "warn", "links", f"Broken outside link ({why})", "Clicking it goes nowhere, which looks neglected.",
                   "Update or remove it.", where=(v.get("from") or [None])[0], evidence=u))
    if unverifiable:
        c.setdefault("notes", []).append(f"{len(unverifiable)} outside link(s) couldn't be checked (timed out or blocked from here), e.g. {unverifiable[0]}. "
                                         "That isn't proof they're broken; open one to be sure.")
    # --- images
    no_alt = [(u, v) for u, v in (c.get("images") or {}).items() if v.get("alt") is None]
    if no_alt:
        f.append(F("IMG_NO_ALT", "warn", "accessibility", f"{len(no_alt)} image(s) without alt text",
                   "Screen readers say nothing useful, and search engines can't tell what the images show.",
                   "Add alt text describing each image (alt=\"\" for purely decorative ones).", where=no_alt[0][1]["pages"][0], evidence=no_alt[0][0]))
    own_site = lambda u: site_key(urllib.parse.urlsplit(u).netloc) == site_key(host)
    broken_imgs = [(u, v) for u, v in (c.get("images") or {}).items() if isinstance(v.get("status"), int) and v["status"] >= 400
                   and (own_site(u) or v["status"] in (404, 410))]
    blocked_imgs = [u for u, v in (c.get("images") or {}).items() if not own_site(u) and v.get("status") in (401, 403, 429)]
    if blocked_imgs:
        c.setdefault("notes", []).append(f"{len(blocked_imgs)} image(s) from other sites refused this checker (e.g. {blocked_imgs[0]}); browsers usually get them fine.")
    if broken_imgs:
        f.append(F("BROKEN_IMAGES", "critical" if any(own_site(u) for u, _ in broken_imgs) else "warn", "visual", f"{len(broken_imgs)} image(s) don't load", "Visitors see an empty box or a broken-image icon.",
                   "Fix the image paths (check capitals and the folder), or remove the images.", where=broken_imgs[0][1]["pages"][0], evidence=broken_imgs[0][0]))
    heavy = sorted([(u, v) for u, v in (c.get("images") or {}).items() if (v.get("bytes") or 0) > 400_000], key=lambda x: -x[1]["bytes"])
    if heavy:
        biggest = heavy[0]
        f.append(F("HEAVY_IMAGES", "warn" if biggest[1]["bytes"] > 1_000_000 else "polish", "speed",
                   f"{len(heavy)} image(s) over 400 KB (largest {biggest[1]['bytes'] // 1024} KB)", "Large images are the most common reason pages load slowly on phones.",
                   "Resize to the size shown and convert to WebP/AVIF (e.g. squoosh.app); lazy-load images below the first screen.",
                   where=biggest[1]["pages"][0], evidence=biggest[0]))
    no_dims = [u for u, v in (c.get("images") or {}).items() if not (v.get("width") and v.get("height"))]
    if len(no_dims) >= 3:
        f.append(F("IMG_NO_DIMENSIONS", "polish", "speed", f"{len(no_dims)} images without width/height", "The page jumps around as images load (layout shift).",
                   "Set width and height (or a CSS aspect-ratio) on images."))
    # --- slow server
    if (c.get("home_seconds") or 0) > 2.5:
        f.append(F("SLOW_SERVER", "warn", "speed", f"The home page took {c['home_seconds']} s to arrive", "Everything else waits for this first response.",
                   "Check for cold starts (sleeping free tiers), slow server-side rendering, or a far-away region; cache or serve statically."))
    # --- freshness signal (footer year)
    years = sorted({y for p in pages for y in p.get("years", [])})
    this_year = date.today().year
    if years and max(years) < this_year - 1:
        f.append(F("STALE_COPYRIGHT", "polish", "story", f"Footer says © {max(years)}", "Visitors read an old year as \"this site isn't maintained\".",
                   "Show the current year (or generate it)."))
    # --- redirects
    if len(c.get("redirects") or []) > 2:
        f.append(F("REDIRECT_CHAIN", "polish", "speed", f"{len(c['redirects'])} redirects before the home page", "Each hop adds a round trip.",
                   "Point links and the domain straight at the final URL."))
    return group(f)


GROUPABLE = {"LONG_TITLE", "NO_DESCRIPTION", "DESCRIPTION_LENGTH", "NO_H1", "MANY_H1", "NOINDEX", "NO_TITLE"}


def group(findings):
    """One finding per rule for per-page issues: 'on N pages', with the pages listed."""
    out, by = [], {}
    order = {"critical": 0, "warn": 1, "polish": 2}
    for x in sorted(findings, key=lambda x: order[x["severity"]]):
        if x["rule"] in GROUPABLE:
            by.setdefault((x["rule"],), []).append(x)
        else:
            out.append(x)
    for (rule,), xs in by.items():
        if len(xs) == 1:
            out.append(xs[0])
            continue
        first = dict(xs[0])
        first["title"] = re.sub(r"^Meta description is \d+ characters$", "Meta descriptions outside 50–170 characters", first["title"])
        first["title"] = re.sub(r"^Title is \d+ characters$", "Titles over 65 characters", first["title"])
        first["title"] += f" (on {len(xs)} pages)"
        first["pages"] = [x["where"] for x in xs]
        first["evidence"] = xs[0].get("evidence")
        out.append(first)
    order = {"critical": 0, "warn": 1, "polish": 2}
    out.sort(key=lambda x: order[x["severity"]])
    return out


def summary(c):
    if c.get("fatal"):
        return c["fatal"]
    pages = c["pages"]
    ints = c["links"]["internal"]
    exts = c["links"]["external"]
    lines = [f"{c['final_url']} · {len(pages)} page(s) crawled · {len(ints)} internal links · {len(exts)} outside links · {len(c['images'])} images",
             f"robots.txt: {'yes' if c['robots']['present'] else 'no'} · sitemap: {c['sitemap']['url'] or 'no'} · http→https: {c['http_redirects_to_https']}"
             f" · home: {c['home_seconds']} s · server: {c.get('server') or '?'}"]
    home = pages[0] if pages else {}
    lines.append(f"Home title: {home.get('title')!r} · description: {(home.get('description') or '')[:80]!r} · text before JS: {home.get('text_chars')} chars")
    lines.append(f"Findings: {len(c['findings'])}")
    for x in c["findings"]:
        lines.append(f"  {SEV[x['severity']]} {x['area']:<13} {x['title'][:100]}")
    for n in c["notes"]:
        lines.append(f"Note: {n}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--pages", type=int, default=30)
    ap.add_argument("--delay", type=float, default=0.6)
    ap.add_argument("--no-external", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    c = crawl(a.url, max_pages=a.pages, delay=a.delay, check_external=not a.no_external)
    host = re.sub(r"[^\w.-]", "_", urllib.parse.urlsplit(a.url if "://" in a.url else "https://" + a.url).netloc)
    out = a.out or os.path.join(tempfile.gettempdir(), f"website-audit-{host}", "crawl.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as fh:
        json.dump(c, fh, indent=1, ensure_ascii=False)
    if not a.quiet:
        print(summary(c))
        print(f"\nWrote {out}")
    if c.get("fatal"):
        sys.exit(2)


if __name__ == "__main__":
    main()
