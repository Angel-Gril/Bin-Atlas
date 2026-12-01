#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_banks_all.py — 遍历全部国家的所有发卡行页

为什么这是最高价值的一步：
  每一页 `/{country}_{bank}-bin-list-bank` 同时给出
    ① 银行全名 / 官网 / 电话 / 城市
    ② 该行的全部 BIN（每页 70 条，比国家页更细）

上一轮只跑了 57 个国家的 7,656 家银行，就补出了 117,647 条银行名。
现在源站国家页已枚举到 257 个 → 预计还有 2 万家银行未被触碰。

国家码取自页面自身（CTRY_RE），无需映射表。

用法：
  python harvest_banks_all.py --limit-countries 5     # 试跑
  python harvest_banks_all.py                        # 全量
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "bin.db")
PAGES = os.path.join(DATA, "all_country_pages.txt")
PROG = os.path.join(DATA, "banks_all_seen.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

GLOBAL_SLICES = ["credit-card", "debit-card", "charge-card"]

BANK_RE = re.compile(
    r'<a target="_blank" href="(/[a-z0-9\-_]+-bin-list-bank)">'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)
CTRY_RE = re.compile(r"Flag\|Code\|Name\|Numeric\|Latitude\|Longitude\|"
                     r"([A-Z]{2})\|([^|]+)\|(\d{3})\|(-?\d+\.?\d*)\|(-?\d+\.?\d*)")
BANK_INFO_RE = re.compile(
    r"Name\|Website\|Phone\|City\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)")


def fetch(url, timeout=30, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "1015" in raw or "Just a moment" in raw:
                time.sleep(90); return None
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(4 * (i + 1))
        except Exception:
            time.sleep(4 * (i + 1))
    return None


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    t = unescape(t)
    return re.sub(r"(\s*\|\s*)+", "|", t)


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


def parse_bank_info(html):
    m = BANK_INFO_RE.search(tokens(html))
    if m:
        return {"bank_name": m.group(1).strip(), "bank_url": m.group(2).strip(),
                "bank_phone": m.group(3).strip(), "bank_city": m.group(4).strip()}
    return {}


def upsert(conn, rows, cc, bank, source):
    n = 0
    bn = (bank or {}).get("bank_name", "")
    bu = (bank or {}).get("bank_url", "")
    bp = (bank or {}).get("bank_phone", "")
    bc = (bank or {}).get("bank_city", "")
    for b, net, ct, lv in rows:
        conn.execute("""
          INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,brand,
                           country_code,bank_name,bank_url,bank_phone,bank_city,
                           source,harvested_at)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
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
        """, (b, len(b), b, net, ct, lv, lv or None, cc, bn, bu, bp, bc, source))
        n += 1
    return n


def load():
    if os.path.exists(PROG):
        return set(l.strip() for l in open(PROG, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-countries", type=int, default=0)
    ap.add_argument("--delay", type=float, default=0.4)
    a = ap.parse_args()

    pages = [l.strip() for l in open(PAGES, encoding="utf-8") if l.strip()]
    pages += GLOBAL_SLICES
    seen = load()
    conn = sqlite3.connect(DB)
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    before_bank = conn.execute(
        "SELECT COUNT(DISTINCT bank_name) FROM bin "
        "WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
    print(f"起始 {before} 条 | 去重银行 {before_bank} | 已抓银行页 {len(seen)}")

    grand = nb_total = 0
    for ci, page in enumerate(pages, 1):
        if a.limit_countries and ci > a.limit_countries:
            break
        html = fetch(f"{BASE}/{page}-bin-list")
        if not html:
            continue
        m = CTRY_RE.search(tokens(html))
        cc = m.group(1) if m else ""
        banks = BANK_RE.findall(html)
        todo = [(p, clean(n)) for p, n, _ in banks if p not in seen]
        if not todo:
            continue
        print(f"\n[{ci}/{len(pages)}] {page} ({cc}) — {len(todo)} 家待抓")

        nb = 0
        for i, (bpath, hint) in enumerate(todo, 1):
            bh = fetch(f"{BASE}{bpath}")
            if not bh:
                continue
            info = parse_bank_info(bh) or {"bank_name": hint}
            rows = parse_bins(bh)
            if rows:
                grand += upsert(conn, rows, cc, info, "fbc-bankall")
                nb += 1
                nb_total += 1
            seen.add(bpath)
            with open(PROG, "a", encoding="utf-8") as f:
                f.write(bpath + "\n")
            if i % 40 == 0:
                conn.commit()
                cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
                print(f"   {i}/{len(todo)} 库内{cur}")
            time.sleep(a.delay)

        conn.commit()
        print(f"   → {page}: 银行 {nb} 家")

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    after_bank = conn.execute(
        "SELECT COUNT(DISTINCT bank_name) FROM bin "
        "WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
    print(f"\n完成：+{after-before} 条，库内 {after}")
    print(f"银行页 {nb_total} 个 | 去重银行 {before_bank} → {after_bank}")
    conn.close()


if __name__ == "__main__":
    main()

