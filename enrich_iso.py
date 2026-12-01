#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
enrich_iso.py — 用 ISO 3166 主数据补全 country_name/numeric/currency/经纬度

数据源: mledoze/countries (250 条, 含 cca2/ccn3/currencies/latlng)
只填空白，写 infer='iso'。
"""
import sqlite3, json

DB = 'data/bin.db'
ISO = 'data/countries_iso.json'

iso = json.load(open(ISO, encoding='utf-8'))
conn = sqlite3.connect(DB)
c = conn.cursor()

name2cc = {}
by_cc = {}
for r in iso:
    cc = r['cca2']
    name = r['name']['common']
    official = r['name']['official']
    ccn3 = r.get('ccn3')
    latlng = r.get('latlng') or [None, None]
    curr = list((r.get('currencies') or {}).keys())
    by_cc[cc] = {
        'name': name, 'official': official, 'numeric': ccn3,
        'lat': latlng[0] if len(latlng) > 0 else None,
        'lon': latlng[1] if len(latlng) > 1 else None,
        'currency': curr[0] if curr else None,
    }
    name2cc[name.lower()] = cc
    name2cc[official.lower()] = cc
    for alt in r.get('altSpellings', []):
        if isinstance(alt, str):
            name2cc[alt.lower()] = cc

# 填充国家信息（不覆盖已有值）
fields = ['country_name', 'country_numeric', 'latitude', 'longitude', 'currency']
stats = {f: 0 for f in fields}
for cc, m in by_cc.items():
    stats['country_name'] += c.execute(
        "UPDATE bin SET country_name=?, infer=COALESCE(NULLIF(infer,'')||',','')||'iso' "
        "WHERE country_code=? AND (country_name IS NULL OR country_name='')",
        (m['name'], cc)).rowcount
    stats['country_numeric'] += c.execute(
        "UPDATE bin SET country_numeric=?, infer=COALESCE(NULLIF(infer,'')||',','')||'iso' "
        "WHERE country_code=? AND (country_numeric IS NULL OR country_numeric='')",
        (m['numeric'], cc)).rowcount
    stats['latitude'] += c.execute(
        "UPDATE bin SET latitude=?, longitude=?, infer=COALESCE(NULLIF(infer,'')||',','')||'iso' "
        "WHERE country_code=? AND (latitude IS NULL OR longitude IS NULL)",
        (m['lat'], m['lon'], cc)).rowcount
    stats['longitude'] = stats['latitude']
    if m['currency']:
        stats['currency'] += c.execute(
            "UPDATE bin SET currency=?, infer=COALESCE(NULLIF(infer,'')||',','')||'iso' "
            "WHERE country_code=? AND (currency IS NULL OR currency='')",
            (m['currency'], cc)).rowcount

conn.commit()
T = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
print('total', T)
print('filled', stats)
for col in ['country_name','country_numeric','latitude','longitude','currency']:
    v = c.execute(f"SELECT COUNT(*) FROM bin WHERE {col} IS NOT NULL AND {col}!=''").fetchone()[0]
    print(f'  {col}: {v} ({v*100/T:.1f}%)')
print('country_code empty:', c.execute("SELECT COUNT(*) FROM bin WHERE country_code IS NULL OR country_code=''").fetchone()[0])
json.dump({'filled': stats, 'by': 'mledoze/countries'},
          open('data/enrich_iso_report.json','w',encoding='utf-8'), ensure_ascii=False, indent=2)
conn.close()
