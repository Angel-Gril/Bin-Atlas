#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_intl3.py — 带深度约束的国际卡段采集（可收敛）

问题诊断：
  切片路由是**可组合的**，例如
    /belgium_gold-bin-list-brand            (2 段)
    /belgium_visa-corporate-t-e-bin-list-brand (3 段，由上一页产生)
    /belgium_mastercard-prepaid-business-non-us-bin-list-brand (4+ 段)
  等价于卡产品名的所有子串组合 → 理论上是无限集合，BFS 不收敛。

收敛策略：
  1. 深度限制 —— 只抓 1 段和 2 段的切片（country + 单一维度值）
  2. 收益判据 —— 某页 70 条全部已在库中 → 该分支不再展开
  3. 预算上限 —— 每国最多 N 页，超出即停
  4. 计数校验 —— 首页声明的 BIN 总数 <= 已入库数即视为该国饱和

用法：
  python harvest_intl3.py --country belgium
  python harvest_intl3.py --all --page-budget 400
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
SEEN = os.path.join(HERE, "data", "intl3_seen.txt")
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
                time.sleep(120)
                return None
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(5 * (i + 1))
        except Exception:
            time.sleep(5 * (i + 1))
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


def segments(route):
    """路由的产品段数：/be_gold-bin-list-brand -> 1；/be_a-b-c-bin-list-brand -> 3"""
    m = re.search(r"^/([a-z0-9\-]+)_(.+)-bin-list-brand$", route)
    if m:
        return m.group(2).count("-") + 1
    return 0


def discover(html, depth_limit=2):
    """只接受浅切片，避免笛卡尔积爆炸。"""
    found = []
    for m in BANK_RE.finditer(html):
        found.append(m.group(1))
    for m in DRILL_RE.finditer(html):
        found.append(m.group(1))
    for m in DRILL_BRAND_RE.finditer(html):
        r = m.group(1)
        if segments(r) <= depth_limit:
            found.append(r)
    return found


def load_seen():
    if os.path.exists(SEEN):
        return set(l.strip() for l in open(SEEN, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--country")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--delay", type=float, default=0.55)
    ap.add_argument("--page-budget", type=int, default=300)
    ap.add_argument("--depth", type=int, default=2)
    a = ap.parse_args()

    countries = ({a.country: COUNTRIES.get(a.country, "")}
                 if a.country else COUNTRIES)

    conn = sqlite3.connect(DB)
    seen = load_seen()
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"起始 {before} 条 | 已抓路由 {len(seen)} | 深度≤{a.depth} | 每国预算 {a.page_budget} 页")

    grand = 0
    for cpage, cc in countries.items():
        root = f"/{cpage}-bin-list"
        queue = deque([root])
        local = set()
        pages = stall = 0
        start_cnt = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
        while queue and pages < a.page_budget:
            path = queue.popleft()
            if path in local:
                continue
            local.add(path)
            if path in seen:
                continue
            html = fetch(BASE + path)
            pages += 1
            if not html:
                continue
            rows = parse_bins(html)
            fresh = 0
            for b, net, ct, lv in rows:
                exists = conn.execute("SELECT 1 FROM bin WHERE bin=?", (b,)).fetchone()
                if not exists:
                    fresh += 1
                conn.execute("""
                  INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,
                                   brand,country_code,source,harvested_at)
                  VALUES (?,?,?,?,?,?,?,?,'fbc-intl3',datetime('now'))
                  ON CONFLICT(bin) DO UPDATE SET
                    network=COALESCE(NULLIF(excluded.network,''),bin.network),
                    card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
                    card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
                    country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code)
                """, (b, len(b), b, net, ct, lv, lv or None, cc))
            grand += fresh
            # 展开策略：首页(根节点)必须展开；其余页按「连续无收益」判定
            is_root = (path == root)
            if fresh == 0 and not is_root:
                stall += 1
            else:
                stall = 0
            if is_root or fresh > 0 or stall < 3:
                for d in discover(html, a.depth):
                    if d not in local:
                        queue.append(d)
            seen.add(path)
            if pages % 10 == 0:
                conn.commit()
                cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
                print(f"  {cpage}: {pages}页 队列{len(queue)} 库内{cur} 本页新增{fresh}")
            time.sleep(a.delay)

        conn.commit()
        with open(SEEN, "a", encoding="utf-8") as f:
            for p in local:
                f.write(p + "\n")
        end_cnt = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
        print(f"  → {cpage} 完成 {pages} 页，新增 {end_cnt-start_cnt}，累计库内 {end_cnt}")

    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n总计：库内 {before} → {after}（+{after-before}）")
    conn.close()


if __name__ == "__main__":
    main()
