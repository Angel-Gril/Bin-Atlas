import sqlite3, re

conn = sqlite3.connect('data/bin.db')
cur = conn.cursor()

# 多词级别串规范化：取其中最具体的单一档位
RULES = [
    (r'INFINITE', 'INFINITE'),
    (r'SIGNATURE', 'SIGNATURE'),
    (r'PLATIN', 'PLATINUM'),
    (r'PREPAID', 'PREPAID'),
    (r'CORPORATE', 'CORPORATE'),
    (r'PURCHASING', 'PURCHASING'),
    (r'BUSINESS', 'BUSINESS'),
    (r'ELECTRON', 'ELECTRON'),
    (r'GOLD', 'GOLD'),
    (r'WORLD', 'WORLD'),
    (r'REWARD', 'REWARDS'),
    (r'STANDARD|CLASSIC|TRADITIONAL', 'STANDARD'),
]

rows = cur.execute("""SELECT bin, card_level FROM bin
                      WHERE card_level IS NOT NULL AND card_level != ''
                        AND card_level LIKE '% %'""").fetchall()
n = 0
for b, lv in rows:
    u = lv.upper()
    mapped = None
    for pat, std in RULES:
        if re.search(pat, u):
            mapped = std
            break
    if mapped and mapped != lv:
        cur.execute("UPDATE bin SET card_level=? WHERE bin=?", (mapped, b))
        n += 1
    elif not mapped:
        # 无法归一到单一档位，置空（宁缺勿错）
        cur.execute("UPDATE bin SET card_level=NULL WHERE bin=?", (b,))
        n += 1

conn.commit()
print('规范化多词级别', n, '条')
tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
lv = cur.execute("SELECT COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!=''").fetchone()[0]
print('级别覆盖 %d / %d = %.1f%%' % (lv, tot, lv*100.0/tot))
print('\n--- 最终级别分布 ---')
for r in cur.execute("SELECT card_level, COUNT(*) FROM bin WHERE card_level IS NOT NULL AND card_level!='' GROUP BY card_level ORDER BY 2 DESC"):
    print('  %5d  %s' % (r[1], r[0]))
