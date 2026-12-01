#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Expand co-brand recognition into a dedicated `cobrand` column.

Only writes when a curated issuer/partner name is found in brand/card_level.
Issuer legal names (BANK/BANCO/NBD etc.) are guarded; a product-level
loyalty/rights keyword is required in that case.
Network product names (Visa Electron, Dankort) are NOT treated as co-brands.
The rule that fired is preserved in infer as `cobrand@keyword`.
"""
import sqlite3, json, re, unicodedata
from collections import Counter

DB = 'data/bin.db'

# label -> patterns. Patterns are matched against normalized uppercase text.
# Longer, more specific rules are evaluated first.
RULES = [
    # Fintech / wallets / neobanks
    ('Revolut', ['REVOLUT']), ('N26', ['N26']), ('Wise', [r'\bWISE\b']),
    ('Monzo', ['MONZO']), ('Chime', ['CHIME']), ('Varo Bank', ['VARO']),
    ('SoFi', ['SOFI']), ('Greenlight', ['GREENLIGHT']), ('Go2Bank', ['GO2BANK']),
    ('MoneyLion', ['MONEYLION']), ('Albert', [r'\bALBERT\b']), ('Aspiration', ['ASPIRATION']),
    ('Dave', [r'\bDAVE\b']), ('Copper', [r'\bCOPPER\b']),
    ('Till Financial', ['TILL FINANCIAL']), ('Zolve', ['ZOLVE']),
    ('Petal', ['PETAL']), ('Deserve', ['DESERVE']),
    ('Gemini', ['GEMINI']), ('BlockFi', ['BLOCKFI']), ('Crypto.com', ['CRYPTO.COM']),
    ('Coinbase', ['COINBASE']), ('Binance', ['BINANCE']), ('Wirex', ['WIREX']),
    ('Nexo', ['NEXO']), ('Plutus', ['PLUTUS']), ('Baanx', ['BAANX']),
    ('Gnosis Pay', ['GNOSIS PAY']), ('TenX', [r'\bTENX\b']), ('Uquid', ['UQUID']),
    ('SpectroCoin', ['SPECTROCOIN']), ('Embily', ['EMBILY']), ('BitPay', ['BITPAY']),
    ('Uphold', ['UPHOLD']), ('eToro', ['ETORO']), ('Payoneer', ['PAYONEER']),
    ('Neteller', ['NETELLER']), ('Skrill', ['SKRILL']), ('ecoPayz', ['ECOPAYZ']),
    ('MuchBetter', ['MUCHBETTER']), ('Jeton', ['JETON']), ('AstroPay', ['ASTROPAY']),
    ('Neosurf', ['NEOSURF']), ('Payeer', ['PAYEER']), ('AdvCash', ['ADVCASH']),
    ('Perfect Money', ['PERFECT MONEY']), ('WebMoney', ['WEBMONEY']),
    ('PayPal', ['PAYPAL']), ('Paysafecard', ['PAYSAFECARD']), ('Paysafe', ['PAYSAFE']),
    ('Paysera', ['PAYSERA']), ('Viva Wallet', ['VIVA WALLET']), ('iCard', [r'\bICARD\b']),
    ('myPOS', ['MYPOS']), ('Naga', ['NAGA']), ('Paga', [r'\bPAGA\b']),
    ('M-Pesa', ['M-PESA']), ('Tigo Money', ['TIGO MONEY']),
    ('Orange Money', ['ORANGE MONEY']), ('MTN Mobile Money', ['MTN MOBILE MONEY']),
    ('Airtel Money', ['AIRTEL MONEY']), ('Wave Money', ['WAVE MONEY']),
    ('Free Money', ['FREE MONEY']), ('TMoney', ['TMONEY']), ('T-Kash', ['T-KASH']),
    ('Starling Bank', ['STARLING']), ('Tandem Bank', ['TANDEM']), ('Kroo', ['KROO']),
    ('Zopa', ['ZOPA']), ('Bunq', ['BUNQ']), ('Monese', ['MONESE']),
    ('Pockit', ['POCKIT']), ('Suits Me', ['SUITS ME']), ('Think Money', ['THINK MONEY']),
    ('Card One', ['CARD ONE']), ('iCount', ['ICOUNT']), ('Cashplus', ['CASHPLUS']),
    ('Snoop', ['SNOOP']), ('HyperJar', ['HYPERJAR']), ('Roar Money', ['ROAR MONEY']),
    ('ImageNPay', ['IMAGENPAY']), ('Tymit', ['TYMIT']), ('Lydia', ['LYDIA']),
    ('Sumeria', ['SUMERIA']), ('Qonto', ['QONTO']), ('Treezor', ['TREEZOR']),
    ('Memo Bank', ['MEMO BANK']), ('Kard', [r'\bKARD\b']), ('Nickel', [r'\bNICKEL\b']),
    ('BforBank', ['BFORBANK']), ('Fortuneo', ['FORTUNEO']), ('Hello bank!', ['HELLO BANK']),
    ('Boursorama', ['BOURSORAMA']), ('Orange Bank', ['ORANGE BANK']),
    ('Nalo', ['NALO']), ('Yomoni', ['YOMONI']), ('Zaap', ['ZAAP']),
    ('Dejamobile', ['DEJAMOBILE']),
    # Latin America fintech
    ('Ualá', ['UALA']), ('Nubank', ['NUBANK']), ('Banco Inter', ['BANCO INTER']),
    ('C6 Bank', ['C6 BANK']), ('Neon Pagamentos', ['NEON PAGAMENTOS']),
    ('Banco Original', ['BANCO ORIGINAL']), ('Digio', ['DIGIO']),
    ('Banco Next', ['BANCO NEXT']), ('PicPay', ['PICPAY']),
    ('Mercado Pago', ['MERCADO PAGO']), ('PagBank', ['PAGBANK']),
    ('Ame Digital', ['AME DIGITAL']), ('RappiCard', ['RAPPICARD']),
    ('Klar', [r'\bKLAR\b']), ('Stori', ['STORI']), ('Kueski', ['KUESKI']),
    ('Albo', ['ALBO']), ('Bineo', ['BINEO']), ('Hey Banco', ['HEY BANCO']),
    ('Openbank', ['OPENBANK']), ('Fintual', ['FINTUAL']), ('Fondeadora', ['FONDEADORA']),
    ('Mibo', ['MIBO']), ('DolarApp', ['DOLARAPP']), ('Global66', ['GLOBAL66']),
    ('Tenpo', ['TENPO']), ('Mach', [r'\bMACH\b']), ('Prex', ['PREX']),
    ('Zinli', ['ZINLI']), ('Wally', ['WALLY']), ('Ligo', ['LIGO']),
    ('Littio', ['LITTIO']), ('Habi', [r'\bHABI\b']), ('Tpaga', ['TPAGA']),
    ('Movii', ['MOVII']), ('Nequi', ['NEQUI']), ('Daviplata', ['DAVIPLATA']),
    ('ePayco', ['EPAYCO']),
    # Asia fintech
    ('Paytm', ['PAYTM']), ('PhonePe', ['PHONEPE']), ('Google Pay', ['GOOGLE PAY']),
    ('Amazon Pay', ['AMAZON PAY']), ('MobiKwik', ['MOBIKWIK']),
    ('Freecharge', ['FREECHARGE']), ('Niyo', ['NIYO']), ('Niyo Global', ['NIYO GLOBAL']),
    ('SlicePay', ['SLICEPAY']), ('OneCard', ['ONECARD']), ('LazyPay', ['LAZYPAY']),
    ('ZestMoney', ['ZESTMONEY']), ('KreditBee', ['KREDITBEE']),
    ('MoneyTap', ['MONEYTAP']), ('EarlySalary', ['EARLYSALARY']),
    ('PaySense', ['PAYSENSE']), ('Cashe', ['CASHE']), ('Kissht', ['KISSHT']),
    ('KrazyBee', ['KRAZYBEE']), ('ePayLater', ['EPAYLATER']), ('Simpl', ['SIMPL']),
    ('PayU', ['PAYU']), ('Razorpay', ['RAZORPAY']), ('Instamojo', ['INSTAMOJO']),
    ('CCAvenue', ['CCAVENUE']), ('BillDesk', ['BILLDESK']), ('PayZapp', ['PAYZAPP']),
    ('JioMoney', ['JIOMONEY']), ('Alipay', ['ALIPAY']), ('WeChat Pay', ['WECHAT PAY']),
    # Retail / loyalty
    ('Amazon', ['AMAZON']), ('Walmart', ['WALMART']), ('Costco', ['COSTCO']),
    ("Sam's Club", ["SAM'S CLUB"]), ('Target', [r'\bTARGET\b']), ('Kroger', ['KROGER']),
    ('Tesco', ['TESCO']), ("Sainsbury's", ['SAINSBURY']),
    ('Marks & Spencer', ['MARKS & SPENCER']), ('John Lewis', ['JOHN LEWIS']),
    ('Waitrose', ['WAITROSE']), ('ASDA', ['ASDA']), ('Carrefour', ['CARREFOUR']),
    ('Auchan', ['AUCHAN']), ('Leclerc', ['LECLERC']), ('Intermarché', ['INTERMARCHE']),
    ('IKEA', ['IKEA']), ('Decathlon', ['DECATHLON']), ('Fnac', ['FNAC']),
    ('Darty', ['DARTY']), ('Boulanger', ['BOULANGER']), ('Conforama', ['CONFORAMA']),
    ('Cdiscount', ['CDISCOUNT']), ('Rakuten', ['RAKUTEN']), ('Zalando', ['ZALANDO']),
    ('Otto', ['OTTO']), ('About You', ['ABOUT YOU']), ('Breuninger', ['BREUNINGER']),
    ('Galeria', ['GALERIA']), ('El Corte Inglés', ['EL CORTE INGLES']),
    ('Mercadona', ['MERCADONA']), ('Alcampo', ['ALCAMPO']),
    # Hotels / travel loyalty
    ('Marriott', ['MARRIOTT']), ('Hilton', ['HILTON']), ('Hyatt', ['HYATT']),
    ('IHG', ['IHG']), ('Accor', ['ACCOR']), ('Radisson', ['RADISSON']),
    ('Wyndham', ['WYNDHAM']), ('Best Western', ['BEST WESTERN']),
    ('Choice Hotels', ['CHOICE HOTELS']), ('Melia', ['MELIA']),
    ('NH Hotels', ['NH HOTELS']), ('Barcelo', ['BARCELO']), ('RIU', ['RIU']),
    ('Iberostar', ['IBEROSTAR']), ('Club Med', ['CLUB MED']), ('Sandals', ['SANDALS']),
    # Airlines
    ('Lufthansa', ['LUFTHANSA']), ('Air France', ['AIR FRANCE']), ('KLM', ['KLM']),
    ('British Airways', ['BRITISH AIRWAYS']), ('Iberia', ['IBERIA']),
    ('Aer Lingus', ['AER LINGUS']), ('Ryanair', ['RYANAIR']), ('easyJet', ['EASYJET']),
    ('Emirates', ['EMIRATES']), ('Etihad', ['ETIHAD']), ('Qatar Airways', ['QATAR AIRWAYS']),
    ('Turkish Airlines', ['TURKISH AIRLINES']), ('Singapore Airlines', ['SINGAPORE AIRLINES']),
    ('Cathay Pacific', ['CATHAY PACIFIC']), ('Qantas', ['QANTAS']),
    ('Air New Zealand', ['AIR NEW ZEALAND']), ('ANA', [r'\bANA\b']), ('JAL', ['JAL']),
    ('Korean Air', ['KOREAN AIR']), ('Asiana', ['ASIANA']), ('Thai Airways', ['THAI AIRWAYS']),
    ('Malaysia Airlines', ['MALAYSIA AIRLINES']), ('Vietnam Airlines', ['VIETNAM AIRLINES']),
    ('Aeroflot', ['AEROFLOT']), ('S7', ['S7']), ('Azur', ['AZUR']), ('Ural', ['URAL AIRLINES']),
    ('Nordwind', ['NORDWIND']), ('Pegas', ['PEGAS']), ('Aeromexico', ['AEROMEXICO']),
    ('LATAM', ['LATAM']), ('Avianca', ['AVIANCA']), ('Copa', ['COPA']),
    ('GOL', [r'\bGOL\b']), ('Azul', ['AZUL']), ('Volaris', ['VOLARIS']),
    ('VivaAerobus', ['VIVAAEROBUS']), ('JetBlue', ['JETBLUE']), ('Southwest', ['SOUTHWEST AIRLINES']),
    ('Delta', ['DELTA AIRLINES', 'DELTA SKYMILES']), ('United', ['UNITED AIRLINES', 'UNITED AIR']), ('American Airlines', ['AMERICAN AIRLINES']),
    ('Alaska', ['ALASKA']), ('Hawaiian', ['HAWAIIAN']), ('Frontier', ['FRONTIER']),
    ('Spirit', ['SPIRIT AIRLINES']), ('Allegiant', ['ALLEGIANT']),
    # Telecom
    ('AT&T', ['AT&T']), ('Verizon', ['VERIZON']), ('T-Mobile', ['T-MOBILE']),
    ('Vodafone', ['VODAFONE']), ('Orange', ['ORANGE']), ('Telefónica', ['TELEFONICA']),
    ('Movistar', ['MOVISTAR']), ('O2', ['O2']), ('EE', [r'\bEE\b']), ('Three', ['THREE']),
    ('BT', [r'\bBT\b']), ('Deutsche Telekom', ['DEUTSCHE TELEKOM']), ('TIM', ['TIM']),
    ('Wind Tre', ['WIND TRE']), ('Iliad', ['ILIAD']), ('Free Mobile', ['FREE MOBILE']),
    ('Bouygues', ['BOUYGUES']), ('SFR', ['SFR']), ('Telstra', ['TELSTRA']),
    ('Optus', ['OPTUS']), ('MTN', ['MTN']), ('Vodacom', ['VODACOM']),
    ('Cell C', ['CELL C']), ('Rain', ['RAIN']), ('Airtel', ['AIRTEL']),
    ('Jio', ['JIO']), ('Vi', [r'\bVI\b']), ('BSNL', ['BSNL']), ('Telenor', ['TELENOR']),
    ('Telia', ['TELIA']), ('DNA', ['DNA']), ('Elisa', ['ELISA']), ('Tele2', ['TELE2']),
    ('Swisscom', ['SWISSCOM']), ('Salt', ['SALT']), ('Sunrise', ['SUNRISE']),
    ('UPC', ['UPC']), ('Magenta', ['MAGENTA']), ('A1', ['A1']), ('Drei', ['DREI']),
    ('Lycamobile', ['LYCAMOBILE']), ('Lebara', ['LEBARA']), ('giffgaff', ['GIFFGAFF']),
    ('Voxi', ['VOXI']), ('Smarty', ['SMARTY']), ('iD Mobile', ['ID MOBILE']),
    # Mobility / delivery / marketplaces
    ('Uber', ['UBER']), ('Lyft', ['LYFT']), ('Grab', ['GRAB']), ('Gojek', ['GOJEK']),
    ('Ola', [r'\bOLA\b']), ('Bolt', ['BOLT']), ('Free Now', ['FREE NOW']),
    ('Cabify', ['CABIFY']), ('Didi', ['DIDI']), ('Yandex.Taxi', ['YANDEX.TAXI']),
    ('Careem', ['CAREEM']), ('inDrive', ['INDRIVE']), ('Gett', ['GETT']),
    ('Zomato', ['ZOMATO']), ('Swiggy', ['SWIGGY']), ('Foodpanda', ['FOODPANDA']),
    ('Deliveroo', ['DELIVEROO']), ('Just Eat', ['JUST EAT']), ('Uber Eats', ['UBER EATS']),
    ('DoorDash', ['DOORDASH']), ('Grubhub', ['GRUBHUB']), ('Instacart', ['INSTACART']),
    ('Glovo', ['GLOVO']), ('Rappi', ['RAPPI']), ('iFood', ['IFOOD']),
    ('PedidosYa', ['PEDIDOSYA']), ('Mercado Libre', ['MERCADO LIBRE']),
]

# Evaluate longer patterns first so specific names win (e.g. Amazon Pay before Amazon).
RULES = sorted(RULES, key=lambda x: max(len(p) for p in x[1]), reverse=True)

BANK_WORDS = ('BANK', 'BANCO', 'BANCA', 'BANQUE', 'BANKASA', 'BANKASI',
              'NBD', 'NBK', 'P.J.S.C', 'PJSC', 'S.A.', 'LTD', 'LIMITED')
LOYALTY_HINTS = ('SKYWARD', 'MILE', 'REWARD', 'POINT', 'LOYAL', 'CLUB',
                 'CARD', 'CASHBACK', 'LOYALTY')


def norm(s):
    if not s:
        return ''
    s = unicodedata.normalize('NFKD', str(s))
    return ''.join(ch for ch in s if not unicodedata.combining(ch)).upper()


def main():
    conn = sqlite3.connect(DB)
    c = conn.cursor()
    cols = {r[1] for r in c.execute('PRAGMA table_info(bin)')}
    if 'cobrand' not in cols:
        c.execute('ALTER TABLE bin ADD COLUMN cobrand TEXT')
    conn.commit()

    rows = c.execute('SELECT bin, brand, bank_name, card_level FROM bin').fetchall()
    counts = Counter()
    updates = []
    for b, brand, bank, level in rows:
        # 只在产品名/卡级别中识别；发卡行名称可能是同名但不同的机构
        text = norm(' '.join(str(x or '') for x in (brand, level)))
        if not text:
            continue
        found = None
        for label, pats in RULES:
            for p in pats:
                if p.startswith(r'\b'):
                    if re.search(p, text):
                        found = label
                        break
                elif p in text:
                    found = label
                    break
            if found:
                break
        if found:
            # 发卡行法定名称不等于联名产品；需要明确的联名/权益词
            brand_text = norm(brand)
            if (any(w in text for w in BANK_WORDS)
                    and not any(h in brand_text for h in LOYALTY_HINTS)):
                found = None
        if found:
            updates.append((found, b))
            counts[found] += 1
    c.executemany(
        "UPDATE bin SET cobrand=?, infer=COALESCE(NULLIF(infer,'')||',','')||'cobrand@keyword' WHERE bin=?",
        updates)
    conn.commit()
    total = len(updates)
    out = {'rules': len(RULES), 'rows_tagged': total,
           'distinct_cobrands': len(counts), 'top': counts.most_common(40)}
    json.dump(out, open('data/cobrand_report.json', 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    conn.close()


if __name__ == '__main__':
    main()