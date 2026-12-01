#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Import NDT-BIN-Database CSV into our exact-prefix SQLite DB.

Data source: https://github.com/nguyenduytan/NDT-BIN-Database
License: MIT. The dataset aggregates public BIN/IIN records from multiple
upstream sources; `source_count` is the number of upstream sources per row,
`conflict_fields` lists fields where upstream sources disagree.

Policy:
- New BINs are inserted with full fields from NDT.
- Existing BINs keep their current values on conflict; NDT only fills blanks.
- NDT `prepaid=True` becomes 1; blank stays unknown (NULL).
- We append "+ndt" to existing source strings for traceability.
"""
import csv, os, sqlite3, json, time, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, 'data', 'ndt_bins.csv')
DB = os.path.join(HERE, 'data', 'bin.db')
REPORT = os.path.join(HERE, 'data', 'ndt_import_report.json')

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
  source=COALESCE(bin.source,'')||'+ndt'
"""


def main():
    if not os.path.exists(CSV):
        sys.exit('missing data/ndt_bins.csv')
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
    batch = []
    total = 0
    t0 = time.time()
    with open(CSV, encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            b = (r.get('bin') or '').strip()
            if not b.isdigit() or len(b) < 6 or len(b) > 10:
                continue
            n = int(r.get('bin_length') or len(b))
            scheme = (r.get('scheme') or '').strip().upper() or None
            typ = (r.get('type') or '').strip().lower() or None
            level = (r.get('level') or '').strip().upper() or None
            issuer = (r.get('issuer') or '').strip() or None
            cc = (r.get('country_code') or '').strip().upper() or None
            prep_raw = (r.get('prepaid') or '').strip().lower()
            prepaid = 1 if prep_raw == 'true' else None
            src_count = int(r['source_count']) if (r.get('source_count') or '').isdigit() else None
            conflicts = (r.get('conflict_fields') or '').strip() or None
            batch.append((b, len(b), b, scheme, typ, level, issuer, cc,
                          issuer, prepaid, src_count, conflicts,
                          f'ndt:src{src_count}' if src_count else 'ndt'))
            total += 1
            if len(batch) >= 5000:
                c.executemany(SQL, batch)
                batch = []
                if (total // 5000) % 20 == 0:
                    conn.commit()
                    print(f'  {total} rows, {time.time()-t0:.0f}s', flush=True)
    if batch:
        c.executemany(SQL, batch)
    conn.commit()

    after = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
    report = {
        'source': 'https://github.com/nguyenduytan/NDT-BIN-Database',
        'csv_rows': total, 'total_before': before, 'total_after': after,
        'new_bins': after - before, 'overlap_rows': total - (after - before),
        'policy': 'existing rows keep values on conflict; NDT fills blanks only',
        'imported_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
    }
    json.dump(report, open(REPORT, 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    conn.close()

if __name__ == '__main__':
    main()