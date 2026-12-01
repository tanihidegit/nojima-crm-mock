# Opportunity -> WorkHistory 合成データ受入検証ツール (`tools/opp_to_work`)

`docs/customer_data/CUSTOMER_IMPLEMENTATION_ROADMAP.md`（段階1・最初の実装スライス）および
`docs/flows/opportunity_to_work_transition.md` / `opportunity_to_work_test_plan.md` / `opportunity_to_work_rollback.md`
を、**ローカル隔離環境・完全合成データのみ**で検証するオフライン実装・テストスイートです。

## 安全境界（非対象）

- 実環境・SharePoint・Microsoft Graph・Power Automate への接続や書き込みは一切行いません。
- 実顧客データ・資格情報・シークレットは扱いません（PII パターン検出ガード付き）。
- `provisioning/schema/lists.json` や `docs/contract/crm_contract.json` は変更しません（読み取り専用で参照）。

## 構成

| ファイル | 役割 |
|---|---|
| `store.py` | `provisioning/schema/lists.json` 準拠のインメモリ SharePoint 風ストア（ETag/If-Match 412、Lookup、一意制約、ごみ箱、障害注入、`current` / `lock_preview` 2モード） |
| `transition.py` | 商談→工事履歴遷移（§3〜§6）、フォールバック G1–G5、`lock_preview` 向け排他ロック/fencing L1–L5（§7.1〜§7.1.2）、2段階スイープ（§7.1.3）、ロールバック・ごみ箱復元 |
| `integrity.py` | 5 List 横断のキー整合性・孤児ゼロ・ミラー一致・失注Phase保持・ログPII検査、`tools/contract/contract.py` 契約検証、既存 CAML ビュー評価 |
| `sandbox_acceptance.py` | 合成データ受入検証 CLI（`--json` / `--md` 対応） |
| `tests/test_opp_to_work.py` | `opportunity_to_work_test_plan.md` A〜E・ロールバック・ビュー・契約整合・負の対照を網羅する単体テスト |

## 2つのスキーマモード

1. `schema_mode="current"`（既定）:
   - コミット済みの `provisioning/schema/lists.json` をそのまま使用（追加列・追加選択肢なし）。
   - 生成された全アイテムは `tools/contract/contract.py::validate_item(..., strict_choices=True)` で検証されます。
   - 競合制御は仕様 §7.1 のフォールバック G1–G5 で動作します。
2. `schema_mode="lock_preview"`（ローカル fixture プレビューのみ）:
   - ディスク上の `lists.json` を変更せず、メモリ上のコピーにのみ仕様 §7.1 / §8.1 の将来列（`WorkCreationLock`, `LockToken`, `ActivityLogs.ErrorCode`, `ActivityType='PropertyIssue'`, `WorkHistory.Source='Opportunity転記(廃棄)'`）を有効化します。
   - ETag 条件付きロック・`LockToken` fencing・412 リトライ分岐・採用/廃棄競合・2段階スイープ（C3〜C3j）をローカルで検証します。

## 実行方法

```bash
python -I tools/opp_to_work/tests/test_opp_to_work.py
python -I tools/opp_to_work/sandbox_acceptance.py
```
