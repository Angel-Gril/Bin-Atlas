#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_samples.py — 从库里挑代表性 BIN，生成通过 Luhn 的示例卡号写入 HTML 模板"""

import sqlite3, os, json

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")


def luhn_check_digit(partial):
    def s(n):
        t = 0
        for i, ch in enumerate(reversed(n)):
            d = int(ch)
            if i % 2 == 1:
                d *= 2
                if d > 9:
                    d -= 9
            t += d
        return t
    for cd in range(10):
        if s(partial + str(cd)) % 10 == 0:
            return str(cd)
    return "0"


def make(bin_prefix, length):
    body = bin_prefix + "0" * (length - len(bin_prefix) - 1)
    return body + luhn_check_digit(body)


QUERIES = [
    ("中国·工行 借记", "SELECT bin,length_required FROM bin WHERE country_code='CN' AND bank_name LIKE '中国工商银行%' AND card_type='debit' ORDER BY bin LIMIT 1"),
    ("中国·工行 贷记", "SELECT bin,length_required FROM bin WHERE country_code='CN' AND bank_name LIKE '中国工商银行%' AND card_type='credit' ORDER BY bin LIMIT 1"),
    ("中国·建行", "SELECT bin,length_required FROM bin WHERE country_code='CN' AND bank_name LIKE '中国建设银行%' ORDER BY bin LIMIT 1"),
    ("中国·招行", "SELECT bin,length_required FROM bin WHERE country_code='CN' AND bank_name LIKE '招商银行%' ORDER BY bin LIMIT 1"),
    ("中国·银联标准", "SELECT bin,length_required FROM bin WHERE country_code='CN' AND bin LIKE '625543%' LIMIT 1"),
    ("中国·19位卡", "SELECT bin,length_required FROM bin WHERE country_code='CN' AND length_required=19 ORDER BY bin LIMIT 1"),
]

c = sqlite3.connect(DB)
samples = []
for label, q in QUERIES:
    r = c.execute(q).fetchone()
    if not r:
        continue
    b, ln = r
    ln = ln or (16 if len(b) == 6 else 19)
    card = make(b, ln)
    samples.append((label, b, card))

print(json.dumps(samples, ensure_ascii=False, indent=1))

# 写回 build_html.py 的 SAMPLES
p = os.path.join(HERE, "build_html.py")
src = open(p, encoding="utf-8").read()
arr = "[" + ",".join('"%s"' % s[2] for s in samples) + "]"
import re
src2 = re.sub(r'var SAMPLES=\[[^\]]*\];', 'var SAMPLES=' + arr + ';', src)
open(p, "w", encoding="utf-8").write(src2)
print("\n已写入 build_html.py 的 SAMPLES:", arr)
