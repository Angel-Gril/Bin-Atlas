#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fill_more.py — 两类保守补全

1. currency：补齐 fill_rest 未覆盖的国家码（ISO 3166 → ISO 4217）
2. card_level：从 brand 文本反推，仅在文本含明确档位关键词时采用

两者都只填空白，写入 infer 列；含糊的产品名（如 "Visa"、"DEBIT"、"NULL"）
一律保持空白，不猜。
"""
import sqlite3, json

DB = 'data/bin.db'

CURRENCY = {
    'NO': 'NOK', 'PR': 'USD', 'CD': 'CDF', 'PS': 'ILS', 'IS': 'ISK',
    'UZ': 'UZS', 'KG': 'KGS', 'CG': 'XAF', 'TD': 'XAF', 'LI': 'CHF',
    'GA': 'XAF', 'TC': 'USD', 'KM': 'KMF', 'SX': 'ANG', 'GQ': 'XAF',
    'BQ': 'USD', 'VI': 'USD', 'CF': 'XAF', 'MR': 'MRU', 'SC': 'SCR',
    'VG': 'USD', 'TJ': 'TJS', 'AI': 'XCD', 'GY': 'GYD', 'SM': 'EUR',
    'GU': 'USD', 'SZ': 'SZL', 'SR': 'SRD', 'AX': 'EUR', 'BL': 'EUR',
    'MF': 'EUR', 'CW': 'ANG', 'SS': 'SSP', 'UM': 'USD', 'EH': 'MAD',
    'YT': 'EUR', 'RE': 'EUR', 'GP': 'EUR', 'MQ': 'EUR', 'GF': 'EUR',
    'WF': 'XPF', 'NC': 'XPF', 'PF': 'XPF', 'PM': 'EUR', 'SJ': 'NOK',
    'BV': 'NOK', 'HM': 'AUD', 'TF': 'EUR', 'GS': 'GBP', 'IO': 'USD',
    'CX': 'AUD', 'CC': 'AUD', 'NF': 'AUD', 'TK': 'NZD', 'NU': 'NZD',
    'CK': 'NZD', 'PN': 'NZD', 'SH': 'SHP', 'FK': 'FKP', 'GI': 'GIP',
    'MS': 'XCD', 'KN': 'XCD', 'DM': 'XCD', 'AG': 'XCD', 'LC': 'XCD',
    'VC': 'XCD', 'GD': 'XCD', 'BB': 'BBD', 'BS': 'BSD', 'BZ': 'BZD',
    'KY': 'KYD', 'BM': 'BMD', 'AW': 'AWG', 'TT': 'TTD', 'JM': 'JMD',
    'HT': 'HTG', 'CU': 'CUP', 'DO': 'DOP', 'GT': 'GTQ', 'HN': 'HNL',
    'NI': 'NIO', 'SV': 'USD', 'CR': 'CRC', 'PA': 'PAB', 'CO': 'COP',
    'VE': 'VES', 'EC': 'USD', 'PE': 'PEN', 'BO': 'BOB', 'PY': 'PYG',
    'UY': 'UYU', 'AR': 'ARS', 'CL': 'CLP', 'BR': 'BRL', 'MX': 'MXN',
}

# brand 关键词 → 标准档位（按优先级，先具体后笼统）
LEVEL_RULES = [
    ('BLACK', 'BLACK'),
    ('INFINITE', 'INFINITE'),
    ('SIGNATURE', 'SIGNATURE'),
    ('PLATIN', 'PLATINUM'),
    ('TITANIUM', 'TITANIUM'),
    ('PURCHASING', 'PURCHASING'),
    ('CORPORATE', 'CORPORATE'),
    ('BUSINESS', 'BUSINESS'),
    ('COMMERCIAL', 'BUSINESS'),
    ('PREPAID', 'PREPAID'),
    ('PRE-PAID', 'PREPAID'),
    ('ELECTRON', 'ELECTRON'),
    ('FLEET', 'FLEET'),
    ('GIFT', 'GIFT'),
    ('WORLD', 'WORLD'),
    ('GOLD', 'GOLD'),
    ('CLASSIC', 'STANDARD'),
    ('TRADITIONAL', 'STANDARD'),
    ('STANDARD', 'STANDARD'),
]

# 含这些词的 brand 视为含糊，不参与推断
AMBIGUOUS = ('NULL', 'ATM ONLY', 'V PAY', 'MBS', 'MIXED', 'OTHER',
             'EUROPEAN REGULATED', 'PROPRIETARY', 'UNKNOWN')


def derive_level(brand):
    if not brand:
        return None
    u = brand.upper()
    if any(a in u for a in AMBIGUOUS):
        return None
    for pat, lv in LEVEL_RULES:
        if pat in u:
            return lv
    return None


def main():
    conn = sqlite3.connect(DB)
    c = conn.cursor()

    # ---- 1. 货币 ----
    n_cur = 0
    for cc, code in CURRENCY.items():
        n_cur += c.execute(
            "UPDATE bin SET currency=?, infer=COALESCE(NULLIF(infer,'')||',','')||'currency' "
            "WHERE country_code=? AND (currency IS NULL OR currency='')",
            (code, cc)).rowcount
    conn.commit()
    print(f'currency 补齐 {n_cur}')

    # ---- 2. 从 brand 反推 level ----
    rows = c.execute("""SELECT bin, brand FROM bin
                        WHERE (card_level IS NULL OR card_level='')
                          AND brand IS NOT NULL AND brand!=''""").fetchall()
    items = []
    skipped = 0
    for b, brand in rows:
        lv = derive_level(brand)
        if lv:
            items.append((lv, b))
        else:
            skipped += 1
    c.executemany(
        "UPDATE bin SET card_level=?, "
        "infer=COALESCE(NULLIF(infer,'')||',','')||'card_level@brand' WHERE bin=?",
        items)
    conn.commit()
    print(f'card_level 由 brand 反推 {len(items)}，含糊跳过 {skipped}')

    # ---- 覆盖率 ----
    T = c.execute('SELECT COUNT(*) FROM bin').fetchone()[0]

    def cov(col):
        return c.execute(
            f"SELECT COUNT(*) FROM bin WHERE {col} IS NOT NULL AND {col}!=''").fetchone()[0]

    report = {'total': T, 'filled': {'currency': n_cur,
                                     'card_level_from_brand': len(items)},
              'coverage': {}}
    for col in ['network', 'card_type', 'card_level', 'brand', 'currency',
                'bank_name', 'prepaid', 'commercial']:
        v = cov(col)
        report['coverage'][col] = {'count': v, 'percent': round(100*v/T, 1)}
    json.dump(report, open('data/fill_more_report.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    conn.close()


if __name__ == '__main__':
    main()