#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_intl2.py — 走四维切片，把国际卡段抓全

freebinchecker 的分页真相（实测确认）：
  任意列表页只输出 **70 条/页**，`?page=` 参数无效；
  唯一翻页方式是**下钻维度切片**，四种路由：
    /{country}-bin-list                                 国家层（列银行+计数）
    /{country}_{bank}-bin-list-bank                     银行层
    /{country}-{SCHEME}-bin-list-scheme                 国家 × 卡组织
    /{country}-{type}-bin-list-type                     国家 × 卡种
    /{country}_{brand}-bin-list-brand                   国家 × 卡产品
  每种切片各出 70 条，组合起来才能拼出全量。

策略：BFS 扩展切片 → 每页解析 → 入库 → 记录已抓路径（断点续跑）
"""
import os, re, sys, time, json, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
SEEN = os.path.join(HERE, "data", "intl2_seen.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

COUNTRIES = {
 "united-states": "US", "united-kingdom": "GB", "japan": "JP",
 "germany": "DE", "france": "FR", "hong-kong": "HK", "taiwan": "TW",
 "singapore": "SG", "south-korea": "KR", "india": "IN", "brazil": "BR",
 "russian-federation": "RU", "australia": "AU", "canada": "CA",
 "mexico": "MX", "spain": "ES", "italy": "IT", "the-netherlands": "NL",
 "turkey": "TR", "indonesia": "ID", "thailand": "TH", "vietnam": "VN",
 "malaysia": "MY", "philippines": "PH", "united-arab-emirates": "AE",
 "saudi-arabia": "SA", "south-africa": "ZA", "nigeria": "NG",
 "argentina": "AR", "chile": "CL", "poland": "PL", "sweden": "SE",
 "switzerland": "CH", "austria": "AT", "belgium": "BE", "ireland": "IE",
 "new-zealand": "NZ", "israel": "IL", "norway": "NO", "denmark": "DK",
 "finland": "FI", "portugal": "PT", "greece": "GR", "czech-republic": "CZ",
 "hungary": "HU", "romania": "RO", "ukraine": "UA", "egypt": "EG",
 "kenya": "KE", "morocco": "MA", "pakistan": "PK", "bangladesh": "BD",
 "colombia": "CO", "peru": "PE", "uruguay": "UY",
}

# 任一页面里出现的可下钻链接
DRILL_RE = re.compile(
    r'<a[^>]+href="(/([a-z0-9\-]+)-(bin-list-scheme|bin-list-type))"[^>]*>'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)
DRILL_BRAND_RE = re.compile(
    r'<a[^>]+href="(/([a-z0-9\-]+)_([a-z0-9\-]+)-bin-list-brand)"[^>]*>'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)
BANK_RE = re.compile(
    r'<a target="_blank" href="(/([a-z0-9\-]+)-bin-list-bank)">'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)


def fetch(url, timeout=30, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "error code: 1015" in raw or "Just a moment" in raw:
                time.sleep(60 * (i + 1))
                return None
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_bins(html):
    out = []
    for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
        cells = [clean(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) < 4:
            continue
        b = cells[0]
        if not re.fullmatch(r"\d{6,10}", b):
            continue
        out.append((b, cells[1].upper(), cells[2].lower(), cells[3].upper()))
    return out


def discover(html, cc):
    """从页面抽取所有可下钻路由。"""
    found = []
    for m in DRILL_RE.finditer(html):
        found.append(m.group(1))
    for m in DRILL_BRAND_RE.finditer(html):
        found.append(m.group(1))
    for m in BANK_RE.finditer(html):
        found.append(m.group(1))
    return found


def load_seen():
    if os.path.exists(SEEN):
        return set(l.strip() for l in open(SEEN, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.6)
    ap.add_argument("--country")
    ap.add_argument("--max-pages", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    countries = ({a.country: COUNTRIES.get(a.country, "")}
                 if a.country else COUNTRIES)

    conn = sqlite3.connect(DB)
    seen = load_seen()
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"起始库内 {before} 条，已抓路由 {len(seen)}")

    total_new = 0
    pages = 0
    for cpage, cc in countries.items():
        root = f"/{cpage}-bin-list"
        queue = deque([root])
        local_seen = set()
        print(f"\n=== {cpage} ({cc}) ===")
        while queue:
            path = queue.popleft()
            if path in local_seen:
                continue
            local_seen.add(path)
            if path in seen:
                continue
            if a.max_pages and pages >= a.max_pages:
                break
            html = fetch(BASE + path)
            pages += 1
            if not html:
                continue
            rows = parse_bins(html)
            for b, net, ct, lv in rows:
                conn.execute("""
                  INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,
                                   brand,country_code,source,harvested_at)
                  VALUES (?,?,?,?,?,?,?,?,'fbc-intl2',datetime('now'))
                  ON CONFLICT(bin) DO UPDATE SET
                    network=COALESCE(NULLIF(excluded.network,''),bin.network),
                    card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
                    card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
                    country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code)
                """, (b, len(b), b, net, ct, lv, lv or None, cc))
                total_new += 1
            for d in discover(html, cc):
                if d not in local_seen:
                    queue.append(d)
            seen.add(path)
            if pages % 10 == 0:
                conn.commit()
                cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
                print(f"  页 {pages}  队列 {len(queue)}  库内 {cur}")
            time.sleep(a.delay)
        conn.commit()
        with open(SEEN, "a", encoding="utf-8") as f:
            for p in local_seen:
                f.write(p + "\n")

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n完成：处理 {pages} 页，写入 {total_new} 行，库内 {before} → {after}")
    conn.close()


if __name__ == "__main__":
    main()
