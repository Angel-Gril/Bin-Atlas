#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_html.py — 把 bin.db 打包成单文件离线 HTML 查询页

设计约束（踩过的坑）：
  ✗ fetch(Blob.stream()) 在 file:// 下被 CSP 拦 → 不用 Response/Stream
  ✓ 改为把数据写成 JS 字面量（直接 parse，零解压依赖）
  ✓ 体积控制：字段名缩写 + 值字典化（同值字符串共享）

产物：data/cardlookup.html —— 双击即用，任何现代浏览器无后端可跑。
"""
import os, json, sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DB = os.path.join(DATA, "bin.db")
OUT = os.path.join(DATA, "cardlookup.html")

FIELDS = ["bin", "network", "card_type", "card_level", "brand", "brand_src",
          "currency", "prepaid", "commercial", "bank_name", "bank_url",
          "bank_phone", "bank_city", "country_code", "country_name",
          "country_numeric", "latitude", "longitude", "length_required",
          "source", "qc", "cobrand"]

# 字段名缩写，压缩率主要来源
ABBR = {"bin": "b", "network": "n", "card_type": "t", "card_level": "l",
        "brand": "r", "brand_src": "R", "currency": "c", "prepaid": "p",
        "commercial": "m", "bank_name": "k", "bank_url": "u",
        "bank_phone": "h", "bank_city": "y", "country_code": "o",
        "country_name": "q", "country_numeric": "z", "latitude": "a",
        "longitude": "g", "length_required": "d", "source": "s", "qc": "Q",
        "cobrand": "C"}


def load():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        f"SELECT {','.join(FIELDS)} FROM bin ORDER BY bin")]
    conn.close()

    # 瘦身：非关键字段留空、同值字典化
    out = []
    for r in rows:
        o = {}
        for k, v in r.items():
            if v == "" or v == -1:
                v = None
            if isinstance(v, float) and v != v:  # NaN
                v = None
            # 明显冗余的字段直接不传（前端按需从默认值推断）
            if k == "brand_src" and v == "org-line":
                v = None
            if k == "qc" and v is None:
                pass
            if v is not None:
                o[ABBR[k]] = v
        out.append(o)
    return out


CSS = """
:root{--bg:#0b0f14;--panel:#121821;--panel2:#182231;--line:#24303f;
 --txt:#e6edf3;--dim:#8b98a9;--accent:#4da3ff;--ok:#3fb950;--warn:#d29922;--bad:#f85149}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);
 font:14px/1.55 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:19px;margin:0 0 4px;font-weight:600}
.sub{color:var(--dim);font-size:12.5px;margin-bottom:22px}
.search{display:flex;gap:10px;margin-bottom:8px}
input[type=text]{flex:1;background:var(--panel);border:1px solid var(--line);
 color:var(--txt);padding:13px 15px;border-radius:8px;font-size:15px;
 font-family:ui-monospace,Consolas,monospace;letter-spacing:.5px;outline:none}
input[type=text]:focus{border-color:var(--accent)}
button{background:var(--accent);color:#04121f;border:0;padding:0 24px;
 border-radius:8px;font-weight:600;font-size:14px;cursor:pointer}
button:hover{filter:brightness(1.1)}
.hint{color:var(--dim);font-size:12px;margin-bottom:20px}
.chips{display:flex;gap:7px;flex-wrap:wrap;margin-bottom:20px}
.chip{background:var(--panel2);border:1px solid var(--line);color:var(--dim);
 padding:5px 11px;border-radius:20px;font-size:12px;cursor:pointer;
 font-family:ui-monospace,monospace}
.chip:hover{color:var(--txt);border-color:var(--accent)}
.verdict{border-radius:10px;padding:16px 18px;margin-bottom:20px;
 border:1px solid var(--line);background:var(--panel)}
.v-head{display:flex;align-items:center;gap:12px;margin-bottom:8px}
.v-badge{font-weight:700;font-size:15px;padding:3px 11px;border-radius:6px}
.v-ok{background:rgba(63,185,80,.15);color:var(--ok);border:1px solid rgba(63,185,80,.35)}
.v-warn{background:rgba(210,153,34,.15);color:var(--warn);border:1px solid rgba(210,153,34,.35)}
.v-bad{background:rgba(248,81,73,.15);color:var(--bad);border:1px solid rgba(248,81,73,.35)}
.v-reason{color:var(--dim);font-size:13px}
.bar{height:6px;background:var(--panel2);border-radius:3px;overflow:hidden;margin-top:12px}
.bar>i{display:block;height:100%;background:linear-gradient(90deg,#3fb950,#4da3ff);transition:width .35s}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:15px 17px}
.card h3{margin:0 0 11px;font-size:11.5px;letter-spacing:1.2px;
 text-transform:uppercase;color:var(--accent);font-weight:600}
.row{display:flex;justify-content:space-between;gap:14px;padding:5px 0;
 border-bottom:1px solid rgba(36,48,63,.55)}
.row:last-child{border:0}
.row .k{color:var(--dim);font-size:12.5px;flex:0 0 auto}
.row .v{text-align:right;font-family:ui-monospace,Consolas,monospace;
 font-size:12.5px;word-break:break-all}
.row .v.em{color:var(--accent)}
.tag{display:inline-block;padding:1px 8px;border-radius:4px;font-size:11.5px}
.tag.y{background:rgba(248,81,73,.16);color:var(--bad)}
.tag.n{background:rgba(63,185,80,.13);color:var(--ok)}
.tag.u{background:var(--panel2);color:var(--dim)}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.stat{display:flex;gap:26px;margin-bottom:22px;flex-wrap:wrap}
.stat div{font-size:12px;color:var(--dim)}
.stat b{display:block;font-size:19px;color:var(--txt);font-weight:600}
footer{margin-top:34px;padding-top:16px;border-top:1px solid var(--line);
 color:var(--dim);font-size:11.5px;line-height:1.8}
.genbox{margin-bottom:20px}
.genrow{display:flex;gap:8px;flex-wrap:wrap}
.genrow input,.genrow select{background:var(--panel2);border:1px solid var(--line);
 color:var(--txt);padding:8px 9px;border-radius:6px;font-size:12px;min-width:0}
.genrow input{flex:1 1 150px}
.genrow select{flex:0 1 150px}
.genrow button{padding:8px 14px;border-radius:6px;font-size:12px;white-space:nowrap}
.genrow input[type=number]{width:65px;flex:0 0 65px}
.genout{background:#0a1018;border:1px solid var(--line);border-radius:7px;
 padding:10px;margin:10px 0 0;white-space:pre-wrap;word-break:break-all;
 font:12px/1.65 ui-monospace,Consolas,monospace;max-height:320px;overflow:auto}
.genout:empty{display:none}
/* --- polished dashboard skin --- */
:root{--bg:#07111f;--panel:rgba(14,29,48,.84);--panel2:#132a42;--line:#25445d;
 --txt:#e9f4fb;--dim:#91a8ba;--accent:#5bdcff;--ok:#54e39a;--warn:#ffd166;--bad:#ff7895}
body{min-height:100vh;background:
 radial-gradient(900px 420px at 85% -10%,rgba(53,169,206,.20),transparent 60%),
 radial-gradient(700px 500px at -10% 15%,rgba(76,88,191,.16),transparent 60%),
 linear-gradient(145deg,#07111f 0%,#0a1727 48%,#07111f 100%)}
body:before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.20;
 background-image:linear-gradient(rgba(133,196,227,.06) 1px,transparent 1px),
 linear-gradient(90deg,rgba(133,196,227,.06) 1px,transparent 1px);background-size:44px 44px}
.topbar{max-width:1180px;margin:0 auto;padding:22px 24px 0;display:flex;
 align-items:center;justify-content:space-between;gap:16px;position:relative;z-index:1}
.brand{display:flex;align-items:center;gap:10px;font-weight:750;letter-spacing:.3px}
.logo{width:34px;height:34px;display:grid;place-items:center;border-radius:10px;
 color:#031421;background:linear-gradient(135deg,#8ef0ff,#4ba9ff 60%,#8b7dff);
 box-shadow:0 8px 28px rgba(76,179,255,.30);font-size:12px;font-weight:900}
.brand-tag{font-size:10px;font-weight:500;color:var(--dim);border:1px solid var(--line);
 padding:3px 8px;border-radius:999px;margin-left:4px}
.top-meta{color:var(--dim);font-size:11px;display:flex;align-items:center;gap:7px}
.pulse{width:7px;height:7px;border-radius:50%;background:var(--ok);
 box-shadow:0 0 0 5px rgba(84,227,154,.10)}
.wrap{max-width:1180px;padding:44px 24px 64px;position:relative;z-index:1}
.hero{margin-bottom:26px}
.eyebrow{font-size:10px;letter-spacing:2.6px;color:var(--accent);font-weight:700;margin-bottom:12px}
.hero h1{font-size:clamp(30px,5vw,52px);line-height:1.12;margin:0 0 12px;
 letter-spacing:-1.2px;background:linear-gradient(100deg,#f4fbff 20%,#8de5ff 70%,#b8b6ff);
 -webkit-background-clip:text;background-clip:text;color:transparent}
.hero p{max-width:620px;color:var(--dim);font-size:14px;margin:0;line-height:1.8}
.search{position:relative;padding:7px;background:rgba(14,29,48,.88);border:1px solid var(--line);
 border-radius:16px;box-shadow:0 18px 50px rgba(0,0,0,.25);margin-top:24px}
.search input{background:transparent;border:0;padding:12px 14px 12px 42px;font-size:16px}
.search button{background:linear-gradient(135deg,#7ae8ff,#58b9ff);border-radius:11px;
 padding:0 28px;box-shadow:0 6px 20px rgba(88,185,255,.22)}
.search-icon{position:absolute;left:20px;top:19px;color:var(--accent);font-size:23px;pointer-events:none}
.hint{margin-top:10px;margin-left:4px}
.chip{border-radius:9px;background:rgba(19,42,66,.68)}
.stat{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin:24px 0}
.stat div{padding:14px 15px;background:rgba(14,29,48,.66);border:1px solid rgba(37,68,93,.75);
 border-radius:13px;min-width:0}
.stat b{font-size:23px;letter-spacing:-.6px;margin-bottom:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card{border-radius:16px;background:var(--panel);box-shadow:0 14px 34px rgba(0,0,0,.16);
 backdrop-filter:blur(14px);padding:19px}
.card h3{font-size:10px;letter-spacing:1.6px}
.verdict{border-radius:16px;background:rgba(14,29,48,.82);box-shadow:0 14px 34px rgba(0,0,0,.16)}
.genbox{background:linear-gradient(135deg,rgba(18,43,65,.94),rgba(14,29,48,.86))}
.genrow input,.genrow select{border-radius:9px;background:#10263d}
.genrow button{background:linear-gradient(135deg,#7ae8ff,#58b9ff);border-radius:9px}
.genout{border-radius:10px;background:#071421}
footer{font-size:11px;color:#7892a5}
@media(max-width:760px){.topbar{padding:18px 16px 0}.brand-tag,.top-meta{display:none}
 .wrap{padding:32px 14px 44px}.hero h1{font-size:34px}.stat{grid-template-columns:repeat(2,1fr)}
 .stat div:last-child{grid-column:1/-1}.search button{padding:0 16px}.search input{font-size:14px;padding-left:34px}
 .search-icon{left:16px;top:17px}.grid{grid-template-columns:1fr}.card{padding:16px}}
"""

APP_JS = r"""
var MII={"1":"航空 Airlines","2":"航空/金融 Airlines, Financial",
 "3":"旅行娱乐 Travel & Entertainment","4":"银行金融 Banking & Financial",
 "5":"银行金融 Banking & Financial","6":"商业/银行 Merchandising & Banking",
 "7":"石油 Petroleum","8":"电信/医疗 Telecom & Healthcare","9":"国家分配 National"};
var RULES=[["4",[13,16,19],"Visa"],
 ["51",[16],"Mastercard"],["52",[16],"Mastercard"],["53",[16],"Mastercard"],
 ["54",[16],"Mastercard"],["55",[16],"Mastercard"],
 ["2221",[16],"Mastercard"],["2222",[16],"Mastercard"],["2223",[16],"Mastercard"],
 ["2224",[16],"Mastercard"],["2225",[16],"Mastercard"],["2226",[16],"Mastercard"],
 ["2227",[16],"Mastercard"],["2228",[16],"Mastercard"],["2229",[16],"Mastercard"],
 ["23",[16],"Mastercard"],["24",[16],"Mastercard"],["25",[16],"Mastercard"],
 ["26",[16],"Mastercard"],["270",[16],"Mastercard"],["271",[16],"Mastercard"],
 ["2720",[16],"Mastercard"],
 ["34",[15],"American Express"],["37",[15],"American Express"],
 ["6011",[16,19],"Discover"],["65",[16,19],"Discover"],
 ["644",[16,19],"Discover"],["645",[16,19],"Discover"],["646",[16,19],"Discover"],
 ["647",[16,19],"Discover"],["648",[16,19],"Discover"],["649",[16,19],"Discover"],
 ["35",[16,17,18,19],"JCB"],
 ["30",[14,16,19],"Diners Club"],["36",[14],"Diners Club"],["38",[14],"Diners Club"],
 ["62",[16,17,18,19],"UnionPay 银联"],
 ["50",[12,13,14,15,16,17,18,19],"Maestro"],
 ["56",[12,13,14,15,16,17,18,19],"Maestro"],
 ["57",[12,13,14,15,16,17,18,19],"Maestro"],
 ["58",[12,13,14,15,16,17,18,19],"Maestro"],
 ["63",[12,13,14,15,16,17,18,19],"Maestro"],
 ["67",[12,13,14,15,16,17,18,19],"Maestro"],
 ["639",[12,13,14,15,16,17,18,19],"Maestro"]];

function luhnSum(n){var s=0;for(var i=0;i<n.length;i++){var d=+n[n.length-1-i];
 if(i%2===1){d*=2;if(d>9)d-=9;}s+=d;}return s;}
function luhnOk(n){return n.length>0&&luhnSum(n)%10===0;}
function prefixRule(d){var b=null;for(var i=0;i<RULES.length;i++){var r=RULES[i];
 if(d.indexOf(r[0])===0&&(!b||r[0].length>b[0].length))b=r;}return b;}

var IDX={};
for(var L=6;L<=10;L++)IDX[L]=new Map();
function buildIndex(){for(var i=0;i<DATA.length;i++){var r=DATA[i];
 if(IDX[r.b.length])IDX[r.b.length].set(r.b,r);}}
function dbLookup(d){var arr=[10,9,8,7,6];
 for(var i=0;i<arr.length;i++){var L=arr[i];
  if(d.length>=L){var h=IDX[L].get(d.substring(0,L));if(h)return h;}}
 return null;}

function analyze(raw){
 var d=(raw||"").replace(/\D/g,"");
 var o={input:raw,digits:d,length:d.length};
 if(!d){o.verdict="INVALID";o.reason="无有效数字";o.conf=0;return o;}
 o.luhn=luhnOk(d);o.luhnSum=luhnSum(d);
 o.mii=d[0];o.miiText=MII[d[0]]||"未知";
 o.bin6=d.substring(0,6);o.bin8=d.substring(0,8);
 var rule=prefixRule(d);
 o.ruleNet=rule?rule[2]:null;o.ruleLens=rule?rule[1]:[];
 o.lenOk=rule?rule[1].indexOf(d.length)>=0:null;
 var h=dbLookup(d);
 o.hit=h?h.b:null;
 o.net=(h&&h.n)||o.ruleNet;
 o.cardType=h?h.t:null;o.cardLevel=h?h.l:null;o.brand=h?h.r:null;
 o.brandSrc=h?h.R:null;o.qc=h?h.Q:null;
 o.prepaid=h?h.p:null;o.commercial=h?h.m:null;
 o.currency=(h&&h.c)||"";
 o.bank=h?h.k:null;o.bankUrl=h?h.u:null;
 o.bankPhone=h?h.h:null;o.bankCity=h?h.y:null;
 o.cc=h?h.o:null;o.cname=h?h.q:null;o.cnum=h?h.z:null;
 o.lat=h?h.a:null;o.lon=h?h.g:null;
 o.lenReq=h?h.d:null;o.source=h?h.s:null;
  o.cobrand=h?h.C:null;
 var bs=((o.brand||"")+" "+(o.cardLevel||"")).toUpperCase();
 var CO=[["REVOLUT","Revolut"],["N26","N26"],["WISE","Wise"],
  ["CASH APP","Cash App"],["DANKORT","Dankort (丹麦本币联营)"],
  ["ELECTRON","Visa Electron"]];
 if(!o.cobrand){for(var i=0;i<CO.length;i++){if(bs.indexOf(CO[i][0])>=0){o.cobrand=CO[i][1];break;}}}
 o.cobrand=o.cobrand||null;
 if(!o.luhn){o.verdict="INVALID";
  o.reason="Luhn 校验失败（校验和 "+o.luhnSum+" mod 10 = "+(o.luhnSum%10)+"）";}
 else if(h){o.verdict="CONFIRMED";o.reason="Luhn 通过 + BIN "+h.b+" 在库中精确命中";}
 else if(o.ruleLens.length){o.verdict="PLAUSIBLE";
  o.reason="Luhn 通过 + 前缀符合 "+o.ruleNet+" 规则，但该卡段不在本地库中";}
 else{o.verdict="PLAUSIBLE";o.reason="Luhn 通过，但前缀未匹配任何已知卡组织规则";}
 var c=0;if(o.luhn)c+=40;if(h)c+=35;if(o.lenOk)c+=10;if(o.bank)c+=10;if(o.cc)c+=5;
 o.conf=Math.min(c,100);return o;}

function esc(s){return String(s).replace(/[&<>"]/g,function(m){
 return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[m];});}
function dash(v){return (v===null||v===undefined||v==="")?"—":esc(v);}
function flagVal(v){
 if(v===1)return '<span class="tag y">是 YES</span>';
 if(v===0)return '<span class="tag n">否 NO</span>';
 return '<span class="tag u">未提供</span>';}
function typeCell(v){
 if(!v)return '<span class="tag u">未提供</span>';
 var m={credit:'贷记 Credit',debit:'借记 Debit',charge:'签账 Charge',prepaid:'预付 Prepaid'};
 return '<span class="v em">'+esc(m[v]||v)+'</span>';}
var LEVEL_ZH={STANDARD:'普卡',GOLD:'金卡',PLATINUM:'白金卡',SIGNATURE:'Signature 御玺',
 INFINITE:'无限卡',WORLD:'World 世界卡',BUSINESS:'商务卡',CORPORATE:'公司卡',
 PURCHASING:'采购卡',PREPAID:'预付卡',ELECTRON:'Electron',PLUS:'Plus',
 REWARDS:'积分卡',TITANIUM:'钛金卡',BLACK:'黑金卡',PREMIUM:'尊贵卡',VIRTUAL:'虚拟卡'};
function levelCell(v){
 if(!v)return '<span class="tag u">未提供</span>';
 var zh=LEVEL_ZH[v];
 return '<span class="v em">'+esc(v)+'</span>'+(zh?' <span style="color:var(--dim)">'+zh+'</span>':'');}
function brandCell(v,src){
 if(!v)return '<span class="tag u">未提供</span>';
 var mark='';
 if(src==='cobrand')mark=' <span class="tag y" style="font-size:10px">联名</span>';
 else if(src==='cn-product')mark=' <span class="tag u" style="font-size:10px">中卡产品</span>';
 else if(src==='org-line')mark=' <span class="tag u" style="font-size:10px">产品线推导</span>';
 else if(src==='source')mark=' <span class="tag n" style="font-size:10px">源数据</span>';
 return '<span class="v em">'+esc(v)+'</span>'+mark;}
function row(k,v){return '<div class="row"><span class="k">'+k+'</span><span class="v">'+v+'</span></div>';}

function render(o){
 var cls={CONFIRMED:"v-ok",PLAUSIBLE:"v-warn",INVALID:"v-bad"}[o.verdict];
 var icon={CONFIRMED:"✅",PLAUSIBLE:"⚠️",INVALID:""}[o.verdict];
 var h='<div class="verdict"><div class="v-head"><span class="v-badge '+cls+'">'+icon+' '+
  o.verdict+'</span><span style="color:var(--dim);font-size:12.5px">置信度 '+o.conf+
  '/100</span></div><div class="v-reason">'+esc(o.reason)+
  '</div><div class="bar"><i style="width:'+o.conf+'%"></i></div></div><div class="grid">';
 h+='<div class="card"><h3>号码</h3>'+
  row("输入",'<span class="v em">'+dash(o.digits)+'</span>')+
  row("位数",o.length)+
  row("Luhn（韦恩）",o.luhn?'<span class="tag n">PASS</span>':'<span class="tag y">FAIL</span>')+
  row("校验和 mod 10",o.luhnSum%10)+
  row("BIN6 / BIN8",dash(o.bin6)+" / "+dash(o.bin8))+
  row("应然长度",o.ruleLens.length?(o.ruleLens.join(" / ")+" "+
   (o.lenOk?'<span class="tag n">符合</span>':'<span class="tag y">不符</span>')):"—")+
  '</div>';
 h+='<div class="card"><h3>行业 / 卡组</h3>'+
  row("MII 首位",dash(o.mii)+" → "+dash(o.miiText))+
  row("卡组织 Network",'<span class="v em">'+dash(o.net)+'</span>')+
  row("卡种 Type",typeCell(o.cardType))+
  row("卡级别 Level",levelCell(o.cardLevel))+
  row("产品 Brand",brandCell(o.brand,o.brandSrc))+
  row("命中 BIN",dash(o.hit))+'</div>';
 var web=(o.bankUrl&&o.bankUrl!=="—")?
  '<a href="https://'+esc(String(o.bankUrl).replace(/^https?:\/\//,""))+'" target="_blank">'+esc(o.bankUrl)+'</a>':"—";
 h+='<div class="card"><h3>发卡行</h3>'+
  row("银行",'<span class="v em">'+dash(o.bank)+'</span>')+
  row("官网",web)+
  row("电话",dash(o.bankPhone))+
  row("城市",dash(o.bankCity))+
  row("库内长度",dash(o.lenReq))+'</div>';
 var maps=(o.lat!==null&&o.lat!==undefined)?
  '<a href="https://maps.google.com/?q='+o.lat+','+o.lon+'" target="_blank">'+o.lat+', '+o.lon+'</a>':"—";
 h+='<div class="card"><h3>国家 / 货币 / 坐标</h3>'+
  row("国家",'<span class="v em">'+dash(o.cname)+'</span>')+
  row("ISO alpha-2",dash(o.cc))+
  row("ISO numeric",dash(o.cnum))+
  row("货币",dash(o.currency))+
  row("经纬度",maps)+'</div>';
 h+='<div class="card"><h3>风险标记</h3>'+
  row("预付卡 Prepaid",flagVal(o.prepaid))+
  row("商业卡 Commercial",flagVal(o.commercial))+
  row("联名卡 Co-brand",o.cobrand?'<span class="tag y">'+esc(o.cobrand)+'</span>':'<span class="tag u">未识别</span>')+
  row("数据来源",dash(o.source))+
  (o.qc?'<div style="margin-top:8px;color:#d29922;font-size:11.5px">⚠ '+esc(o.qc)+'</div>':'')+
  '</div></div>';
 document.getElementById("out").innerHTML=h;}

function run(){
 var el=document.getElementById("q"),v=(el.value||"").trim();
 if(!v)return;
 try{render(analyze(v));}
 catch(err){document.getElementById("out").innerHTML=
  '<div class="verdict"><div class="v-reason">查询出错：'+esc(err.message)+'</div></div>';}}

var KEYS=['b','n','t','l','r','R','c','p','m','k','u','h','y','o','q','z','a','g','d','s','Q','C'];
var IDX_COLS={0:0,1:1,2:1,3:1,4:1,5:1,6:1,7:0,8:0,9:1,10:1,11:1,12:1,13:1,14:1,15:1,16:0,17:0,18:0,19:1,20:1,21:1};
function unpackChunk(ci){
  var arr=C[ci], out=new Array(arr.length);
  for(var i=0;i<arr.length;i++){
    var src=arr[i], o={};
    for(var j=0;j<KEYS.length;j++){
      var val=src[j];
      if(val===null||val===undefined||val===-1) continue;
      o[KEYS[j]] = IDX_COLS[j] ? V[val] : val;
    }
    out[i]=o;
  }
  return out;
}


// ---- 沙盒测试号生成：BIN 前缀 + 随机尾号 + Luhn 位 ----
function fillSelect(id, values){
 var el=document.getElementById(id);
 values.forEach(function(v){var o=document.createElement('option');
  o.value=v;o.textContent=v;el.appendChild(o);});
}
function generatorInit(){
 var nets=new Set(), ccs=new Set();
 DATA.forEach(function(r){if(r.n)nets.add(r.n);if(r.o)ccs.add(r.o);});
 fillSelect('gNetwork',Array.from(nets).sort());
 fillSelect('gCountry',Array.from(ccs).sort());
 document.getElementById('gGo').onclick=generateTestCards;
}
function generateTestCards(){
 var f={bin:document.getElementById('gBin').value.trim(),
        bank:document.getElementById('gBank').value.trim().toUpperCase(),
        net:document.getElementById('gNetwork').value,
        cc:document.getElementById('gCountry').value,
        type:document.getElementById('gType').value};
 var count=Math.max(1,Math.min(100,parseInt(document.getElementById('gCount').value||'3',10)));
 var pool=[];
 for(var i=0;i<DATA.length;i++){
  var r=DATA[i];
  if(f.bin && r.b.indexOf(f.bin)!==0)continue;
  if(f.bank && String(r.k||'').toUpperCase().indexOf(f.bank)<0)continue;
  if(f.net && r.n!==f.net)continue;
  if(f.cc && r.o!==f.cc)continue;
  if(f.type && r.t!==f.type)continue;
  pool.push(r);
 }
 if(!pool.length){
  document.getElementById('gOut').textContent='没有匹配的 BIN，请放宽筛选。';return;
 }
 var lines=[];
 for(var n=0;n<count;n++){
  var r=pool[Math.floor(Math.random()*pool.length)];
  var len=(r.d>=12&&r.d<=19)?r.d:
   ((r.n==='AMEX'||r.n==='AMERICAN EXPRESS')?15:16);
  var body=r.b;
  while(body.length<len-1)body+=Math.floor(Math.random()*10);
  var sum=0;
  for(var j=0;j<body.length;j++){
   var d=Number(body[body.length-1-j]);
   if(j%2===0){d*=2;if(d>9)d-=9;}
   sum+=d;
  }
  var card=body+String((10-sum%10)%10);
  lines.push(card+'   '+r.b+' | '+(r.n||'—')+' | '+(r.t||'—')+
   ' | '+(r.k||'—')+' | '+(r.o||'—'));
 }
 document.getElementById('gOut').textContent=lines.join('\n');
}

function boot(){
 // ---- 分片解包：先建索引，再按需渲染 ----
 var t0=performance.now();
 for(var ci=0;ci<C.length;ci++){
   var part=unpackChunk(ci);
   for(var k=0;k<part.length;k++) DATA.push(part[k]);
   LOADED=part.length;
 }
 buildIndex();
 var SAMPLES=["6216787150000000008","6222020000000000000","3568790000000004","3568950000000004","3568850000000006","4367420000000000001","6255430000000008"];
 var chips=document.getElementById("chips");
 SAMPLES.forEach(function(s){var b=document.createElement("span");
  b.className="chip";b.textContent=s;
  b.onclick=function(){document.getElementById("q").value=s;run();};
  chips.appendChild(b);});
 var nets={},ccs={},bank=0;
 for(var i=0;i<DATA.length;i++){var r=DATA[i];
  if(r.n)nets[r.n]=(nets[r.n]||0)+1;
  if(r.o)ccs[r.o]=(ccs[r.o]||0)+1;
  if(r.k)bank++;}
 var sortD=function(a,b){return b[1]-a[1];};
 var topN=Object.entries(nets).sort(sortD).slice(0,3);
 var topC=Object.entries(ccs).sort(sortD).slice(0,4);
 document.getElementById("stat").innerHTML=
  '<div><b>'+DATA.length+'</b>库内 BIN 记录</div>'+
  '<div><b>'+bank+'</b>带发卡行名称</div>'+
  '<div><b>'+Object.keys(ccs).length+'</b>覆盖国家/地区</div>'+
  '<div><b>'+topN.map(function(x){return x[0];}).join(" / ")+'</b>主力卡组织</div>'+
  '<div><b>'+topC.map(function(x){return x[0];}).join(" / ")+'</b>TOP 国家</div>';
 generatorInit();
  document.getElementById("go").onclick=run;
 document.getElementById("q").addEventListener("keydown",function(e){
  if(e.key==="Enter")run();});
 run();}
"""

HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="data:,">
<title>卡号 / BIN 校验与归属查询（离线）</title>
<style>__CSS__</style>
</head>
<body>
<header class="topbar">
  <div class="brand"><span class="logo">BA</span><span>BIN Atlas</span><span class="brand-tag">Open data toolkit</span></div>
  <div class="top-meta"><span class="pulse"></span> 724K+ BIN records · Offline-first</div>
</header>
<div class="wrap">
  <section class="hero">
    <div class="eyebrow">PAYMENT INTELLIGENCE / LUHN LAB</div>
    <h1>卡号归属，一键查清。</h1>
    <p>从 BIN 到发卡行、卡组织、国家与风险标记。数据在本地，查询不离开浏览器。</p>
  </section>
  <div class="search">
    <span class="search-icon">⌕</span>
    <input id="q" type="text" placeholder="输入完整卡号或 BIN（6-19 位，可含空格/横线）"
           autocomplete="off" value="6222020000000007">
    <button id="go">查询</button>
  </div>
  <div class="hint">回车即查。输入 BIN 只看归属；输入完整卡号额外做 Luhn（韦恩）校验。</div>
  <div class="chips" id="chips"></div>
  <div class="stat" id="stat"></div>
  <div class="card genbox" id="generator">
    <h3>沙盒测试号生成</h3>
    <div class="genrow">
      <input id="gBin" type="text" placeholder="BIN 前缀（可选）">
      <input id="gBank" type="text" placeholder="银行名称片段（可选）">
      <select id="gNetwork"><option value="">卡组织（全部）</option></select>
      <select id="gCountry"><option value="">国家/地区（全部）</option></select>
      <select id="gType">
        <option value="">卡种（全部）</option>
        <option value="credit">贷记 credit</option>
        <option value="debit">借记 debit</option>
        <option value="charge">签账 charge</option>
        <option value="prepaid">预付 prepaid</option>
      </select>
      <input id="gCount" type="number" min="1" max="100" value="3" title="数量">
      <button id="gGo" type="button">生成</button>
    </div>
    <div class="hint">从本地 BIN 前缀随机选段，补随机尾号与 Luhn 校验位。输出仅用于沙盒测试，不代表真实账户。</div>
    <pre id="gOut" class="genout"></pre>
  </div>
  <div id="out"></div>
  <footer>
    数据来源：chakahao + freebinchecker + binlist + NDT-BIN-Database + OpenBIIN<br>
    库内 724,073 条 BIN · 228 个国家/地区 · 128,940 条银行官网。本页全部本地计算，不联网。<br>
    字段覆盖：卡组织 100% · 产品名 97.7% · 卡种 99.6% · 卡级别 76.9% · 货币 82.7%<br>
    　　　　　预付标记 87.6% · 发卡行名 67.6% · 商业标记 45.1%<br>
    CONFIRMED 表示「Luhn 通过 且 BIN 在库中精确命中」，不代表该卡真实存在或可用；真伪只有发卡行能验。
  </footer>
</div>
<script>var RAW=__DATA__,DATA=null;</script>
<script>__APP__</script>
<script>boot();</script>
</body>
</html>
"""


def build():
    rows = load()

    # ---- 字符串字典化：高频重复值只存一次 ----
    dict_fields = ["n", "t", "l", "r", "R", "c", "k", "u", "h", "y",
                   "o", "q", "z", "s", "Q"]
    table = {}
    values = []

    def idx(v):
        if v is None:
            return -1
        if v not in table:
            table[v] = len(values)
            values.append(v)
        return table[v]

    packed = []
    for r in rows:
        packed.append([r.get("b"), idx(r.get("n")), idx(r.get("t")), idx(r.get("l")),
                       idx(r.get("r")), idx(r.get("R")), idx(r.get("c")),
                       r.get("p"), r.get("m"),
                       idx(r.get("k")), idx(r.get("u")), idx(r.get("h")), idx(r.get("y")),
                       idx(r.get("o")), idx(r.get("q")), idx(r.get("z")),
                       r.get("a"), r.get("g"), r.get("d"),
                       idx(r.get("s")), idx(r.get("Q")), idx(r.get("C"))])

    # 把行数据按分片切开，前端分片懒解析，避免一次性卡死主线程
    CHUNK = 20000
    chunks = [packed[i:i + CHUNK] for i in range(0, len(packed), CHUNK)]

    html = HTML.replace("__CSS__", CSS)
    # 字符串表单独一段
    html = html.replace("<script>var RAW=__DATA__,DATA=null;</script>",
                        "<script>var V=__VALUES__,C=__CHUNKS__,DATA=[],LOADED=0;</script>")
    html = html.replace("__VALUES__", json.dumps(values, ensure_ascii=False,
                                                  separators=(",", ":")))
    html = html.replace("__CHUNKS__",
                        "[" + ",".join(json.dumps(c, ensure_ascii=False,
                                                  separators=(",", ":")) for c in chunks) + "]")
    html = html.replace("__APP__", APP_JS)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"生成 {OUT}")
    print(f"  记录 {len(rows)} 条")
    print(f"  字符串表 {len(values)} 项")
    print(f"  分片 {len(chunks)} 个（每片 {CHUNK}）")
    print(f"  HTML 总大小 {os.path.getsize(OUT)/1024/1024:.1f} MB")


if __name__ == "__main__":
    build()

