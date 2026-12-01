#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate an exact resume/field-gap report without refetching country pages."""
import os, re, json, sqlite3, csv
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
DB = os.path.join(DATA, 'bin.db')
smap = json.load(open(os.path.join(DATA, 'slug_map.json'), encoding='utf-8'))
with open(os.path.join(DATA, 'banks_all_seen.txt'), encoding='utf-8') as f:
    seen = {l.strip() for l in f if l.strip()}

# Optional live verification: replace raw link counts with unique live URLs.
live = {}
live_path = os.path.join(DATA, 'actual_missing_pages.json')
if os.path.exists(live_path):
    verified = json.load(open(live_path, encoding='utf-8'))
    for r in verified.get('results', []):
        if r.get('live_unique_links') is not None:
            live[r['slug']] = (r['live_unique_links'], r.get('missing', []))

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
countries = {}
for slug, meta in smap.items():
    cc = meta.get('cc') or ''
    countries[slug] = {
        'slug': slug, 'cc': cc,
        'bank_pages_total': int(meta.get('banks') or 0),
        'bank_pages_done': 0,
    }

for path in seen:
    for slug in countries:
        if path.startswith('/' + slug + '_'):
            countries[slug]['bank_pages_done'] += 1
            break

cc_counts = {r['country_code']: r for r in conn.execute('''
    SELECT country_code,
           COUNT(*) total,
           SUM(CASE WHEN bank_name IS NULL OR bank_name='' THEN 1 ELSE 0 END) missing_bank,
           SUM(CASE WHEN card_level IS NULL OR card_level='' THEN 1 ELSE 0 END) missing_level,
           SUM(CASE WHEN prepaid IS NULL THEN 1 ELSE 0 END) missing_prepaid,
           SUM(CASE WHEN commercial IS NULL THEN 1 ELSE 0 END) missing_commercial
    FROM bin GROUP BY country_code''')}

rows = []
for slug, r in countries.items():
    cc = r['cc']
    r.update(cc_counts.get(cc, {'total': 0, 'missing_bank': 0, 'missing_level': 0,
                               'missing_prepaid': 0, 'missing_commercial': 0}))
    if slug in live:
        unique_total, missing_paths = live[slug]
        r['bank_pages_total'] = unique_total
        r['bank_pages_done'] = unique_total - len(missing_paths)
        r['bank_pages_remaining'] = len(missing_paths)
        r['live_verified'] = True
    else:
        r['bank_pages_remaining'] = max(0, r['bank_pages_total'] - r['bank_pages_done'])
        r['live_verified'] = False
    r['done_percent'] = round(100 * r['bank_pages_done'] / r['bank_pages_total'], 1) if r['bank_pages_total'] else 100
    if r['total'] or r['bank_pages_remaining'] or slug in live:
        rows.append(r)
rows.sort(key=lambda x: (-x['bank_pages_remaining'], -x['missing_bank']))

summary = {
    'total_bins': conn.execute('SELECT COUNT(*) FROM bin').fetchone()[0],
    'bank_pages_total': sum(r['bank_pages_total'] for r in rows),
    'bank_pages_done_unique': len(seen),
    'bank_pages_remaining': sum(r['bank_pages_remaining'] for r in rows),
    'countries_with_remaining_pages': sum(1 for r in rows if r['bank_pages_remaining'] > 0),
    'top_remaining': rows[:30],
}
with open(os.path.join(DATA, 'harvest_gap_report.json'), 'w', encoding='utf-8') as f:
    json.dump({'summary': summary, 'countries': rows}, f, ensure_ascii=False, indent=2)

fields = ['slug','cc','bank_pages_total','bank_pages_done','bank_pages_remaining',
          'done_percent','total','missing_bank','missing_level','missing_prepaid','missing_commercial']
with open(os.path.join(DATA, 'harvest_gap_report.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
    w.writeheader(); w.writerows(rows)

print(json.dumps(summary, ensure_ascii=False, indent=2)[:7000])
