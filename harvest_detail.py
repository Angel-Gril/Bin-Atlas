#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_detail.py — 慢速补全详情页字段（currency / bank / lat-lon / prepaid）

策略（针对 Cloudflare 1015）：
  · 串行 + 3.5s 间隔 + 请求间随机抖动
  · 检测到 1015 立刻全局刹车 120s，连续 3 次则退出（保护 IP）
  · 幂等：已有 currency 的 BIN 默认跳过，支持断点续跑
"""
import os, re, sys, time, random, sqlite3, argparse, urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data"); DB = os.path.join(DATA, "bin.db")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

CARD_LABELS = {"iin", "bin", "/", "length required", "prepaid", "commercial",
               "network company", "card type", "card level", "currency",
               "card information", "bank issuer information",
               "country issuer information"}
BANK_LABELS = {"name", "website", "phone", "city"}
COUNTRY_LABELS = {"flag", "code", "numeric", "latitude", "longitude"}


def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Referer": BASE + "/",
        "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    t = unescape(t)
    t = re.sub(r"(\s*\|\s*)+", "|", t)
    return [x.strip() for x in t.split("|") if x.strip()]


def parse(html, qbin):
    tk = tokens(html)

    def seq_at(seq, start=0):
        n = len(seq)
        for i in range(start, len(tk) - n + 1):
            if all(tk[i + j].lower() == seq[j] for j in range(n)):
                return i
        return -1

    i_card = seq_at(["iin", "/", "bin"])
    if i_card < 0:
        i_card = seq_at(["card", "information"])
    i_bank = seq_at(["bank", "issuer", "information"], max(i_card, 0) + 1)
    i_ctry = seq_at(["country", "issuer", "information"], max(i_bank, 0) + 1)
    if min(i_card, i_bank, i_ctry) < 0:
        return None

    card = tk[i_card:i_bank]
    bank = tk[i_bank:i_ctry]
    i_end = seq_at(["related", "contents"], i_ctry + 1)
    ctry = tk[i_ctry:(i_end if i_end > 0 else len(tk))][:16]

    rec = {"bin": qbin}
    cv = [x for x in card if x.lower() not in CARD_LABELS]

    # Length Required：首个纯2位数字
    length = next((int(x) for x in cv if re.fullmatch(r"\d{2}", x)), None)
    rec["length_required"] = length

    # Prepaid / Commercial：真值按顺序
    flags = [1 if x.lower() == "true" else 0 for x in cv
             if x.lower() in ("true", "false")]
    has_p = any(x.lower() == "prepaid" for x in card)
    has_c = any(x.lower() == "commercial" for x in card)
    rec["prepaid_flag"] = flags[0] if (has_p and len(flags) >= 1) else -1
    rec["commercial"] = flags[1] if (has_c and len(flags) >= 2) else -1

    # 剩余：去掉 length 与真值
    rest = [x for x in cv if x.lower() not in ("true", "false")
            and x != str(length) and x != qbin]
    # currency：末尾 3 位纯大写字母
    currency = ""
    for i in range(len(rest) - 1, -1, -1):
        if re.fullmatch(r"[A-Z]{3}", rest[i]):
            currency = rest[i]; rest.pop(i); break
    rec["currency"] = currency
    # network / type / level 依次取前三
    rec["network_d"] = rest[0].upper() if len(rest) > 0 else ""
    rec["card_type_d"] = rest[1].lower() if len(rest) > 1 else ""
    rec["card_level_d"] = rest[2].upper() if len(rest) > 2 else ""

    # Bank
    bv = [x for x in bank if x.lower() not in BANK_LABELS and x.lower() != qbin]
    city = phone = url = ""
    tail = list(bv)
    if tail:
        if re.match(r"^(\+|\d)[\d\s\-\(\)\.]{5,}", tail[-1]):
            phone = tail.pop()
        elif "." in tail[-1] and " " not in tail[-1]:
            url = tail.pop()
        elif len(tail) > 1:
            city = tail.pop()
    if tail and ("." in tail[-1] or "http" in tail[-1].lower()):
        url = tail.pop()
    rec["bank_name"] = " ".join(tail).strip()
    rec["bank_url"] = url; rec["bank_phone"] = phone; rec["bank_city"] = city

    # Country
    flat = [x for x in ctry if x.lower() not in COUNTRY_LABELS and x.lower() != qbin]
    lat = lon = None; num = ""; cc = ""; cname = ""
    nums = []
    i = len(flat) - 1
    while i >= 0 and re.fullmatch(r"-?\d+(\.\d+)?", flat[i]) and len(nums) < 2:
        nums.append(flat[i]); i -= 1
    if len(nums) == 2:
        lon, lat = float(nums[0]), float(nums[1])
    if i >= 0 and re.fullmatch(r"\d{3}", flat[i]):
        num = flat[i]; i -= 1
    parts = []
    while i >= 0 and not re.fullmatch(r"[A-Z]{2}", flat[i]):
        parts.append(flat[i]); i -= 1
    if i >= 0: cc = flat[i]
    cname = " ".join(reversed(parts)).strip()
    rec.update({"latitude": lat, "longitude": lon, "country_numeric": num,
                "country_code_d": cc, "country_name_d": cname})
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=3.5)
    ap.add_argument("--all", action="store_true", help="含已有 currency 的也重抓")
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    q = "SELECT bin FROM bin WHERE currency IS NULL OR currency='' ORDER BY bin"
    if a.all:
        q = "SELECT bin FROM bin ORDER BY bin"
    todo = [r[0] for r in conn.execute(q)]
    if a.limit:
        todo = todo[:a.limit]
    print(f"待抓详情 {len(todo)} 条，间隔 {a.delay}s，预估 {len(todo)*a.delay/60:.0f} 分钟")

    ok = fail = brake = 0
    t0 = time.time()
    for i, b in enumerate(todo, 1):
        try:
            html = fetch(f"{BASE}/bin-lookup/{b}")
            if "error code: 1015" in html or "Access denied" in html:
                raise RuntimeError("1015")
            rec = parse(html, b)
            if rec and rec.get("bank_name"):
                conn.execute("""UPDATE bin SET
                    length_required=COALESCE(?,length_required),
                    prepaid=CASE WHEN ?>0 THEN ? ELSE prepaid END,
                    commercial=CASE WHEN ?>0 THEN ? ELSE commercial END,
                    currency=COALESCE(NULLIF(?,''),currency),
                    bank_name=COALESCE(NULLIF(?,''),bank_name),
                    bank_url=COALESCE(NULLIF(?,''),bank_url),
                    bank_phone=COALESCE(NULLIF(?,''),bank_phone),
                    bank_city=COALESCE(NULLIF(?,''),bank_city),
                    country_code=COALESCE(NULLIF(?,''),country_code),
                    country_name=COALESCE(NULLIF(?,''),country_name),
                    country_numeric=COALESCE(NULLIF(?,''),country_numeric),
                    latitude=COALESCE(?,latitude), longitude=COALESCE(?,longitude),
                    source=COALESCE(source,'')||'+detail'
                    WHERE bin=?""",
                    (rec["length_required"],
                     rec["prepaid_flag"], rec["prepaid_flag"],
                     rec["commercial"], rec["commercial"],
                     rec["currency"], rec["bank_name"], rec["bank_url"],
                     rec["bank_phone"], rec["bank_city"],
                     rec["country_code_d"], rec["country_name_d"],
                     rec["country_numeric"], rec["latitude"], rec["longitude"], b))
                ok += 1
            else:
                fail += 1
        except Exception as e:
            if "1015" in str(e) or "429" in str(e) or "403" in str(e):
                brake += 1
                print(f"  [刹车] {b} → 限流，等 120s (第 {brake} 次)")
                conn.commit()
                if brake >= 3:
                    print("  连续限流 3 次，保护 IP，退出。已入库进度保留。")
                    break
                time.sleep(120); continue
            fail += 1
        if i % 20 == 0:
            conn.commit()
            el = time.time() - t0
            print(f"  {i}/{len(todo)} ok={ok} fail={fail} {el/60:.1f}min "
                  f"({i/max(el,1):.2f}/s)")
        time.sleep(a.delay + random.uniform(0, 1.5))
    conn.commit(); conn.close()
    print(f"\n完成：成功 {ok}，失败 {fail}，限流中止 {brake}")


if __name__ == "__main__":
    main()
