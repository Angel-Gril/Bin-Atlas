#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bounded resume probe: fetch N unseen bank pages for one country."""
import os, sys, time, json, sqlite3, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harvest_banks_prio as h

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, 'data')
DB = os.path.join(DATA, 'bin.db')
PROG = os.path.join(DATA, 'banks_all_seen.txt')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('slug')
    ap.add_argument('--max-pages', type=int, default=12)
    a = ap.parse_args()
    smap = json.load(open(os.path.join(DATA, 'slug_map.json'), encoding='utf-8'))
    cc = smap.get(a.slug, {}).get('cc', '')
    seen = {l.strip() for l in open(PROG, encoding='utf-8') if l.strip()}
    html = h.fetch(f'{h.BASE}/{a.slug}-bin-list')
    if not html:
        raise SystemExit('country page fetch failed')
    todo = [p for p, _, _ in h.BANK_RE.findall(html) if p not in seen][:a.max_pages]
    print('country', a.slug, cc, 'probe pages', len(todo), flush=True)
    if not todo:
        return
    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA journal_mode=WAL')
    t0 = time.time()
    total_bins = 0
    batch = []
    for i, path in enumerate(todo, 1):
        path, info, rows = h.fetch_bank(path)
        elapsed = time.time() - t0
        bn, bu, bp, bc = info if info else ('', '', '', '')
        for b, net, ct, lv in rows:
            batch.append((b, len(b), b, net, ct, lv, lv or None, cc, bn, bu, bp, bc))
        if rows:
            conn.executemany(h.SQL, batch)
            conn.commit()
            total_bins += len(batch)
            batch = []
        with open(PROG, 'a', encoding='utf-8') as f:
            f.write(path + '\n')
        print(i, path, 'bins', len(rows), 'elapsed', round(elapsed, 1), flush=True)
    print('done pages', len(todo), 'bin rows', total_bins,
          'seconds', round(time.time()-t0, 1), flush=True)
    conn.close()

if __name__ == '__main__':
    main()
