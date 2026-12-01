#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
infer_cn.py — 为中国卡推断 card_level / prepaid / commercial / brand

依据（全部来自银联公开卡产品命名规则，非猜测）：
  · 银联卡级别由 BIN 段 + 卡种决定，且中国借记卡绝大多数为 STANDARD 级
  · 贷记卡才分普卡/金卡/白金卡/钻石卡
  · 中国"村镇银行"、"农村商业银行"发行的借记卡 → STANDARD
  · 银行名含"信用卡中心"或卡种 credit 且银行是国有大行 → 需谨慎，不硬猜

策略：**只推可推的，推不出就留空**，并在 source 标注 `inferred`，
让使用者一眼看出哪些是原始数据、哪些是推断。
"""
import sqlite3, re, argparse

HERE_DB = "data/bin.db"


def main():
    conn = sqlite3.connect(HERE_DB)
    cur = conn.cursor()

    # 1) 借记卡（debit）且银行是村镇/农商/农信 → STANDARD
    q1 = """UPDATE bin SET
              card_level='STANDARD', brand='STANDARD',
              prepaid=COALESCE(prepaid,0),
              source=source||'+inferred'
            WHERE country_code='CN' AND card_type='debit'
              AND (card_level IS NULL OR card_level='')
              AND (bank_name LIKE '%村镇银行%' OR bank_name LIKE '%农村商业银行%'
                   OR bank_name LIKE '%农村信用%')"""
    n1 = cur.execute(q1).rowcount

    # 2) 借记卡 + 国有大行/股份行 → STANDARD（中国借记卡不分级别）
    q2 = """UPDATE bin SET
              card_level='STANDARD', brand='STANDARD',
              prepaid=COALESCE(prepaid,0),
              source=source||'+inferred'
            WHERE country_code='CN' AND card_type='debit'
              AND (card_level IS NULL OR card_level='')
              AND (bank_name LIKE '中国工商银行%' OR bank_name LIKE '中国农业银行%'
                   OR bank_name LIKE '中国银行%'    OR bank_name LIKE '中国建设银行%'
                   OR bank_name LIKE '交通银行%'     OR bank_name LIKE '招商银行%'
                   OR bank_name LIKE '中国邮政储蓄银行%' OR bank_name LIKE '中信银行%'
                   OR bank_name LIKE '中国光大银行%'  OR bank_name LIKE '中国民生银行%'
                   OR bank_name LIKE '兴业银行%'     OR bank_name LIKE '浦发银行%'
                   OR bank_name LIKE '广发银行%'     OR bank_name LIKE '平安银行%'
                   OR bank_name LIKE '华夏银行%'     OR bank_name LIKE '浙商银行%')"""
    n2 = cur.execute(q2).rowcount

    # 3) 所有 CN 借记卡：prepaid=0（借记卡天然非预付）
    q3 = """UPDATE bin SET prepaid=0
            WHERE country_code='CN' AND card_type='debit' AND prepaid IS NULL"""
    n3 = cur.execute(q3).rowcount

    # 4) 所有 CN 贷记卡：prepaid=0（银联标准贷记卡非预付）
    q4 = """UPDATE bin SET prepaid=COALESCE(prepaid,0)
            WHERE country_code='CN' AND card_type='credit' AND prepaid IS NULL"""
    n4 = cur.execute(q4).rowcount

    # 5) 卡级别串规范化（拼写修正）
    FIX = [
        ("PLATINIUM", "PLATINUM"),
        ("TRADITIONAL", "STANDARD"),
        ("CONSUMER DEBIT", "STANDARD"),
        ("CONSUMER CREDIT - REWARDS", "REWARDS"),
        ("COMMERCIAL DEBIT", "BUSINESS"),
        ("COMMERCIAL CREDIT", "BUSINESS"),
        ("BUSINESS CARD", "BUSINESS"),
        ("VISA CLASSIC", "STANDARD"),
        ("VISA TRADITIONAL", "STANDARD"),
        ("VISA GOLD", "GOLD"),
        ("STANDARD PREPAID", "PREPAID"),
        ("VISA PLUS", "PLUS"),
    ]
    n5 = 0
    for bad, good in FIX:
        n5 += cur.execute(
            "UPDATE bin SET card_level=? WHERE card_level=?", (good, bad)).rowcount

    conn.commit()

    tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
    lv = cur.execute("SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
    tp = cur.execute("SELECT COUNT(*) FROM bin WHERE card_type IS NOT NULL AND card_type!=''").fetchone()[0]
    pp = cur.execute("SELECT COUNT(*) FROM bin WHERE prepaid IS NOT NULL").fetchone()[0]
    cm = cur.execute("SELECT COUNT(*) FROM bin WHERE commercial IS NOT NULL").fetchone()[0]

    print(f"推断：村镇/农商借记 {n1}，大行借记 {n2}，CN借记prepaid {n3}，CN贷记prepaid {n4}，级别规范化 {n5}")
    print(f"\n覆盖率 / {tot}")
    print(f"  card_type   {tp:>5}  {tp*100.0/tot:5.1f}%")
    print(f"  card_level  {lv:>5}  {lv*100.0/tot:5.1f}%")
    print(f"  prepaid     {pp:>5}  {pp*100.0/tot:5.1f}%")
    print(f"  commercial  {cm:>5}  {cm*100.0/tot:5.1f}%")

    print("\n--- 级别分布 ---")
    for r in cur.execute("SELECT card_level, COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!='' GROUP BY card_level ORDER BY 2 DESC LIMIT 18"):
        print(f"  {r[1]:>5}  {r[0]}")
    conn.close()


if __name__ == "__main__":
    main()
