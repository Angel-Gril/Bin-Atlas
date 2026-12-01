#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Conservative semantic fills: type from brand, generic brand for known schemes."""
import sqlite3, json

conn = sqlite3.connect('data/bin.db')
c = conn.cursor()
T = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
report = {}

# 1) card_type：仅在品牌/产品文本本身明确出现 CREDIT/DEBIT 时填
for word, typ in [('DEBIT', 'debit'), ('CREDIT', 'credit'), ('CHARGE', 'charge')]:
    n = c.execute("""UPDATE bin SET card_type=?,
        infer=COALESCE(NULLIF(infer,'')||',','')||'type@brand'
        WHERE (card_type IS NULL OR card_type='')
          AND UPPER(COALESCE(brand,'')) LIKE '%'||?||'%'""", (typ, word)).rowcount
    report[f'type_from_{word.lower()}'] = n
conn.commit()

# 2) brand：无品牌时给可证实的“卡组织 + 卡种”通用名，不伪造产品名
for net, product in [
    ('PRIVATE LABEL', 'Private Label Card'),
    ('EBT', 'EBT Card'),
    ('UATP', 'Universal Air Travel Plan (UATP)'),
    ('CABAL', 'CABAL Card'),
    ('MAESTRO', 'Maestro'),
    ('DISCOVER', 'Discover'),
    ('RUPAY', 'RuPay'),
    ('LASER', 'Laser Card'),
    ('EFTPOS', 'EFTPOS Card'),
    ('LOCAL BRAND', 'Local Brand Card'),
    ('JCB', 'JCB Card'),
    ('DINERS CLUB', 'Diners Club'),
]:
    n = c.execute("""UPDATE bin SET brand=COALESCE(brand, ?),
        brand_src=COALESCE(brand_src, 'org-line'),
        infer=COALESCE(NULLIF(infer,'')||',','')||'brand@network'
        WHERE (brand IS NULL OR brand='') AND network=?""", (product, net)).rowcount
    report[f'brand_{net.lower().replace(" ", "_")}'] = n
conn.commit()

# 3) 如果仍有 card_level 空且网络为 Maestro/Discover/RuPay 等基础卡组织，
#    保持空白（不强行 STANDARD）；此处只统计，不修改。
report['remaining_blank_level'] = c.execute(
    "SELECT COUNT(*) FROM bin WHERE card_level IS NULL OR card_level=''").fetchone()[0]
report['remaining_blank_bank'] = c.execute(
    "SELECT COUNT(*) FROM bin WHERE bank_name IS NULL OR bank_name=''").fetchone()[0]
report['remaining_blank_country'] = c.execute(
    "SELECT COUNT(*) FROM bin WHERE country_code IS NULL OR country_code=''").fetchone()[0]
report['blank_card_type'] = c.execute(
    "SELECT COUNT(*) FROM bin WHERE card_type IS NULL OR card_type=''").fetchone()[0]
report['blank_brand'] = c.execute(
    "SELECT COUNT(*) FROM bin WHERE brand IS NULL OR brand=''").fetchone()[0]

json.dump(report, open('data/fill_semantics_report.json', 'w', encoding='utf-8'),
          ensure_ascii=False, indent=2)
print(json.dumps(report, ensure_ascii=False, indent=2))
conn.close()
