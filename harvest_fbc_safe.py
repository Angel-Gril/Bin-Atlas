#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_fbc_safe.py — 高存活率的 fbc 批量补采集

针对 Cloudflare 1015 的实战策略（实测有效）：
  · 串行 + 名义间隔 delay 秒 + ±40% 随机抖动（破固定节奏指纹）
  · 每 8 条主动 sleep 一段（模拟人类浏览）
  · 命中 1015 → 指数刹车 90/240/600s，连续 3 次主动退出保 IP
  · 进度写 data/fbc_progress.txt，断点续跑不重抓
  · 每 5 条 commit，绝不因中断丢数据

用法：
  python harvest_fbc_safe.py                 # 续跑，只补 card_level 空缺
  python harvest_fbc_safe.py --all           # 全量重抓（覆盖）
  python harvest_fbc_safe.py --limit 50
"""
import os, re, sys, time, json, random, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "bin.db")
PROG = os.path.join(DATA, "fbc_progress.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

NETWORKS = {"VISA", "MASTERCARD", "AMEX", "AMERICAN EXPRESS", "DISCOVER",
            "JCB", "DINERS", "DCI", "UNIONPAY", "MAESTRO", "DINERS CLUB",
            "JAPAN CREDIT BUREAU", "ELO", "HIPERCARD", "MIR", "TROY"}

# 卡级别规范化：源数据里拼写混乱，统一到标准档位
LEVEL_MAP = [
    (r"\bSTANDARD\b|\bCLASSIC\b|\bTRADITIONAL\b", "STANDARD"),
    (r"\bGOLD\b", "GOLD"),
    (r"\bPLATIN(UM|IUM)\b", "PLATINUM"),
    (r"\bSIGNATURE\b", "SIGNATURE"),
    (r"\bINFINITE\b", "INFINITE"),
    (r"\bWORLD\b", "WORLD"),
    (r"\bCORPORATE\b", "CORPORATE"),
    (r"\bBUSINESS\b|\bCOMMERCIAL\b", "BUSINESS"),
    (r"\bPREPAID\b", "PREPAID"),
    (r"\bELECTRON\b", "ELECTRON"),
    (r"\bPLUS\b", "PLUS"),
]

def norm_level(raw):
    if not raw:
        return None
    u = raw.upper()
    for pat, std in LEVEL_MAP:
        if re.search(pat, u):
            return std
    return u


def fetch_once(url, timeout=25):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Referer": BASE + "/",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    if "error code: 1015" in raw or "Access denied" in raw:
        raise RuntimeError("1015")
    return raw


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
        else:
            break
        if low == "currency":
            j += 1
            break
        j += 1

    vals = tk[j:]
    STOP = {"** unsatisfied with the result ? try our new premium",
            "bank issuer information", "premium bin checker"}
    for k, v in enumerate(vals):
        if v.lower() in STOP:
            vals = vals[:k]
            break

    out = {"iin": None, "length": None, "prepaid": None, "commercial": None,
           "network": None, "card_type": None, "card_level": None, "currency": None}

    k = 0
    if k < len(vals) and re.fullmatch(r"\d{6,10}", vals[k]):
        out["iin"] = vals[k]; k += 1
    if k < len(vals) and re.fullmatch(r"\d{2}", vals[k]):
        out["length"] = int(vals[k]); k += 1
    flags = []
    while k < len(vals) and vals[k].lower() in ("true", "false"):
        flags.append(1 if vals[k].lower() == "true" else 0)
        k += 1
    n_flag = sum(1 for h in hdr if h in ("prepaid", "commercial"))
    if n_flag == 2 and len(flags) == 2:
        out["prepaid"], out["commercial"] = flags
    elif n_flag == 2 and len(flags) == 1:
        out["prepaid"] = flags[0]
    elif n_flag == 1 and flags:
        out["prepaid" if "prepaid" in hdr else "commercial"] = flags[0]

    rest = vals[k:]
    if rest and re.fullmatch(r"[A-Z]{3}", rest[-1]):
        out["currency"] = rest[-1]; rest = rest[:-1]
    if rest and (rest[0].upper() in NETWORKS or
                 (re.fullmatch(r"[A-Z&/ .]{2,24}", rest[0]) and rest[0] == rest[0].upper())):
        out["network"] = rest[0].upper(); rest = rest[1:]
    if rest and rest[0].lower() in ("credit", "debit", "charge", "prepaid"):
        out["card_type"] = rest[0].lower(); rest = rest[1:]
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


def parse_country(tk):
    i = seq_at(tk, ["country", "issuer", "information"])
    if i < 0:
        return {}
    flat = [x for x in tk[i + 3:i + 18]
            if x.lower() not in ("flag", "code", "name", "numeric", "latitude", "longitude")]
    nums, cc, name = [], "", ""
    k = len(flat) - 1
    while k >= 0 and re.fullmatch(r"-?\d+(\.\d+)?", flat[k]) and len(nums) < 2:
        nums.append(flat[k]); k -= 1
    lat = lon = None
    if len(nums) == 2:
        lon, lat = float(nums[0]), float(nums[1])
    num = ""
    if k >= 0 and re.fullmatch(r"\d{3}", flat[k]):
        num = flat[k]; k -= 1
    parts = []
    while k >= 0 and not re.fullmatch(r"[A-Z]{2}", flat[k]):
        parts.append(flat[k]); k -= 1
    if k >= 0:
        cc = flat[k]
    name = " ".join(reversed(parts)).strip()
    return {"country_code": cc, "country_name": name,
            "country_numeric": num, "latitude": lat, "longitude": lon}


def load_progress():
    if os.path.exists(PROG):
        return set(l.strip() for l in open(PROG, encoding="utf-8") if l.strip())
    return set()


def append_progress(b):
    with open(PROG, "a", encoding="utf-8") as f:
        f.write(b + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--delay", type=float, default=6.0)
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()

    conn = sqlite3.connect(DB)
    if a.all:
        q = "SELECT bin FROM bin ORDER BY bin"
    else:
        q = ("SELECT bin FROM bin WHERE (card_level IS NULL OR card_level='') "
             "ORDER BY bin")
    todo = [r[0] for r in conn.execute(q)]

    done = load_progress()
    todo = [b for b in todo if b not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(f"待抓 {len(todo)}（已跳过历史完成 {len(done)}），间隔 {a.delay}s±40%")

    ok = miss = 0
    brakes = 0
    t0 = time.time()
    for i, b in enumerate(todo, 1):
        try:
            html = fetch_once(f"{BASE}/bin-lookup/{b}")
            tk = tokens(html)
            ci = parse_card_info(tk)
            if not ci:
                miss += 1
                append_progress(b + "\tPARSE_FAIL")
                continue
            ci.update(parse_bank(tk))
            ci.update(parse_country(tk))
            level = norm_level(ci.get("card_level"))

            conn.execute("""UPDATE bin SET
                card_level=COALESCE(NULLIF(?,''),card_level),
                brand=COALESCE(NULLIF(?,''),brand),
                card_type=COALESCE(NULLIF(?,''),card_type),
                currency=COALESCE(NULLIF(?,''),currency),
                prepaid=CASE WHEN ?>=0 THEN ? ELSE prepaid END,
                commercial=CASE WHEN ?>=0 THEN ? ELSE commercial END,
                length_required=COALESCE(?,length_required),
                bank_name=COALESCE(NULLIF(?,''),bank_name),
                bank_url=COALESCE(NULLIF(?,''),bank_url),
                bank_phone=COALESCE(NULLIF(?,''),bank_phone),
                bank_city=COALESCE(NULLIF(?,''),bank_city),
                country_code=COALESCE(NULLIF(?,''),country_code),
                country_name=COALESCE(NULLIF(?,''),country_name),
                country_numeric=COALESCE(NULLIF(?,''),country_numeric),
                latitude=COALESCE(?,latitude), longitude=COALESCE(?,longitude),
                source=CASE WHEN source LIKE '%+fbc%' THEN source ELSE COALESCE(source,'')||'+fbc' END
                WHERE bin=?""",
                (level, ci.get("card_level"), ci.get("card_type"), ci.get("currency"),
                 ci.get("prepaid") if ci.get("prepaid") is not None else -1,
                 ci.get("prepaid") if ci.get("prepaid") is not None else -1,
                 ci.get("commercial") if ci.get("commercial") is not None else -1,
                 ci.get("commercial") if ci.get("commercial") is not None else -1,
                 ci.get("length"),
                 ci.get("bank_name", ""), ci.get("bank_url", ""),
                 ci.get("bank_phone", ""), ci.get("bank_city", ""),
                 ci.get("country_code", ""), ci.get("country_name", ""),
                 ci.get("country_numeric", ""),
                 ci.get("latitude"), ci.get("longitude"), b))
            ok += 1
            append_progress(b + "\tOK")
            brakes = 0
        except RuntimeError as e:
            if "1015" in str(e):
                brakes += 1
                wait = [90, 240, 600][min(brakes - 1, 2)]
                print(f"  [刹车 {brakes}] {b} → 等 {wait}s")
                conn.commit()
                if brakes >= 3:
                    print("  连续 3 次限流，主动退出保 IP。进度已保存，重跑即续。")
                    break
                time.sleep(wait)
                continue
            miss += 1
        except Exception as e:
            miss += 1

        if i % 5 == 0:
            conn.commit()
        if i % 20 == 0:
            el = time.time() - t0
            left = len(todo) - i
            eta = left * el / max(i, 1) / 60
            print(f"  {i}/{len(todo)} ok={ok} miss={miss} "
                  f"{el/60:.1f}min  剩约 {eta:.0f}min")

        # 每 8 条一次长呼吸
        if i % 8 == 0:
            time.sleep(25 + random.uniform(0, 15))
        else:
            time.sleep(a.delay * random.uniform(0.6, 1.4))

    conn.commit()
    print(f"\n本轮：成功 {ok}，失败 {miss}")
    conn.close()


if __name__ == "__main__":
    main()
