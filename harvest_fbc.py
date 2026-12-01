#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_fbc.py — 从 freebinchecker 单 BIN 页补 card_level / prepaid / commercial / brand

核心难点（此前解析错位的根因）：
  "Card Information" 表的**表头恒为 8 列**：
      IIN | Length Required | Prepaid | Commercial | Network | Card Type | Card Level | Currency
  但**值列数不固定** —— 当 Prepaid/Commercial 为 false 时，该列被整列省略。
  例子：
      表头  IIN Length Prepaid Commercial Network Type Level Currency  (8)
      值    625187         false    false    UNIONPAY credit STANDARD CNY (6)
  → 按固定位置取值必然错位。

本脚本用「表头-值对齐」算法：
  1. 取表头序列 H 与值序列 V
  2. 已知哪些表头可缺（Prepaid / Commercial / Card Level / Currency）
  3. 从左扫描：遇到 "true"/"false" 就依次消费一个 flag 表头；
     遇到 network 词消费 Network；剩余尾部按 Currency/Level/Type 从右往左对齐
"""
import os, re, sys, time, json, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

NETWORKS = {"VISA", "MASTERCARD", "AMEX", "AMERICAN EXPRESS", "DISCOVER",
            "JCB", "DINERS", "DCI", "UNIONPAY", "MAESTRO", "DINERS CLUB",
            "JAPAN CREDIT BUREAU", "ELO", "HIPERCARD", "MIR", "TROY"}


def fetch(url, timeout=25, retries=4, backoff=8):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/",
                "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "error code: 1015" in raw or "Access denied" in raw:
                time.sleep(backoff * (3 ** i))
                continue
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(backoff * (2 ** i))
        except Exception:
            time.sleep(backoff * (2 ** i))
    return None


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    t = unescape(t)
    t = re.sub(r"(\s*\|\s*)+", "|", t)
    return [x.strip() for x in t.split("|") if x.strip()]


def seq_at(tk, seq, start=0):
    n = len(seq)
    for i in range(start, len(tk) - n + 1):
        if all(tk[i + j].lower() == seq[j] for j in range(n)):
            return i
    return -1


def parse_card_info(tk):
    """
    返回 {iin, length, prepaid, commercial, network, card_type, card_level, currency}
    用表头-值对齐，容许列缺失。
    """
    # 锚点：单 token 'IIN / BIN' 或分裂场景都兼容
    i_hdr = -1
    for i, t in enumerate(tk):
        if re.fullmatch(r"iin\s*/\s*bin", t, re.I):
            i_hdr = i
            break
    if i_hdr < 0:
        for i, t in enumerate(tk):
            if t.lower() == "card information":
                i_hdr = i
                break
    if i_hdr < 0:
        return None
    i_hdr += 1

    # 收集表头直到 Currency（含）
    hdr = []
    j = i_hdr
    while j < len(tk) and j < i_hdr + 24:
        low = tk[j].lower().strip()
        if low.startswith("length"):
            hdr.append("length")
        elif low in ("prepaid", "commercial", "currency"):
            hdr.append(low)
        elif "network" in low:
            hdr.append("network")
        elif low in ("card type", "type"):
            hdr.append("type")
        elif "level" in low:
            hdr.append("level")
        elif re.fullmatch(r"iin\s*/\s*bin", low):
            hdr.append("iin")
        else:
            break
        if low == "currency":
            j += 1
            break
        j += 1

    vals = tk[j:]
    # 截到第一个已知噪音
    STOP = {"** unsatisfied with the result ? try our new premium",
            "bank issuer information"}
    cut = len(vals)
    for k, v in enumerate(vals):
        if v.lower() in STOP or v.lower() == "premium bin checker":
            cut = k
            break
    vals = vals[:cut]

    out = {"iin": None, "length": None, "prepaid": None, "commercial": None,
           "network": None, "card_type": None, "card_level": None, "currency": None}

    # 从左消费：INNN / length / flags / network
    k = 0
    # iin
    if k < len(vals) and re.fullmatch(r"\d{6,10}", vals[k]):
        out["iin"] = vals[k]; k += 1
    # length（可能缺失）
    if k < len(vals) and re.fullmatch(r"\d{2}", vals[k]):
        out["length"] = int(vals[k]); k += 1
    # flags：连续 true/false
    flags = []
    while k < len(vals) and vals[k].lower() in ("true", "false"):
        flags.append(1 if vals[k].lower() == "true" else 0)
        k += 1
    # 按表头里 flag 的数量分配
    n_flag_hdr = sum(1 for h in hdr if h in ("prepaid", "commercial"))
    if n_flag_hdr == 2 and len(flags) == 2:
        out["prepaid"], out["commercial"] = flags
    elif n_flag_hdr == 2 and len(flags) == 1:
        out["prepaid"] = flags[0]
    elif n_flag_hdr == 1 and len(flags) == 1:
        out["prepaid" if "prepaid" in hdr else "commercial"] = flags[0]

    rest = vals[k:]
    # currency：尾部 3 位纯大写字母
    if rest and re.fullmatch(r"[A-Z]{3}", rest[-1]):
        out["currency"] = rest[-1]; rest = rest[:-1]
    # network：首项出现在已知集合 or 全大写短词
    if rest and (rest[0].upper() in NETWORKS or
                 (re.fullmatch(r"[A-Z&/ .]{2,24}", rest[0]) and len(rest[0]) <= 24
                  and rest[0].upper() == rest[0])):
        out["network"] = rest[0].upper(); rest = rest[1:]
    # card_type：credit/debit/charge/prepaid
    if rest and rest[0].lower() in ("credit", "debit", "charge", "prepaid"):
        out["card_type"] = rest[0].lower(); rest = rest[1:]
    # 剩下全部是 card_level / brand
    if rest:
        out["card_level"] = " ".join(rest).strip().upper()
    return out


def parse_bank(tk):
    i = seq_at(tk, ["bank", "issuer", "information"])
    if i < 0:
        return {}
    i2 = seq_at(tk, ["country", "issuer", "information"], i + 1)
    seg = tk[i:(i2 if i2 > 0 else i + 14)]
    v = [x for x in seg if x.lower() not in
         ("bank", "issuer", "information", "name", "website", "phone", "city")]
    if not v:
        return {}
    out = {"bank_name": v[0]}
    tail = v[1:]
    if tail and re.match(r"^[\+\d][\d\s\-\(\)\.]{5,}", tail[-1]):
        out["bank_phone"] = tail.pop()
    if tail and ("." in tail[-1] or "http" in tail[-1].lower()):
        out["bank_url"] = tail.pop()
    if tail:
        out["bank_city"] = tail[-1]
    return out


def probe(b):
    html = fetch(f"{BASE}/bin-lookup/{b}")
    if not html:
        return None
    tk = tokens(html)
    ci = parse_card_info(tk)
    if not ci:
        return None
    bk = parse_bank(tk)
    ci.update(bk)
    return ci


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=3.0)
    ap.add_argument("--only-missing", action="store_true",
                    help="只补 card_level 为空的行")
    ap.add_argument("--test", nargs="*", help="只测这几个 BIN")
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    if a.test:
        for b in a.test:
            r = probe(b)
            print(b, "->", json.dumps(r, ensure_ascii=False))
        return

    q = "SELECT bin FROM bin ORDER BY bin"
    if a.only_missing:
        q = ("SELECT bin FROM bin WHERE (card_level IS NULL OR card_level='') "
             "ORDER BY bin")
    todo = [r[0] for r in conn.execute(q)]
    if a.limit:
        todo = todo[:a.limit]
    print(f"待补 {len(todo)} 条，间隔 {a.delay}s")

    ok = miss = 0
    t0 = time.time()
    for i, b in enumerate(todo, 1):
        r = probe(b)
        if r:
            conn.execute("""UPDATE bin SET
                card_level=COALESCE(NULLIF(?,''),card_level),
                brand=COALESCE(NULLIF(?,''),brand),
                card_type=COALESCE(NULLIF(?,''),card_type),
                currency=COALESCE(NULLIF(?,''),currency),
                prepaid=CASE WHEN ?>=0 THEN ? ELSE prepaid END,
                commercial=CASE WHEN ?>=0 THEN ? ELSE commercial END,
                bank_name=COALESCE(NULLIF(?,''),bank_name),
                bank_url=COALESCE(NULLIF(?,''),bank_url),
                bank_phone=COALESCE(NULLIF(?,''),bank_phone),
                bank_city=COALESCE(NULLIF(?,''),bank_city),
                source=COALESCE(source,'')||'+fbc'
                WHERE bin=?""",
                (r.get("card_level"), r.get("card_level"), r.get("card_type"),
                 r.get("currency"),
                 r.get("prepaid") if r.get("prepaid") is not None else -1,
                 r.get("prepaid") if r.get("prepaid") is not None else -1,
                 r.get("commercial") if r.get("commercial") is not None else -1,
                 r.get("commercial") if r.get("commercial") is not None else -1,
                 r.get("bank_name", ""), r.get("bank_url", ""),
                 r.get("bank_phone", ""), r.get("bank_city", ""), b))
            ok += 1
        else:
            miss += 1
        if i % 25 == 0:
            conn.commit()
            el = time.time() - t0
            print(f"  {i}/{len(todo)} ok={ok} miss={miss} {el/60:.1f}min ({i/max(el,1):.2f}/s)")
        time.sleep(a.delay)

    conn.commit()
    print(f"\n补全 {ok}，失败 {miss}")
    conn.close()


if __name__ == "__main__":
    main()
