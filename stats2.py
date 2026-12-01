import sqlite3
conn = sqlite3.connect('data/bin.db')
cur = conn.cursor()
tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
print('库内总数:', tot)
print()

print('=== 国家覆盖（前 25）===')
rows = cur.execute("""SELECT country_code, COUNT(*) c FROM bin
                      GROUP BY country_code ORDER BY c DESC""").fetchall()
for r in rows[:25]:
    print('  %-4s %7d' % (r[0] or '??', r[1]))
print('  ... 共 %d 个国家/地区' % len(rows))
print()

print('=== 卡组织分布 ===')
for r in cur.execute("""SELECT network, COUNT(*) c FROM bin
                        WHERE network IS NOT NULL AND network!=''
                        GROUP BY network ORDER BY c DESC LIMIT 12"""):
    print('  %-22s %7d' % (r[0], r[1]))
print()

print('=== BIN 长度分布 ===')
for r in cur.execute("SELECT length(bin) L, COUNT(*) c FROM bin GROUP BY L ORDER BY L"):
    print('  %2d 位  %7d' % (r[0], r[1]))
print()

print('=== 字段覆盖率 ===')
for col in ['network','card_type','card_level','brand','prepaid','commercial','currency','country_code']:
    n = cur.execute("SELECT COUNT(*) FROM bin WHERE %s IS NOT NULL AND %s!=''" % (col,col)).fetchone()[0]
    print('  %-13s %7d / %7d = %5.1f%%' % (col, n, tot, n*100.0/tot))
print()

print('=== 卡级别分布（前 15）===')
for r in cur.execute("""SELECT card_level, COUNT(*) c FROM bin
                        WHERE card_level IS NOT NULL AND card_level!=''
                        GROUP BY card_level ORDER BY c DESC LIMIT 15"""):
    print('  %-14s %7d' % (r[0], r[1]))
print()

cn = cur.execute("SELECT COUNT(*) FROM bin WHERE country_code='CN'").fetchone()[0]
print('中国段 %d  /  国际段 %d' % (cn, tot-cn))
print('国家未知 %d' % cur.execute("SELECT COUNT(*) FROM bin WHERE country_code IS NULL OR country_code=''").fetchone()[0])
