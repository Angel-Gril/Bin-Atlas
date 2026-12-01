#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_intl.py — 走「国家 → 银行 → BIN」三级树，全量抓国际卡段

对比原方案：
  旧：抓 /{country}-bin-list   每国仅得 70 行（页面顶部的 suffice 摘要）
  新：解析该国全部发卡行链接 → 逐个抓 /{country}_{bank}-bin-list-bank → 拿到真实全量

实测量级（单页可得的 BIN 数）：
  US 85,155 / UK 12,205 / JP 9,777 / DE 8,863 …

用法：
  python harvest_intl.py --country united-states --delay 0.5
  python harvest_intl.py --countries united-states,united-kingdom --delay 0.5
  python harvest_intl.py --list-only            # 只列出待抓规模
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
PROG = os.path.join(HERE, "data", "intl_progress.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

COUNTRIES = {
 "united-states": "US", "united-kingdom": "GB", "japan": "JP",
 "germany": "DE", "france": "FR", "china": "CN", "hong-kong": "HK",
 "taiwan": "TW", "singapore": "SG", "south-korea": "KR", "india": "IN",
 "brazil": "BR", "russian-federation": "RU", "australia": "AU",
 "canada": "CA", "mexico": "MX", "spain": "ES", "italy": "IT",
 "the-netherlands": "NL", "turkey": "TR", "indonesia": "ID",
 "thailand": "TH", "vietnam": "VN", "malaysia": "MY", "philippines": "PH",
 "united-arab-emirates": "AE", "saudi-arabia": "SA", "south-africa": "ZA",
 "nigeria": "NG", "argentina": "AR", "chile": "CL", "poland": "PL",
 "sweden": "SE", "switzerland": "CH", "austria": "AT", "belgium": "BE",
 "ireland": "IE", "new-zealand": "NZ", "israel": "IL", "norway": "NO",
 "denmark": "DK", "finland": "FI", "portugal": "PT", "greece": "GR",
 "czech-republic": "CZ", "hungary": "HU", "romania": "RO", "ukraine": "UA",
 "egypt": "EG", "kenya": "KE", "morocco": "MA", "pakistan": "PK",
 "bangladesh": "BD", "colombia": "CO", "peru": "PE", "uruguay": "UY",
}

BANK_RE = re.compile(
    r'<a target="_blank" href="(/([a-z0-9\-]+)-bin-list-bank)">'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)


def fetch(url, timeout=30, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 ** i)
        except Exception:
            time.sleep(2 ** i)
    return None


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_bin_rows(html):
    """银行页表格：BIN | Network | Card Type | Card Level"""
    out = []
    for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
        cells = [clean(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) < 4:
            continue
        b = cells[0]
        if not re.fullmatch(r"\d{6,10}", b):
            continue
        out.append({"bin": b,
                    "network": cells[1].upper(),
                    "card_type": cells[2].lower(),
                    "card_level": cells[3].upper()})
    return out


def upsert(conn, rows, cc, source_tag):
    n = 0
    for r in rows:
        conn.execute("""
          INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,brand,
                           country_code,source,harvested_at)
          VALUES (?,?,?,?,?,?,?,?,?,datetime('now'))
          ON CONFLICT(bin) DO UPDATE SET
            network=COALESCE(NULLIF(excluded.network,''),bin.network),
            card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
            card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
            brand=COALESCE(NULLIF(excluded.brand,''),bin.brand),
            country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code),
            source=CASE WHEN bin.source LIKE '%intl%' THEN bin.source
                        ELSE COALESCE(bin.source,'')||'+intl' END
        """, (r["bin"], len(r["bin"]), r["bin"], r["network"], r["card_type"],
              r["card_level"], r["card_level"] or None, cc, source_tag))
        n += 1
    return n


def load_prog():
    if os.path.exists(PROG):
        return set(l.strip() for l in open(PROG, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--country")
    ap.add_argument("--countries")
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--list-only", action="store_true")
    a = ap.parse_args()

    if a.country:
        targets = {a.country: COUNTRIES.get(a.country, "")}
    elif a.countries:
        targets = {c: COUNTRIES.get(c, "") for c in a.countries.split(",")}
    else:
        targets = COUNTRIES

    if a.list_only:
        print(f"{'国家':<24} {'银行数':>6} {'BIN 总量':>9}")
        print("-" * 44)
        tot_b = tot_n = 0
        for page, cc in targets.items():
            html = fetch(f"{BASE}/{page}-bin-list")
            if not html:
                continue
            banks = BANK_RE.findall(html)
            n = sum(int(b[3]) for b in banks)
            tot_b += len(banks)
            tot_n += n
            print(f"{page:<24} {len(banks):>6} {n:>9,}")
            time.sleep(a.delay)
        print("-" * 44)
        print(f"{'合计':<24} {tot_b:>6} {tot_n:>9,}")
        return

    conn = sqlite3.connect(DB)
    done = load_prog()
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"起始库内 {before} 条，已完成银行页 {len(done)}")

    grand = 0
    for page, cc in targets.items():
        html = fetch(f"{BASE}/{page}-bin-list")
        if not html:
            print(f"[skip] {page}")
            continue
        banks = BANK_RE.findall(html)
        print(f"\n{page} ({cc}) — {len(banks)} 家银行")
        for i, (bpath, _, bname, cnt) in enumerate(banks, 1):
            if bpath in done:
                continue
            bh = fetch(f"{BASE}{bpath}")
            if not bh:
                continue
            rows = parse_bin_rows(bh)
            if rows:
                n = upsert(conn, rows, cc, "fbc-intl" + bpath)
                grand += n
            done.add(bpath)
            with open(PROG, "a", encoding="utf-8") as f:
                f.write(bpath + "\n")
            if i % 20 == 0:
                conn.commit()
                cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
                print(f"  {i}/{len(banks)}  库内 {cur}  (+{grand})")
            time.sleep(a.delay)
        conn.commit()

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n完成：新增 {grand}，库内 {before} → {after}")
    conn.close()


if __name__ == "__main__":
    main()
