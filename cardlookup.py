#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cardlookup.py — 卡号 / BIN 全字段校验与归属判定（本地优先 + 在线补全）

三层数据策略：
  L1 本地库 bin.db          —— 7652 条，离线秒出，覆盖卡组织/卡种/卡级/银行(中国段)/国家/货币/坐标
  L2 前缀规则表            —— 覆盖全部 ISO/IEC 7812 分配的卡组织段，库未命中也能判卡组织+应然长度
  L3 在线补全（可选）      —— binlist.net 免费 API，补银行名/官网/电话/城市/预付标记

判决三态（不给你假确定性）：
  CONFIRMED  Luhn 通过 + BIN 本地命中（归属可断言）
  PLAUSIBLE  Luhn 通过 + 前缀规则合法，但 BIN 未入库（只能到卡组织级）
  INVALID    Luhn 失败 —— 号码本身构造错误，与归属无关

用法：
  python cardlookup.py 6222020000000007
  python cardlookup.py 6222020000000007 --online
  python cardlookup.py 4571736000000000 --json
  python cardlookup.py --bin 457173 --online
  python cardlookup.py --batch cards.txt
"""
import os, sys, re, json, sqlite3, argparse, urllib.request, urllib.error, time

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
CACHE = os.path.join(HERE, "data", "online_cache.json")

# ------------------------------------------------------------------ Luhn
def luhn_sum(n):
    s = 0
    for i, ch in enumerate(reversed(n)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        s += d
    return s

def luhn_ok(n):
    return bool(n) and n.isdigit() and luhn_sum(n) % 10 == 0

# ------------------------------------------------------- ISO/IEC 7812 表
MII = {"1": "航空 Airlines", "2": "航空/金融 Airlines & Financial",
       "3": "旅行娱乐 Travel & Entertainment",
       "4": "银行金融 Banking & Financial",
       "5": "银行金融 Banking & Financial",
       "6": "商业/银行 Merchandising & Banking",
       "7": "石油 Petroleum", "8": "电信/医疗 Telecom & Healthcare",
       "9": "国家分配 National Assignment"}

NET_RULES = [
    ("4", (13, 16, 19), "Visa"),
    ("51", (16,), "Mastercard"), ("52", (16,), "Mastercard"),
    ("53", (16,), "Mastercard"), ("54", (16,), "Mastercard"),
    ("55", (16,), "Mastercard"),
    ("2221", (16,), "Mastercard"), ("2222", (16,), "Mastercard"),
    ("2223", (16,), "Mastercard"), ("2224", (16,), "Mastercard"),
    ("2225", (16,), "Mastercard"), ("2226", (16,), "Mastercard"),
    ("2227", (16,), "Mastercard"), ("2228", (16,), "Mastercard"),
    ("2229", (16,), "Mastercard"),
    ("23", (16,), "Mastercard"), ("24", (16,), "Mastercard"),
    ("25", (16,), "Mastercard"), ("26", (16,), "Mastercard"),
    ("270", (16,), "Mastercard"), ("271", (16,), "Mastercard"),
    ("2720", (16,), "Mastercard"),
    ("34", (15,), "American Express"), ("37", (15,), "American Express"),
    ("6011", (16, 19), "Discover"), ("65", (16, 19), "Discover"),
    ("644", (16, 19), "Discover"), ("645", (16, 19), "Discover"),
    ("646", (16, 19), "Discover"), ("647", (16, 19), "Discover"),
    ("648", (16, 19), "Discover"), ("649", (16, 19), "Discover"),
    ("35", (16, 17, 18, 19), "JCB"),
    ("30", (14, 16, 19), "Diners Club"), ("36", (14,), "Diners Club"),
    ("38", (14,), "Diners Club"),
    ("62", (16, 17, 18, 19), "UnionPay 银联"),
    ("50", tuple(range(12, 20)), "Maestro"),
    ("56", tuple(range(12, 20)), "Maestro"),
    ("57", tuple(range(12, 20)), "Maestro"),
    ("58", tuple(range(12, 20)), "Maestro"),
    ("63", tuple(range(12, 20)), "Maestro"),
    ("67", tuple(range(12, 20)), "Maestro"),
    ("639", tuple(range(12, 20)), "Maestro"),
]

def prefix_rule(d):
    best = None
    for pfx, lens, name in NET_RULES:
        if d.startswith(pfx) and (best is None or len(pfx) > len(best[0])):
            best = (pfx, lens, name)
    return best

# ------------------------------------------------------------- 本地库
def db_lookup(d):
    if not os.path.exists(DB):
        return None
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    hit = None
    for ln in (10, 9, 8, 7, 6):
        if len(d) >= ln:
            r = conn.execute("SELECT * FROM bin WHERE bin=?", (d[:ln],)).fetchone()
            if r:
                hit = dict(r)
                break
    conn.close()
    return hit

# --------------------------------------------------------- 在线补全
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

def load_cache():
    if os.path.exists(CACHE):
        try:
            return json.load(open(CACHE, encoding="utf-8"))
        except Exception:
            return {}
    return {}

def save_cache(c):
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(c, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def online_lookup(bin6or8, cache):
    """binlist.net 免费端点。命中缓存则不请求。"""
    if bin6or8 in cache:
        return cache[bin6or8], "cache"
    try:
        req = urllib.request.Request(
            "https://lookup.binlist.net/" + bin6or8,
            headers={"User-Agent": UA, "Accept-Version": "3"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode())
        cache[bin6or8] = d
        save_cache(cache)
        return d, "online"
    except urllib.error.HTTPError as e:
        if e.code == 404:
            cache[bin6or8] = {"_nf": 1}
            save_cache(cache)
            return {"_nf": 1}, "online(404)"
        return None, f"online-err HTTP {e.code}"
    except Exception as e:
        return None, f"online-err {type(e).__name__}"

# ------------------------------------------------------------- 判定
def analyze(raw, online=False, cache=None):
    digits = re.sub(r"\D", "", raw or "")
    o = {"input": raw, "digits": digits, "length": len(digits)}
    if not digits:
        o.update(verdict="INVALID", reason="无有效数字", confidence=0)
        return o

    o["luhn_ok"] = luhn_ok(digits)
    o["luhn_sum"] = luhn_sum(digits)
    o["mii"] = digits[0]
    o["mii_industry"] = MII.get(digits[0], "未知")
    o["bin6"] = digits[:6]
    o["bin8"] = digits[:8]

    rule = prefix_rule(digits)
    o["rule_network"] = rule[2] if rule else None
    o["rule_lengths"] = list(rule[1]) if rule else []
    o["length_matches_rule"] = (len(digits) in rule[1]) if rule else None

    hit = db_lookup(digits)

    # 在线补全（仅当启用且本地缺银行名）
    onl, onl_src = None, None
    if online:
        key = digits[:8] if len(digits) >= 8 else digits[:6]
        onl, onl_src = online_lookup(key, cache or {})
        if onl and onl.get("_nf"):
            onl = None

    def pick(local_key, onl_path):
        """本地优先，在线兜底。"""
        v = hit.get(local_key) if hit else None
        if v not in (None, "", -1):
            return v, "local"
        cur = onl
        for p in onl_path:
            if cur is None:
                break
            cur = cur.get(p) if isinstance(cur, dict) else None
        if cur not in (None, "", {}):
            return cur, "online"
        return None, None

    o["network"], s = pick("network", ["scheme"])
    o["network"] = (o["network"] or o["rule_network"] or "")
    o["network"] = o["network"].upper() if o["network"] else ""
    o["card_type"], _ = pick("card_type", ["type"])
    o["card_level"], _ = pick("card_level", [])
    o["brand"], _ = pick("brand", ["brand"])
    o["currency"], _ = pick("currency", ["country", "currency"])
    o["bank_name"], o["_src_bank"] = pick("bank_name", ["bank", "name"])
    o["bank_url"], _ = pick("bank_url", ["bank", "url"])
    o["bank_phone"], _ = pick("bank_phone", ["bank", "phone"])
    o["bank_city"], _ = pick("bank_city", ["bank", "city"])
    o["country_code"], _ = pick("country_code", ["country", "alpha2"])
    o["country_name"], _ = pick("country_name", ["country", "name"])
    o["country_numeric"], _ = pick("country_numeric", ["country", "numeric"])
    o["latitude"], _ = pick("latitude", ["country", "latitude"])
    o["longitude"], _ = pick("longitude", ["country", "longitude"])
    o["length_required"] = hit.get("length_required") if hit else None
    o["prepaid"] = hit.get("prepaid") if hit else None
    o["commercial"] = hit.get("commercial") if hit else None
    if onl and o["prepaid"] in (None, -1):
        pv = onl.get("prepaid")
        o["prepaid"] = 1 if pv is True else (0 if pv is False else None)
    o["matched_bin"] = hit.get("bin") if hit else None
    o["source"] = hit.get("source") if hit else None
    o["online_used"] = onl_src

    # 联名卡：优先使用独立 cobrand 字段；无该字段时保留旧的 brand 推断
    o["cobrand"] = hit.get("cobrand") if hit else None
    if not o["cobrand"]:
        bs = ((o.get("brand") or "") + " " + (o.get("card_level") or "")).upper()
        for kw, org in [("REVOLUT", "Revolut"), ("N26", "N26"), ("WISE", "Wise"),
                        ("CASH APP", "Cash App"),
                        ("DANKORT", "Dankort (丹麦本币联营)"),
                        ("ELECTRON", "Visa Electron")]:
            if kw in bs:
                o["cobrand"] = org
                break
    o.setdefault("cobrand", None)

    # 三态
    if not o["luhn_ok"]:
        o["verdict"] = "INVALID"
        o["reason"] = (f"Luhn 校验失败（校验和 {o['luhn_sum']} mod 10 = "
                       f"{o['luhn_sum'] % 10}）")
    elif hit or onl:
        o["verdict"] = "CONFIRMED"
        src = "本地库" if hit else "在线 API"
        o["reason"] = f"Luhn 通过 + BIN {o['matched_bin'] or (digits[:8])} {src}命中"
    elif o["rule_lengths"]:
        o["verdict"] = "PLAUSIBLE"
        o["reason"] = (f"Luhn 通过 + 前缀符合 {o['rule_network']} 规则，"
                       f"但该卡段未命中数据源，归属只能到卡组织级")
    else:
        o["verdict"] = "PLAUSIBLE"
        o["reason"] = "Luhn 通过，但前缀未匹配任何已知卡组织规则"

    c = 0
    if o["luhn_ok"]: c += 40
    if hit: c += 30
    elif onl: c += 25
    if o["length_matches_rule"]: c += 10
    if o["bank_name"]: c += 10
    if o["country_code"]: c += 5
    if o["prepaid"] in (0, 1): c += 5
    o["confidence"] = min(c, 100)
    return o

# ------------------------------------------------------------- 展示
def render(a):
    icon = {"CONFIRMED": "[OK]  ", "PLAUSIBLE": "[WARN]", "INVALID": "[FAIL]"}[a["verdict"]]
    L = ["=" * 64,
         f"  {icon} {a['verdict']}    置信度 {a.get('confidence',0)}/100",
         f"  理由: {a.get('reason','')}",
         "=" * 64,
         f"  输入号          : {a['input']}",
         f"  规范化          : {a['digits']}  ({a['length']} 位)",
         f"  Luhn (韦恩)校验 : {'PASS' if a['luhn_ok'] else 'FAIL'}"
         f"   (sum mod 10 = {a['luhn_sum'] % 10})",
         "",
         "  -- 行业 --",
         f"  MII 首位        : {a['mii']} -> {a['mii_industry']}",
         "",
         "  -- 卡组织 --",
         f"  卡组织          : {a.get('network') or '未识别'}",
         f"  卡种 Type       : {a.get('card_type') or '—'}",
         f"  卡级别 Level    : {a.get('card_level') or '—'}",
         f"  品牌 Brand      : {a.get('brand') or '—'}",
         f"  前缀规则        : {a.get('rule_network') or '未命中'}"
         f"  应然长度 {a.get('rule_lengths') or '—'}",
         "",
         "  -- 发卡行 --",
         f"  银行            : {a.get('bank_name') or '—'}",
         f"  官网            : {a.get('bank_url') or '—'}",
         f"  电话            : {a.get('bank_phone') or '—'}",
         f"  城市            : {a.get('bank_city') or '—'}",
         "",
         "  -- 国家 / 货币 / 坐标 --",
         f"  国家            : {a.get('country_name') or '—'}"
         f"  [{a.get('country_code') or '??'}]"
         f"  ISO数字 {a.get('country_numeric') or '—'}",
         f"  货币            : {a.get('currency') or '—'}"]
    if a.get("latitude") is not None:
        L += [f"  经纬度          : {a['latitude']}, {a['longitude']}",
              f"  地图            : https://maps.google.com/?q={a['latitude']},{a['longitude']}"]
    else:
        L += ["  经纬度          : —"]
    pv, cv = a.get("prepaid"), a.get("commercial")
    L += ["", "  -- 风险标记 --",
          f"  预付卡 Prepaid  : {'YES' if pv == 1 else 'NO' if pv == 0 else '未提供'}",
          f"  商业卡 Commercial: {'YES' if cv == 1 else 'NO' if cv == 0 else '未提供'}",
          f"  联名卡 Co-brand : {a.get('cobrand') or '未提供'}",
          "",
          f"  命中 BIN        : {a.get('matched_bin') or '—'}",
          f"  数据来源        : {a.get('source') or '—'}"
          f"   在线: {a.get('online_used') or '未启用'}",
          "=" * 64]
    return "\n".join(L)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("card", nargs="*")
    ap.add_argument("--bin", help="仅查 BIN")
    ap.add_argument("--online", action="store_true", help="启用 binlist 在线补全")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--batch", help="批量文件，每行一个卡号")
    a = ap.parse_args()

    cache = load_cache() if a.online else {}
    targets = []
    if a.batch:
        targets = [l.strip() for l in open(a.batch, encoding="utf-8") if l.strip()]
    elif a.bin:
        targets = [a.bin]
    else:
        targets = ["".join(a.card)]
    if not targets or not targets[0]:
        ap.print_help(); return

    results = []
    for t in targets:
        r = analyze(t, a.online, cache)
        results.append(r)
        if a.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(render(r))
            print()
    if a.batch and not a.json:
        okc = sum(1 for r in results if r["verdict"] == "CONFIRMED")
        pl = sum(1 for r in results if r["verdict"] == "PLAUSIBLE")
        bad = sum(1 for r in results if r["verdict"] == "INVALID")
        print(f"合计 {len(results)}：CONFIRMED {okc} / PLAUSIBLE {pl} / INVALID {bad}")

if __name__ == "__main__":
    main()

