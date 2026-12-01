#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fill_gaps.py — 用详情页兜住抓取遗漏的 BIN

场景：银行树抓取时偶发漏页，导致某些 BIN 不在库但仍可查。
做法：给一批候选 BIN（或全部 9/10 位 BIN 的邻居）走详情页，命中即补入库。

用法：
  python fill_gaps.py 621678715 621678716
  python fill_gaps.py --prefix 621678
"""
import os, re, sys, time, sqlite3, argparse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.chakahao.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

RE_BIN = re.compile(r"银行卡BIN：(\d{6,10})")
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


def probe(bin_):
    html = fetch(f"{BASE}/cardbin/html/{bin_}.html")
    if not html:
        return None
    t = text_of(html)
    m_bank = RE_BANK.search(t)
    m_len = RE_LEN.search(t)
    if not m_bank:
        return None
    bank = m_bank.group(2).strip()
    ctype = TYPE_MAP.get(m_bank.group(3), "")
    length = int(m_len.group(1)) if m_len else None
    return {"bin": bin_, "bank_name": bank, "card_type": ctype,
            "length_required": length}


def upsert(conn, r):
    conn.execute("""
      INSERT INTO bin (bin,bin_len,iin,bank_name,card_type,length_required,
                       country_code,country_name,network,currency,
                       latitude,longitude,source,harvested_at)
      VALUES (?,?,?,?,?,?,'CN','China','UNIONPAY','CNY',
              35.86166, 104.195397, 'chakahao-detail', datetime('now'))
      ON CONFLICT(bin) DO UPDATE SET
        bank_name=COALESCE(NULLIF(excluded.bank_name,''),bin.bank_name),
        card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
        length_required=COALESCE(excluded.length_required,bin.length_required)
    """, (r["bin"], len(r["bin"]), r["bin"], r["bank_name"],
          r["card_type"], r["length_required"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bins", nargs="*")
    ap.add_argument("--prefix", help="补整个前缀段（会逐个探测）")
    ap.add_argument("--range", help="数字范围，如 621678710-621678799")
    ap.add_argument("--delay", type=float, default=0.5)
    a = ap.parse_args()

    targets = list(a.bins)
    if a.prefix:
        targets += [a.prefix + "%02d" % i for i in range(100)]
    if a.range:
        lo, hi = a.range.split("-")
        targets += [str(i) for i in range(int(lo), int(hi) + 1)]

    conn = sqlite3.connect(DB)
    ok = miss = 0
    for b in targets:
        r = probe(b)
        if r:
            upsert(conn, r)
            ok += 1
            print(f"  + {b}  {r['bank_name']}  {r['card_type']}  {r['length_required']}位")
        else:
            miss += 1
        time.sleep(a.delay)
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n补入 {ok}，未命中 {miss}，库内总数 {total}")
    conn.close()


if __name__ == "__main__":
    main()
