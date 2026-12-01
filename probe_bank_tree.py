#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
probe_bank_tree.py — 验证 freebinchecker 的「国家 → 银行 → BIN」三级树

发现：
  国家清单页 /{country}-bin-list 并不直接列 BIN，
  而是列出该国所有发卡行及各自的 BIN 数量，链到 /{country}_{bank}-bin-list-bank

这才是完整的取数路径。本脚本只做探测与量级估算，不写入数据库。
"""
import re, sys, time, urllib.request, urllib.error

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
BASE = "https://www.freebinchecker.com"

COUNTRY_PAGES = [
    "united-states", "united-kingdom", "japan", "germany", "france",
    "china", "hong-kong", "taiwan", "singapore", "south-korea",
    "india", "brazil", "russian-federation", "australia", "canada",
    "mexico", "spain", "italy", "netherlands", "turkey",
    "indonesia", "thailand", "vietnam", "malaysia", "philippines",
    "united-arab-emirates", "saudi-arabia", "south-africa", "nigeria",
    "argentina", "chile", "poland", "sweden", "switzerland", "austria",
    "belgium", "ireland", "new-zealand", "israel",
]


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
            time.sleep(3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    return None


BANK_RE = re.compile(
    r'<a target="_blank" href="(/([a-z0-9\-]+)_([a-z0-9\-]+)-bin-list-bank)">'
    r'([^<]+)</a>\s*<small>\((\d+)\s+BINs found\)</small>', re.S)


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    pages = [only] if only else COUNTRY_PAGES

    grand_banks = 0
    grand_bins = 0
    print(f"{'国家页面':<26} {'银行数':>6} {'BIN 总量':>9}")
    print("-" * 46)
    for p in pages:
        html = fetch(f"{BASE}/{p}-bin-list")
        if not html:
            print(f"{p:<26} {'—':>6} {'抓取失败':>9}")
            continue
        banks = BANK_RE.findall(html)
        total = sum(int(b[4]) for b in banks)
        grand_banks += len(banks)
        grand_bins += total
        print(f"{p:<26} {len(banks):>6} {total:>9,}")
        time.sleep(1.2)

    print("-" * 46)
    print(f"{'合计':<26} {grand_banks:>6} {grand_bins:>9,}")
    print()
    print("对比：当前库内国际段（非中国）记录数 = 4,455")
    if grand_bins:
        print(f"覆盖率估算 {4455*100.0/grand_bins:.1f}%  ← 这就是为什么说国际段不全")


if __name__ == "__main__":
    main()
