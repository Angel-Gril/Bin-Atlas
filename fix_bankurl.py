#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_bankurl.py — 清理误填进 bank_url 的非网址值"""

import re, sqlite3

DB = "data/bin.db"


def main():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()

    rows = cur.execute(
        "SELECT bin, bank_url, bank_phone FROM bin "
        "WHERE bank_url IS NOT NULL AND bank_url != ''").fetchall()

    bad = 0
    moved = 0
    for b, url, phone in rows:
        u = (url or "").strip()
        ok = bool(re.match(r"^(https?://)?[a-z0-9\-]+(\.[a-z0-9\-]+)+([/?#].*)?$",
                           u, re.I)) and " " not in u and len(u) < 120
        if ok:
            continue
        # 不是网址：像电话则移入 phone，否则清空
        if re.match(r"^[\+\(]?[\d][\d\s\-\(\)\.]{5,}$", u):
            if not phone:
                cur.execute("UPDATE bin SET bank_phone=?, bank_url=NULL WHERE bin=?",
                            (u, b))
                moved += 1
            else:
                cur.execute("UPDATE bin SET bank_url=NULL WHERE bin=?", (b,))
                bad += 1
        else:
            cur.execute("UPDATE bin SET bank_url=NULL WHERE bin=?", (b,))
            bad += 1

    conn.commit()
    keep = cur.execute(
        "SELECT COUNT(*) FROM bin WHERE bank_url IS NOT NULL AND bank_url != ''").fetchone()[0]
    print(f"清空无效 bank_url {bad} 条，迁移为 phone {moved} 条，保留 {keep} 条")
    conn.close()


if __name__ == "__main__":
    main()
