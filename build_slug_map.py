#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_slug_map.py — 预取全部国家页，建立 slug → (code, name, 银行数) 映射

只跑一次（约 2 分钟）。产出 data/slug_map.json，
供后续按缺口排序 / 断点续跑 / 覆盖率统计使用。
"""
import json, os, re, time
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
PAGES = os.path.join(DATA, "all_country_pages.txt")
OUT = os.path.join(DATA, "slug_map.json")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

GLOBAL_SLICES = ["credit-card", "debit-card", "charge-card"]
BANK_RE = re.compile(r'href="(/{0,1}[a-z0-9\-_]+-bin-list-bank)"')
CTRY_RE = re.compile(r"Flag\|Code\|Name\|Numeric\|Latitude\|Longitude\|"
                     r"([A-Z]{2})\|([^|]+)\|(\d{3})\|(-?\d+\.?\d*)\|(-?\d+\.?\d*)")

FALLBACK = {
    "aland-islands": "AX", "caribbean-netherlands": "BQ", "curacao": "CW",
    "saint-barthelemy": "BL", "saint-martin-france": "MF",
    "saint-martin-pays-bas": "SX", "south-sudan": "SS",
    "united-states-minor-outlying-islands": "UM", "european-union": "EU",
}


def fetch(url, timeout=25, retries=2):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            time.sleep(2 * (i + 1))
    return None


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    return re.sub(r"(\s*\|\s*)+", "|", unescape(t))


def main():
    pages = [l.strip() for l in open(PAGES, encoding="utf-8") if l.strip()]
    pages += GLOBAL_SLICES
    out = {}
    t0 = time.time()
    for i, p in enumerate(pages, 1):
        html = fetch(f"{BASE}/{p}-bin-list")
        if not html:
            print(f"  [miss] {p}")
            continue
        m = CTRY_RE.search(tokens(html))
        cc = m.group(1) if m else FALLBACK.get(p, "")
        name = m.group(2).strip() if m else ""
        banks = BANK_RE.findall(html)
        out[p] = {"cc": cc, "name": name, "banks": len(set(banks))}
        if i % 25 == 0:
            print(f"  {i}/{len(pages)}  {time.time()-t0:.0f}s")
        time.sleep(0.25)

    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    have_cc = sum(1 for v in out.values() if v["cc"])
    total_banks = sum(v["banks"] for v in out.values())
    print(f"\n写入 {OUT}")
    print(f"  {len(out)} 个页面，{have_cc} 个有国家码，共 {total_banks:,} 家银行链接")


if __name__ == "__main__":
    main()