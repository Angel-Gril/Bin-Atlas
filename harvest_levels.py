#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_levels.py — 用「卡级别清单页」批量补 card_level / prepaid / commercial

为什么走清单页而不是详情页：
  详情页 /bin-lookup/{bin}   被 Cloudflare 限流（429 / 1015），~3 条就停
  清单页 /{level}-card-level 完全不受限，每页 ~170 条，8 个级别页 ≈ 1,300 条定向数据

清单页本身就编码了语义：
  prepaid-card-level   → card_level=PREPAID,  prepaid=1
  platinum-card-level  → card_level=PLATINUM, prepaid=0
  gold-card-level      → card_level=GOLD
  ...
  corporate/business   → commercial=1

配合「按国家 × 按卡组织」清单页可反推 card_level 缺失项。
"""
import os, re, time, sqlite3, argparse, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

# 页面 -> (card_level, prepaid, commercial)
LEVEL_PAGES = [
    ("prepaid-card-level",    "PREPAID",   1, None),
    ("platinum-card-level",   "PLATINUM",  0, None),
    ("gold-card-level",       "GOLD",      0, None),
    ("corporate-card-level",  "CORPORATE", None, 1),
    ("business-card-level",   "BUSINESS",  None, 1),
    ("infinite-card-level",   "INFINITE",  None, None),
    ("signature-card-level",  "SIGNATURE", None, None),
    ("standard-card-level",   "STANDARD",  None, None),
    # 第二批（此前未抓）
    ("premium-card-level",    "PREMIUM",   None, None),
    ("world-card-level",      "WORLD",     None, None),
    ("electron-card-level",   "ELECTRON",  None, None),
    ("virtual-card-level",    "VIRTUAL",   1,    None),
    ("purchasing-card-level", "PURCHASING", None, 1),
    ("cash-card-level",       "CASH",      None, None),
    ("charge-card-bin-list",  "CHARGE",    None, None),
]


def fetch(url, timeout=25, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_rows(html):
    """清单页表格：BIN | Network | Card Type | Card Level"""
    out = []
    for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
        cells = [clean(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) < 2:
            continue
        b = cells[0]
        if not re.fullmatch(r"\d{6,10}", b):
            continue
        out.append({
            "bin": b,
            "network": cells[1].upper() if len(cells) > 1 else "",
            "card_type": cells[2].lower() if len(cells) > 2 else "",
            "card_level_raw": cells[3].upper() if len(cells) > 3 else "",
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=1.2)
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    before_lv = conn.execute(
        "SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
    before_pp = conn.execute("SELECT COUNT(*) FROM bin WHERE prepaid=1").fetchone()[0]
    before_cm = conn.execute("SELECT COUNT(*) FROM bin WHERE commercial=1").fetchone()[0]
    print(f"起始：有级别 {before_lv}，预付卡 {before_pp}，商业卡 {before_cm}")

    total_upd = total_ins = 0
    for page, level, prepaid, commercial in LEVEL_PAGES:
        html = fetch(f"{BASE}/{page}")
        if not html:
            print(f"  [skip] {page}")
            continue
        rows = parse_rows(html)
        upd = ins = 0
        for r in rows:
            # raw level 优先（页内可能细分），否则用页面语义
            lv = r["card_level_raw"] or level
            exists = conn.execute("SELECT 1 FROM bin WHERE bin=?", (r["bin"],)).fetchone()
            if exists:
                conn.execute("""UPDATE bin SET
                    card_level=COALESCE(NULLIF(?,''),card_level),
                    brand=COALESCE(NULLIF(?,''),brand),
                    network=COALESCE(NULLIF(?,''),network),
                    card_type=COALESCE(NULLIF(?,''),card_type),
                    prepaid=CASE WHEN ?>=0 THEN ? ELSE prepaid END,
                    commercial=CASE WHEN ?>=0 THEN ? ELSE commercial END,
                    source=CASE WHEN source LIKE '%+lv%' THEN source ELSE COALESCE(source,'')||'+lv' END
                    WHERE bin=?""",
                    (lv, r["card_level_raw"] or lv, r["network"], r["card_type"],
                     prepaid if prepaid is not None else -1,
                     prepaid if prepaid is not None else -1,
                     commercial if commercial is not None else -1,
                     commercial if commercial is not None else -1,
                     r["bin"]))
                upd += 1
            else:
                conn.execute("""INSERT INTO bin
                    (bin,bin_len,iin,network,card_type,card_level,brand,
                     prepaid,commercial,source,harvested_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
                    (r["bin"], len(r["bin"]), r["bin"], r["network"], r["card_type"],
                     lv, lv, prepaid, commercial, "fbc-level:" + page))
                ins += 1
        total_upd += upd
        total_ins += ins
        print(f"  {page:<26} 更新 {upd:>4}  新增 {ins:>4}")
        conn.commit()
        time.sleep(a.delay)

    after_lv = conn.execute(
        "SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
    after_pp = conn.execute("SELECT COUNT(*) FROM bin WHERE prepaid=1").fetchone()[0]
    after_cm = conn.execute("SELECT COUNT(*) FROM bin WHERE commercial=1").fetchone()[0]
    tot = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n合计 更新 {total_upd}，新增 {total_ins}，库内 {tot}")
    print(f"有级别 {before_lv} → {after_lv}  ({after_lv*100.0/tot:.1f}%)")
    print(f"预付卡 {before_pp} → {after_pp}")
    print(f"商业卡 {before_cm} → {after_cm}")
    conn.close()


if __name__ == "__main__":
    main()
