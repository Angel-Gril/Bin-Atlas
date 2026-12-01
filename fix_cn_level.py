#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fix_cn_level.py — 只补中国卡的 card_level，不动 brand

背景：中国卡在源站多数只给"贷记卡/借记卡"，
卡级别需要按国内卡产品惯例推定：借记卡不分级（STANDARD），
贷记卡没有额外标注时也按普卡（STANDARD）处理。

只填空白，写入 infer 标记。
"""
import sqlite3

conn = sqlite3.connect('data/bin.db')
c = conn.cursor()

q = """UPDATE bin SET card_level='STANDARD',
         infer=COALESCE(NULLIF(infer,'')||',','')||'cn_level'
       WHERE country_code='CN'
         AND (card_level IS NULL OR card_level='')
         AND card_type IN ('debit','credit')"""
n = c.execute(q).rowcount
conn.commit()

T = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
lv = c.execute("SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
left = c.execute("SELECT COUNT(*) FROM bin WHERE country_code='CN' AND (card_level IS NULL OR card_level='')").fetchone()[0]
print(f'中国卡补级别 {n}，剩余 {left}')
print(f'全库卡级别 {lv}/{T} = {lv*100/T:.1f}%')
print('622202:', c.execute("SELECT card_level,brand FROM bin WHERE bin='622202'").fetchone())
conn.close()