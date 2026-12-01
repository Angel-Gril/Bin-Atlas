#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
enrich.py — 补全 currency / latitude / longitude / country_name

两条路：
  1. 局部：从 country_code 映射 ISO 4217 货币 + 国别中心坐标（离线，零请求）
  2. 全局：对国际段 BIN 尝试 binlist 公开 API 逐条补（慢，受限流，靠断点续跑）

用法:
  python enrich.py local            # 离线补 country 相关字段
  python enrich.py binlist --limit 60 --delay 65
"""
import os, sys, time, json, sqlite3, argparse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "bin.db")

# ISO 3166-1 alpha2 -> (中文名/英文名, ISO4217货币, 纬度, 经度)
C = {
 "AD": ("安道尔 Andorra","EUR",42.546245,1.601554),
 "AE": ("阿联酋 UAE","AED",23.424076,53.847818),
 "AF": ("阿富汗 Afghanistan","AFN",33.93911,67.709953),
 "AG": ("安提瓜和巴布达","XCD",17.060816,-61.796428),
 "AL": ("阿尔巴尼亚 Albania","ALL",41.153332,20.168331),
 "AM": ("亚美尼亚 Armenia","AMD",40.069099,45.038189),
 "AO": ("安哥拉 Angola","AOA",-11.202692,17.873887),
 "AR": ("阿根廷 Argentina","ARS",-38.416097,-63.616672),
 "AT": ("奥地利 Austria","EUR",47.516231,14.550072),
 "AU": ("澳大利亚 Australia","AUD",-25.274398,133.775136),
 "AW": ("阿鲁巴 Aruba","AWG",12.52111,-69.968338),
 "AZ": ("阿塞拜疆 Azerbaijan","AZN",40.143105,47.576927),
 "BA": ("波黑 Bosnia","BAM",43.915886,17.679076),
 "BB": ("巴巴多斯 Barbados","BBD",13.193887,-59.543198),
 "BD": ("孟加拉 Bangladesh","BDT",23.684994,90.356331),
 "BE": ("比利时 Belgium","EUR",50.503887,4.469936),
 "BF": ("布基纳法索","XOF",12.238333,-1.561593),
 "BG": ("保加利亚 Bulgaria","BGN",42.733883,25.48583),
 "BH": ("巴林 Bahrain","BHD",25.930414,50.637772),
 "BI": ("布隆迪 Burundi","BIF",-3.373056,29.918886),
 "BJ": ("贝宁 Benin","XOF",9.30769,2.315834),
 "BN": ("文莱 Brunei","BND",4.535277,114.727669),
 "BO": ("玻利维亚 Bolivia","BOB",-16.290154,-63.588653),
 "BR": ("巴西 Brazil","BRL",-14.235004,-51.92528),
 "BS": ("巴哈马 Bahamas","BSD",25.03428,-77.39628),
 "BT": ("不丹 Bhutan","BTN",27.514162,90.433601),
 "BW": ("博茨瓦纳 Botswana","BWP",-22.328474,24.684866),
 "BY": ("白俄罗斯 Belarus","BYN",53.709807,27.953389),
 "BZ": ("伯利兹 Belize","BZD",17.189877,-88.49765),
 "CA": ("加拿大 Canada","CAD",56.130366,-106.346771),
 "CD": ("刚果(金) DR Congo","CDF",-4.038333,21.758664),
 "CH": ("瑞士 Switzerland","CHF",46.818188,8.227512),
 "CI": ("科特迪瓦 Côte d'Ivoire","XOF",7.539989,-5.54708),
 "CL": ("智利 Chile","CLP",-35.675147,-71.542969),
 "CM": ("喀麦隆 Cameroon","XAF",7.369722,12.354722),
 "CN": ("中国 China","CNY",35.86166,104.195397),
 "CO": ("哥伦比亚 Colombia","COP",4.570868,-74.297333),
 "CR": ("哥斯达黎加 Costa Rica","CRC",9.748917,-83.753428),
 "CU": ("古巴 Cuba","CUP",21.521757,-77.781167),
 "CV": ("佛得角 Cape Verde","CVE",16.002082,-24.013197),
 "CY": ("塞浦路斯 Cyprus","EUR",35.126413,33.429859),
 "CZ": ("捷克 Czechia","CZK",49.817492,15.472962),
 "DE": ("德国 Germany","EUR",51.165691,10.451526),
 "DJ": ("吉布提 Djibouti","DJF",11.825138,42.590275),
 "DK": ("丹麦 Denmark","DKK",56.26392,9.501785),
 "DO": ("多米尼加 Dominican Rep.","DOP",18.735693,-70.162651),
 "DZ": ("阿尔及利亚 Algeria","DZD",28.033886,1.659626),
 "EC": ("厄瓜多尔 Ecuador","USD",-1.831239,-78.183406),
 "EE": ("爱沙尼亚 Estonia","EUR",58.595272,25.013607),
 "EG": ("埃及 Egypt","EGP",26.820553,30.802498),
 "ES": ("西班牙 Spain","EUR",40.463667,-3.74922),
 "ET": ("埃塞俄比亚 Ethiopia","ETB",9.145,40.489673),
 "FI": ("芬兰 Finland","EUR",61.92411,25.748151),
 "FJ": ("斐济 Fiji","FJD",-16.578193,179.414413),
 "FR": ("法国 France","EUR",46.227638,2.213749),
 "GB": ("英国 United Kingdom","GBP",55.378051,-3.435973),
 "GE": ("格鲁吉亚 Georgia","GEL",42.315407,43.356892),
 "GH": ("加纳 Ghana","GHS",7.946527,-1.023194),
 "GI": ("直布罗陀 Gibraltar","GIP",36.137741,-5.345374),
 "GR": ("希腊 Greece","EUR",39.074208,21.824312),
 "GT": ("危地马拉 Guatemala","GTQ",15.783471,-90.230759),
 "HK": ("香港 Hong Kong","HKD",22.396428,114.109497),
 "HN": ("洪都拉斯 Honduras","HNL",15.199999,-86.241905),
 "HR": ("克罗地亚 Croatia","EUR",45.1,15.2),
 "HU": ("匈牙利 Hungary","HUF",47.162494,19.503304),
 "ID": ("印尼 Indonesia","IDR",-0.789275,113.921327),
 "IE": ("爱尔兰 Ireland","EUR",53.41291,-8.24389),
 "IL": ("以色列 Israel","ILS",31.046051,34.851612),
 "IN": ("印度 India","INR",20.593684,78.96288),
 "IQ": ("伊拉克 Iraq","IQD",33.223191,43.679291),
 "IR": ("伊朗 Iran","IRR",32.427908,53.688046),
 "IS": ("冰岛 Iceland","ISK",64.963051,-19.020835),
 "IT": ("意大利 Italy","EUR",41.87194,12.56738),
 "JM": ("牙买加 Jamaica","JMD",18.109581,-77.297508),
 "JO": ("约旦 Jordan","JOD",30.585164,36.238414),
 "JP": ("日本 Japan","JPY",36.204824,138.252924),
 "KE": ("肯尼亚 Kenya","KES",-0.023559,37.906193),
 "KG": ("吉尔吉斯斯坦","KGS",41.20438,74.766098),
 "KH": ("柬埔寨 Cambodia","KHR",12.565679,104.990963),
 "KR": ("韩国 South Korea","KRW",35.907757,127.766922),
 "KW": ("科威特 Kuwait","KWD",29.31166,47.481766),
 "KZ": ("哈萨克斯坦 Kazakhstan","KZT",48.019573,66.923684),
 "LA": ("老挝 Laos","LAK",19.85627,102.495496),
 "LB": ("黎巴嫩 Lebanon","LBP",33.854721,35.862285),
 "LK": ("斯里兰卡 Sri Lanka","LKR",7.873054,80.771797),
 "LT": ("立陶宛 Lithuania","EUR",55.169438,23.881275),
 "LU": ("卢森堡 Luxembourg","EUR",49.815273,6.129583),
 "LV": ("拉脱维亚 Latvia","EUR",56.879635,24.603189),
 "LY": ("利比亚 Libya","LYD",26.3351,17.228331),
 "MA": ("摩洛哥 Morocco","MAD",31.791702,-7.09262),
 "MC": ("摩纳哥 Monaco","EUR",43.750298,7.412841),
 "MD": ("摩尔多瓦 Moldova","MDL",47.411631,28.369885),
 "ME": ("黑山 Montenegro","EUR",42.708678,19.37439),
 "MK": ("北马其顿","MKD",41.608635,21.745275),
 "MM": ("缅甸 Myanmar","MMK",21.913965,95.956223),
 "MN": ("蒙古 Mongolia","MNT",46.862496,103.846656),
 "MO": ("澳门 Macau","MOP",22.198745,113.543873),
 "MT": ("马耳他 Malta","EUR",35.937496,14.375416),
 "MU": ("毛里求斯 Mauritius","MUR",-20.348404,57.552152),
 "MV": ("马尔代夫 Maldives","MVR",3.202778,73.22068),
 "MX": ("墨西哥 Mexico","MXN",23.634501,-102.552784),
 "MY": ("马来西亚 Malaysia","MYR",4.210484,101.975766),
 "MZ": ("莫桑比克 Mozambique","MZN",-18.665695,35.529562),
 "NA": ("纳米比亚 Namibia","NAD",-22.95764,18.49041),
 "NG": ("尼日利亚 Nigeria","NGN",9.081999,8.675277),
 "NL": ("荷兰 Netherlands","EUR",52.132633,5.291266),
 "NO": ("挪威 Norway","NOK",60.472024,8.468946),
 "NP": ("尼泊尔 Nepal","NPR",28.394857,84.124008),
 "NZ": ("新西兰 New Zealand","NZD",-40.900557,174.885971),
 "OM": ("阿曼 Oman","OMR",21.512583,55.923255),
 "PA": ("巴拿马 Panama","PAB",8.537981,-80.782127),
 "PE": ("秘鲁 Peru","PEN",-9.189967,-75.015152),
 "PG": ("巴布亚新几内亚","PGK",-6.314993,143.95555),
 "PH": ("菲律宾 Philippines","PHP",12.879721,121.774017),
 "PK": ("巴基斯坦 Pakistan","PKR",30.375321,69.345116),
 "PL": ("波兰 Poland","PLN",51.919438,19.145136),
 "PT": ("葡萄牙 Portugal","EUR",39.399872,-8.224454),
 "PY": ("巴拉圭 Paraguay","PYG",-23.442503,-58.443832),
 "QA": ("卡塔尔 Qatar","QAR",25.354826,51.183884),
 "RO": ("罗马尼亚 Romania","RON",45.943161,24.96676),
 "RS": ("塞尔维亚 Serbia","RSD",44.016521,21.005859),
 "RU": ("俄罗斯 Russia","RUB",61.52401,105.318756),
 "RW": ("卢旺达 Rwanda","RWF",-1.940278,29.873888),
 "SA": ("沙特 Saudi Arabia","SAR",23.885942,45.079162),
 "SE": ("瑞典 Sweden","SEK",60.128161,18.643501),
 "SG": ("新加坡 Singapore","SGD",1.352083,103.819836),
 "SI": ("斯洛文尼亚 Slovenia","EUR",46.151241,14.995463),
 "SK": ("斯洛伐克 Slovakia","EUR",48.669026,19.699024),
 "SN": ("塞内加尔 Senegal","XOF",14.497401,-14.452362),
 "SV": ("萨尔瓦多 El Salvador","USD",13.794185,-88.89653),
 "TH": ("泰国 Thailand","THB",15.870032,100.992541),
 "TJ": ("塔吉克斯坦","TJS",38.861034,71.276093),
 "TM": ("土库曼斯坦","TMT",38.969719,59.556278),
 "TN": ("突尼斯 Tunisia","TND",33.886917,9.537499),
 "TR": ("土耳其 Türkiye","TRY",38.963745,35.243322),
 "TT": ("特立尼达和多巴哥","TTD",10.691803,-61.222503),
 "TW": ("台湾 Taiwan","TWD",23.69781,120.960515),
 "TZ": ("坦桑尼亚 Tanzania","TZS",-6.369028,34.888822),
 "UA": ("乌克兰 Ukraine","UAH",48.379433,31.16558),
 "UG": ("乌干达 Uganda","UGX",1.373333,32.290275),
 "US": ("美国 United States","USD",37.09024,-95.712891),
 "UY": ("乌拉圭 Uruguay","UYU",-32.522779,-55.765835),
 "UZ": ("乌兹别克斯坦","UZS",41.377491,64.585262),
 "VE": ("委内瑞拉 Venezuela","VES",6.42375,-66.58973),
 "VN": ("越南 Vietnam","VND",14.058324,108.277199),
 "YE": ("也门 Yemen","YER",15.552727,48.516388),
 "ZA": ("南非 South Africa","ZAR",-30.559482,22.937506),
 "ZM": ("赞比亚 Zambia","ZMW",-13.133897,27.849332),
 "ZW": ("津巴布韦 Zimbabwe","ZWL",-19.015438,29.154857),
 "EU": ("欧盟 Europe","EUR",50.0,10.0),
 "XX": ("未知 Unknown","",None,None),
}

def local():
    conn = sqlite3.connect(DB)
    n_cur = n_coord = n_name = 0
    for code, (nm, cur, la, lo) in C.items():
        if cur:
            r = conn.execute(
                "UPDATE bin SET currency=? WHERE country_code=? AND (currency IS NULL OR currency='')",
                (cur, code)); n_cur += r.rowcount
        if la is not None:
            r = conn.execute(
                "UPDATE bin SET latitude=?, longitude=? WHERE country_code=? AND latitude IS NULL",
                (la, lo, code)); n_coord += r.rowcount
        r = conn.execute(
            "UPDATE bin SET country_name=? WHERE country_code=? AND (country_name IS NULL OR country_name='')",
            (nm, code)); n_name += r.rowcount
    conn.commit()
    print(f"补货币 {n_cur} 行、补坐标 {n_coord} 行、补国名 {n_name} 行")
    conn.close()


def binlist(limit, delay):
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36"
    conn = sqlite3.connect(DB)
    rows = conn.execute(
        "SELECT bin FROM bin WHERE (bank_name IS NULL OR bank_name='') "
        "AND (source LIKE '%list%') ORDER BY bin LIMIT ?", (limit,)).fetchall()
    ok = thr = 0
    for i, (b,) in enumerate(rows, 1):
        try:
            req = urllib.request.Request("https://lookup.binlist.net/" + b,
                headers={"User-Agent": UA, "Accept-Version": "3"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
            bank = (d.get("bank") or {})
            c = d.get("country") or {}
            conn.execute("""UPDATE bin SET
                bank_name=COALESCE(NULLIF(?,''),bank_name),
                bank_url=COALESCE(NULLIF(?,''),bank_url),
                bank_phone=COALESCE(NULLIF(?,''),bank_phone),
                currency=COALESCE(NULLIF(?,''),currency),
                network=COALESCE(NULLIF(?, ''),network),
                card_type=COALESCE(NULLIF(?,''),card_type),
                brand=COALESCE(NULLIF(?,''),brand),
                country_code=COALESCE(NULLIF(?,''),country_code),
                country_name=COALESCE(NULLIF(?,''),country_name),
                latitude=COALESCE(?,latitude), longitude=COALESCE(?,longitude)
                WHERE bin=?""",
                (bank.get("name", ""), bank.get("url", ""), bank.get("phone", ""),
                 c.get("currency", ""), (d.get("scheme") or "").upper(),
                 (d.get("type") or ""), (d.get("brand") or ""),
                 c.get("alpha2", ""), c.get("name", ""),
                 c.get("latitude"), c.get("longitude"), b))
            ok += 1
        except urllib.error.HTTPError as e:
            if e.code == 429:
                thr += 1
            elif e.code == 404:
                conn.execute("UPDATE bin SET source=COALESCE(source,'')||'+bl404' WHERE bin=?", (b,))
        except Exception:
            pass
        if i % 10 == 0:
            conn.commit()
            print(f"  {i}/{len(rows)} ok={ok} 429={thr}")
        time.sleep(delay)
    conn.commit(); conn.close()
    print(f"补全 {ok} 条，429 限流 {thr} 次")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["local", "binlist"])
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--delay", type=float, default=65)
    a = ap.parse_args()
    local() if a.mode == "local" else binlist(a.limit, a.delay)

