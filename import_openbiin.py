#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Import OpenBIIN BIN6 and 8-digit sub-ranges with conflict preservation.

Source: https://github.com/Wayproyect/openbiin
License: GPL-3.0 (upstream source, retain source attribution).

A BIN can have multiple issuers. We never collapse conflicting values into a
single guessed issuer. Only unique values are written; conflicts are retained
in the `conflicts` column.
"""
import csv, glob, os, re, sqlite3, json, time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'data', 'bin.db')
OUT = os.path.join(HERE, 'data', 'openbiin_import_report.json')

BRAND = {
    'visa': 'VISA', 'mastercard': 'MASTERCARD', 'maestro': 'MAESTRO',
    'american express': 'AMEX', 'diners club international': 'DCI',
    'discover': 'DISCOVER', 'jcb': 'JCB', 'rupay': 'RUPAY',
    'private label': 'PRIVATE LABEL', 'ebt': 'EBT', 'uatp': 'UATP',
    'local': 'LOCAL BRAND', 'local brand': 'LOCAL BRAND',
}

six = defaultdict(list)
eight = defaultdict(list)

for path in glob.glob(os.path.join(HERE, 'data', 'openbiin', '*.csv')):
    with open(path, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            b = (r.get('BIN6') or '').strip()
            if not re.fullmatch(r'\d{6}', b):
                continue
            item = {
                'issuer': (r.get('Issuer') or '').strip(),
                'country': (r.get('Country') or '').strip().upper(),
                'network': BRAND.get((r.get('Brand') or '').strip().lower(),
                                      (r.get('Brand') or '').strip().upper()),
                'type': (r.get('Type') or '').strip().lower(),
            }
            if item['type'] not in ('credit', 'debit', 'prepaid', 'charge'):
                item['type'] = ''
            six[b].append(item)
            rng = (r.get('Ranges') or '').strip()
            if rng and rng != '00-99':
                for part in rng.split('|'):
                    part = part.strip()
                    if re.fullmatch(r'\d{2}', part):
                        eight[b + part].append(item)
                    elif re.fullmatch(r'\d{2}-\d{2}', part):
                        lo, hi = map(int, part.split('-'))
                        if 0 <= lo <= hi <= 99:
                            for x in range(lo, hi + 1):
                                eight[b + f'{x:02d}'].append(item)


def unique(rows, key):
    vals = {r[key] for r in rows if r[key]}
    return next(iter(vals)) if len(vals) == 1 else None


def make_row(bin_):
    rows = six[bin_] if len(bin_) == 6 else eight[bin_]
    issuer = unique(rows, 'issuer')
    cc = unique(rows, 'country')
    net = unique(rows, 'network')
    typ = unique(rows, 'type')
    conflicts = [k for k in ('issuer', 'country', 'network', 'type')
                 if len({r[k] for r in rows if r[k]}) > 1]
    prepaid = None
    if typ:
        prepaid = 1 if typ == 'prepaid' else 0
    # brand：只在发行机构唯一时记录；冲突时留空，避免错误绑定
    brand = issuer
    return (bin_, len(bin_), bin_, net, typ, None, brand, cc, issuer,
            prepaid, 1, '|'.join(conflicts) if conflicts else None, 'openbiin')


SQL = """
INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,brand,
                 country_code,bank_name,prepaid,src_count,conflicts,
                 source,harvested_at)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
ON CONFLICT(bin) DO UPDATE SET
  network=COALESCE(NULLIF(bin.network,''),NULLIF(excluded.network,'')),
  card_type=COALESCE(NULLIF(bin.card_type,''),NULLIF(excluded.card_type,'')),
  card_level=COALESCE(NULLIF(bin.card_level,''),NULLIF(excluded.card_level,'')),
  brand=COALESCE(NULLIF(bin.brand,''),NULLIF(excluded.brand,'')),
  country_code=COALESCE(NULLIF(bin.country_code,''),NULLIF(excluded.country_code,'')),
  bank_name=COALESCE(NULLIF(bin.bank_name,''),NULLIF(excluded.bank_name,'')),
  prepaid=COALESCE(bin.prepaid,excluded.prepaid),
  src_count=COALESCE(bin.src_count,excluded.src_count),
  conflicts=COALESCE(bin.conflicts,excluded.conflicts),
  source=COALESCE(bin.source,'')||'+openbiin'
"""


def main():
    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA journal_mode=WAL')
    c = conn.cursor()
    cols = {r[1] for r in c.execute('PRAGMA table_info(bin)')}
    if 'src_count' not in cols:
        c.execute('ALTER TABLE bin ADD COLUMN src_count INTEGER')
    if 'conflicts' not in cols:
        c.execute('ALTER TABLE bin ADD COLUMN conflicts TEXT')
    conn.commit()

    before = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
    t0 = time.time()
    allbins = list(six.keys()) + list(eight.keys())
    batch = []
    for i, b in enumerate(allbins, 1):
        batch.append(make_row(b))
        if len(batch) >= 5000:
            c.executemany(SQL, batch)
            batch = []
        if i % 50000 == 0:
            conn.commit()
            print(f'  {i}/{len(allbins)} {time.time()-t0:.0f}s', flush=True)
    if batch:
        c.executemany(SQL, batch)
    conn.commit()
    after = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]

    conflict_count = sum(1 for rows in (list(six.values()) + list(eight.values()))
                         if any(len({r[k] for r in rows if r[k]}) > 1
                                for k in ('issuer', 'country', 'network', 'type')))
    report = {
        'source': 'https://github.com/Wayproyect/openbiin',
        'license': 'GPL-3.0',
        'bin6_groups': len(six), 'bin8_groups': len(eight),
        'total_before': before, 'total_after': after, 'new_bins': after - before,
        'conflicting_prefixes_preserved': conflict_count,
        'policy': 'unique values only; conflicts retained in conflicts column',
        'imported_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    json.dump(report, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    conn.close()

if __name__ == '__main__':
    main()
