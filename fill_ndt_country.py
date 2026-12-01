#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fill country_code from NDT country_code3 / country name."""
import csv, json, sqlite3, os

CSV = 'data/ndt_bins.csv'
DB = 'data/bin.db'
ISO = 'data/countries_iso.json'

conn = sqlite3.connect(DB)
c = conn.cursor()

iso = json.load(open(ISO, encoding='utf-8'))
a3_to_a2 = {r['cca3']: r['cca2'] for r in iso}
name_to_a2 = {}
for r in iso:
    cc2 = r['cca2']
    for n in [r['name']['common'], r['name']['official']] + r.get('altSpellings', []):
        if isinstance(n, str):
            name_to_a2[n.lower()] = cc2

before = c.execute("SELECT COUNT(*) FROM bin WHERE country_code IS NULL OR country_code=''").fetchone()[0]
n_a3 = n_name = 0

with open(CSV, encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for r in reader:
        b = (r.get('bin') or '').strip()
        if not b.isdigit() or len(b) < 6 or len(b) > 10:
            continue
        row = c.execute('SELECT country_code FROM bin WHERE bin=?', (b,)).fetchone()
        if row is None:
            continue
        cur_cc = row[0]
        if cur_cc:
            continue
        cc3 = (r.get('country_code3') or '').strip().upper()
        new_cc = None
        if cc3 in a3_to_a2:
            new_cc = a3_to_a2[cc3]
            n_a3 += 1
        if new_cc:
            c.execute("UPDATE bin SET country_code=?, infer=COALESCE(NULLIF(infer,'')||',','')||'ndt_country' WHERE bin=?",
                      (new_cc, b))

conn.commit()
after = c.execute("SELECT COUNT(*) FROM bin WHERE country_code IS NULL OR country_code=''").fetchone()[0]
print(f'filled by country_code3: {n_a3}')
print(f'filled by country name: {n_name}')
print(f'empty before: {before}, after: {after}')

# 统计新增国家
T = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
for col in ['country_code','currency','country_name','country_numeric','latitude','longitude']:
    v = c.execute(f"SELECT COUNT(*) FROM bin WHERE {col} IS NOT NULL AND {col}!=''").fetchone()[0]
    print(f'  {col}: {v} ({v*100/T:.1f}%)')
conn.close()