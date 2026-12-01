#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
refetch_banks.py — 重抓被误归一的银行名

从 chakahao 详情页 /cardbin/html/{bin}.html 精确还原每家银行的真实名称。
只处理 source='NEED_REFETCH' 的行。
"""
import os, re, sys, time, sqlite3, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.chakahao.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

RE_BANK = re.compile(r"(\d{6,10})开头的银行卡是(.+?)(贷记卡|借记卡|准贷记卡|预付卡)")
RE_LEN = re.compile(r"银行卡号数字长度为(\d{2})位")
TYPE_MAP = {"贷记卡": "credit", "借记卡": "debit", "准贷记卡": "credit", "预付卡": "prepaid"}


def fetch(url, timeout=20, retries=3):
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
            time.sleep(1.5 * (i + 1))
        except Exception:
            time.sleep(1.5 * (i + 1))
    return None


def text_of(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\s+", "", t)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.45)
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    todo = [r[0] for r in conn.execute(
        "SELECT bin FROM bin WHERE source='NEED_REFETCH' ORDER BY bin")]
    print(f"待重抓 {len(todo)}")

    ok = miss = 0
    t0 = time.time()
    for i, b in enumerate(todo, 1):
        html = fetch(f"{BASE}/cardbin/html/{b}.html")
        if not html:
            miss += 1
            time.sleep(a.delay); continue
        t = text_of(html)
        m = RE_BANK.search(t)
        ml = RE_LEN.search(t)
        if m:
            bank = m.group(2).strip()
            ct = TYPE_MAP.get(m.group(3), "")
            ln = int(ml.group(1)) if ml else None
            conn.execute(
                "UPDATE bin SET bank_name=?, card_type=COALESCE(NULLIF(?,''),card_type), "
                "length_required=COALESCE(?,length_required), source='chakahao-detail' WHERE bin=?",
                (bank, ct, ln, b))
            ok += 1
        else:
            miss += 1
        if i % 100 == 0:
            conn.commit()
            el = time.time() - t0
            print(f"  {i}/{len(todo)} ok={ok} miss={miss} {el/60:.1f}min")
        time.sleep(a.delay)

    conn.commit()
    left = conn.execute("SELECT COUNT(*) FROM bin WHERE source='NEED_REFETCH'").fetchone()[0]
    print(f"\n还原 {ok}，失败 {miss}，仍待抓 {left}")
    print("--- 样本 ---")
    for r in conn.execute("SELECT bin,bank_name,card_type,length_required FROM bin WHERE source='chakahao-detail' LIMIT 6"):
        print('  ', r)
    conn.close()


if __name__ == "__main__":
    main()
