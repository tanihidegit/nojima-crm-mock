import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equipment_spec_check as checker  # noqa: E402


VALID_YAML = """Screens:
  scrPropertyDetail:
    Properties:
      OnVisible: |-
        =ClearCollect(
            colEquipVendorOptions,
            { DisplayLabel: "（仕入先未選択）", VendorRecId: 0, VendorId: "", VendorName: "", VendorRole: "" }
        );
        ClearCollect(colMakerOptions, { Value: "（未選択）" });
        ForAll(
            ["LIXIL", "TOTO", "パナソニック", "タカラスタンダード", "クリナップ", "トクラス"],
            Collect(colMakerOptions, { Value: ThisRecord.Value })
        );
        Collect(colMakerOptions, { Value: "その他（手入力）" })
    Children:
      - btnAddEquip:
          Control: Classic/Button@2.2.0
          Properties:
            OnSelect: =Set(varFormEquipVendorLabel, "（仕入先未選択）")
      - galPropEquipment:
          Control: Gallery@2.15.0
          Properties:
            Items: =設備メーカー仕様
          Children:
            - lblEquipMakerLine:
                Control: Label@2.5.1
                Properties:
                  Text: ="メーカー（製造元）: " & If(IsBlank(Trim(ThisItem.メーカー)), "未入力", Trim(ThisItem.メーカー))
            - lblEquipVendorLine:
                Control: Label@2.5.1
                Properties:
                  Text: ="仕入先: " & Coalesce(LookUp(colActiveVendors, VendorRecId = ThisItem.メーカーマスタ.Id).VendorName, "未入力")
            - btnEditEquip:
                Control: Classic/Button@2.2.0
                Properties:
                  OnSelect: =Set(varFormEquipVendorLabel, Coalesce(LookUp(colActiveVendors, VendorRecId = ThisItem.メーカーマスタ.Id).DisplayLabel, "（仕入先未選択）"))
      - lblEquipMaker:
          Control: Label@2.5.1
          Properties:
            Text: ="メーカー（製造元：タカラ・TOTO・LIXIL等・任意）"
      - lblEquipVendor:
          Control: Label@2.5.1
          Properties:
            Text: ="仕入先（販売/仕入業者：アリタ・ヤマイチ等・任意）"
      - lblEquipPreview:
          Control: Label@2.5.1
          Properties:
            Text: |-
              ="メーカー（製造元）: " & ddEquipMaker.Selected.Value & " ｜ 仕入先: " & If(ddEquipVendor.Selected.VendorRecId = 0, "未選択", ddEquipVendor.Selected.VendorName)
      - btnEquipSave:
          Control: Classic/Button@2.2.0
          Properties:
            OnSelect: |-
              =With(
                  { _makerVal: Trim(txtEquipMakerOther.Text) },
                  If(
                      !IsBlank(LookUp(colActiveVendors, VendorRole <> "設備メーカー" && VendorName = _makerVal)),
                      Set(varModalError, "メーカー（製造元）欄に仕入先業者名は入力できません。"),
                      Patch(
                          設備メーカー仕様,
                          Defaults(設備メーカー仕様),
                          {
                              メーカー: _makerVal,
                              メーカーマスタ: If(ddEquipVendor.Selected.VendorRecId = 0, Blank(), { Id: ddEquipVendor.Selected.VendorRecId, Value: ddEquipVendor.Selected.VendorId }),
                              '業者ID(文字列)': If(ddEquipVendor.Selected.VendorRecId = 0, "", ddEquipVendor.Selected.VendorId)
                          }
                      )
                  )
              )
"""


class EquipmentSpecCheckTest(unittest.TestCase):
    def test_valid_yaml_passes(self):
        self.assertEqual([], checker.check_scr_property_detail(VALID_YAML))

    def test_rejects_mixed_labels_and_record_pollution(self):
        broken = VALID_YAML.replace(
            'ClearCollect(colMakerOptions, { Value: "（未選択）" });',
            'ClearCollect(colMakerOptions, { Value: "（未選択）" });\n        ForAll(Filter(設備メーカー仕様, true), Collect(colMakerOptions, { Value: Trim(ThisRecord.メーカー) }));',
        ).replace(
            '="仕入先: "',
            '="仕入先/マスタ: "',
        ).replace(
            '仕入先（販売/仕入業者：アリタ・ヤマイチ等・任意）',
            '仕入先・メーカーマスタ（既存有効Vendor・任意）',
        )
        codes = {v["code"] for v in checker.check_scr_property_detail(broken)}
        self.assertIn("MAKER_OPTIONS_POLLUTED_FROM_RECORDS", codes)
        self.assertIn("FORBIDDEN_LABEL_SHIIRE_MASTER_SLASH", codes)
        self.assertIn("FORBIDDEN_LABEL_SHIIRE_MAKER_MASTER", codes)
        self.assertIn("CARD_SUPPLIER_LINE_LABEL", codes)
        self.assertIn("SUPPLIER_LABEL_CONTAINS_MAKER_MASTER", codes)

    def test_rejects_preview_without_supplier_and_save_without_guard(self):
        broken = VALID_YAML.replace(
            '& " ｜ 仕入先: " & If(ddEquipVendor.Selected.VendorRecId = 0, "未選択", ddEquipVendor.Selected.VendorName)',
            "",
        ).replace(
            '!IsBlank(LookUp(colActiveVendors, VendorRole <> "設備メーカー" && VendorName = _makerVal)),\n                      Set(varModalError, "メーカー（製造元）欄に仕入先業者名は入力できません。"),',
            "",
        )
        codes = {v["code"] for v in checker.check_scr_property_detail(broken)}
        self.assertIn("PREVIEW_MISSING_SUPPLIER", codes)
        self.assertIn("SAVE_MISSING_SUPPLIER_IN_MAKER_GUARD", codes)


if __name__ == "__main__":
    unittest.main()
