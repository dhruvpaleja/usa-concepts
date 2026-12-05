#!/usr/bin/env python3
"""publish_qa.py - a pre-publish QA gate for automated content pipelines.

Run it on a staging URL or a local HTML file before a post goes live.
It fails (exit 1) on anything that would hurt the page in search or read as
obvious AI copy, so a pipeline can stop the publish instead of fixing it later.

    python publish_qa.py https://staging.example.com/post/  [--links] [--json]
    python publish_qa.py draft.html

Checks: title and meta description length, one H1, canonical, JSON-LD that
parses, images without alt, thin content, heading order, AI-sounding phrases
and dash density, and (with --links) broken links.

Standard library only. Concept by Dhruv Paleja, not affiliated with Search Atlas.
"""
import json, re, sys, html, urllib.request, urllib.error
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

UA = "Mozilla/5.0 (publish-qa; +https://dhruvpaleja.vercel.app)"

# Phrases editors flag as machine-written. Keep the list short and specific:
# false positives make people ignore a QA gate.
AI_PHRASES = [
    "delve", "in today's fast-paced", "in today's digital", "it's important to note",
    "it is important to note", "in the ever-evolving", "ever-changing landscape",
    "navigate the complexities", "unlock the power", "unlock the potential",
    "elevate your", "a testament to", "tapestry", "game-changer", "game changer",
    "seamlessly", "embark on", "look no further", "in conclusion,", "dive deep",
    "harness the power", "revolutionize", "supercharge", "plays a crucial role",
    "plays a pivotal role", "whether you're a", "let's dive in", "furthermore,",
    "moreover,", "in this article, we will",
]


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""; self._in = None; self.meta = {}; self.canon = None
        self.h = []; self.imgs_no_alt = 0; self.imgs = 0; self.links = []
        self.ld = []; self.text = []; self._skip = 0; self._htext = ""
        self.robots = ""

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
            if tag == "script" and a.get("type") == "application/ld+json":
                self._in = "ld"; self.ld.append("")
            return
        if tag == "title": self._in = "title"
        elif tag == "meta":
            n = (a.get("name") or a.get("property") or "").lower()
            if n: self.meta[n] = a.get("content") or ""
        elif tag == "link" and "canonical" in (a.get("rel") or "").lower():
            self.canon = a.get("href")
        elif re.fullmatch(r"h[1-6]", tag):
            self._in = tag; self._htext = ""
        elif tag == "img":
            self.imgs += 1
            if not (a.get("alt") or "").strip(): self.imgs_no_alt += 1
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip = max(0, self._skip - 1)
            if self._in == "ld": self._in = None
            return
        if tag == "title" and self._in == "title": self._in = None
        if re.fullmatch(r"h[1-6]", tag) and self._in == tag:
            self.h.append((int(tag[1]), self._htext.strip())); self._in = None

    def handle_data(self, d):
        if self._in == "ld": self.ld[-1] += d; return
        if self._skip: return
        if self._in == "title": self.title += d
        elif self._in and self._in.startswith("h"): self._htext += d
        self.text.append(d)


def fetch(src):
    if re.match(r"https?://", src):
        req = urllib.request.Request(src, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
    return open(src, encoding="utf-8").read()


def status(url):
    """HEAD first; on any error retry with GET and a browser UA (many sites
    refuse HEAD or bot UAs, which would be false 'broken link' alarms)."""
    ua_list = [UA, "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"]
    last = 0
    for method, ua in (("HEAD", UA), ("GET", ua_list[1])):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status
        except urllib.error.HTTPError as e:
            last = e.code
        except Exception:
            last = 0
    return last


def check(src, links=False):
    p = Page(); p.feed(fetch(src))
    body = re.sub(r"\s+", " ", " ".join(p.text))
    words = len(re.findall(r"[A-Za-z']+", body))
    low = body.lower()
    out = []  # (level, check, detail)

    def add(level, name, detail): out.append((level, name, detail))

    t = html.unescape(p.title.strip())
    if not t: add("FAIL", "title", "missing")
    elif not 30 <= len(t) <= 65: add("WARN", "title", f"{len(t)} chars (aim 30-65): {t}")
    d = p.meta.get("description", "")
    if not d: add("FAIL", "meta description", "missing")
    elif not 70 <= len(d) <= 160: add("WARN", "meta description", f"{len(d)} chars (aim 70-160)")
    h1 = [x for x in p.h if x[0] == 1]
    if len(h1) != 1: add("FAIL", "h1", f"{len(h1)} H1 tags (want exactly 1)")
    jumps = [f"H{a[0]}->H{b[0]}" for a, b in zip(p.h, p.h[1:]) if b[0] > a[0] + 1]
    if jumps: add("WARN", "heading order", f"skipped levels: {', '.join(sorted(set(jumps)))}")
    if not p.canon: add("FAIL", "canonical", "missing")
    if "noindex" in p.meta.get("robots", "").lower(): add("FAIL", "robots", "page is noindex")
    bad_ld = 0
    for block in p.ld:
        try: json.loads(block)
        except Exception: bad_ld += 1
    if not p.ld: add("WARN", "schema", "no JSON-LD")
    elif bad_ld: add("FAIL", "schema", f"{bad_ld} JSON-LD block(s) do not parse")
    if p.imgs_no_alt: add("WARN", "image alt", f"{p.imgs_no_alt}/{p.imgs} images without alt")
    if words < 300: add("WARN", "thin content", f"{words} words")
    hits = {ph: low.count(ph) for ph in AI_PHRASES if ph in low}
    if hits:
        level = "FAIL" if sum(hits.values()) >= 4 else "WARN"
        add(level, "AI-sounding phrases", ", ".join(f'"{k}" x{v}' for k, v in sorted(hits.items(), key=lambda x: -x[1])))
    dashes = body.count("—")
    if words and dashes / words * 1000 > 6:
        add("WARN", "em dash density", f"{dashes} em dashes in {words} words")
    if links and re.match(r"https?://", src):
        base = src; seen = set(); broken = []
        for href in p.links:
            u = urljoin(base, href.split("#")[0])
            if not u.startswith("http") or u in seen: continue
            seen.add(u)
            if urlparse(u).netloc == "" : continue
            s = status(u)
            if s == 0 or s >= 400: broken.append(f"{s or 'DNS/timeout'} {u}")
        if broken: add("FAIL", "broken links", f"{len(broken)}: " + "; ".join(broken[:8]))
    return {"source": src, "title": t, "words": words, "issues": out,
            "pass": not any(l == "FAIL" for l, _, _ in out)}


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if not args: print(__doc__); return 2
    res = [check(a, links="--links" in argv) for a in args]
    if "--json" in argv: print(json.dumps(res, indent=2))
    else:
        for r in res:
            print(("PASS " if r["pass"] else "BLOCK ") + r["source"] + f"  ({r['words']} words)")
            for l, n, d in r["issues"]: print(f"  {l:4} {n}: {d}")
    return 0 if all(r["pass"] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
