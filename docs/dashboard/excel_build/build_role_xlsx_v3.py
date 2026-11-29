"""役割別ダッシュボードExcel雛形 v3（v1と同じ4タブ＋『データ』をPower Query接続化）を生成する。

出力: dist/dashboard/CRM_役割別ダッシュボードv3_連動.xlsx（v1/v2 は無変更で保持）
方針: v1 の build_role_xlsx.main() を実行して4シートを得て、Workbook.save を横取りして保存後、
      xlsx(zip) に Power Query 定義(customXml/DataMashup + xl/connections.xml)を後付けする。
      既存の集計数式(COUNTIFS/SUMIFS等191件)は構造そのまま。変わるのは参照範囲の終端(35行目→1005行目)のみ。
      これはリスト増加に追従するため（空白行はCOUNTIFS/SUMIFS/COUNTA/AVERAGEの対象外）。
接続先: SharePoint.Tables() のサイトURLはプレースホルダー。PO が実環境URLへ書き換える（手順書参照）。
注意: DataMashup は MS-QDEFF 仕様に沿って生成した最小定義。実機Excelでの読み込みは未検証。
      読み込めない場合は『データ』シート AE 列に同梱した M コードを詳細エディターへ貼り付ける。
実データ・外部通信なし。
"""
import base64
import io
import struct
import sys
import uuid
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

import build_role_xlsx as v1

ROOT = v1.ROOT
OUT = ROOT / "dist" / "dashboard" / "CRM_役割別ダッシュボードv3_連動.xlsx"
V3_RN = 1005  # 参照範囲の終端（v1は35）。リスト約1,000件まで追従
SITE_PLACEHOLDER = "https://<TENANT>.sharepoint.com/sites/<SANDBOX_SITE>"
BANNER = ("【検証用・架空データ30件（サンプル）】CRM役割別ダッシュボード v3（SharePoint Lists連動／Power Query） ／ "
          "既存『野島建設CRM_売上ダッシュボード_v2.xlsx』とは別物（v2は無変更・参照もしない）／ "
          "時点: 2026-11-29 ／ 接続先URLはプレースホルダー（PO作業で書換え）")
DATA_NOTE = ("出どころ=SharePoint Lists(CustomersV1/Properties/WorkHistory)をPower Queryで取得（AE列にMコード）。"
             "現在の行はサンプル30件。Step4で A5:AB35 を消して3クエリを A5/I5/P5 へ読み込む。")

M_HEAD = ('let\n'
          f'    SiteUrl = "{SITE_PLACEHOLDER}",\n'
          '    Site = SharePoint.Tables(SiteUrl, [ApiVersion = 15]),\n'
          '    Items = Site{[Title = "%s"]}[Items],\n')
M_CUSTOMERS = (
    M_HEAD % "CustomersV1" +
    '    Picked = Table.SelectColumns(Items, {"CustomerId", "Title", "CustomerStatus", "SalesRep", "Area", "LastContactOn", "DedupState"}, MissingField.UseNull),\n'
    '    Typed = Table.TransformColumnTypes(Picked, {{"LastContactOn", type date}})\n'
    "in\n    Typed")
M_PROPERTIES = (
    M_HEAD % "Properties" +
    '    Picked = Table.SelectColumns(Items, {"PropertyId", "PropertyName", "CustomerCode", "City", "BuildingType", "BuiltYear"}, MissingField.UseNull),\n'
    '    Typed = Table.TransformColumnTypes(Picked, {{"BuiltYear", Int64.Type}})\n'
    "in\n    Typed")
M_WORKHISTORY = (
    M_HEAD % "WorkHistory" +
    '    Picked = Table.SelectColumns(Items, {"WorkId", "Title", "CustomerCode", "WorkType", "WorkStatus", "AssignedTo", "StartDate", "CompletedOn", "SalesAmountMillionYen"}, MissingField.UseNull),\n'
    '    Typed = Table.TransformColumnTypes(Picked, {{"StartDate", type date}, {"CompletedOn", type date}, {"SalesAmountMillionYen", type number}}),\n'
    '    Joined = Table.NestedJoin(Typed, {"CustomerCode"}, Properties, {"CustomerCode"}, "P", JoinKind.LeftOuter),\n'
    '    Expanded = Table.ExpandTableColumn(Joined, "P", {"BuildingType", "BuiltYear"}, {"BuildingType(算出)", "BuiltYear"}),\n'
    '    FY = Table.AddColumn(Expanded, "会計年度(算出)", each if [CompletedOn] = null then null else Date.Year([CompletedOn]) - (if Date.Month([CompletedOn]) < 4 then 1 else 0), Int64.Type),\n'
    '    Age = Table.AddColumn(FY, "築年数(算出)", each if [BuiltYear] = null then null else Date.Year(DateTime.LocalNow()) - [BuiltYear], Int64.Type),\n'
    '    Band = Table.AddColumn(Age, "築年数区分(算出)", each if [#"築年数(算出)"] = null then "築年不明" else {"〜9年", "10〜19年", "20〜29年", "30〜39年", "40年〜"}{List.Min({Number.RoundDown([#"築年数(算出)"] / 10), 4})}, type text),\n'
    '    Ordered = Table.SelectColumns(Band, {"WorkId", "Title", "CustomerCode", "WorkType", "WorkStatus", "AssignedTo", "StartDate", "CompletedOn", "SalesAmountMillionYen", "会計年度(算出)", "BuildingType(算出)", "築年数(算出)", "築年数区分(算出)"})\n'
    "in\n    Ordered")
QUERIES = {"CustomersV1": M_CUSTOMERS, "Properties": M_PROPERTIES, "WorkHistory": M_WORKHISTORY}


def section_m():
    parts = ["section Section1;", ""]
    for name, body in QUERIES.items():
        parts += [f"shared {name} = {body};", ""]
    return "\n".join(parts)


def _u32(n):
    return struct.pack("<I", n)


def data_mashup():
    """MS-QDEFF の DataMashup バイナリ（version0 / package / permissions / metadata / bindings）を組み立てる。"""
    pkg = io.BytesIO()
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="xml" ContentType="text/xml" /><Default Extension="m" ContentType="application/x-ms-m" /></Types>')
        z.writestr("Config/Package.xml",
                   '<?xml version="1.0" encoding="utf-8"?><Package xmlns="http://schemas.microsoft.com/DataMashup">'
                   "<Version>1.0.0.0</Version><MinVersion>1.0.0.0</MinVersion><Culture>ja-JP</Culture></Package>")
        z.writestr("Formulas/Section1.m", "﻿" + section_m())
    perm = ('<?xml version="1.0" encoding="utf-8"?><PermissionList xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            'xmlns:xsd="http://www.w3.org/2001/XMLSchema"><CanEvaluateFuturePackages>false</CanEvaluateFuturePackages>'
            '<FirewallEnabled>true</FirewallEnabled></PermissionList>').encode("utf-8")
    items = ('<Item><ItemLocation><ItemType>AllFormulas</ItemType><ItemPath /></ItemLocation><StableEntries /></Item>' +
             "".join(f'<Item><ItemLocation><ItemType>Formula</ItemType><ItemPath>Section1/{n}</ItemPath></ItemLocation>'
                     '<StableEntries><Entry Type="FillEnabled" Value="l0" /><Entry Type="FillToDataModelEnabled" Value="l0" />'
                     '<Entry Type="ResultType" Value="sTable" /></StableEntries></Item>' for n in QUERIES))
    meta_xml = ('<?xml version="1.0" encoding="utf-8"?><LocalPackageMetadataFile xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
                f'xmlns:xsd="http://www.w3.org/2001/XMLSchema"><Items>{items}</Items></LocalPackageMetadataFile>').encode("utf-8")
    meta = _u32(0) + _u32(len(meta_xml)) + meta_xml + _u32(0)
    body = pkg.getvalue()
    return _u32(0) + _u32(len(body)) + body + _u32(len(perm)) + perm + _u32(len(meta)) + meta + _u32(0)


def connections_xml():
    cons = "".join(
        f'<connection id="{i}" keepAlive="1" name="Query - {n}" description="SharePoint Lists({n})へ接続（Power Query）" '
        f'type="5" refreshedVersion="6" background="1" refreshOnLoad="1" saveData="1">'
        f'<dbPr connection="Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;Location={n};Extended Properties=&quot;&quot;" '
        f'command="SELECT * FROM [{n}]" /></connection>' for i, n in enumerate(QUERIES, 1))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<connections xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{cons}</connections>')


def inject(path):
    src = path.read_bytes()
    out = io.BytesIO()
    item_id = "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, "nojima-crm-mock/excel-v3")).upper() + "}"
    mashup = base64.b64encode(data_mashup()).decode("ascii")
    item = ('<?xml version="1.0" encoding="utf-16"?>'
            f'<DataMashup xmlns="http://schemas.microsoft.com/DataMashup">{mashup}</DataMashup>').encode("utf-16")
    props = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             f'<ds:datastoreItem ds:itemID="{item_id}" xmlns:ds="http://schemas.openxmlformats.org/officeDocument/2006/customXml">'
             '<ds:schemaRefs><ds:schemaRef ds:uri="http://schemas.microsoft.com/DataMashup" /></ds:schemaRefs></ds:datastoreItem>')
    item_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/customXmlProps" Target="itemProps1.xml" /></Relationships>')
    with zipfile.ZipFile(io.BytesIO(src)) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == "[Content_Types].xml":
                data = data.decode("utf-8").replace(
                    "</Types>",
                    '<Override PartName="/customXml/itemProps1.xml" ContentType="application/vnd.openxmlformats-officedocument.customXmlProperties+xml" />'
                    '<Override PartName="/xl/connections.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.connections+xml" /></Types>').encode("utf-8")
            elif info.filename == "xl/_rels/workbook.xml.rels":
                data = data.decode("utf-8").replace(
                    "</Relationships>",
                    '<Relationship Id="rIdPQ1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/customXml" Target="../customXml/item1.xml" />'
                    '<Relationship Id="rIdPQ2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/connections" Target="connections.xml" /></Relationships>').encode("utf-8")
            zo.writestr(info, data)
        zo.writestr("customXml/item1.xml", item)
        zo.writestr("customXml/itemProps1.xml", props)
        zo.writestr("customXml/_rels/item1.xml.rels", item_rels)
        zo.writestr("xl/connections.xml", connections_xml())
    path.write_bytes(out.getvalue())


def main():
    captured = []

    class Cap(Workbook):  # v1.main() の保存を横取り（グラフを保持したまま追記するため）
        def save(self, filename):
            captured.append(self)

    v1.Workbook, v1.BANNER, v1.OUT, v1.RN = Cap, BANNER, OUT, V3_RN
    v1.main()
    wb = captured[0]
    ws = wb["データ"]
    ws["A2"] = DATA_NOTE
    ws["AE4"] = "Power Query Mコード（詳細エディターへ貼り付け用・クエリ名=CustomersV1 / Properties / WorkHistory）"
    ws["AE4"].font = v1.BOLD
    row = 5
    for name, body in QUERIES.items():
        ws.cell(row, 31, f"// ===== クエリ名: {name} =====").font = Font(bold=True, color="1F4E79")
        row += 1
        for line in body.split("\n"):
            ws.cell(row, 31, line)
            row += 1
        row += 1
    ws.column_dimensions["AE"].width = 120
    wb.calculation.fullCalcOnLoad = True
    OUT.parent.mkdir(parents=True, exist_ok=True)
    Workbook.save(wb, OUT)
    inject(OUT)
    print("saved", OUT)


if __name__ == "__main__":
    sys.exit(main())
