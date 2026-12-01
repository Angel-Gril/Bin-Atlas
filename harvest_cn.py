#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_cn.py — 抓 chakahao.com（卡号网）中国银行卡 BIN 表

这个源的价值：**银行名 + 卡种（贷记卡/借记卡）+ 卡号长度** 三项齐全，无限流。
url 形态：https://www.chakahao.com/bin/bin_N.html   N = 1..285
"""
import os, re, sys, time, sqlite3, argparse, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data"); DB = os.path.join(DATA, "bin.db")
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


# 表头：银行 | 卡BIN | 卡类型 | 卡号长度
ROW_RE = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
CELL_RE = re.compile(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>")


def parse_page(html):
    out = []
    for tr in ROW_RE.findall(html):
        cells = [clean(c) for c in CELL_RE.findall(tr)]
        if len(cells) < 4:
            continue
        bank, b, ctype, clen = cells[0], cells[1], cells[2], cells[3]
        if not re.fullmatch(r"\d{6,8}", b):
            continue
        m_len = re.search(r"(\d{2,3})", clen)
        out.append({
            "bin": b,
            "bank_name": bank,
            "card_type_raw": ctype,          # 贷记卡 / 借记卡 / 准贷记卡
            "length_required": int(m_len.group(1)) if m_len else None,
        })
    return out


TYPE_MAP = {"贷记卡": "credit", "借记卡": "debit", "准贷记卡": "credit",
            "预付卡": "prepaid", "储蓄卡": "debit", "信用卡": "credit"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=285)
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS bin (
        bin TEXT PRIMARY KEY, bin_len INTEGER, iin TEXT,
        length_required INTEGER, prepaid INTEGER, commercial INTEGER,
        network TEXT, card_type TEXT, card_level TEXT, brand TEXT, currency TEXT,
        bank_name TEXT, bank_url TEXT, bank_phone TEXT, bank_city TEXT,
        country_code TEXT, country_name TEXT, country_numeric TEXT,
        latitude REAL, longitude REAL, source TEXT, harvested_at TEXT);
    """)

    total = 0
    for n in range(a.start, a.end + 1):
        url = f"{BASE}/bin/bin_{n}.html" if n > 1 else f"{BASE}/bin/"
        html = fetch(url)
        if not html:
            print(f"  [miss] {url}")
            continue
        rows = parse_page(html)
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
            """, (r["bin"], len(r["bin"]), r["bin"], r["bank_name"],
                  ct, r["length_required"]))
        total += len(rows)
        if n % 25 == 0:
            conn.commit()
            print(f"  页 {n}/{a.end}  累计行 {total}")
        time.sleep(a.delay)
    conn.commit()
    cnt = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n抓取行 {total}，库内总数 {cnt}")
    conn.close()


if __name__ == "__main__":
    main()
