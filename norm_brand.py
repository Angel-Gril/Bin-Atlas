import sqlite3, re

conn = sqlite3.connect('data/bin.db')
cur = conn.cursor()

# 剩余 brand_src='source' 的脏串，统一做人话映射
MAP = {
    'TRADITIONAL':        'Classic / Standard',
    'VISA CLASSIC':       'Visa Classic',
    'VISA GOLD':          'Visa Gold',
    'VISA TRADITIONAL':   'Visa Classic',
    'VISA PLUS':          'Visa Plus',
    'VISA CLASSIC/DANKORT': 'Visa Classic / Dankort',
    'PLATINIUM':          'Platinum',
    'PLATINUM':           'Platinum',
    'STANDARD PREPAID':   'Prepaid Standard',
    'CONSUMER CREDIT - REWARDS': 'Consumer Credit (Rewards)',
    'COMMERCIAL DEBIT':   'Commercial Debit',
    'COMMERCIAL CREDIT':  'Commercial Credit',
    'CONSUMER DEBIT':     'Consumer Debit',
    'BUSINESS CARD':      'Business Card',
    'AMERICAN EXPRESS':   'American Express',
    'PIN ONLY W/O EBT':   'PIN-only Debit (no EBT)',
    'STANDARD':           'Standard',
    'GOLD':               'Gold',
    'BUSINESS':           'Business',
    'PREPAID':            'Prepaid',
    'CORPORATE':          'Corporate',
    'INFINITE':           'Infinite',
    'SIGNATURE':          'Signature',
    'WORLD':              'World',
    'PURCHASING':         'Purchasing',
    'ELECTRON':           'Visa Electron',
    'PLUS':               'Visa Plus',
    'REWARDS':            'Rewards',
    'TITANIUM':           'Titanium',
    'BLACK':              'Black',
    'PREMIUM':            'Premium',
    'VIRTUAL':            'Virtual',
}
n = 0
for bad, good in MAP.items():
    n += cur.execute(
        "UPDATE bin SET brand=? WHERE brand=? AND (brand_src='source' OR brand_src IS NULL)",
        (good, bad)).rowcount

conn.commit()
print('规范化剩余 brand', n, '条')

tot = cur.execute("SELECT COUNT(*) FROM bin").fetchone()[0]
br = cur.execute("SELECT COUNT(*) FROM bin WHERE brand IS NOT NULL AND brand!=''").fetchone()[0]
print('品牌覆盖 %d/%d = %.1f%%' % (br, tot, br*100.0/tot))
print()
for r in cur.execute("SELECT brand, COUNT(*) FROM bin WHERE brand IS NOT NULL AND brand!='' GROUP BY brand ORDER BY 2 DESC LIMIT 22"):
    print('  %5d  %s' % (r[1], r[0]))
