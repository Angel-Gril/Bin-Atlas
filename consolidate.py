#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
consolidate.py — 库内推导补全（不联网、可追溯、集合式写入）

只做有明确依据的补全，全部记入 infer 列，绝不覆盖原始值：

1. 发卡行信息传播：同一 bank_name 共享 url/phone/city
2. bank_name 按 6 位前缀：IIN 即发卡机构标识，前缀内银行名唯一才采用
3. card_level 按前缀：先 8 位（精确），再 6 位；组内唯一才采用

性能要点：先把映射读入内存，再按主键 executemany，
避免逐条 UPDATE 触发全表扫描。
"""
import sqlite3, json
from collections import defaultdict

DB = 'data/bin.db'


def main():
    conn = sqlite3.connect(DB)
    conn.execute('PRAGMA journal_mode=WAL')
    c = conn.cursor()
    if 'infer' not in [r[1] for r in c.execute('PRAGMA table_info(bin)')]:
        c.execute('ALTER TABLE bin ADD COLUMN infer TEXT')
    conn.commit()

    rows = c.execute(
        'SELECT bin, bank_name, bank_url, bank_phone, bank_city, card_level '
        'FROM bin').fetchall()
    total = len(rows)

    # ---- 1. 同银行信息传播（取出现次数最多的非空值）----
    votes = {f: defaultdict(lambda: defaultdict(int)) for f in ('bank_url', 'bank_phone', 'bank_city')}
    for b, name, url, phone, city, lv in rows:
        if not name:
            continue
        if url:
            votes['bank_url'][name][url] += 1
        if phone:
            votes['bank_phone'][name][phone] += 1
        if city:
            votes['bank_city'][name][city] += 1

    best = {f: {n: max(v.items(), key=lambda kv: kv[1])[0] for n, v in d.items()}
            for f, d in votes.items()}

    fill = {f: [] for f in best}
    for b, name, url, phone, city, lv in rows:
        if not name or name not in best['bank_url']:
            continue
        if not url and name in best['bank_url']:
            fill['bank_url'].append((best['bank_url'][name], f'bank_url', b))
        if not phone and name in best['bank_phone']:
            fill['bank_phone'].append((best['bank_phone'][name], f'bank_phone', b))
        if not city and name in best['bank_city']:
            fill['bank_city'].append((best['bank_city'][name], f'bank_city', b))

    stats = {}
    for f, items in fill.items():
        c.executemany(
            f"UPDATE bin SET {f}=?, infer=COALESCE(NULLIF(infer,'')||',','')||? WHERE bin=?",
            items)
        stats[f] = len(items)
        conn.commit()
        print(f'  {f} 补齐 {len(items)}', flush=True)

    # ---- 2. bank_name 按 6 位前缀 ----
    grp = defaultdict(set)
    for b, name, url, phone, city, lv in rows:
        if name:
            grp[b[:6]].add(name)
    p2name = {p: next(iter(s)) for p, s in grp.items() if len(s) == 1}
    items = [(p2name[b[:6]], b) for b, name, *_ in rows
             if not name and b[:6] in p2name]
    c.executemany(
        "UPDATE bin SET bank_name=?, infer=COALESCE(NULLIF(infer,'')||',','')||'bank_name@6' WHERE bin=?",
        items)
    stats['bank_name_from_6'] = len(items)
    conn.commit()
    print(f'  bank_name(6位前缀) 补齐 {len(items)}', flush=True)

    # ---- 3. card_level：8 位优先，再 6 位 ----
    def infer_level(n, tag):
        g = defaultdict(set)
        for b, name, url, phone, city, lv in rows:
            if lv:
                g[b[:n]].add(lv)
        p2lv = {p: next(iter(s)) for p, s in g.items() if len(s) == 1}
        # 重新读取当前状态，避免重复填已填的
        cur = dict(c.execute('SELECT bin, card_level FROM bin').fetchall())
        items = [(p2lv[b[:n]], b) for b, lv in cur.items()
                 if not lv and b[:n] in p2lv]
        c.executemany(
            f"UPDATE bin SET card_level=?, infer=COALESCE(NULLIF(infer,'')||',','')||'{tag}' WHERE bin=?",
            items)
        conn.commit()
        stats[tag] = len(items)
        print(f'  {tag} 补齐 {len(items)}', flush=True)

    infer_level(8, 'card_level@8')
    infer_level(6, 'card_level@6')

    # ---- 覆盖率 ----
    def cov(col):
        return c.execute(
            f"SELECT COUNT(*) FROM bin WHERE {col} IS NOT NULL AND {col}!=''").fetchone()[0]

    report = {'total': total, 'filled': stats, 'coverage': {}}
    for col in ['network', 'card_type', 'card_level', 'brand', 'currency',
                'bank_name', 'bank_url', 'bank_phone', 'bank_city',
                'prepaid', 'commercial']:
        v = cov(col)
        report['coverage'][col] = {'count': v, 'percent': round(100*v/total, 1)}
    report['inferred_rows'] = c.execute(
        "SELECT COUNT(*) FROM bin WHERE infer IS NOT NULL AND infer!=''").fetchone()[0]

    json.dump(report, open('data/consolidate_report.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    conn.close()


if __name__ == '__main__':
    main()