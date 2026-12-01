#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Measure which remaining field gaps are actually fillable without new sources."""
import sqlite3

DB = 'data/bin.db'
conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
c = conn.cursor()
T = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
print('total', T)

def miss(col):
    return c.execute(
        f"SELECT COUNT(*) FROM bin WHERE {col} IS NULL OR {col}=''").fetchone()[0]

print('\n=== 当前空白 ===')
for col in ['network','card_type','card_level','brand','currency',
            'bank_name','bank_url','bank_phone','bank_city','prepaid','commercial']:
    print(f'{col:<12} {miss(col):>7}')

# 1) bank_url/phone/city 可按 bank_name 在库内传播
print('\n=== 机会1：同一发卡行内传播官网/电话/城市 ===')
print('  有行名但缺官网:',
      c.execute("SELECT COUNT(*) FROM bin WHERE bank_name!='' AND bank_name IS NOT NULL "
                "AND (bank_url IS NULL OR bank_url='')").fetchone()[0])
q = """SELECT COUNT(*) FROM bin b WHERE (b.bank_url IS NULL OR b.bank_url='')
       AND b.bank_name IS NOT NULL AND b.bank_name!=''
       AND EXISTS (SELECT 1 FROM bin s WHERE s.bank_name=b.bank_name
                   AND s.bank_url IS NOT NULL AND s.bank_url!='')"""
print('  其中可通过同名行补齐:', c.execute(q).fetchone()[0])

q = """SELECT COUNT(*) FROM bin b WHERE (b.bank_phone IS NULL OR b.bank_phone='')
       AND b.bank_name IS NOT NULL AND b.bank_name!=''
       AND EXISTS (SELECT 1 FROM bin s WHERE s.bank_name=b.bank_name
                   AND s.bank_phone IS NOT NULL AND s.bank_phone!='')"""
print('  电话可补齐:', c.execute(q).fetchone()[0])

q = """SELECT COUNT(*) FROM bin b WHERE (b.bank_city IS NULL OR b.bank_city='')
       AND b.bank_name IS NOT NULL AND b.bank_name!=''
       AND EXISTS (SELECT 1 FROM bin s WHERE s.bank_name=b.bank_name
                   AND s.bank_city IS NOT NULL AND s.bank_city!='')"""
print('  城市可补齐:', c.execute(q).fetchone()[0])

# 2) card_level 可按同 6 位前缀的唯一值推断
print('\n=== 机会2：同 6 位前缀内 card_level 唯一则可推断 ===')
q = """WITH g AS (
         SELECT substr(bin,1,6) p, COUNT(DISTINCT card_level) n, MIN(card_level) v
         FROM bin WHERE card_level IS NOT NULL AND card_level!=''
         GROUP BY p)
       SELECT COUNT(*) FROM bin b JOIN g ON substr(b.bin,1,6)=g.p
       WHERE (b.card_level IS NULL OR b.card_level='') AND g.n=1"""
print('  可推断:', c.execute(q).fetchone()[0])

# 3) 按同前缀推断 bank_name（唯一）
print('\n=== 机会3：同 6 位前缀内 bank_name 唯一则可推断 ===')
q = """WITH g AS (
         SELECT substr(bin,1,6) p, COUNT(DISTINCT bank_name) n, MIN(bank_name) v
         FROM bin WHERE bank_name IS NOT NULL AND bank_name!=''
         GROUP BY p)
       SELECT COUNT(*) FROM bin b JOIN g ON substr(b.bin,1,6)=g.p
       WHERE (b.bank_name IS NULL OR b.bank_name='') AND g.n=1"""
print('  可推断:', c.execute(q).fetchone()[0])

# 4) prepaid/commercial 从 brand 文本推断（保守）
print('\n=== 机会4：从 brand/level 文本判定 prepaid ===')
q = """SELECT COUNT(*) FROM bin WHERE prepaid IS NULL
       AND (UPPER(COALESCE(brand,'')) LIKE '%PREPAID%'
            OR UPPER(COALESCE(card_level,''))='PREPAID')"""
print('  文本含 PREPAID 但 prepaid 为空:', c.execute(q).fetchone()[0])

print('\n=== 不可免费补齐的结构性空白 ===')
for col in ['card_level','bank_name','prepaid','commercial']:
    print(f'  {col}: {miss(col)} 条源站/{chr(65)}推导都无法确定')