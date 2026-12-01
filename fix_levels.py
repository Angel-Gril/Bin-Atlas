#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_levels.py — 精准归一 card_level 到 16 档标准 + 保留合法特殊档

修复 norm_levels2.py 的过度清理：新抓的 6.5 万条里
  TRADITIONAL / PLATINIUM / ELECTRONIC / PRE-PAID 等是合法别名，应映射而非清空

映射表（左=源站写法，右=标准档位）：
  TRADITIONAL      -> STANDARD      (Visa Traditional = 普卡)
  VISA CLASSIC     -> STANDARD
  PLATINIUM        -> PLATINUM      (拼写错误)
  ELECTRONIC       -> ELECTRON
  PRE-PAID         -> PREPAID
  STANDARD PREPAID -> PREPAID
  COMMERCIAL/CORP  -> BUSINESS
  GOLD/PREM        -> GOLD
  VISA/DANKORT     -> STANDARD      (联名信息另存 brand)
  MAESTRO/BANCONTACT -> STANDARD
  VISA.            -> STANDARD

保留的合法特殊档（银联/区域市场特有，不强行归一）：
  TITANIUM / BLACK / FLEET / GIFT / EXECUTIVE / RUS / QUANTUM /
  MASTERMONEY / AARP / PAYPASS / MULTIPLO / OUROCARD / PMJDY /
  SALUTE / WOOLWORTHS / ALIMENTACAO / AGRO / PROPRIETARY
"""
import sqlite3

DB = "data/bin.db"

ALIAS = {
    "TRADITIONAL": "STANDARD",
    "VISA CLASSIC": "STANDARD",
    "VISA TRADITIONAL": "STANDARD",
    "VISA.": "STANDARD",
    "VISA/DANKORT": "STANDARD",
    "MAESTRO/BANCONTACT": "STANDARD",
    "PLATINIUM": "PLATINUM",
    "ELECTRONIC": "ELECTRON",
    "PRE-PAID": "PREPAID",
    "STANDARD PREPAID": "PREPAID",
    "COMMERCIAL/CORP": "BUSINESS",
    "COMMERCIAL DEBIT": "BUSINESS",
    "COMMERCIAL CREDIT": "BUSINESS",
    "BUSINESS CARD": "BUSINESS",
    "GOLD/PREM": "GOLD",
    "CONSUMER CREDIT - REWARDS": "REWARDS",
    "CONSUMER DEBIT": "STANDARD",
}

KEEP = {
    "STANDARD", "GOLD", "PLATINUM", "SIGNATURE", "INFINITE", "WORLD",
    "BUSINESS", "CORPORATE", "PURCHASING", "PREPAID", "ELECTRON", "PLUS",
    "REWARDS", "TITANIUM", "BLACK", "PREMIUM", "VIRTUAL", "FLEET", "GIFT",
    "EXECUTIVE", "RUS", "QUANTUM", "MASTERMONEY", "AARP", "PAYPASS",
    "MULTIPLO", "OUROCARD", "PMJDY", "SALUTE", "WOOLWORTHS", "ALIMENTACAO",
    "AGRO", "PROPRIETARY", "OTHER", "ATM",
}


def main():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    n_alias = 0
    for bad, good in ALIAS.items():
        n_alias += cur.execute(
            "UPDATE bin SET card_level=? WHERE card_level=? COLLATE NOCASE",
            (good, bad)).rowcount

    # 多词串（含空格且不在 KEEP 里）→ 取最具体的单一档位
    rows = cur.execute(
        "SELECT DISTINCT card_level FROM bin WHERE card_level LIKE '% %'").fetchall()
    n_prec = 0
    ORDER = ["INFINITE", "SIGNATURE", "PLATIN", "CORPORATE", "PURCHASING",
             "BUSINESS", "PREPAID", "ELECTRON", "GOLD", "WORLD", "REWARDS",
             "CUSTOM", "STANDARD"]
    for (lv,) in rows:
        if not lv:
            continue
        u = lv.upper()
        mapped = None
        for pat in ORDER:
            if pat in u:
                mapped = {"PLATIN": "PLATINUM"}.get(pat, pat)
                break
        if mapped and mapped != lv:
            n_prec += cur.execute(
                "UPDATE bin SET card_level=? WHERE card_level=?", (mapped, lv)).rowcount
        elif not mapped:
            cur.execute("UPDATE bin SET card_level=NULL WHERE card_level=?", (lv,))

    conn.commit()

    tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    lv = cur.execute(
        "SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
    print(f"别名归一 {n_alias} 条，多词归并 {n_prec} 条")
    print(f"级别覆盖 {lv}/{tot} = {lv*100.0/tot:.1f}%")
    print()
    for r in cur.execute("""SELECT card_level, COUNT(*) c FROM bin
                            WHERE card_level IS NOT NULL AND card_level!=''
                            GROUP BY card_level ORDER BY c DESC"""):
        print('  %-16s %7d' % (r[0], r[1]))
    conn.close()


if __name__ == "__main__":
    main()
