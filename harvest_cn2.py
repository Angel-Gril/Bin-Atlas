#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_cn2.py — 补充抓取 chakahao 的中间页路由

第一轮用 /bin/bin_N.html 只拿到 ~3480 行，因为站点并未分 285 页。
真正路由在 /bin/list/ 下：list_N.html + 数字ID页。

本脚本：
  1. 枚举 /bin/list/list_N.html 与 /bin/list/{id}.html 的路由
  2. 从 /bin 主页抓全部分页链接
  3. 详情页 /cardbin/html/{bin}.html 补充卡种/长度（无限流）
"""
import os, re, sys, time, sqlite3, argparse, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.chakahao.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")


def fetch(url, timeout=25, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/bin/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            for enc in ("utf-8", "gbk", "gb18030"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 ** i)
        except Exception:
            time.sleep(2 ** i)
    return None


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


ROW_RE = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
CELL_RE = re.compile(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>")
LINK_RE = re.compile(r'href=["\']([^"\']+)["\']')


def parse_table(html):
    out = []
    for tr in ROW_RE.findall(html):
        cells = [clean(c) for c in CELL_RE.findall(tr)]
        if len(cells) < 4:
            continue
        bank, b, ctype, clen = cells[0], cells[1], cells[2], cells[3]
        if not re.fullmatch(r"\d{6,8}", b):
            continue
        m = re.search(r"(\d{2,3})", clen)
        out.append({"bin": b, "bank_name": bank, "card_type_raw": ctype,
                    "length_required": int(m.group(1)) if m else None})
    return out


TYPE_MAP = {"贷记卡": "credit", "借记卡": "debit", "准贷记卡": "credit",
            "预付卡": "prepaid", "储蓄卡": "debit", "信用卡": "credit"}


def discover_routes():
    """从主页与 list 页发现全部分页链接。"""
    routes = set()
    for seed in ("/bin/", "/bin/list/list_1.html", "/bin/list/"):
        html = fetch(BASE + seed)
        if not html:
            continue
        for href in LINK_RE.findall(html):
            if re.search(r"/bin/(list/)?(list_)?\d+\.html$", href):
                routes.add(href if href.startswith("http") else BASE + href)
        time.sleep(0.3)
    return sorted(routes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.4)
    ap.add_argument("--discover", action="store_true")
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    before = conn.execute("SELECT COUNT(*) FROM bin WHERE source='chakahao'").fetchone()[0]
    print("抓取前 chakahao 行数:", before)

    if a.discover:
        routes = discover_routes()
        print(f"发现路由 {len(routes)} 条")
        for r in routes[:10]:
            print("  ", r)

    # 暴力枚举 list_N（先探 1..60）
    hits = 0
    new_rows = 0
    for n in range(1, 200):
        url = f"{BASE}/bin/list/list_{n}.html" if n > 1 else f"{BASE}/bin/list/list_1.html"
        html = fetch(url)
        if not html:
            continue
        rows = parse_table(html)
        if not rows:
            continue
        hits += 1
        for r in rows:
            ct = TYPE_MAP.get(r["card_type_raw"], "")
            conn.execute("""
              INSERT INTO bin (bin,bin_len,iin,bank_name,card_type,length_required,
                               country_code,country_name,network,source,harvested_at)
              VALUES (?,?,?,?,?,?,'CN','China','UNIONPAY','chakahao',datetime('now'))
              ON CONFLICT(bin) DO UPDATE SET
                bank_name=COALESCE(NULLIF(excluded.bank_name,''),bin.bank_name),
                card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
                length_required=COALESCE(excluded.length_required,bin.length_required)
            """, (r["bin"], len(r["bin"]), r["bin"], r["bank_name"], ct, r["length_required"]))
            new_rows += 1
        if hits % 10 == 0:
            conn.commit()
            print(f"  有效页 {hits}（n={n}）累计行 {new_rows}")
        time.sleep(a.delay)

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin WHERE source='chakahao'").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n有效页 {hits}，处理行 {new_rows}")
    print(f"chakahao 行数 {before} -> {after}，库内总数 {total}")
    conn.close()


if __name__ == "__main__":
    main()
