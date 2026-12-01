#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_length.py — 用 chakahao 详情页补全 length_required / 卡种

详情页 /cardbin/html/{bin}.html 结构稳定，含：
  "622202开头的银行卡是工商银行借记卡"
  "622202开头的银行卡类型是工商银行E时代卡借记卡"
  "622202开头的银行卡号数字长度为19位 如：622202xxxxxxxxxxxxx"

只对 length_required 为 NULL 的 CN 段发起请求，带重试与限速。
"""
import os, re, sys, time, sqlite3, argparse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.chakahao.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

RE_MARK = re.compile(r"(\d{6,10})开头的银行卡是(.+?)(贷记卡|借记卡|准贷记卡|预付卡)")
RE_TYPE = re.compile(r"开头的银行卡类型是(.+?)(贷记卡|借记卡|准贷记卡|预付卡)")
RE_LEN = re.compile(r"银行卡号数字长度为(\d{2})位")

TYPE_MAP = {"贷记卡": "credit", "借记卡": "debit", "准贷记卡": "credit", "预付卡": "prepaid"}


def fetch(url, timeout=20, retries=4):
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
    t = re.sub(r"\s+", "", t)
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    q = ("SELECT bin FROM bin WHERE country_code='CN' "
         "AND (length_required IS NULL) ORDER BY bin")
    todo = [r[0] for r in conn.execute(q)]
    if a.limit:
        todo = todo[:a.limit]
    print(f"待补长度 {len(todo)} 条")

    ok = miss = 0
    t0 = time.time()
    for i, b in enumerate(todo, 1):
        html = fetch(f"{BASE}/cardbin/html/{b}.html")
        if not html:
            miss += 1
            continue
        t = text_of(html)
        m_len = RE_LEN.search(t)
        m_mark = RE_MARK.search(t)
        m_type = RE_TYPE.search(t)
        ln = int(m_len.group(1)) if m_len else None
        ct = ""
        if m_type:
            ct = TYPE_MAP.get(m_type.group(2), "")
        elif m_mark:
            ct = TYPE_MAP.get(m_mark.group(3), "")
        if ln or ct:
            conn.execute(
                "UPDATE bin SET length_required=COALESCE(?, length_required), "
                "card_type=COALESCE(NULLIF(?,''), card_type) WHERE bin=?",
                (ln, ct, b))
            ok += 1
        else:
            miss += 1
        if i % 100 == 0:
            conn.commit()
            el = time.time() - t0
            print(f"  {i}/{len(todo)} ok={ok} miss={miss} {el/60:.1f}min")
        time.sleep(a.delay)

    conn.commit()
    left = conn.execute("SELECT COUNT(*) FROM bin WHERE country_code='CN' AND length_required IS NULL").fetchone()[0]
    print(f"\n补全 {ok}，失败 {miss}，CN 段仍缺长度 {left}")
    conn.close()


if __name__ == "__main__":
    main()
