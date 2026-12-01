#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_banks_prio.py — 真实按缺口排序的并发银行采集

修掉的 bug：
  上一版用 slug（如 barbados）去查 country_code 缺口表（如 BB），键不同永远得 0，
  于是退化成字母序，跑的都是小国。

修法：
  从库内 source 字段反查 slug → country_code
  （source 形如 'fbc-country:barbados'，配合该行的 country_code 即可建立映射）

排序依据：该国「缺 bank_name 的 BIN 数」降序。

用法：
  python harvest_banks_prio.py --top 15
  python harvest_banks_prio.py
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
import concurrent.futures as cf
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "bin.db")
PAGES = os.path.join(DATA, "all_country_pages.txt")
PROG = os.path.join(DATA, "banks_all_seen.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

BANK_RE = re.compile(
    r'<a target="_blank" href="(/[a-z0-9\-_]+-bin-list-bank)">'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)
CTRY_RE = re.compile(r"Flag\|Code\|Name\|Numeric\|Latitude\|Longitude\|"
                     r"([A-Z]{2})\|([^|]+)\|(\d{3})\|(-?\d+\.?\d*)\|(-?\d+\.?\d*)")
BANK_INFO_RE = re.compile(
    r"Name\|Website\|Phone\|City\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)")


def fetch(url, timeout=25, retries=2):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "error code: 1015" in raw or "Just a moment..." in raw:
                time.sleep(60); return None
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    return re.sub(r"(\s*\|\s*)+", "|", unescape(t))


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_bins(html):
    out = []
    for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
        cells = [clean(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) < 4:
            continue
        b = cells[0]
        if re.fullmatch(r"\d{6,10}", b):
            out.append((b, cells[1].upper(), cells[2].lower(), cells[3].upper()))
    return out


def parse_bank_info(html):
    m = BANK_INFO_RE.search(tokens(html))
    if m:
        return (m.group(1).strip(), m.group(2).strip(),
                m.group(3).strip(), m.group(4).strip())
    return None


def fetch_bank(path):
    html = fetch(BASE + path)
    if not html:
        return (path, None, [])
    return (path, parse_bank_info(html), parse_bins(html))


SQL = """
INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,brand,
                 country_code,bank_name,bank_url,bank_phone,bank_city,
                 source,harvested_at)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'fbc-bankprio',datetime('now'))
ON CONFLICT(bin) DO UPDATE SET
  network=COALESCE(NULLIF(excluded.network,''),bin.network),
  card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
  card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
  brand=COALESCE(NULLIF(excluded.brand,''),bin.brand),
  country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code),
  bank_name=COALESCE(NULLIF(bin.bank_name,''),NULLIF(excluded.bank_name,'')),
  bank_url=COALESCE(NULLIF(bin.bank_url,''),NULLIF(excluded.bank_url,'')),
  bank_phone=COALESCE(NULLIF(bin.bank_phone,''),NULLIF(excluded.bank_phone,'')),
  bank_city=COALESCE(NULLIF(bin.bank_city,''),NULLIF(excluded.bank_city,''))
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--delay", type=float, default=0.1)
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    seen = set()
    if os.path.exists(PROG):
        seen = set(l.strip() for l in open(PROG, encoding="utf-8") if l.strip())

    # ---- slug → country_code（读预取的 slug_map.json）----
    import json
    smap = json.load(open(os.path.join(DATA, "slug_map.json"), encoding="utf-8"))
    slug2cc = {k: v["cc"] for k, v in smap.items() if v.get("cc")}

    # ---- 每国缺口 ----
    gap = dict(conn.execute("""
        SELECT country_code, COUNT(*) FROM bin
        WHERE (bank_name IS NULL OR bank_name='')
          AND country_code IS NOT NULL AND country_code!=''
        GROUP BY country_code""").fetchall())

    pages = [l.strip() for l in open(PAGES, encoding="utf-8") if l.strip()]
    ranked = sorted(pages, key=lambda p: -gap.get(slug2cc.get(p, ""), 0))

    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"起始 {before} 条 | 已抓银行页 {len(seen)} | slug→cc 映射 {len(slug2cc)}")
    print("缺口 TOP10:",
          [(p, slug2cc.get(p, "?"), gap.get(slug2cc.get(p, ""), 0))
           for p in ranked[:10]])

    done_c = grand = 0
    for page in ranked:
        if a.top and done_c >= a.top:
            break
        html = fetch(f"{BASE}/{page}-bin-list")
        if not html:
            continue
        m = CTRY_RE.search(tokens(html))
        cc = m.group(1) if m else slug2cc.get(page, "")
        banks = BANK_RE.findall(html)
        todo = [p for p, _, _ in banks if p not in seen]
        if not todo:
            continue
        done_c += 1
        print(f"\n[{done_c}] {page} ({cc}) 缺口 {gap.get(cc,0)} 待抓 {len(todo)} 家")

        t0 = time.time()
        nb = 0
        with cf.ThreadPoolExecutor(a.workers) as ex:
            batch = []
            for fut in cf.as_completed({ex.submit(fetch_bank, p): p for p in todo}):
                path, info, rows = fut.result()
                seen.add(path)
                if not rows:
                    continue
                bn, bu, bp, bc = info if info else ("", "", "", "")
                for b, net, ct, lv in rows:
                    batch.append((b, len(b), b, net, ct, lv, lv or None,
                                  cc, bn, bu, bp, bc))
                nb += 1
                if len(batch) >= 1400:
                    conn.executemany(SQL, batch); grand += len(batch); batch = []
            if batch:
                conn.executemany(SQL, batch); grand += len(batch)
        conn.commit()
        with open(PROG, "a", encoding="utf-8") as f:
            for p in todo:
                f.write(p + "\n")
        el = time.time() - t0
        withbank = conn.execute(
            "SELECT COUNT(*) FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
        cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
        print(f"   → 银行 {nb} 家，{el:.0f}s（{len(todo)/max(el,1):.2f}/s）"
              f"库内 {cur} 带名 {withbank} ({withbank*100.0/cur:.1f}%)")
        time.sleep(a.delay)

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    withbank = conn.execute(
        "SELECT COUNT(*) FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
    print(f"\n完成：{before} → {after}（+{after-before}）")
    print(f"带银行名 {withbank} = {withbank*100.0/after:.1f}%")
    conn.close()


if __name__ == "__main__":
    main()
