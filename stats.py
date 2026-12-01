import sqlite3
conn = sqlite3.connect('data/bin.db')
cur = conn.cursor()
tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
print('库内 BIN 总数:', tot)
print()
print('=== 三个字段最终覆盖率 ===')
for col in ['card_type', 'card_level', 'brand']:
    n = cur.execute("SELECT COUNT(*) FROM bin WHERE %s IS NOT NULL AND %s != ''" % (col, col)).fetchone()[0]
    print('  %-11s %5d / %5d = %5.1f%%' % (col, n, tot, n * 100.0 / tot))
print()
print('=== 风险标记 ===')
for col in ['prepaid', 'commercial']:
    n = cur.execute("SELECT COUNT(*) FROM bin WHERE %s IS NOT NULL" % col).fetchone()[0]
    y = cur.execute("SELECT COUNT(*) FROM bin WHERE %s=1" % col).fetchone()[0]
    print('  %-11s %5d / %5d = %5.1f%%  （其中=1 有 %d 条）' % (col, n, tot, n * 100.0 / tot, y))
print()
print('=== brand_src 来源分布 ===')
for r in cur.execute("SELECT brand_src, COUNT(*) FROM bin WHERE brand_src IS NOT NULL GROUP BY brand_src ORDER BY 2 DESC"):
    print('  %5d  %s' % (r[1], r[0]))
