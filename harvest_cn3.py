#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_cn3.py — 走 chakahao 的完整银行→BIN 树

结构：
  /bin/list/list_N.html      银行索引（每页 ~14 个银行的链接）
  /bin/list/{id}.html        该银行的 BIN 表（银行|卡BIN|卡类型|卡号长度）

这是全站唯一的完整遍历路径。无限流，可放心跑。
"""
import os, re, time, sqlite3, argparse, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.chakahao.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

TYPE_MAP = {"贷记卡": "credit", "借记卡": "debit", "准贷记卡": "credit",
            "预付卡": "prepaid", "储蓄卡": "debit", "信用卡": "credit",
            "借贷合一卡": "credit", "特色卡": "credit"}

ROW_RE = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
CELL_RE = re.compile(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>")
A_RE = re.compile(r'href=["\'](?:[^"\']*/bin/list/)?(\d+)\.html["\'][^>]*>(.*?)</a>', re.S)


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


def parse_rows(html):
    out = []
    for tr in ROW_RE.findall(html):
        cells = [clean(c) for c in CELL_RE.findall(tr)]
        if len(cells) < 4:
            continue
        bank, b, ctype, clen = cells[0], cells[1], cells[2], cells[3]
        if not re.fullmatch(r"\d{6,10}", b):
            continue
        m = re.search(r"(\d{2,3})", clen)
        out.append({"bin": b, "bank_name": bank, "card_type_raw": ctype,
                    "length_required": int(m.group(1)) if m else None})
    return out


def collect_bank_ids(delay, max_index_pages=400):
    """抓 list_N.html 索引页，收集全部银行 detail id。"""
    ids = {}
    empty_streak = 0
    for n in range(1, max_index_pages + 1):
        url = f"{BASE}/bin/list/list_{n}.html" if n > 1 else f"{BASE}/bin/list/list_1.html"
        html = fetch(url)
        if not html:
            empty_streak += 1
            if empty_streak >= 5:
                break
            continue
        found = A_RE.findall(html)
        real = [(i, name) for (i, name) in found
                if clean(name) and "BIN" in clean(name)]
        if not real:
            empty_streak += 1
            if empty_streak >= 5:
                break
            continue
        empty_streak = 0
        for i, name in real:
            ids[i] = clean(name)
        if n % 20 == 0:
            print(f"  索引页 {n}  累计银行 {len(ids)}")
        time.sleep(delay)
    return ids


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.35)
    ap.add_argument("--skip-discover", action="store_true")
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    before = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]

    print("阶段1：收集银行索引…")
    banks = collect_bank_ids(a.delay)
    print(f"  银行条目 {len(banks)}")

    print("阶段2：抓每家银行的 BIN 表…")
    total_rows = 0
    done = 0
    for i, (bid, bname) in enumerate(banks.items(), 1):
        html = fetch(f"{BASE}/bin/list/{bid}.html")
        if not html:
            continue
        rows = parse_rows(html)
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
            """, (r["bin"], len(r["bin"]), r["bin"], r["bank_name"], ct,
                  r["length_required"]))
            total_rows += 1
        done += 1
        if i % 100 == 0:
            conn.commit()
            print(f"  银行 {i}/{len(banks)}  BIN行 {total_rows}")
        time.sleep(a.delay)

    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n完成：银行 {done}，BIN 行 {total_rows}")
    print(f"库内总数 {before} -> {after}")
    conn.close()


if __name__ == "__main__":
    main()

