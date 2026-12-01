#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the static GitHub Pages app from the local BIN database.

Outputs:
  docs/index.html          lightweight shell + existing lookup/generator UI
  docs/data/binpack.json.gz string-table + chunked BIN records, gzip compressed

Run from repository root:
  python tools/build_pages.py
"""
from pathlib import Path
import gzip, json, re, sqlite3

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT
DB = ROOT / 'data' / 'bin.db'
if not DB.exists():
    SRC = ROOT.parent / 'binlookup'
    DB = SRC / 'data' / 'bin.db'
OUT = ROOT / 'docs'
OUT.mkdir(exist_ok=True)
(OUT / 'data').mkdir(exist_ok=True)

FIELDS = ["bin", "network", "card_type", "card_level", "brand", "brand_src",
          "currency", "prepaid", "commercial", "bank_name", "bank_url",
          "bank_phone", "bank_city", "country_code", "country_name",
          "country_numeric", "latitude", "longitude", "length_required",
          "source", "qc", "cobrand"]
ABBR = {"bin": "b", "network": "n", "card_type": "t", "card_level": "l",
        "brand": "r", "brand_src": "R", "currency": "c", "prepaid": "p",
        "commercial": "m", "bank_name": "k", "bank_url": "u",
        "bank_phone": "h", "bank_city": "y", "country_code": "o",
        "country_name": "q", "country_numeric": "z", "latitude": "a",
        "longitude": "g", "length_required": "d", "source": "s", "qc": "Q",
        "cobrand": "C"}


def pack_records():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        f"SELECT {','.join(FIELDS)} FROM bin ORDER BY bin")]
    conn.close()
    values, table, packed = [], {}, []
    for original in rows:
        r = {ABBR[k]: v for k, v in original.items()}
        def idx(v):
            if v is None or v == '' or v == -1:
                return -1
            if v not in table:
                table[v] = len(values)
                values.append(v)
            return table[v]
        packed.append([
            r.get('b'), idx(r.get('n')), idx(r.get('t')), idx(r.get('l')),
            idx(r.get('r')), idx(r.get('R')), idx(r.get('c')),
            r.get('p'), r.get('m'), idx(r.get('k')), idx(r.get('u')),
            idx(r.get('h')), idx(r.get('y')), idx(r.get('o')), idx(r.get('q')),
            idx(r.get('z')), r.get('a'), r.get('g'), r.get('d'),
            idx(r.get('s')), idx(r.get('Q')), idx(r.get('C')),
        ])
    chunks = [packed[i:i + 20000] for i in range(0, len(packed), 20000)]
    return {'v': values, 'c': chunks}


LOADER = r'''<script>
var V = null, C = null, DATA = [], LOADED = 0;
async function bootData() {
  try {
    const response = await fetch('data/binpack.json.gz', { cache: 'force-cache' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const buffer = await response.arrayBuffer();
    const stream = new Blob([buffer]).stream().pipeThrough(
      new DecompressionStream('gzip'));
    const text = await new Response(stream).text();
    const pack = JSON.parse(text);
    V = pack.v;
    C = pack.c;
    boot();
  } catch (error) {
    const el = document.getElementById('out');
    if (el) el.textContent = '数据加载失败：' + error.message;
  }
}
</script>'''


def main():
    pack = pack_records()
    target = OUT / 'data' / 'binpack.json.gz'
    raw = json.dumps(pack, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    with gzip.GzipFile(target, 'wb', compresslevel=9) as f:
        f.write(raw)
    source = (SRC / 'data' / 'cardlookup.html').read_text(encoding='utf-8')
    html, count = re.subn(r'<script>var V=.*?</script>', LOADER, source,
                          count=1, flags=re.S)
    if count != 1:
        raise RuntimeError('inline data script not found')
    html = html.replace('<script>boot();</script>', '<script>bootData();</script>')
    (OUT / 'index.html').write_text(html, encoding='utf-8')
    print('records:', sum(len(c) for c in pack['c']))
    print('values:', len(pack['v']))
    print('json.gz:', round(target.stat().st_size / 1024 / 1024, 2), 'MB')
    print('index:', round((OUT / 'index.html').stat().st_size / 1024, 1), 'KB')


if __name__ == '__main__':
    main()
