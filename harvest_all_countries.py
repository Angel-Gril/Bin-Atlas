#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_all_countries.py — 遍历源站全部 257 个国家页

突破点：源站有 257 个 `/{country}-bin-list` 页面，我们此前只挖了 57 个。
其余 200 个是完全的空白区（南极洲、瓦努阿图、圣马力诺、各小岛国…）。

关键技巧：**国家 alpha-2 码直接从页面自身的
  "Flag | Code | Name | Numeric | Latitude | Longitude" 区块抽取**，
不需要手工维护 200+ 条目映射表 —— 这也正是之前只敢硬编码 57 个的原因。

每个国家页提供：
  ① 国家信息（code/name/numeric/经纬度）
  ② 发卡行链接列表（含各自 BIN 数量）
  ③ 该国的 BIN 表格首屏 70 条

用法：
  python harvest_all_countries.py --discover        # 只枚举，不抓
  python harvest_all_countries.py --limit 20        # 试跑 20 个新国家
  python harvest_all_countries.py                   # 全量
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "bin.db")
PAGES = os.path.join(DATA, "all_country_pages.txt")
PROG = os.path.join(DATA, "country_done.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

BANK_RE = re.compile(
    r'<a target="_blank" href="(/([a-z0-9\-]+)-bin-list-bank)">'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)
# 国家区块：Flag Code Name Numeric Latitude Longitude 之后跟值
CTRY_RE = re.compile(r"Flag\|Code\|Name\|Numeric\|Latitude\|Longitude\|"
                     r"([A-Z]{2})\|([^|]+)\|(\d{3})\|(-?\d+\.?\d*)\|(-?\d+\.?\d*)")


def fetch(url, timeout=30, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "error code: 1015" in raw or "Just a moment" in raw:
                time.sleep(90)
                return None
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
    t = re.sub(r"(\s*\|\s*)+", "|", t)
    return t


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_country(html):
    """从页面自身抽国家信息，免维护映射表。"""
    m = CTRY_RE.search(tokens(html))
    if not m:
        return None
    return {"code": m.group(1), "name": clean(m.group(2)),
            "numeric": m.group(3),
            "lat": float(m.group(4)), "lon": float(m.group(5))}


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
    """银行页的 Name/Website/Phone/City。"""
    t = tokens(html)
    m = re.search(r"Name\|Website\|Phone\|City\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)", t)
    if m:
        return {"bank_name": m.group(1).strip(), "bank_url": m.group(2).strip(),
                "bank_phone": m.group(3).strip(), "bank_city": m.group(4).strip()}
    return {}


def upsert(conn, rows, cc, bank=None, source="fbc-country"):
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


def load_done():
    if os.path.exists(PROG):
        return set(l.strip() for l in open(PROG, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--with-banks", action="store_true",
                    help="同时抓该国所有银行页（更慢但补银行名）")
    a = ap.parse_args()

    if not os.path.exists(PAGES):
        sys.exit(f"缺少 {PAGES}，先跑国家页枚举")
    pages = [l.strip() for l in open(PAGES, encoding="utf-8") if l.strip()]
    done = load_done()
    todo = [p for p in pages if p not in done]
    if a.limit:
        todo = todo[:a.limit]

    print(f"国家页 {len(pages)} 个，已完成 {len(done)}，本轮 {len(todo)}")
    if a.discover:
        print("\n".join(todo[:40]))
        print(f"... 共 {len(todo)}")
        return

    conn = sqlite3.connect(DB)
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    grand = banks_n = 0

    for idx, page in enumerate(todo, 1):
        html = fetch(f"{BASE}/{page}-bin-list")
        if not html:
            print(f"  [skip] {page}")
            continue
        ci = parse_country(html)
        if not ci:
            print(f"  [no-country-code] {page}")
            continue
        cc = ci["code"]
        rows = parse_bins(html)
        n = upsert(conn, rows, cc)
        grand += n

        msg = f"  {idx}/{len(todo)} {page} ({cc}) +{n}"
        if a.with_banks:
            banks = BANK_RE.findall(html)
            nb = 0
            for bpath, _, bname, cnt in banks:
                bh = fetch(f"{BASE}{bpath}")
                if not bh:
                    continue
                info = parse_bank_info(bh) or {"bank_name": clean(bname)}
                rows2 = parse_bins(bh)
                n2 = upsert(conn, rows2, cc, info, "fbc-country-bank")
                grand += n2
                nb += 1
                banks_n += 1
                time.sleep(a.delay)
            msg += f" 银行{nb}"
        print(msg)

        done.add(page)
        with open(PROG, "a", encoding="utf-8") as f:
            f.write(page + "\n")
        if idx % 10 == 0:
            conn.commit()
            cur = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
            print(f"    ...库内 {cur}")
        time.sleep(a.delay)

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    ncc = conn.execute("SELECT COUNT(DISTINCT country_code) FROM bin").fetchone()[0]
    print(f"\n完成：+{after-before} 条，库内 {after}，覆盖 {ncc} 个国家/地区，银行页 {banks_n}")
    conn.close()


if __name__ == "__main__":
    main()