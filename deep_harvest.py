#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
deep_harvest.py — 深度 3 挖矿（组合切片），带严格收益熔断

现状：深度≤2 的切片已全部抓完（germany 首页路由 0 条未抓，US 400 页预算新增 0）。
要继续提升只能放开到深度 3，但那意味着组合数暴涨。

本脚本的安全阀：
  · 队列上限 3000，超出即丢弃新路由（保已有进度不崩）
  · 连续 5 页零新增 → 该国立即终止
  · 全局页预算，防止无限跑
  · 每国独立计数并打印收益曲线，便于判断是否还值得继续

用法：
  python deep_harvest.py --country united-states --budget 300
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
SEEN = os.path.join(HERE, "data", "deep_seen.txt")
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


def seg_count(route):
    m = re.search(r"^/[a-z0-9\-]+_(.+)-bin-list-brand$", route)
    return (m.group(1).count("-") + 1) if m else 0


def discover(html, depth):
    out = []
    for m in BANK_RE.finditer(html):
        out.append(m.group(1))
    for m in DRILL_RE.finditer(html):
        out.append(m.group(1))
    for m in DRILL_BRAND_RE.finditer(html):
        r = m.group(1)
        if seg_count(r) <= depth:
            out.append(r)
    return out


def load(path):
    if os.path.exists(path):
        return set(l.strip() for l in open(path, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--country")
    ap.add_argument("--budget", type=int, default=250)
    ap.add_argument("--delay", type=float, default=0.4)
    ap.add_argument("--depth", type=int, default=3)
    ap.add_argument("--queue-cap", type=int, default=3000)
    ap.add_argument("--stall-stop", type=int, default=8)
    a = ap.parse_args()

    countries = ({a.country: COUNTRIES.get(a.country, "")}
                 if a.country else COUNTRIES)

    conn = sqlite3.connect(DB)
    seen = load(SEEN) | load(os.path.join(HERE, "data", "intl3_seen.txt"))
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]

    print(f"起始 {before} | 已知路由 {len(seen)} | 深度≤{a.depth} | "
          f"预算 {a.budget} 页 | 队列上限 {a.queue_cap}")
    print()

    grand = 0
    report = []
    for cpage, cc in countries.items():
        root = f"/{cpage}-bin-list"
        queue = deque([root])
        local = set()
        pages = fresh_total = stall = 0

        while queue and pages < a.budget:
            path = queue.popleft()
            if path in local:
                continue
            local.add(path)
            is_root = (path == root)
            # 根节点始终重抓（用于发现深度 3 的新路由），其余按 seen 跳过
            if path in seen and not is_root:
                continue

            html = fetch(BASE + path)
            pages += 1
            if not html:
                continue

            fresh = 0
            for b, net, ct, lv in parse_bins(html):
                hit = conn.execute("SELECT 1 FROM bin WHERE bin=?", (b,)).fetchone()
                if not hit:
                    fresh += 1
                conn.execute("""
                  INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,
                                   brand,country_code,source,harvested_at)
                  VALUES (?,?,?,?,?,?,?,?,'fbc-deep',datetime('now'))
                  ON CONFLICT(bin) DO UPDATE SET
                    network=COALESCE(NULLIF(excluded.network,''),bin.network),
                    card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
                    card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
                    country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code)
                """, (b, len(b), b, net, ct, lv, lv or None, cc))

            fresh_total += fresh
            grand += fresh
            stall = 0 if fresh else stall + 1

            if stall < a.stall_stop:
                for d in discover(html, a.depth):
                    if d not in local and len(queue) < a.queue_cap:
                        queue.append(d)

            seen.add(path)
            if pages % 25 == 0:
                conn.commit()
                cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
                print(f"  {cpage}: {pages}页 队列{len(queue)} 库内{cur} 本轮+{fresh_total}")

            if stall >= a.stall_stop:
                print(f"  {cpage}: 连续 {a.stall_stop} 页零新增，终止")
                break

            time.sleep(a.delay)

        conn.commit()
        with open(SEEN, "a", encoding="utf-8") as f:
            for p in local:
                f.write(p + "\n")
        report.append((cpage, pages, fresh_total))
        print(f"  → {cpage}: {pages}页 +{fresh_total}")

    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n{'国家':<22} {'页数':>6} {'新增':>7} {'产出率':>8}")
    print("-" * 46)
    for c, p, n in report:
        print(f"{c:<22} {p:>6} {n:>7} {n/max(p,1):>7.1f}/页")
    print("-" * 46)
    print(f"总计：{before} → {after}（+{after-before}）")
    conn.close()


if __name__ == "__main__":
    main()
