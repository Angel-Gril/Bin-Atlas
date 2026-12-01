#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest2.py — 双档采集
  档A（快、无限量）：freebinchecker 卡段清单页，每页 70 行
        → BIN / Network / CardType / CardLevel 四字段，覆盖 40+ 页面
  档B（慢、补充）：bin-lookup 详情页，补全 Currency / Bank / 经纬度 / Prepaid
        → 触发 Cloudflare 1015 时自动刹车 + 长退避

产出 data/bin.db，字段与 harvest_bin.py 的 schema 一致。
"""
import os, re, sys, time, sqlite3, argparse, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data"); DB = os.path.join(DATA, "bin.db")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

SCHEMA = """
CREATE TABLE IF NOT EXISTS bin (
    bin TEXT PRIMARY KEY, bin_len INTEGER, iin TEXT,
    length_required INTEGER, prepaid INTEGER, commercial INTEGER,
    network TEXT, card_type TEXT, card_level TEXT, brand TEXT, currency TEXT,
    bank_name TEXT, bank_url TEXT, bank_phone TEXT, bank_city TEXT,
    country_code TEXT, country_name TEXT, country_numeric TEXT,
    latitude REAL, longitude REAL, source TEXT, harvested_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_prefix ON bin(substr(bin,1,6));
CREATE TABLE IF NOT EXISTS country (code TEXT PRIMARY KEY, name TEXT,
    numeric TEXT, currency TEXT, latitude REAL, longitude REAL);
"""

# (页面, 卡组织, 卡种, 卡级别) —— 页面本身编码了后三个字段的语义
LIST_PAGES = [
    ("china-bin-list", "UNIONPAY", "", ""),
    ("unionpay-credit-card", "UNIONPAY", "credit", ""),
    ("unionpay-debit-card", "UNIONPAY", "debit", ""),
    ("VISA-credit-card", "VISA", "credit", ""),
    ("VISA-debit-card", "VISA", "debit", ""),
    ("MASTERCARD-credit-card", "MASTERCARD", "credit", ""),
    ("MASTERCARD-debit-card", "MASTERCARD", "debit", ""),
    ("AMEX-credit-card", "AMEX", "credit", ""),
    ("AMEX-debit-card", "AMEX", "debit", ""),
    ("MAESTRO-debit-card", "MAESTRO", "debit", ""),
    ("DISCOVER-credit-card", "DISCOVER", "credit", ""),
    ("DISCOVER-debit-card", "DISCOVER", "debit", ""),
    ("JCB-credit-card", "JCB", "credit", ""),
    ("JCB-debit-card", "JCB", "debit", ""),
    ("DCI-credit-card", "DINERS", "credit", ""),
    ("DCI-debit-card", "DINERS", "debit", ""),
    ("credit-card-bin-list", "", "credit", ""),
    ("debit-card-bin-list", "", "debit", ""),
    ("prepaid-card-level", "", "", "PREPAID"),
    ("platinum-card-level", "", "", "PLATINUM"),
    ("gold-card-level", "", "", "GOLD"),
    ("business-card-level", "", "", "BUSINESS"),
    ("corporate-card-level", "", "", "CORPORATE"),
    ("infinite-card-level", "", "", "INFINITE"),
    ("signature-card-level", "", "", "SIGNATURE"),
    ("standard-card-level", "", "", "STANDARD"),
    ("united-states-bin-list", "", "", ""), ("united-kingdom-bin-list", "", "", ""),
    ("japan-bin-list", "", "", ""), ("germany-bin-list", "", "", ""),
    ("france-bin-list", "", "", ""), ("hong-kong-bin-list", "", "", ""),
    ("taiwan-bin-list", "", "", ""), ("singapore-bin-list", "", "", ""),
    ("south-korea-bin-list", "", "", ""), ("india-bin-list", "", "", ""),
    ("brazil-bin-list", "", "", ""), ("russian-federation-bin-list", "", "", ""),
    ("australia-bin-list", "", "", ""), ("canada-bin-list", "", "", ""),
    ("mexico-bin-list", "", "", ""), ("spain-bin-list", "", "", ""),
    ("italy-bin-list", "", "", ""), ("netherlands-bin-list", "", "", ""),
    ("turkey-bin-list", "", "", ""), ("indonesia-bin-list", "", "", ""),
    ("thailand-bin-list", "", "", ""), ("vietnam-bin-list", "", "", ""),
    ("malaysia-bin-list", "", "", ""), ("philippines-bin-list", "", "", ""),
    ("uae-bin-list", "", "", ""), ("saudi-arabia-bin-list", "", "", ""),
    ("south-africa-bin-list", "", "", ""), ("nigeria-bin-list", "", "", ""),
    ("argentina-bin-list", "", "", ""), ("chile-bin-list", "", "", ""),
    ("poland-bin-list", "", "", ""), ("sweden-bin-list", "", "", ""),
    ("switzerland-bin-list", "", "", ""), ("austria-bin-list", "", "", ""),
    ("belgium-bin-list", "", "", ""), ("ireland-bin-list", "", "", ""),
    ("new-zealand-bin-list", "", "", ""), ("israel-bin-list", "", "", ""),
]

# 页面 -> 国家码（从 URL 反推，用于补充 country_code；中国页已知 CN）
def country_from_page(page):
    m = {"china": "CN", "united-states": "US", "united-kingdom": "GB",
         "japan": "JP", "germany": "DE", "france": "FR", "hong-kong": "HK",
         "taiwan": "TW", "singapore": "SG", "south-korea": "KR", "india": "IN",
         "brazil": "BR", "russian-federation": "RU", "australia": "AU",
         "canada": "CA", "mexico": "MX", "spain": "ES", "italy": "IT",
         "netherlands": "NL", "turkey": "TR", "indonesia": "ID",
         "thailand": "TH", "vietnam": "VN", "malaysia": "MY",
         "philippines": "PH", "uae": "AE", "saudi-arabia": "SA",
         "south-africa": "ZA", "nigeria": "NG", "argentina": "AR",
         "chile": "CL", "poland": "PL", "sweden": "SE", "switzerland": "CH",
         "austria": "AT", "belgium": "BE", "ireland": "IE",
         "new-zealand": "NZ", "israel": "IL"}
    for k, v in m.items():
        if page.startswith(k):
            return v
    return ""


def fetch(url, timeout=30, retries=3, backoff=6):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/",
                "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "error code: 1015" in raw or "Access denied" in raw:
                time.sleep(backoff * (3 ** i)); continue
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            time.sleep(backoff * (2 ** i))
        except Exception:
            time.sleep(backoff * (2 ** i))
    return None


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def harvest_lists(conn, delay=2.0):
    seen = set()
    total = 0
    for page, net, ctype, level in LIST_PAGES:
        html = fetch(f"{BASE}/{page}")
        if not html:
            print(f"  [skip] {page}"); time.sleep(delay); continue
        n = 0
        for r in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
            cells = re.findall(r"(?s)<td[^>]*>(.*?)</td>", r)
            if len(cells) < 2: continue
            v = [clean(c) for c in cells]
            b = v[0]
            if not re.fullmatch(r"\d{6,8}", b): continue
            seen.add(b); n += 1
            row = {
                "bin": b, "bin_len": len(b), "iin": b,
                "network": (v[1] if len(v) > 1 and v[1] else net).upper(),
                "card_type": (v[2] if len(v) > 2 and v[2] else ctype).lower(),
                "card_level": (v[3] if len(v) > 3 and v[3] else level).upper(),
                "country_code": country_from_page(page),
                "source": "fbc-list:" + page,
                "harvested_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            row["brand"] = row["card_level"]
            cols = list(row)
            conn.execute(f"INSERT INTO bin ({','.join(cols)}) VALUES ({','.join('?'*len(cols))}) "
                         f"ON CONFLICT(bin) DO UPDATE SET "
                         + ",".join(f"{c}=COALESCE(NULLIF(excluded.{c},''),bin.{c})"
                                    for c in cols if c != "bin"),
                         [row[c] for c in cols])
        total += n
        print(f"  {page:<32} +{n:<4} unique={len(seen)}")
        conn.commit()
        time.sleep(delay)
    print(f"\n列表档完成：{len(seen)} 个唯一 BIN")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=2.0)
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    conn = sqlite3.connect(DB); conn.executescript(SCHEMA)
    harvest_lists(conn, a.delay)
    conn.close()


if __name__ == "__main__":
    main()
