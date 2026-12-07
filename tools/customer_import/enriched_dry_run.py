"""PII-free aggregate preview for the enriched legacy workbook (stdlib only)."""
import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from tools.customer_import.excel_dry_run import WorkbookError, _read_rows

TRADES = ("解体", "地質調査", "仮設トイレ", "ゴミ", "基礎", "電気", "プレカット", "配管", "浄化槽", "大工", "仮設足場", "レッカー", "屋根", "板金", "サッシ", "トップライト", "シャッター", "窓枠", "住設機器", "FRP", "断熱", "換気", "建材", "既製品建具", "外壁", "コーキング", "塗装", "クロス", "左官・タイル", "造付建具", "照明器具", "畳", "クリーニング", "外構", "造園", "カーポート", "太陽光", "造成")
CATEGORIES = ("解体", "調査", "仮設", "廃棄", "基礎", "電気", "木工", "配管", "浄化槽", "足場", "運搬", "屋根", "板金", "開口部", "住設", "FRP", "断熱", "換気", "建材", "内装", "外構")
TRADE_CAT = {t: c for t,c in zip(TRADES, ("解体","調査","仮設","廃棄","基礎","電気","木工","配管","浄化槽","木工","仮設","運搬","屋根","板金","開口部","開口部","開口部","開口部","住設","FRP","断熱","換気","建材","建材","外壁","外壁","外壁","内装","内装","内装","電気","内装","内装","外構","外構","外構","電気","外構"))}
ALIASES = {"レッカ―":"レッカー", "ﾄｯﾌﾟﾗｲﾄ":"トップライト", "ｼｬｯﾀｰ":"シャッター", "左官・ﾀｲﾙ":"左官・タイル"}
EQUIPMENT = ("キッチン", "UB", "トイレ", "洗面台", "エコキュート", "エアコン", "その他")
SPLIT = re.compile(r"[・/／,、\r\n]+")
NUMERIC = {"TotalFloorAreaTsubo", "UaValue", "QValue", "AcConversionValue", "SrUnitCount"}
ALIASES_HEADERS = {"氏名":"customer", "顧客名":"customer", "郵便番号":"postal", "住所":"address", "電話番号":"phone", "電話":"phone", "携帯電話":"mobile", "携帯":"mobile", "携帯番号":"mobile", "備考":"notes", "完成年月日":"completion", "玄関向":"entrance", "玄関方向":"entrance", "玄関向":"entrance", "延床面積":"area", "延面積(坪)":"area", "延面積（坪）":"area", "UA値":"ua", "玄関向":"entrance", "Q値":"q", "q値":"q", "AC換算値":"ac", "SR台数":"sr", "工法":"method", "保険":"insurance", "特記事項":"property_notes", "メーカー":"manufacturer", "仕様":"spec"}

def _norm(s): return unicodedata.normalize("NFKC", s or "").strip()
def _number(s):
    v = _norm(s).replace(",", "").replace("㎡", "").replace("坪", "").replace("台", "")
    if not v: return None
    try:
        n = float(v)
        return n if n >= 0 else None
    except ValueError: return None
def _trade(s):
    n = ALIASES.get(_norm(s), _norm(s))
    return n if n in TRADES else None
def _headers(rows):
    bynum=dict(rows)
    if 3 not in bynum: raise WorkbookError("HEADER_ROWS_MISSING")
    out={i: (ALIASES_HEADERS.get(_norm(v), "") or _trade(v) or "") for i,v in bynum[3].items()}
    # Equipment headings are merged over manufacturer/spec pairs on row 2.
    equipment_alias={"キッチン":0,"UB":1,"トイレ":2,"洗面台":3,"エコキュート":4,"エアコン":5,"その他":6}
    for rownum in (2,3):
        for i,v in bynum.get(rownum,{}).items():
            label=_norm(v)
            category=next((k for k in equipment_alias if (unicodedata.normalize("NFKC",k) == label if rownum == 3 else unicodedata.normalize("NFKC",k) in label)),None)
            if category and i < 78:
                out[i]="equipment:"+category+":manufacturer"
                out[i+1]="equipment:"+category+":spec"
    return out
def transform(path):
    rows=_read_rows(path); hdr=_headers(rows); data=[v for rn,v in rows if rn>3 and any(_norm(x) for x in v.values())]
    cnt=Counter(); trades=Counter(); vendors=set(); makers=set(); equipment=Counter(); equipment_m=Counter(); equipment_s=Counter()
    contact={k:0 for k in ("postal_code","address","phone","mobile_phone","customer_notes")}
    mapping={"postal":"postal_code","address":"address","phone":"phone","mobile":"mobile_phone","notes":"customer_notes"}
    prop={k:0 for k in ("entrance","method","insurance","property_notes")}; nums={k:Counter() for k in NUMERIC}
    for row in data:
        vals={hdr.get(i,""): _norm(x) for i,x in row.items() if hdr.get(i)}
        for k, target in mapping.items(): contact[target]+=bool(vals.get(k))
        cnt["customers_convertible"]+=bool(vals.get("customer")); cnt["customers_quarantined"]+=not bool(vals.get("customer"))
        for k in prop: prop[k]+=bool(vals.get(k))
        for k in NUMERIC:
            source={"TotalFloorAreaTsubo":"area","UaValue":"ua","QValue":"q","AcConversionValue":"ac","SrUnitCount":"sr"}[k]
            raw=vals.get(source,""); nums[k]["parsed"]+=_number(raw) is not None; nums[k]["review"]+=bool(raw) and _number(raw) is None
        for i, cell in row.items():
            if i not in hdr or hdr[i] not in TRADES or not _norm(cell): continue
            pieces=[x.strip() for x in SPLIT.split(_norm(cell)) if x.strip()]
            cnt["vendor_cells_before_split"]+=1; cnt["vendor_cells_after_split"]+=len(pieces)
            for piece in pieces:
                cnt["assignment_estimate"]+=1; vendors.add(_norm(piece)); trades[hdr[i]]+=1
        row_equipment=set()
        for i,x in row.items():
            marker=hdr.get(i,"")
            if marker.startswith("equipment:"):
                _,category,kind=marker.split(":")
                if _norm(x): row_equipment.add(category)
                if _norm(x) and kind=="manufacturer": makers.add(_norm(x)); equipment_m[category]+=1
                if _norm(x) and kind=="spec": equipment_s[category]+=1
        for category in row_equipment: equipment[category]+=1
    return {"customers":{"total_rows":len(data),"convertible":cnt["customers_convertible"],"quarantined":cnt["customers_quarantined"],"contacts":contact},"properties":{"planned_records":len(data),"numeric":{k:dict(v) for k,v in nums.items()},"text_present":prop},"vendors":{"unique_candidates":len(vendors),"cells_before_split":cnt["vendor_cells_before_split"],"cells_after_split":cnt["vendor_cells_after_split"],"assignment_estimate":cnt["assignment_estimate"],"by_category":{k:sum(n for t,n in trades.items() if TRADE_CAT[t]==k) for k in CATEGORIES},"by_trade":{k:trades[k] for k in TRADES}},"equipment":{"by_category":{k:{"planned":equipment[k],"manufacturer_present":equipment_m[k],"spec_present":equipment_s[k],"both_present":min(equipment_m[k],equipment_s[k])} for k in EQUIPMENT},"unique_manufacturer_candidates":len(makers)}}
def render(report):
    out=json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)
    # JSON values are aggregate integers and allow-listed schema/category labels only.
    parsed=json.loads(out)
    def walk(x):
        if isinstance(x,dict):
            for k,v in x.items():
                if not isinstance(k,str) or (not k.isascii() and k not in TRADES+CATEGORIES+EQUIPMENT): raise WorkbookError("OUTPUT_GUARD")
                walk(v)
        elif isinstance(x,list):
            for v in x: walk(v)
        elif isinstance(x,int):
            if x<0: raise WorkbookError("OUTPUT_GUARD")
        elif isinstance(x,str):
            raise WorkbookError("OUTPUT_GUARD")
        else: raise WorkbookError("OUTPUT_GUARD")
    walk(parsed); return out
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument("--workbook",required=True,type=Path); a=ap.parse_args(argv)
    try: output=render(transform(a.workbook))
    except WorkbookError as e: sys.stdout.write(json.dumps({"status":"failed_closed","error_codes":[str(e)]})+"\n"); return 2
    sys.stdout.write(output+"\n"); return 0
if __name__=="__main__": raise SystemExit(main())
