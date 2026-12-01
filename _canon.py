import sqlite3

# 中国银行简称 -> (全称, 官网)
CANON = {
    "工商银行": ("中国工商银行 ICBC", "www.icbc.com.cn"),
    "中国工商银行": ("中国工商银行 ICBC", "www.icbc.com.cn"),
    "农业银行": ("中国农业银行 ABC", "www.abchina.com"),
    "中国农业银行": ("中国农业银行 ABC", "www.abchina.com"),
    "中国银行": ("中国银行 BOC", "www.boc.cn"),
    "建设银行": ("中国建设银行 CCB", "www.ccb.com"),
    "中国建设银行": ("中国建设银行 CCB", "www.ccb.com"),
    "交通银行": ("交通银行 BOCOM", "www.bankcomm.com"),
    "招商银行": ("招商银行 CMB", "www.cmbchina.com"),
    "邮政储蓄银行": ("中国邮政储蓄银行 PSBC", "www.psbc.com"),
    "中国邮政储蓄银行": ("中国邮政储蓄银行 PSBC", "www.psbc.com"),
    "民生银行": ("中国民生银行 CMBC", "www.cmbc.com.cn"),
    "兴业银行": ("兴业银行 CIB", "www.cib.com.cn"),
    "中信银行": ("中信银行 CITIC", "www.citicbank.com"),
    "光大银行": ("中国光大银行 CEB", "www.cebbank.com"),
    "浦发银行": ("浦发银行 SPDB", "www.spdb.com.cn"),
    "上海浦东发展银行": ("浦发银行 SPDB", "www.spdb.com.cn"),
    "广发银行": ("广发银行 CGB", "www.cgbchina.com.cn"),
    "广东发展银行": ("广发银行 CGB", "www.cgbchina.com.cn"),
    "华夏银行": ("华夏银行 HXB", "www.hxb.com.cn"),
    "平安银行": ("平安银行 PAB", "bank.pingan.com"),
    "浙商银行": ("浙商银行 CZB", "www.czbank.com"),
    "恒丰银行": ("恒丰银行", "www.hfbank.com.cn"),
    "渤海银行": ("渤海银行", "www.cbhb.com.cn"),
    "北京银行": ("北京银行 BOB", "www.bankofbeijing.com.cn"),
    "上海银行": ("上海银行 BOS", "www.bosc.cn"),
    "江苏银行": ("江苏银行", "www.jsbchina.cn"),
    "南京银行": ("南京银行", "www.njcb.com.cn"),
    "宁波银行": ("宁波银行", "www.nbcb.com.cn"),
    "杭州银行": ("杭州银行", "www.hzbank.com.cn"),
    "北京农村商业银行": ("北京农商银行", "www.bjrcb.com"),
    "上海农村商业银行": ("上海农商银行", "www.srcb.com"),
    "农村商业银行": ("农村商业银行 RCB", ""),
    "农村信用合作社": ("农村信用合作社 RCC", ""),
    "村镇银行": ("村镇银行", ""),
    "银联": ("中国银联 UnionPay", "www.unionpay.com"),
    "中国银联": ("中国银联 UnionPay", "www.unionpay.com"),
}

c = sqlite3.connect('data/bin.db')
rows = c.execute("SELECT bin, bank_name FROM bin WHERE country_code='CN' AND bank_name IS NOT NULL AND bank_name != ''").fetchall()
n = 0
for b, name in rows:
    nm = name.strip()
    hit = CANON.get(nm)
    # 只在「名称完全等于某个已知简称」时归一，避免把「福泉富民村镇银行」吞成「村镇银行」
    if hit and nm != hit[0]:
        c.execute("UPDATE bin SET bank_name=?, bank_url=COALESCE(NULLIF(?, ''), bank_url) WHERE bin=?",
                  (hit[0], hit[1], b))
        n += 1
c.commit()
print('规范化银行名', n, '条')
print('--- 规范化后 top15 ---')
for r in c.execute("SELECT bank_name, COUNT(*) FROM bin WHERE country_code='CN' GROUP BY bank_name ORDER BY 2 DESC LIMIT 15"):
    print('  ', r)
