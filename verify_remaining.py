#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verify remaining bank pages by unique URL instead of raw link count."""
import os, re, json, sys, time
import concurrent.futures as cf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harvest_banks_prio as h

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
RE = re.compile(r'href="(/[a-z0-9\-_]+-bin-list-bank)"')

report = json.load(open(os.path.join(DATA, 'harvest_gap_report.json'), encoding='utf-8'))
slugs = [r['slug'] for r in report['countries'] if r['bank_pages_remaining'] > 0]
seen = {l.strip() for l in open(os.path.join(DATA, 'banks_all_seen.txt'), encoding='utf-8') if l.strip()}


def probe(slug):
    html = h.fetch(f'{h.BASE}/{slug}-bin-list')
    if not html:
        return slug, None, []
    links = set(RE.findall(html))
    return slug, len(links), sorted(links - seen)

results = []
with cf.ThreadPoolExecutor(3) as ex:
    for slug, total, missing in ex.map(probe, slugs):
        results.append({'slug': slug, 'live_unique_links': total, 'missing': missing})
        print(slug, 'unique', total, 'missing', len(missing), flush=True)

missing_all = [dict(slug=r['slug'], path=p) for r in results for p in r['missing']]
out = {
    'countries_checked': len(results),
    'fetch_failures': [r['slug'] for r in results if r['live_unique_links'] is None],
    'unique_pages_missing_count': len(missing_all),
    'missing_pages': missing_all,
    'results': results,
}
json.dump(out, open(os.path.join(DATA, 'actual_missing_pages.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('SUMMARY', out['unique_pages_missing_count'], 'failures', len(out['fetch_failures']))
