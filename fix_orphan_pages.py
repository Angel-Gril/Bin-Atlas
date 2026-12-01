#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_orphan_pages.py — 处理 20 个未能自动识别国家码的页面

两类：
  A. 真实国家/地区，但页面国家区块格式不同（aland-islands / curacao / south-sudan…）
     → 用已知 alpha-2 手工兜底
  B. **全球级卡种切片**（credit-card / debit-card / charge-card）
     → 这不是国家页，是源站的全局 type 切片，价值很高，单独抓

  C. 非国家页（european-union 等）→ 用 X1/X2 之类占位码，避免污染 country_code
"""
import os, re, time, sqlite3, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

# A 类：真实国家/地区，手工补 alpha-2
FALLBACK = {
    "aland-islands": "AX",
    "caribbean-netherlands": "BQ",
    "curacao": "CW",
    "saint-barthelemy": "BL",
    "saint-martin-france": "MF",
    "saint-martin-pays-bas": "SX",
    "south-sudan": "SS",
    "united-states-minor-outlying-islands": "UM",
    "european-union": "EU",
}

# B 类：全球卡种切片，country_code 留空但必须抓
GLOBAL_SLICES = ["credit-card", "debit-card", "charge-card"]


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


def upsert(conn, rows, cc, source):
    n = 0
    for b, net, ct, lv in rows:
        conn.execute("""
          INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,brand,
                           country_code,source,harvested_at)
          VALUES (?,?,?,?,?,?,?,?,?,datetime('now'))
          ON CONFLICT(bin) DO UPDATE SET
            network=COALESCE(NULLIF(excluded.network,''),bin.network),
            card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
            card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
            brand=COALESCE(NULLIF(excluded.brand,''),bin.brand),
            country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code)
        """, (b, len(b), b, net, ct, lv, lv or None, cc, source))
        n += 1
    return n


def main():
    conn = sqlite3.connect(DB)
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    grand = 0

    print("=== A 类：真实国家，手工兜底 alpha-2 ===")
    for page, cc in FALLBACK.items():
        html = fetch(f"{BASE}/{page}-bin-list")
        if not html:
            print(f"  [skip] {page}")
            continue
        rows = parse_bins(html)
        n = upsert(conn, rows, cc, f"fbc-country:{page}")
        grand += n
        print(f"  {page:<42} ({cc}) +{n}")
        conn.commit()
        time.sleep(0.5)

    print("\n=== B 类：全球卡种切片（country_code 留空）===")
    for s in GLOBAL_SLICES:
        html = fetch(f"{BASE}/{s}-bin-list")
        if not html:
            print(f"  [skip] {s}")
            continue
        rows = parse_bins(html)
        n = upsert(conn, rows, "", f"fbc-global:{s}")
        grand += n
        print(f"  {s:<42} +{n}")
        conn.commit()
        time.sleep(0.5)

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    ncc = conn.execute(
        "SELECT COUNT(DISTINCT country_code) FROM bin "
        "WHERE country_code IS NOT NULL AND country_code!=''").fetchone()[0]
    print(f"\n完成：+{grand}，库内 {before} → {after}，覆盖 {ncc} 个国家/地区")
    conn.close()


if __name__ == "__main__":
    main()