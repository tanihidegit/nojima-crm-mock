import tempfile
import unittest
from pathlib import Path
from tools.customer_import.tests.test_excel_dry_run import make_xlsx
from tools.customer_import import enriched_dry_run as dry

class EnrichedDryRunTests(unittest.TestCase):
    def test_aggregate_and_pii_guard(self):
        headers=["氏名","郵便番号","住所","電話番号","携帯電話","備考","完成年月日","延床面積","UA値","Q値","AC換算値","SR台数","玄関向","工法","保険","特記事項"]+list(dry.TRADES)+sum(([category,"仕様"] for category in dry.EQUIPMENT),[])
        vals=["架空顧客X","000-0000","架空住所X","000-000-0000","090-0000-0000","秘密備考X","2025-01","35.2","0.46","1.8","5.2","2","南","木造","保険架空","注意架空"]+["架空業者X/架空業者Y"]*38+["架空メーカーX","架空仕様X"]*7
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"synth.xlsx"; make_xlsx(path,rows=[headers,vals])
            report=dry.transform(path); output=dry.render(report)
        self.assertEqual(report["customers"]["total_rows"],1)
        self.assertEqual(report["properties"]["numeric"]["UaValue"]["parsed"],1)
        self.assertEqual(report["vendors"]["assignment_estimate"],76)
        self.assertEqual(sum(report["equipment"]["by_category"][k]["planned"] for k in dry.EQUIPMENT),7)
        for secret in ("架空顧客X","架空住所X","秘密備考X","架空業者X","架空メーカーX","架空仕様X"):
            self.assertNotIn(secret,output)
    def test_safe_numeric_parser(self):
        self.assertEqual(dry._number("３５．２坪"),35.2)
        for bad in ("要確認値", "inf", "-inf", "nan", "NaN"):
            self.assertIsNone(dry._number(bad))

    def test_exact_schema_categories_and_all_trade_headers(self):
        expected=("解体", "地質調査", "仮設", "基礎", "電気", "配管", "大工", "屋根", "サッシ", "住設", "外壁", "塗装", "内装", "外構", "造園", "太陽光", "その他", "FRP", "断熱", "換気", "建材")
        self.assertEqual(dry.CATEGORIES,expected)
        labels=list(dry.TRADES)
        labels[11]="レッカ―"
        labels[15]="ﾄｯﾌﾟﾗｲﾄ"
        labels[16]="ｼｬｯﾀｰ"
        labels[28]="左官・ﾀｲﾙ"
        labels[1]="地質調査チシツチョウサ"
        labels[2]="仮設トイレカセツ"
        labels[30]="照明器具ショウメイキグ"
        labels[33]="外構ソトカマエ"
        labels[34]="造園ゾウエン"
        labels[36]="太陽光タイヨウコウ"
        labels[37]="造成ゾウセイ"
        rowset=[(3,{i:label for i,label in enumerate(labels)})]
        mapped=dry._headers(rowset)
        self.assertEqual([mapped[i] for i in range(38)],list(dry.TRADES))
        self.assertEqual({trade:dry.TRADE_CAT[trade] for trade in dry.TRADES}['塗装'],"塗装")

    def test_equipment_both_is_counted_per_same_row_and_other_spec_requires_header(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"equipment.xlsx"
            headers=["キッチン","仕様","その他","無見出し"]
            rows=[headers,["架空メーカーA","","架空メーカーB","架空値"],["","架空仕様A","","架空値"]]
            make_xlsx(path,rows=rows)
            report=dry.transform(path)
            out=dry._headers(dry._read_rows(path))
        self.assertEqual(report["equipment"]["by_category"]["キッチン"]["both_present"],0)
        self.assertEqual(report["equipment"]["by_category"]["キッチン"]["manufacturer_present"],1)
        self.assertEqual(report["equipment"]["by_category"]["キッチン"]["spec_present"],1)
        self.assertEqual(out[2],"equipment:その他:manufacturer")
        self.assertNotEqual(out.get(3),"equipment:その他:spec")

    def test_output_guard_rejects_bool(self):
        with self.assertRaises(dry.WorkbookError):
            dry.render({"safe":True})

    def test_trade_aliases(self):
        self.assertEqual(dry._trade("ﾄｯﾌﾟﾗｲﾄ"),"トップライト")
        self.assertEqual(len(dry.TRADES),38)

    def test_unconfirmed_policy_counts_abbreviated_candidates_without_pii(self):
        headers=["氏名"]+list(dry.TRADES)
        vals=["架空顧客"]+["略称業者"]+[""]*37
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"policy.xlsx"; make_xlsx(path,rows=[headers,vals])
            report=dry.transform(path,"unconfirmed"); output=dry.render(report)
            default=dry.transform(path)
        self.assertEqual(report["vendors"]["unconfirmed_candidates"],1)
        self.assertEqual(default["vendors"]["unconfirmed_candidates"],0)
        self.assertNotIn("略称業者",output)
        self.assertNotIn("架空顧客",output)

if __name__=="__main__": unittest.main()
