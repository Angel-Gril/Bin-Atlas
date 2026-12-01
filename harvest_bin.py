#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_bin.py v2 — 从公开页面采集 BIN 主数据 → SQLite

关键修正（v1 的坑）：
  详情页的 "Card Information" 表列数不固定 —— Prepaid 为 false 时整列缺失，
  按固定位置匹配必然错位。v2 改为：
    1. 先按语义锚点切出三个区块（Card / Bank / Country）
    2. 区块内用已知标签词做前缀剔除
    3. 剩余 token 按「从右往左」对齐，因为右侧字段（Currency/城市/经纬度）稳定
  同时把 Cloudflare 1015 纳入退避，抓取节奏调慢。

用法:
  python harvest_bin.py lists                 # 生成候选 BIN 清单
  python harvest_bin.py detail                # 按清单抓详情入库（幂等，可断点续跑）
  python harvest_bin.py detail --bins a,b,c
  python harvest_bin.py stats
"""
import os
import re
import sys
import time
import sqlite3
import argparse
import urllib.request
import urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "bin.db")
CAND = os.path.join(DATA, "candidates.txt")
BASE = "https://www.freebinchecker.com"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

LIST_PAGES = [
    "unionpay-credit-card", "unionpay-debit-card", "VISA-credit-card", "VISA-debit-card",
    "MASTERCARD-credit-card", "MASTERCARD-debit-card", "AMEX-credit-card", "AMEX-debit-card",
    "MAESTRO-debit-card", "DISCOVER-credit-card", "DISCOVER-debit-card",
    "JCB-credit-card", "JCB-debit-card", "DCI-credit-card", "DCI-debit-card",
    "credit-card-bin-list", "debit-card-bin-list", "prepaid-card-level",
    "platinum-card-level", "gold-card-level", "business-card-level",
    "corporate-card-level", "infinite-card-level", "signature-card-level",
    "standard-card-level", "china-bin-list", "united-states-bin-list",
    "united-kingdom-bin-list", "japan-bin-list", "germany-bin-list", "france-bin-list",
    "hong-kong-bin-list", "taiwan-bin-list", "singapore-bin-list", "south-korea-bin-list",
    "india-bin-list", "brazil-bin-list", "russian-federation-bin-list",
    "australia-bin-list", "canada-bin-list",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS bin (
    bin TEXT PRIMARY KEY, bin_len INTEGER, iin TEXT,
    length_required INTEGER, prepaid INTEGER, commercial INTEGER,
    network TEXT, card_type TEXT, card_level TEXT, brand TEXT, currency TEXT,
    bank_name TEXT, bank_url TEXT, bank_phone TEXT, bank_city TEXT,
    country_code TEXT, country_name TEXT, country_numeric TEXT,
    latitude REAL, longitude REAL,
    source TEXT, harvested_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_prefix ON bin(substr(bin,1,6));
"""

# Card Information 栏的已知标签（出现则剔除）
CARD_LABELS = {"iin", "bin", "length required", "prepaid", "commercial",
               "network company", "card type", "card level", "currency"}
BANK_LABELS = {"name", "website", "phone", "city"}
COUNTRY_LABELS = {"flag", "code", "name", "numeric", "latitude", "longitude"}


def fetch(url, timeout=30, retries=4):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": BASE + "/",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
                if "error code: 1015" in raw or "Access denied" in raw:
                    time.sleep(20 + i * 15)
                    continue
                return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(15 + i * 10) if e.code in (429, 1015) else time.sleep(3 ** i)
        except Exception:
            time.sleep(3 ** i)
    return None


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    t = unescape(t)
    t = re.sub(r"(\s*\|\s*)+", "|", t)
    t = re.sub(r"\s+", " ", t)
    return [x.strip() for x in t.split("|") if x.strip()]


def is_prepost(tok):
    return tok.lower() in ("true", "false")


def parse(html, qbin):
    """语义化解析：锚点切区块 → 剔除标签 → 右侧对齐。"""
    tk = tokens(html)

    def find_seq(seq, start=0):
        n = len(seq)
        for i in range(start, len(tk) - n + 1):
            if all(tk[i + j].lower() == seq[j] for j in range(n)):
                return i
        return -1

    # ---- 定位三个区块起点
    i_card = find_seq(["iin", "/", "bin"])
    if i_card < 0:
        i_card = find_seq(["card", "information"])
    i_bank = find_seq(["bank", "issuer", "information"], i_card + 1)
    i_ctry = find_seq(["country", "issuer", "information"], max(i_bank, i_card) + 1)
    if i_card < 0 or i_bank < 0 or i_ctry < 0:
        return None, f"锚点缺失 card={i_card} bank={i_bank} ctry={i_ctry}"

    card = tk[i_card:i_bank]
    bank = tk[i_bank:i_ctry]
    # country 区块之后是 "Related Contents"，截断
    i_end = find_seq(["related", "contents"], i_ctry + 1)
    ctry = tk[i_ctry:(i_end if i_end > 0 else i_ctry + 14)]

    # ---- Card 区块：剔除表头标签，剩下的按已知形态取值
    cv = [x for x in card if x.lower() not in CARD_LABELS]
    rec = {"bin": qbin, "bin_len": len(qbin), "iin": qbin,
           "source": "freebinchecker",
           "harvested_at": time.strftime("%Y-%m-%dT%H:%M:%S")}

    # length required: 第一个纯 2 位数字
    length = None
    for x in cv:
        if re.fullmatch(r"\d{2}", x):
            length = int(x)
            break
    rec["length_required"] = length

    # prepaid / commercial: 表头若在 card 里出现过"Prepaid"，说明该列存在，
    # 值在 length 之后按 true/false 顺序取；否则记 -1（未知）
    has_prepaid_col = any(x.lower() == "prepaid" for x in card)
    has_comm_col = any(x.lower() == "commercial" for x in card)
    flags = []
    if length is not None:
        try:
            idx = cv.index(str(length))
        except ValueError:
            idx = 0
        for x in cv[idx + 1:]:
            if x.lower() in ("true", "false"):
                flags.append(1 if x.lower() == "true" else 0)
            else:
                break
    rec["prepaid"] = flags[0] if (has_prepaid_col and len(flags) > 0) else (-1 if has_prepaid_col else 0)
    rec["commercial"] = flags[1] if (has_comm_col and len(flags) > 1) else (-1 if has_comm_col else 0)

    # 剩余：network / type / level / currency（currency 是 3 位大写字母）
    rest = [x for x in cv if not is_prepost(x) and x != str(length)]
    currency = ""
    while rest and re.fullmatch(r"[A-Z]{3}", rest[-1]):
        currency = rest.pop()
        break
    rec["currency"] = currency
    # network 一般是首个全大写短词
    if rest and re.fullmatch(r"[A-Z&/ ]{2,20}", rest[0]) and len(rest[0]) <= 14:
        rec["network"] = rest.pop(0).upper()
    else:
        rec["network"] = ""
    rec["card_type"] = rest.pop(0).lower() if rest else ""
    rec["card_level"] = rest.pop(0).upper() if rest else ""
    rec["brand"] = rec["card_level"]

    # ---- Bank 区块
    bv = [x for x in bank if x.lower() not in BANK_LABELS]
    # 从右往左：city / phone / url / name
    city = phone = url = ""
    tail = bv[::-1]
    if tail and not re.match(r"^(\+|\d)", tail[0]) and "." not in tail[0]:
        city = tail.pop(0)
    if tail and re.match(r"^[\+\d][\d\s\-\(\)\.]{5,}", tail[0]):
        phone = tail.pop(0)
    if tail and ("." in tail[0] or tail[0].lower().startswith("http")):
        url = tail.pop(0)
    name = " ".join(reversed(tail)).strip()
    if not name and bv:
        name = bv[0]
    rec["bank_name"], rec["bank_url"], rec["bank_phone"], rec["bank_city"] = name, url, phone, city

    # ---- Country 区块
    cc = cn = num = ""
    lat = lon = None
    flat = [x for x in ctry if x.lower() not in COUNTRY_LABELS]
    # 从右往左：lon / lat / numeric / name / code
    nums = []
    i = len(flat) - 1
    while i >= 0 and re.fullmatch(r"-?\d+\.?\d*", flat[i]) and len(nums) < 2:
        nums.append(flat[i]); i -= 1
    if len(nums) == 2:
        lon, lat = float(nums[0]), float(nums[1])
    if i >= 0 and re.fullmatch(r"\d{3}", flat[i]):
        num = flat[i]; i -= 1
    # name 在 code 之前
    while i >= 0 and not re.fullmatch(r"[A-Z]{2}", flat[i]):
        cn = flat[i] + (" " + cn if cn else "")
        i -= 1
    if i >= 0:
        cc = flat[i]
    rec["country_code"], rec["country_name"], rec["country_numeric"] = cc, cn.strip(), num
    rec["latitude"], rec["longitude"] = lat, lon
    return rec, None


def cmd_lists(args):
    os.makedirs(DATA, exist_ok=True)
    found = {}
    for page in LIST_PAGES:
        html = fetch(f"{BASE}/{page}")
        if not html:
            print(f"  [skip] {page}")
            continue
        n = 0
        for r in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
            cells = re.findall(r"(?s)<td[^>]*>(.*?)</td>", r)
            if len(cells) < 2:
                continue
            b = unescape(re.sub(r"<[^>]+>", "", cells[0])).strip()
            if re.fullmatch(r"\d{6,8}", b):
                found[b] = 1; n += 1
        print(f"  {page:<32} +{n:<4} (累计 {len(found)})")
        time.sleep(2.0)
    with open(CAND, "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(found)))
    print(f"\n候选 BIN {len(found)} 条 → {CAND}")


def cmd_detail(args):
    os.makedirs(DATA, exist_ok=True)
    conn = sqlite3.connect(DB); conn.executescript(SCHEMA)
    bins = [b.strip() for b in args.bins.split(",")] if args.bins else \
        [l.strip() for l in open(CAND, encoding="utf-8") if l.strip()]
    if args.resume:
        done = {r[0] for r in conn.execute("SELECT bin FROM bin")}
        bins = [b for b in bins if b not in done]
        print(f"断点续跑：待抓 {len(bins)} 条")

    ok = miss = 0; t0 = time.time()
    for i, b in enumerate(bins, 1):
        html = fetch(f"{BASE}/bin-lookup/{b}")
        if html:
            rec, err = parse(html, b)
            if rec:
                cols = list(rec); 
                conn.execute(f"INSERT OR REPLACE INTO bin ({','.join(cols)}) "
                             f"VALUES ({','.join('?'*len(cols))})", [rec[c] for c in cols])
                ok += 1
            else:
                miss += 1
                if args.verbose:
                    print(f"    miss {b}: {err}")
        else:
            miss += 1
        if i % 20 == 0:
            conn.commit()
            el = time.time() - t0
            print(f"  {i}/{len(bins)} ok={ok} miss={miss} {el:.0f}s ({i/el:.2f}/s)")
        time.sleep(args.delay)
    conn.commit(); conn.close()
    print(f"\n入库 {ok}，失败 {miss} → {DB}")


def cmd_stats(args):
    if not os.path.exists(DB):
        sys.exit("库不存在")
    c = sqlite3.connect(DB); cur = c.cursor()
    print("总数:", cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0])
    print("有银行名:", cur.execute("SELECT COUNT(*) FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0])
    print("有经纬度:", cur.execute("SELECT COUNT(*) FROM bin WHERE latitude IS NOT NULL").fetchone()[0])
    print("有币种:", cur.execute("SELECT COUNT(*) FROM bin WHERE currency!=''").fetchone()[0])
    print("预付卡:", cur.execute("SELECT COUNT(*) FROM bin WHERE prepaid=1").fetchone()[0])
    print("商业卡:", cur.execute("SELECT COUNT(*) FROM bin WHERE commercial=1").fetchone()[0])
    print("\n卡组织:")
    for r in cur.execute("SELECT network,COUNT(*) FROM bin GROUP BY network ORDER BY 2 DESC LIMIT 12"):
        print(f"  {r[0] or '(空)':<12} {r[1]}")
    print("\n国家 top10:")
    for r in cur.execute("SELECT country_code,country_name,COUNT(*) FROM bin GROUP BY country_code ORDER BY 3 DESC LIMIT 10"):
        print(f"  {r[0] or '??'} {(r[1] or '?')[:24]:<26} {r[2]}")
    c.close()


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("lists")
    p = sub.add_parser("detail")
    p.add_argument("--bins"); p.add_argument("--delay", type=float, default=2.5)
    p.add_argument("--resume", action="store_true"); p.add_argument("--verbose", action="store_true")
    sub.add_parser("stats")
    a = ap.parse_args()
    if a.cmd == "lists": cmd_lists(a)
    elif a.cmd == "detail": cmd_detail(a)
    else: cmd_stats(a)


if __name__ == "__main__":
    main()
