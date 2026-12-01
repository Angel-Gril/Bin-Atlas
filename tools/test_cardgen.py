#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Generate Luhn-valid *synthetic* card numbers for sandbox testing.

A generated number is only: a BIN prefix + random account digits + Luhn digit.
It is not a real account, PAN, credential, CVV, expiry or authorization token.

Examples:
  python test_cardgen.py --bin 622202 --count 3 --seed 42
  python test_cardgen.py --bank "中国工商银行" --type debit --count 5
  python test_cardgen.py --network VISA --country US --level PLATINUM --count 5
  python test_cardgen.py --bank Revolut --count 3 --json
"""
import argparse, json, random, sqlite3, sys
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[1] / 'data' / 'bin.db'
ALLOWED_LENGTHS = set(range(12, 20))
NETWORK_LENGTHS = {
    'AMEX': [15], 'AMERICAN EXPRESS': [15],
    'DCI': [14, 16, 19], 'DINERS': [14, 16, 19], 'DINERS CLUB': [14, 16, 19],
    'VISA': [13, 16, 19], 'MASTERCARD': [16], 'MAESTRO': list(range(12, 20)),
    'UNIONPAY': [16, 17, 18, 19], 'JCB': [16, 17, 18, 19],
    'DISCOVER': [16, 19], 'RUPAY': [16], 'UATP': [16],
}


def luhn_digit(prefix: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(prefix + '0')):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - total % 10) % 10)


def luhn_ok(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def allowed_lengths(row):
    net = (row.get('network') or '').upper()
    required = row.get('length_required')
    if required and 12 <= required <= 19:
        return [required]
    lengths = NETWORK_LENGTHS.get(net)
    if lengths:
        return lengths
    return [16]


def synthesize(prefix: str, length: int, rng: random.Random) -> str:
    if length not in ALLOWED_LENGTHS:
        raise ValueError('length must be 12..19')
    if len(prefix) >= length:
        raise ValueError('prefix must be shorter than total length')
    tail_len = length - len(prefix) - 1
    tail = ''.join(str(rng.randrange(10)) for _ in range(tail_len))
    body = prefix + tail
    return body + luhn_digit(body)


def choose_length(row, rng, requested=None):
    lengths = allowed_lengths(row)
    if requested is not None:
        if requested not in lengths:
            raise ValueError(
                f"length {requested} incompatible with BIN {row['bin']} "
                f"({row.get('network')}); allowed {lengths}")
        return requested
    return rng.choice(lengths)


def query_candidates(args):
    conn = sqlite3.connect(args.db or DEFAULT_DB)
    conn.row_factory = sqlite3.Row
    clauses, vals = [], []
    if args.bin:
        clauses.append('bin LIKE ?')
        vals.append(args.bin + '%')
    if args.bank:
        clauses.append('UPPER(bank_name) LIKE UPPER(?)')
        vals.append('%' + args.bank + '%')
    if args.network:
        clauses.append('UPPER(network)=UPPER(?)')
        vals.append(args.network)
    if args.country:
        clauses.append('UPPER(country_code)=UPPER(?)')
        vals.append(args.country)
    if args.type:
        clauses.append('LOWER(card_type)=LOWER(?)')
        vals.append(args.type)
    if args.level:
        clauses.append('UPPER(card_level)=UPPER(?)')
        vals.append(args.level)
    sql = 'SELECT bin,network,card_type,card_level,brand,bank_name,country_code,length_required FROM bin'
    if clauses:
        sql += ' WHERE ' + ' AND '.join(clauses)
    sql += ' LIMIT 10000'
    rows = [dict(r) for r in conn.execute(sql, vals)]
    conn.close()
    return rows


def generate(args):
    if not (args.bin or args.bank or args.network or args.country):
        raise SystemExit('请至少提供 --bin、--bank、--network 或 --country 之一')
    if not 1 <= args.count <= 1000:
        raise SystemExit('count must be 1..1000')
    rows = query_candidates(args)
    if not rows:
        raise SystemExit('没有匹配的 BIN 记录，请放宽筛选条件')
    rng = random.Random(args.seed)
    out = []
    for _ in range(args.count):
        row = rng.choice(rows)
        length = choose_length(row, rng, args.length)
        card = synthesize(row['bin'], length, rng)
        if not luhn_ok(card):
            raise AssertionError('internal Luhn error')
        out.append({
            'card': card,
            'bin': row['bin'],
            'length': length,
            'network': row.get('network'),
            'card_type': row.get('card_type'),
            'card_level': row.get('card_level'),
            'brand': row.get('brand'),
            'bank_name': row.get('bank_name'),
            'country_code': row.get('country_code'),
        })
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bin', help='BIN prefix, e.g. 622202')
    p.add_argument('--bank', help='发卡行名称片段，支持中英文')
    p.add_argument('--network', help='卡组织，如 VISA/MASTERCARD/UNIONPAY')
    p.add_argument('--country', help='国家/地区 alpha-2，如 CN/US/AU')
    p.add_argument('--type', help='卡种：credit/debit/charge/prepaid')
    p.add_argument('--level', help='卡级别，如 STANDARD/GOLD/PLATINUM')
    p.add_argument('--length', type=int, help='总长度 12..19；默认按卡组织/库内长度')
    p.add_argument('--count', type=int, default=1, help='数量，默认 1，最多 1000')
    p.add_argument('--seed', type=int, help='随机种子，便于复现')
    p.add_argument('--db', help='SQLite 数据库路径，默认 data/bin.db')
    p.add_argument('--json', action='store_true', help='输出元数据 JSON')
    args = p.parse_args()
    records = generate(args)
    if args.json:
        print(json.dumps(records, ensure_ascii=False, indent=2))
    else:
        for r in records:
            print(r['card'])


if __name__ == '__main__':
    main()
