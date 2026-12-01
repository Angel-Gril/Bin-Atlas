#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Import binlist/data official CSV ranges into the local exact-prefix DB.

The source is public and versioned on GitHub:
https://github.com/binlist/data/blob/master/ranges.csv

Import policy:
- New prefixes get the full official record.
- Existing prefixes keep their current values on conflict; official data only
  fills blank fields. We report conflicts instead of silently choosing a winner.
"""
import csv, os, sqlite3, json, time

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, 'data', 'binlist_ranges.csv')
DB = os.path.join(HERE, 'data', 'bin.db')
REPORT = os.path.join(HERE, 'data', 'binlist_import_report.json')

SQL = """
INSERT INTO bin (bin,bin_len,iin,network,card_type,card_level,brand,
                 prepaid,country_code,bank_name,bank_url,bank_phone,bank_city,
                 length_required,source,harvested_at)
VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))
ON CONFLICT(bin) DO UPDATE SET
  network=COALESCE(NULLIF(bin.network,''),NULLIF(excluded.network,'')),
  card_type=COALESCE(NULLIF(bin.card_type,''),NULLIF(excluded.card_type,'')),
  brand=COALESCE(NULLIF(bin.brand,''),NULLIF(excluded.brand,'')),
  prepaid=COALESCE(bin.prepaid,excluded.prepaid),
  country_code=COALESCE(NULLIF(bin.country_code,''),NULLIF(excluded.country_code,'')),
  bank_name=COALESCE(NULLIF(bin.bank_name,''),NULLIF(excluded.bank_name,'')),
  bank_url=COALESCE(NULLIF(bin.bank_url,''),NULLIF(excluded.bank_url,'')),
  bank_phone=COALESCE(NULLIF(bin.bank_phone,''),NULLIF(excluded.bank_phone,'')),
  bank_city=COALESCE(NULLIF(bin.bank_city,''),NULLIF(excluded.bank_city,'')),
  length_required=COALESCE(bin.length_required,excluded.length_required),
  source=COALESCE(bin.source, excluded.source)
"""


def main():
    conn = sqlite3.connect(DB)
    rows = list(csv.DictReader(open(CSV, encoding='utf-8')))
    before = conn.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
    existing = {r[0] for r in conn.execute('SELECT bin FROM bin')}
    batch = []
    conflicts = []
    for r in rows:
        start = int(r['iin_start'])
        end = int(r['iin_end'] or start)
        if end < start or end - start > 10000:
            continue
        scheme = (r['scheme'] or '').upper()
        brand = (r['brand'] or '').strip() or None
        typ = (r['type'] or '').lower() or None
        raw_prepaid = (r['prepaid'] or '').strip().lower()
        prepaid = 1 if raw_prepaid == 'true' else (0 if raw_prepaid == 'false' else None)
        if not raw_prepaid:
            # A previous import may have represented blank as 0; reset it to unknown.
            for n in range(start, end + 1):
                conn.execute("UPDATE bin SET prepaid=NULL WHERE bin=? AND source LIKE '%official%'", (str(n),))
        country = (r['country'] or '').upper() or None
        length = int(r['number_length']) if (r['number_length'] or '').isdigit() else None
        for n in range(start, end + 1):
            b = str(n)
            if b in existing:
                old = conn.execute('SELECT bank_name,country_code,card_type FROM bin WHERE bin=?', (b,)).fetchone()
                diffs = []
                if old[0] and r['bank_name'] and old[0].upper() != r['bank_name'].upper():
                    diffs.append('bank_name')
                if old[1] and country and old[1] != country:
                    diffs.append('country_code')
                if old[2] and typ and old[2] != typ:
                    diffs.append('card_type')
                if diffs:
                    conflicts.append({'bin': b, 'fields': diffs,
                                      'existing': old,
                                      'official': [r['bank_name'], country, typ]})
            batch.append((b, len(b), b, scheme, typ, None, brand, prepaid,
                          country, r['bank_name'] or '', r['bank_url'] or '',
                          r['bank_phone'] or '', r['bank_city'] or '',
                          length, 'binlist-official'))
    conn.executemany(SQL, batch)
    conn.commit()
    after = conn.execute('SELECT COUNT(*) FROM bin').fetchone()[0]
    new_bins = len({x[0] for x in batch} - existing)
    report = {'source': 'https://github.com/binlist/data/blob/master/ranges.csv',
              'csv_records': len(rows), 'expanded_prefixes': len(batch),
              'new_prefixes': new_bins, 'total_before': before,
              'total_after': after, 'conflicts_kept_existing': len(conflicts),
              'conflict_samples': conflicts[:100],
              'imported_at': time.strftime('%Y-%m-%dT%H:%M:%S')}
    json.dump(report, open(REPORT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != 'conflict_samples'}, ensure_ascii=False, indent=2))
    print('conflict samples written to', REPORT)
    conn.close()

if __name__ == '__main__':
    main()
