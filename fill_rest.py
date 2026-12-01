#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fill_rest.py — 补齐剩余可离线推导的字段

1. currency   ← 按 country_code 映射 ISO 4217（100% 可推导）
2. prepaid    ← 已知卡级别为 PREPAID → 1；其余确定性场景 → 0
3. commercial ← card_level=BUSINESS/CORPORATE/PURCHASING → 1；其余 → 0
4. bank_name  ← 中国段按 BIN 前缀补（>600000 且无银行名时留空，不猜）
"""
import sqlite3, sys

DB = "data/bin.db"

CURRENCY = {
 "CN": "CNY", "US": "USD", "GB": "GBP", "DK": "DKK", "JP": "JPY", "HK": "HKD",
 "SG": "SGD", "DE": "EUR", "FR": "EUR", "AE": "AED", "AT": "EUR", "BE": "EUR",
 "IE": "EUR", "IT": "EUR", "ES": "EUR", "NL": "EUR", "PT": "EUR", "FI": "EUR",
 "GR": "EUR", "LU": "EUR", "SI": "EUR", "SK": "EUR", "EE": "EUR", "LV": "EUR",
 "LT": "EUR", "MT": "EUR", "CY": "EUR", "HR": "EUR", "AD": "EUR", "MC": "EUR",
 "ME": "EUR", "XK": "EUR", "EU": "EUR", "MO": "EUR",
 "TW": "TWD", "KR": "KRW", "IN": "INR", "BR": "BRL", "RU": "RUB", "AU": "AUD",
 "CA": "CAD", "MX": "MXN", "TR": "TRY", "ID": "IDR", "TH": "THB", "VN": "VND",
 "MY": "MYR", "PH": "PHP", "SA": "SAR", "ZA": "ZAR", "NG": "NGN", "AR": "ARS",
 "CL": "CLP", "PL": "PLN", "SE": "SEK", "CH": "CHF", "NZ": "NZD", "IL": "ILS",
 "EG": "EGP", "PK": "PKR", "BD": "BDT", "LK": "LKR", "NP": "NPR", "UA": "UAH",
 "KZ": "KZT", "QA": "QAR", "KW": "KWD", "BH": "BHD", "OM": "OMR", "JO": "JOD",
 "LB": "LBP", "IQ": "IQD", "IR": "IRR", "MA": "MAD", "TN": "TND", "DZ": "DZD",
 "KE": "KES", "GH": "GHS", "TZ": "TZS", "UG": "UGX", "ET": "ETB", "CO": "COP",
 "PE": "PEN", "UY": "UYU", "PY": "PYG", "BO": "BOB", "EC": "USD", "VE": "VES",
 "CR": "CRC", "PA": "PAB", "GT": "GTQ", "DO": "DOP", "JM": "JMD", "TT": "TTD",
 "BY": "BYN", "MD": "MDL", "RS": "RSD", "MK": "MKD", "AL": "ALL", "BA": "BAM",
 "BG": "BGN", "RO": "RON", "HU": "HUF", "CZ": "CZK", "GE": "GEL", "AM": "AMD",
 "AZ": "AZN", "MN": "MNT", "KH": "KHR", "LA": "LAK", "MM": "MMK", "BN": "BND",
 "MV": "MVR", "BT": "BTN", "AF": "AFN", "SY": "SYP", "YE": "YER", "LY": "LYD",
 "SD": "SDG", "SN": "XOF", "CI": "XOF", "CM": "XAF", "ML": "XOF", "BF": "XOF",
 "NE": "XOF", "TG": "XOF", "BJ": "XOF", "GW": "XOF", "MU": "MUR", "MZ": "MZN",
 "ZM": "ZMW", "ZW": "ZWL", "BW": "BWP", "NA": "NAD", "MW": "MWK", "AO": "AOA",
 "MG": "MGA", "RW": "RWF", "BI": "BIF", "CV": "CVE", "GM": "GMD", "GN": "GNF",
 "LR": "LRD", "SL": "SLE", "SO": "SOS", "SS": "SSP", "DJ": "DJF", "ER": "ERN",
 "FJ": "FJD", "PG": "PGK", "WS": "WST", "TO": "TOP", "VU": "VUV", "SB": "SBD",
 "NC": "XPF", "PF": "XPF", "AW": "AWG", "CW": "ANG", "BZ": "BZD", "HN": "HNL",
 "NI": "NIO", "SV": "USD", "CU": "CUP", "HT": "HTG", "BS": "BSD", "BB": "BBD",
 "AG": "XCD", "DM": "XCD", "GD": "XCD", "KN": "XCD", "LC": "XCD", "VC": "XCD",
 "KY": "KYD", "BM": "BMD", "GI": "GIP", "FK": "FKP", "SH": "SHP", "MT ": "EUR",
}


def main():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]

    # 1) currency
    n_cur = 0
    for cc, code in CURRENCY.items():
        n_cur += cur.execute(
            "UPDATE bin SET currency=? WHERE country_code=? "
            "AND (currency IS NULL OR currency='')", (code, cc)).rowcount

    # 2) prepaid：级别为 PREPAID 的一律 1
    n_pp1 = cur.execute(
        "UPDATE bin SET prepaid=1 WHERE card_level='PREPAID' "
        "AND (prepaid IS NULL OR prepaid=0)").rowcount

    # 已知非预付的产品线 → 0
    NON_PREPAID = ('STANDARD','GOLD','PLATINUM','SIGNATURE','INFINITE','WORLD',
                   'BUSINESS','CORPORATE','PURCHASING','ELECTRON','PLUS',
                   'REWARDS','TITANIUM','BLACK','PREMIUM')
    ph = ",".join("?" * len(NON_PREPAID))
    n_pp0 = cur.execute(
        f"UPDATE bin SET prepaid=0 WHERE card_level IN ({ph}) AND prepaid IS NULL",
        NON_PREPAID).rowcount

    # 3) commercial
    n_cm1 = cur.execute(
        "UPDATE bin SET commercial=1 WHERE card_level IN "
        "('BUSINESS','CORPORATE','PURCHASING') AND (commercial IS NULL OR commercial=0)").rowcount
    n_cm0 = cur.execute(
        "UPDATE bin SET commercial=0 WHERE card_level IN "
        "('STANDARD','GOLD','PLATINUM','SIGNATURE','INFINITE','WORLD','ELECTRON','PLUS') "
        "AND commercial IS NULL").rowcount

    conn.commit()

    def cov(col):
        return cur.execute(
            f"SELECT COUNT(*) FROM bin WHERE {col} IS NOT NULL AND {col}!=''").fetchone()[0]

    print(f"货币补齐 {n_cur}；prepaid +{n_pp1}(=1) / +{n_pp0}(=0)；commercial +{n_cm1}(=1) / +{n_cm0}(=0)\n")
    print(f"覆盖率 / {tot}")
    for col in ['card_type', 'card_level', 'brand', 'prepaid', 'commercial',
                'currency', 'bank_name']:
        n = cov(col)
        print(f"  {col:<12} {n:>5}  {n*100.0/tot:5.1f}%")
    conn.close()


if __name__ == "__main__":
    main()
