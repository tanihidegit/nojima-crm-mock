"""Offline guardrails for the published 2026-12-29 Power Apps contract registration and editing screens."""
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
CONTRACT_DIR = ROOT / "docs" / "powerapps" / "contract_v1"
SCREEN1_YAML = CONTRACT_DIR / "Screen1.published-20261229.fx.yaml"
CONTRACT_YAML = CONTRACT_DIR / "scrContractRegister.published-20261229.fx.yaml"


def _extract_control_block(source: str, control_header: str) -> str:
    idx = source.index(control_header)
    indent = len(control_header) - len(control_header.lstrip(" "))
    lines = source[idx:].splitlines()
    block = [lines[0]]
    for line in lines[1:]:
        if line.strip() and (len(line) - len(line.lstrip(" "))) <= indent:
            break
        block.append(line)
    return "\n".join(block)


class ContractRegistrationChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.screen1 = SCREEN1_YAML.read_text(encoding="utf-8")
        cls.contract = CONTRACT_YAML.read_text(encoding="utf-8")

    def test_top_nav_has_contract_registration_button_without_overlap(self):
        top_buttons = (
            "    Button2_1 As button:",
            "    Button2_2 As button:",
            "    Button2 As button:",
            "    btnOpenContractNav As button:",
            "    btnOpenPropertyRegister As button:",
            "    btnOpenVendorRegister As button:",
            "    btnOpenMakerRegister As button:",
            "    btnClearAll As button:",
        )
        spans = []
        for header in top_buttons:
            block = _extract_control_block(self.screen1, header)
            x_match = re.search(r"\bX:\s*=(\d+)", block)
            w_match = re.search(r"\bWidth:\s*=(\d+)", block)
            self.assertIsNotNone(x_match, f"Missing X in {header}")
            self.assertIsNotNone(w_match, f"Missing Width in {header}")
            x = int(x_match.group(1))
            w = int(w_match.group(1))
            spans.append((header.strip(), x, x + w))

        for left, right in zip(spans, spans[1:]):
            self.assertLess(
                left[2],
                right[1],
                f"Header buttons overlap or touch: {left} vs {right}",
            )
        self.assertLessEqual(spans[-1][2], 1366)

        nav_block = _extract_control_block(self.screen1, "    btnOpenContractNav As button:")
        self.assertIn('Text: ="契約登録"', nav_block)
        self.assertIn('Set(varContractFormMode, "new")', nav_block)
        self.assertIn("Set(varContractInitCustomer, galCustomers.Selected)", nav_block)
        self.assertIn("Navigate(scrContractRegister, ScreenTransition.None)", nav_block)
        self.assertIn("!varShowPropModal && !varShowPetModal", nav_block)

    def test_contracts_tab_supports_view_and_edit_navigation(self):
        row_open = _extract_control_block(self.screen1, "        btnContractRowOpen As button:")
        self.assertIn('Text: ="閲覧・編集"', row_open)
        self.assertIn('Set(varContractFormMode, "edit")', row_open)
        self.assertIn("Set(varSelectedContract, ThisItem)", row_open)
        self.assertIn("EditForm(Form3)", row_open)
        self.assertIn("Navigate(scrContractRegister, ScreenTransition.None)", row_open)

        add_btn = _extract_control_block(self.screen1, "    btnOpenContractRegister As button:")
        self.assertIn('Set(varContractFormMode, "new")', add_btn)
        self.assertIn("Set(varContractInitCustomer, galCustomers.Selected)", add_btn)

    def test_contract_id_uses_four_digit_zero_padded_ct_format(self):
        button4 = _extract_control_block(self.contract, "    Button4 As button:")
        recover = _extract_control_block(self.contract, "    btnCtRecoverPending As button:")
        requery = _extract_control_block(self.contract, "    btnCtRequery As button:")

        self.assertIn('ContractId: "CT-" & Text(_fresh.ID, "0000")', button4)
        self.assertIn('_verified.ContractId = "CT-" & Text(_verified.ID, "0000")', button4)
        self.assertIn('ContractId: "CT-" & Text(_fresh.ID, "0000")', recover)
        self.assertIn('_ver.ContractId = "CT-" & Text(_ver.ID, "0000")', recover)
        self.assertIn('"CT-" & Text(_found.ID, "0000")', requery)
        self.assertIn("Set(varClientRequestId, Text(GUID()))", button4)

    def test_contract_status_choices_and_required_amount_validation(self):
        self.assertIn('Table({Value:"起案中"},{Value:"契約済"},{Value:"取消"})', self.contract)
        button4 = _extract_control_block(self.contract, "    Button4 As button:")
        self.assertIn("税込金額は 1〜999,999,999,999 の整数円で入力してください。", button4)
        self.assertIn("契約日に未来日は指定できません。", button4)

    def test_parent_lookup_comboboxes_preset_customer_and_preserve_search_items(self):
        for ctrl, init_var, expected_search in (
            ("            DataCardValue14 As combobox:", "varContractInitCustomer", "SearchItems: =Search("),
            ("            DataCardValue21 As combobox:", "varContractInitOpp", "SearchItems: =Search("),
            ("            DataCardValue28 As combobox:", "varContractInitProp", "SearchItems: =Search("),
        ):
            with self.subTest(control=ctrl.strip()):
                block = _extract_control_block(self.contract, ctrl)
                self.assertIn(f"!IsBlank({init_var}.ID)", block)
                self.assertIn(expected_search, block)
                self.assertNotIn("ComboBoxSample", block)

    def test_form_and_save_button_support_edit_mode(self):
        self.assertIn('DefaultMode: =If(varContractFormMode = "edit", FormMode.Edit, FormMode.New)', self.contract)
        self.assertIn(
            'Item: =If(varContractFormMode = "edit", Coalesce(varSavedContract, varSelectedContract), Blank())',
            self.contract,
        )
        self.assertIn("EditForm(Form3);", self.contract)
        self.assertIn("ResetForm(Form3)", self.contract)

        button4 = _extract_control_block(self.contract, "    Button4 As button:")
        self.assertIn('varContractFormMode = "edit" && !IsBlank(Coalesce(varSavedContract, varSelectedContract))', button4)
        self.assertIn("契約を更新（", button4)
        self.assertIn("他の更新を検知しました", button4)
        self.assertIn("）を更新しました。", button4)

        hdr = _extract_control_block(self.contract, "    lblCtHdrTitle As label:")
        self.assertIn('varContractFormMode = "edit"', hdr)
        self.assertIn("契約閲覧・編集", hdr)


if __name__ == "__main__":
    unittest.main()
