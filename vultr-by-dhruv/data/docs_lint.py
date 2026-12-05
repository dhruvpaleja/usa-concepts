"""Vultr Docs freshness lint (unsolicited concept by Dhruv Paleja).
Reads the public sitemap + public /v2/os list, fetches OS-specific guides,
flags: prerequisite OS no longer offered, apt-key, docker-compose v1, python2.
Usage: python docs_lint.py  -> scan.json, exit 1 if any guide targets a retired OS"""
import re, json, html, time, urllib.request, concurrent.futures as cf
UA = {"User-Agent": "Mozilla/5.0 (docs-lint concept)"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf8", "replace")
offered = [o["name"] for o in json.loads(get("https://api.vultr.com/v2/os?per_page=500"))["os"]]
idx = get("https://docs.vultr.com/sitemap.xml")
urls = []
for sm in re.findall(r"<loc>([^<]+)", idx):
    urls += re.findall(r"<loc>([^<]+)", get(sm))
OSRX = re.compile(r"(ubuntu|debian|centos|fedora|rocky-linux|almalinux|freebsd|opensuse|openbsd)-?(\d{1,4})(?:-(\d+))?")
cands = [u for u in urls if OSRX.search(u.rsplit("/", 1)[-1])]
def norm(fam, a, b):
    fam = {"rocky-linux": "Rocky Linux", "almalinux": "AlmaLinux", "freebsd": "FreeBSD", "openbsd": "OpenBSD",
           "opensuse": "openSUSE", "centos": "CentOS"}.get(fam, fam.capitalize())
    if fam == "Ubuntu":
        if len(a) == 4: a, b = a[:2], a[2:]
        return f"Ubuntu {a}.{b or '04'}"
    if fam == "OpenBSD": return f"OpenBSD {a}.{b or '0'}"
    return f"{fam} {a}"
def is_offered(v):
    if v.startswith("CentOS"):
        return any(v.split()[1] + " Stream" in o for o in offered)
    if v.startswith("Ubuntu") or v.startswith("OpenBSD"):
        return any(o.startswith(v + " ") or o == v for o in offered)
    return any(o.startswith(v + " ") for o in offered)
def scan(u):
    try:
        raw = get(u)
    except Exception as e:
        return {"url": u, "err": str(e)}
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    title = re.search(r"<title>(.*?)</title>", raw, re.S)
    upd = re.search(r"Updated (\d{1,2} \w+ \d{4})", t)
    m = OSRX.search(u.rsplit("/", 1)[-1])
    os_v = norm(*m.groups())
    pre = re.search(r"Prerequisites (.{0,220})", t[t.find("Introduction"):] if "Introduction" in t else t)
    body = raw
    return {"url": u, "title": html.unescape(title.group(1)).replace(" | Vultr Docs", "").strip() if title else u,
            "updated": upd.group(1) if upd else None, "os": os_v, "offered": is_offered(os_v),
            "upgrade_guide": "upgrade" in u, "prereq": pre.group(1).split(". ")[0] if pre else None,
            "apt_key": "apt-key add" in body, "compose_v1": bool(re.search(r"\$ (sudo )?docker-compose ", t)),
            "python2": bool(re.search(r"\bpython2(\.7)?\b", t))}
out = []
with cf.ThreadPoolExecutor(4) as ex:
    for r in ex.map(scan, cands):
        out.append(r); time.sleep(0.05)
json.dump({"scanned_at": time.strftime("%Y-%m-%d %H:%M"), "sitemap_urls": len(urls), "offered": offered,
           "results": out}, open("scan.json", "w"), indent=1)
dead = sum(1 for r in out if not r.get("offered", True) and not r.get("upgrade_guide"))
print(len(urls), len(cands), dead)
raise SystemExit(1 if dead else 0)
