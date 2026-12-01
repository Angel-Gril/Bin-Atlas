#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
derive_product.py — 推导具体产品名（brand）

brand 应当回答"这是什么卡产品"，而不是"什么级别"。两者来源不同：
  card_level ← 源数据直接给出（STANDARD/GOLD/PLATINUM…）
  brand      ← 卡组织产品线 + 发卡机构联名 + 卡种组合推导

本脚本处理三类：
  A. 卡组织产品线（结构确定，可直接由 network+level+type 推出）
  B. 联名/合作产品（由 bank_name 或已有 brand 串识别，如 N26 / Revolut / Dankort）
  C. 中国卡产品（由银行 + 卡种 + 级别组合，如"工银E时代卡"）

输出写入 brand，并在 brand_src 记录来源（source / derived），便于区分原始值与推断值。
"""
import sqlite3, re

DB = "data/bin.db"

# ---- A. 卡组织产品线命名规则
def product_from_org(net, level, ctype):
    n = (net or "").upper()
    lv = (level or "").upper()
    ct = (ctype or "").lower()
    if n == "VISA":
        if lv == "ELECTRON":
            return "Visa Electron"
        if lv == "PLUS":
            return "Visa Plus"
        if lv == "INFINITE":
            return "Visa Infinite"
        if lv == "SIGNATURE":
            return "Visa Signature"
        if lv == "PLATINUM":
            return "Visa Platinum"
        if lv == "GOLD":
            return "Visa Gold"
        if lv == "PREPAID":
            return "Visa Prepaid"
        if lv == "BUSINESS":
            return "Visa Business"
        if lv == "CORPORATE":
            return "Visa Corporate"
        if lv == "PURCHASING":
            return "Visa Purchasing"
        if lv == "VIRTUAL":
            return "Visa Virtual"
        if ct == "debit":
            return "Visa Debit Classic"
        if ct == "credit":
            return "Visa Classic"
        return "Visa"
    if n == "MASTERCARD":
        if lv == "WORLD":
            return "Mastercard World"
        if lv == "PLATINUM":
            return "Mastercard Platinum"
        if lv == "GOLD":
            return "Mastercard Gold"
        if lv == "BUSINESS":
            return "Mastercard Business"
        if lv == "PREPAID":
            return "Mastercard Prepaid"
        if ct == "debit":
            return "Mastercard Debit Standard"
        if ct == "credit":
            return "Mastercard Standard"
        return "Mastercard"
    if n == "UNIONPAY":
        m = {"INFINITE": "银联钻石卡 Diamond",
             "SIGNATURE": "银联白金卡 Platinum",
             "PLATINUM": "银联白金卡 Platinum",
             "GOLD": "银联金卡 Gold",
             "STANDARD": "银联普卡 Standard",
             "BLACK": "银联黑金卡 Black",
             "TITANIUM": "银联钛金卡 Titanium",
             "PREPAID": "银联预付卡 Prepaid"}
        return m.get(lv)
    if n == "JCB":
        m = {"GOLD": "JCB Gold", "PLATINUM": "JCB Platinum",
             "INFINITE": "JCB The Class"}
        return m.get(lv) or "JCB Standard"
    if n in ("AMEX", "AMERICAN EXPRESS"):
        return {"GOLD": "American Express Gold",
                "PLATINUM": "American Express Platinum",
                "BLACK": "Centurion (Black)"}.get(lv) or "American Express Green"
    if n in ("DINERS", "DCI", "DINERS CLUB"):
        return "Diners Club International"
    if n == "DISCOVER":
        return "Discover"
    if n == "MAESTRO":
        return "Maestro"
    return None


# ---- B. 联名 / 合作产品识别
COBRAND = [
    (r"DANKORT",            "Dankort (丹麦本币联营)"),
    (r"REVOLUT",            "Revolut"),
    (r"\bN26\b",            "N26"),
    (r"\bWISE\b",           "Wise"),
    (r"CASH APP",           "Cash App"),
    (r"ELECTRON",           "Visa Electron"),
    (r"MONZO",              "Monzo"),
    (r"CHIME",              "Chime"),
    (r"VARO",               "Varo"),
    (r"SOFI",               "SoFi"),
    (r"GREENLIGHT",         "Greenlight"),
    (r"GO2BANK",            "Go2Bank"),
]

# ---- C. 中国卡产品（银行 + 卡种）
CN_PRODUCT = [
    (r"中国工商银行", "debit",  "工银灵通卡 / E时代卡"),
    (r"中国工商银行", "credit", "工银牡丹贷记卡"),
    (r"中国农业银行", "debit",  "农行金穗通宝卡"),
    (r"中国农业银行", "credit", "农行金穗贷记卡"),
    (r"中国银行",     "debit",  "中银长城卡"),
    (r"中国银行",     "credit", "中银长城国际卡"),
    (r"中国建设银行", "debit",  "建行龙卡储蓄卡"),
    (r"中国建设银行", "credit", "建行龙卡贷记卡"),
    (r"交通银行",     "debit",  "交行太平洋借记卡"),
    (r"交通银行",     "credit", "交行太平洋贷记卡"),
    (r"招商银行",     "debit",  "招行一卡通"),
    (r"招商银行",     "credit", "招行信用卡"),
    (r"中国邮政储蓄银行", "debit", "邮储绿卡"),
    (r"中国邮政储蓄银行", "credit", "邮储信用卡"),
    (r"中信银行",     "credit", "中信信用卡"),
    (r"中国光大银行", "credit", "光大信用卡"),
    (r"中国民生银行", "credit", "民生信用卡"),
]


def main():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    # 增加来源标记列
    cols = [r[1] for r in cur.execute("PRAGMA table_info(bin)")]
    if "brand_src" not in cols:
        cur.execute("ALTER TABLE bin ADD COLUMN brand_src TEXT")

    # 现有 brand 若非 level 副本，标为 source
    cur.execute("""UPDATE bin SET brand_src='source'
                   WHERE brand IS NOT NULL AND brand != ''
                     AND brand != card_level AND brand_src IS NULL""")
    # brand 是 level 副本的，先清空待重算
    cur.execute("""UPDATE bin SET brand=NULL, brand_src=NULL
                   WHERE brand = card_level""")

    rows = cur.execute("""SELECT bin, network, card_level, card_type,
                                 bank_name, brand FROM bin""").fetchall()

    org_n = cob_n = cn_n = 0
    for b, net, lv, ct, bank, brand in rows:
        cur_brand, cur_src = brand, None

        # B. 联名优先（信息量最大）
        hay = " ".join(x for x in (brand or "", bank or "", lv or "") if x).upper()
        for pat, name in COBRAND:
            if re.search(pat, hay):
                cur_brand, cur_src = name, "cobrand"
                break

        # C. 中国卡产品
        if not cur_brand and bank:
            for pat, want_ct, name in CN_PRODUCT:
                if re.search(pat, bank) and (ct or "") == want_ct:
                    cur_brand, cur_src = name, "cn-product"
                    break

        # A. 卡组织产品线
        if not cur_brand:
            p = product_from_org(net, lv, ct)
            if p:
                cur_brand, cur_src = p, "org-line"

        if cur_brand != brand or cur_src:
            cur.execute("UPDATE bin SET brand=?, brand_src=COALESCE(brand_src,?) WHERE bin=?",
                        (cur_brand, cur_src, b))
            if cur_src == "cobrand": cob_n += 1
            elif cur_src == "cn-product": cn_n += 1
            elif cur_src == "org-line": org_n += 1

    conn.commit()

    tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    br = cur.execute("SELECT COUNT(*) FROM bin WHERE brand IS NOT NULL AND brand!=''").fetchone()[0]
    print(f"品牌覆盖 {br}/{tot} = {br*100.0/tot:.1f}%")
    print(f"  联名识别 {cob_n}，中国产品 {cn_n}，卡组织产品线 {org_n}")
    print("\n--- brand_src 分布 ---")
    for r in cur.execute("SELECT brand_src, COUNT(*) FROM bin WHERE brand_src IS NOT NULL GROUP BY brand_src ORDER BY 2 DESC"):
        print(f"  {r[1]:>5}  {r[0]}")
    print("\n--- brand top20 ---")
    for r in cur.execute("SELECT brand, COUNT(*) FROM bin WHERE brand IS NOT NULL AND brand!='' GROUP BY brand ORDER BY 2 DESC LIMIT 20"):
        print(f"  {r[1]:>5}  {r[0]}")
    conn.close()


if __name__ == "__main__":
    main()
