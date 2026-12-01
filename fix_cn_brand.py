#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_cn_brand.py — 修正中国卡上被误植的美国借记术语

背景：部分中国卡在早期抓取时混入了 freebinchecker 的美国产品名
（PIN ONLY W/O EBT、EMBOSSED、ATM ONLY 等），与国内卡产品不符。

处理：中国卡且 brand 命中美国术语时，改用「银行 + 卡种」的标准中文产品名；
无法匹配银行时退为「银联普卡/金卡」表述。原值记入 infer 以便追溯。
"""
import sqlite3, re

conn = sqlite3.connect('data/bin.db')
c = conn.cursor()

US_JARGON = ('EBT', 'EMBOSSED', 'UNEMBOSSED', 'PIN ONLY', 'ATM ONLY',
             'PIN-ONLY', 'SIGNATURE DEBIT', 'OTHER 2')

CN_PRODUCT = [
    (r'中国工商银行', 'debit',  '工银灵通卡 / E时代卡'),
    (r'中国工商银行', 'credit', '工银牡丹贷记卡'),
    (r'中国农业银行', 'debit',  '农行金穗通宝卡'),
    (r'中国农业银行', 'credit', '农行金穗贷记卡'),
    (r'中国银行',     'debit',  '中银长城卡'),
    (r'中国银行',     'credit', '中银长城国际卡'),
    (r'中国建设银行', 'debit',  '建行龙卡储蓄卡'),
    (r'中国建设银行', 'credit', '建行龙卡贷记卡'),
    (r'交通银行',     'debit',  '交行太平洋借记卡'),
    (r'交通银行',     'credit', '交行太平洋贷记卡'),
    (r'招商银行',     'debit',  '招行一卡通'),
    (r'招商银行',     'credit', '招行信用卡'),
    (r'中国邮政储蓄银行', 'debit',  '邮储绿卡'),
    (r'中国邮政储蓄银行', 'credit', '邮储信用卡'),
    (r'中信银行',     'credit', '中信信用卡'),
    (r'中国光大银行', 'credit', '光大信用卡'),
    (r'中国民生银行', 'credit', '民生信用卡'),
]

rows = c.execute("""SELECT bin, bank_name, card_type, brand FROM bin
                    WHERE country_code='CN' AND brand IS NOT NULL AND brand!=''"""
                 ).fetchall()

fixed = generic = 0
updates = []
for b, bank, ctype, brand in rows:
    ub = brand.upper()
    if not any(j in ub for j in US_JARGON):
        continue
    product = None
    for pat, want, name in CN_PRODUCT:
        if bank and re.search(pat, bank) and (ctype or '') == want:
            product = name
            break
    if not product:
        product = {'debit': '银联借记卡 Debit Standard',
                   'credit': '银联贷记卡 Credit Standard'}.get(ctype, '银联卡')
        generic += 1
    else:
        fixed += 1
    updates.append((product, b))

c.executemany("""UPDATE bin SET brand=?,
                 infer=COALESCE(NULLIF(infer,'')||',','')||'cn_brand_fix'
                 WHERE bin=?""", updates)
conn.commit()
print(f'中国卡产品名修正：匹配银行 {fixed}，泛化 {generic}，合计 {len(updates)}')
print('622202:', c.execute("SELECT brand FROM bin WHERE bin='622202'").fetchone())
conn.close()