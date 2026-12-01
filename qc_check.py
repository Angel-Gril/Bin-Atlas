import sqlite3, re
conn = sqlite3.connect('data/bin.db')
cur = conn.cursor()

# 检测 brand 与 card_type 的语义冲突，并写入 QC 标记列
cols = [r[1] for r in cur.execute("PRAGMA table_info(bin)")]
if "qc" not in cols:
    cur.execute("ALTER TABLE bin ADD COLUMN qc TEXT")

# 冲突1：brand 含 DEBIT 但 card_type=credit（或反之）
n1 = cur.execute("""UPDATE bin SET qc='CONFLICT: brand/card_type 不一致（源站数据矛盾）'
   WHERE brand IS NOT NULL AND brand != ''
     AND ((brand LIKE '%DEBIT%' AND card_type='credit')
       OR (brand LIKE '%CREDIT%' AND card_type='debit'))""").rowcount

# 冲突2：card_level=PREPAID 但 prepaid=0
n2 = cur.execute("""UPDATE bin SET qc='CONFLICT: level=PREPAID 但 prepaid=0'
   WHERE card_level='PREPAID' AND prepaid=0""").rowcount

# 冲突3：card_level=BUSINESS 但 commercial=0
n3 = cur.execute("""UPDATE bin SET qc='CONFLICT: level=BUSINESS 但 commercial=0'
   WHERE card_level IN ('BUSINESS','CORPORATE','PURCHASING') AND commercial=0""").rowcount

conn.commit()
tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
bad = cur.execute("SELECT COUNT(*) FROM bin WHERE qc IS NOT NULL").fetchone()[0]
print('QC 标记冲突行:', bad, '/', tot)
print('   brand/card_type 冲突:', n1)
print('   level/prepaid 冲突  :', n2)
print('   level/commercial 冲突:', n3)
print()
print('--- 冲突样本 ---')
for r in cur.execute("SELECT bin,card_type,card_level,brand,prepaid,commercial,qc FROM bin WHERE qc IS NOT NULL LIMIT 6"):
    print(' ', r)
