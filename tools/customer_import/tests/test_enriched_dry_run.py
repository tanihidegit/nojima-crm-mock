import tempfile
import unittest
from pathlib import Path
from tools.customer_import.tests.test_excel_dry_run import make_xlsx
from tools.customer_import import enriched_dry_run as dry

class EnrichedDryRunTests(unittest.TestCase):
    def test_aggregate_and_pii_guard(self):
        headers=["氏名","郵便番号","住所","電話番号","携帯電話","備考","完成年月日","延床面積","UA値","Q値","AC換算値","SR台数","玄関向","工法","保険","特記事項"]+list(dry.TRADES)+["キッチン","メーカー","仕様","UB","メーカー","仕様","トイレ","メーカー","仕様","洗面台","メーカー","仕様","エコキュート","メーカー","仕様","エアコン","メーカー","仕様","その他","メーカー","仕様"]
        vals=["架空顧客X","000-0000","架空住所X","000-000-0000","090-0000-0000","秘密備考X","2025-01","35.2","0.46","1.8","5.2","2","南","木造","保険架空","注意架空"]+["架空業者X/架空業者Y"]*38+["架空メーカーX","架空仕様X"]*7
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"synth.xlsx"; make_xlsx(path,rows=[headers,vals])
            report=dry.transform(path); output=dry.render(report)
        self.assertEqual(report["customers"]["total_rows"],1)
        self.assertEqual(report["properties"]["numeric"]["UaValue"]["parsed"],1)
        self.assertEqual(report["vendors"]["assignment_estimate"],72)
        self.assertEqual(sum(report["equipment"]["by_category"][k]["planned"] for k in dry.EQUIPMENT),7)
        for secret in ("架空顧客X","架空住所X","秘密備考X","架空業者X","架空メーカーX","架空仕様X"):
            self.assertNotIn(secret,output)
    def test_safe_numeric_parser(self):
        self.assertEqual(dry._number("３５．２坪"),35.2)
        self.assertIsNone(dry._number("要確認値"))
    def test_trade_aliases(self):
        self.assertEqual(dry._trade("ﾄｯﾌﾟﾗｲﾄ"),"トップライト")
        self.assertEqual(len(dry.TRADES),38)

if __name__=="__main__": unittest.main()
