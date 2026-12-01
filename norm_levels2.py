import sqlite3

conn = sqlite3.connect('data/bin.db')
cur = conn.cursor()

# 最后一批脏值
FIX = {
    'BUSINESSCARD': 'BUSINESS',
    'COMMERCIAL/BUSINESS': 'BUSINESS',
    'CLASSIC': 'STANDARD',
    'PREMIER': 'PREMIUM',
    'TITANIUM': 'TITANIUM',   # 保留（Visa 真实档位）
    'BLACK': 'BLACK',         # 保留（Visa Infinite Black/银联黑金）
    'CIRRUS': 'STANDARD',     # Cirrus 是 ATM 网络，不是级别
    'MAESTRO': 'STANDARD',    # Maestro 是品牌，已被 brand 记录
    'MBS': None,              # 无法归类 → 清空
    'DEBIT': None,
    'CREDIT': None,
    'NULL': None,
}
n = 0
for bad, good in FIX.items():
    if good is None:
        n += cur.execute("UPDATE bin SET card_level=NULL WHERE card_level=?", (bad,)).rowcount
    else:
        n += cur.execute("UPDATE bin SET card_level=? WHERE card_level=?", (good, bad)).rowcount

conn.commit()
print('清理', n, '条')

tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
lv = cur.execute("SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
print('级别覆盖 %d / %d = %.1f%%' % (lv, tot, lv*100.0/tot))
print()
for r in cur.execute("SELECT card_level, COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!='' GROUP BY card_level ORDER BY 2 DESC"):
    print('  %5d  %s' % (r[1], r[0]))
