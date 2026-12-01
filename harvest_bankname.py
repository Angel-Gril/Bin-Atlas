#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
harvest_bankname.py — 用「银行页」补全国际段 bank_name

重大发现：
  /{country}_{bank}-bin-list-bank 页面同时包含
    ① 银行全名（页面里的 issuer 信息）
    ② 该银行的 BIN 列表（表格 BIN/Network/CardType/CardLevel）
  → 抓这个页面就能**一次拿到 BIN + 银行名**，完全不需要逐条请求被 Cloudflare 封的详情页。

这是补 bank_name 的唯一可行路径（此前 5.2% 的覆盖率就是因为只用了列表页）。

用法：
  python harvest_bankname.py --country united-states --delay 0.5
  python harvest_bankname.py --all --delay 0.45
"""
import os, re, sys, time, sqlite3, argparse
import urllib.request, urllib.error
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")
PROG = os.path.join(HERE, "data", "bankname_seen.txt")
BASE = "https://www.freebinchecker.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

COUNTRIES = {
 "united-states": "US", "united-kingdom": "GB", "japan": "JP",
 "germany": "DE", "france": "FR", "hong-kong": "HK", "taiwan": "TW",
 "singapore": "SG", "south-korea": "KR", "india": "IN", "brazil": "BR",
 "russian-federation": "RU", "australia": "AU", "canada": "CA",
 "mexico": "MX", "spain": "ES", "italy": "IT", "the-netherlands": "NL",
 "turkey": "TR", "indonesia": "ID", "thailand": "TH", "vietnam": "VN",
 "malaysia": "MY", "philippines": "PH", "united-arab-emirates": "AE",
 "saudi-arabia": "SA", "south-africa": "ZA", "nigeria": "NG",
 "argentina": "AR", "chile": "CL", "poland": "PL", "sweden": "SE",
 "switzerland": "CH", "austria": "AT", "belgium": "BE", "ireland": "IE",
 "new-zealand": "NZ", "israel": "IL", "norway": "NO", "denmark": "DK",
 "finland": "FI", "portugal": "PT", "greece": "GR", "czech-republic": "CZ",
 "hungary": "HU", "romania": "RO", "ukraine": "UA", "egypt": "EG",
 "kenya": "KE", "morocco": "MA", "pakistan": "PK", "bangladesh": "BD",
 "colombia": "CO", "peru": "PE", "uruguay": "UY",
}

# 银行页链接：/united-states_bank-of-america-bin-list-bank + 显示名
BANK_LINK_RE = re.compile(
    r'href="(/([a-z0-9\-]+)_([a-z0-9\-]+)-bin-list-bank)"[^>]*>([^<]+)</a>', re.S)

# 银行区块：Name | Website | Phone | City 后紧跟值
BANK_INFO_RE = re.compile(
    r"Name\|Website\|Phone\|City\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)")


def fetch(url, timeout=30, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": BASE + "/"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", "replace")
            if "error code: 1015" in raw or "Just a moment" in raw:
                time.sleep(90)
                return None
            return raw
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(4 * (i + 1))
        except Exception:
            time.sleep(4 * (i + 1))
    return None


def tokens(html):
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", html)
    t = re.sub(r"<[^>]+>", "|", t)
    t = unescape(t)
    t = re.sub(r"(\s*\|\s*)+", "|", t)
    return [x.strip() for x in t.split("|") if x.strip()]


def clean(s):
    return unescape(re.sub(r"<[^>]+>", "", s)).strip()


def extract_bank_info(html, tk):
    """从银行区块取 Name / Website / Phone / City。"""
    info = {}
    joined = "|".join(tk)
    m = BANK_INFO_RE.search(joined)
    if m:
        info["bank_name"] = m.group(1).strip()
        info["bank_url"] = m.group(2).strip()
        info["bank_phone"] = m.group(3).strip()
        info["bank_city"] = m.group(4).strip()
        return info
    # 退路：页面 <title> 或 h1 里通常带银行名
    m2 = re.search(r"<title>([^<]+)</title>", html)
    if m2:
        t = clean(m2.group(1))
        t = re.sub(r"\s*BIN\s*List.*$", "", t, flags=re.I).strip()
        if t:
            info["bank_name"] = t
    return info


def parse_bins(html):
    out = []
    for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", html):
        cells = [clean(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
        if len(cells) < 4:
            continue
        b = cells[0]
        if not re.fullmatch(r"\d{6,10}", b):
            continue
        out.append((b, cells[1].upper(), cells[2].lower(), cells[3].upper()))
    return out


def load():
    if os.path.exists(PROG):
        return set(l.strip() for l in open(PROG, encoding="utf-8") if l.strip())
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--country")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--budget", type=int, default=0)
    a = ap.parse_args()

    countries = ({a.country: COUNTRIES.get(a.country, "")}
                 if a.country else COUNTRIES)

    conn = sqlite3.connect(DB)
    seen = load()
    before_have = conn.execute(
        "SELECT COUNT(*) FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
    print(f"起始有银行名 {before_have} 条 | 已抓银行页 {len(seen)}")

    total_bank = total_bin = 0
    for cpage, cc in countries.items():
        html = fetch(f"{BASE}/{cpage}-bin-list")
        if not html:
            print(f"[skip] {cpage}")
            continue
        banks = BANK_LINK_RE.findall(html)
        uniq = {}
        for path, _, slug, name in banks:
            uniq[path] = clean(name)
        todo = [(p, n) for p, n in uniq.items() if p not in seen]
        print(f"\n{cpage}: {len(uniq)} 家银行，待抓 {len(todo)}")
        if a.budget and total_bank >= a.budget:
            break

        nb = nbin = 0
        for i, (path, hint_name) in enumerate(todo, 1):
            if a.budget and total_bank >= a.budget:
                break
            bh = fetch(f"{BASE}{path}")
            if not bh:
                continue
            tk = tokens(bh)
            info = extract_bank_info(bh, tk)
            bank = info.get("bank_name") or hint_name
            rows = parse_bins(bh)
            if bank and rows:
                for b, net, ct, lv in rows:
                    conn.execute("""
                      INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,
                                       brand,country_code,bank_name,bank_url,
                                       bank_phone,bank_city,source,harvested_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'fbc-bank',datetime('now'))
                      ON CONFLICT(bin) DO UPDATE SET
                        bank_name=COALESCE(NULLIF(bin.bank_name,''),excluded.bank_name),
                        bank_url=COALESCE(NULLIF(bin.bank_url,''),excluded.bank_url),
                        bank_phone=COALESCE(NULLIF(bin.bank_phone,''),excluded.bank_phone),
                        bank_city=COALESCE(NULLIF(bin.bank_city,''),excluded.bank_city),
                        network=COALESCE(NULLIF(excluded.network,''),bin.network),
                        card_type=COALESCE(NULLIF(excluded.card_type,''),bin.card_type),
                        card_level=COALESCE(NULLIF(excluded.card_level,''),bin.card_level),
                        country_code=COALESCE(NULLIF(excluded.country_code,''),bin.country_code),
                        source=CASE WHEN bin.source LIKE '%+bank' THEN bin.source
                                    ELSE COALESCE(bin.source,'')||'+bank' END
                    """, (b, len(b), b, net, ct, lv, lv or None, cc,
                          bank, info.get("bank_url", ""),
                          info.get("bank_phone", ""), info.get("bank_city", "")))
                    nbin += 1
                nb += 1
            seen.add(path)
            with open(PROG, "a", encoding="utf-8") as f:
                f.write(path + "\n")
            total_bank += 1
            total_bin += nbin
            if i % 25 == 0:
                conn.commit()
                have = conn.execute(
                    "SELECT COUNT(*) FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
                print(f"  {i}/{len(todo)} 有银行名 {have}")

        conn.commit()
        print(f"  → {cpage}: 银行 {nb} 家，关联 BIN {nbin} 条")

    conn.commit()
    after_have = conn.execute(
        "SELECT COUNT(*) FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''").fetchone()[0]
    tot = conn.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    print(f"\n银行页 {total_bank} 个 | 有银行名 {before_have} → {after_have} "
          f"({after_have*100.0/tot:.1f}% of {tot})")
    conn.close()


if __name__ == "__main__":
    main()
