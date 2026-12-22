# CRM P1 入力・検索改善の適用設計

> 状態: 実装済み（ローカル検証のみ）。SharePoint / Power Apps / Power Automate への実適用、公開、既存データ更新、権限変更は本書の範囲外。
>
> **HIGH 領域・独立レビュー必須**: `provisioning/schema/lists.json` を変更する。この PR はマージ前に、スキーマ差分・既存行互換性・採番競合処理を後続の独立レビュー対象にする。

## 変更内容

- `CustomersV1.CustomerStatus` の既定値を `見込み`、`RegisteredOn` の既定値を SharePoint 動的トークン `[today]` とする。既存行は更新しない。
- `Opportunities.OpportunityId` (`OPP-0001` 形式)、`WorkHistory.WorkId` (`W00001` 形式)、`AfterService.AfterServiceId` (`AS-0001` 形式) を入力ゲートが採番する管理IDにする。SSOTの既存形式を維持するため、`OP-` ではなく `OPP-` を使う。
- `tools/crm_intake/intake.py` は、新規入力で手入力IDを拒否し、Lookup の参照先業務キーから対応する `*Code` を設定する。片側だけの入力、参照不能、Lookup と Code の不一致は保存前に拒否する。
- 顧客カルテの REST 読取りは、`DedupState='通常'` のインデックス絞り込みを維持したまま、安全に検証した continuation URL を最後まで辿る。画面は100件ずつ段階表示するが、検索・「全N件」表示は取得済み全件を対象とする。

## 入力ゲートの契約

| 新規リスト | 必須整合ペア | IDの扱い |
|---|---|---|
| Opportunities | `CustomerId` Lookup / `CustomerCode` | 自動採番のみ |
| WorkHistory | `Customer` / `CustomerCode`、`Property` / `PropertyCode`、任意の `Opportunity` / `OpportunityCode` | 自動採番のみ |
| AfterService | `Customer` / `CustomerCode`、`Property` / `PropertyCode`、任意の `RelatedWork` / `RelatedWorkCode` | 自動採番のみ |

Lookup を選ぶと Code は参照先の業務キーで補完する。Code だけの入力または異なるCodeは、推測・自動修正せずエラーにする。採番は既存最大値の次番を使い、実運用アダプターでは一意制約エラー時に最大値を再取得して再試行することを必須とする。

## 適用前後の手順

1. 独立レビュワーが schema diff、既存 `OPP-` / `W` / `AS-` 値、既存のLookup–Code対を読み取り専用で確認する。
2. 承認済みの sandbox 向け手順だけで `[today]` と Choice 既定値、ID列の required / unique / indexed を適用する。既存レコードを一括更新しない。
3. Power Apps / Flow アダプターへ入力ゲートと採番時の一意制約リトライを実装し、C2061 → B1056 → 新規商談 → 新規工事 → 新規アフターの合成データで検証する。
4. 顧客検索は新規作成分を含む全件数、ID・氏名検索、`さらに100件表示`、0件表示を確認する。SharePointの実機確認結果は別途記録する。

ローカル検証コマンド:

```powershell
python -I tools/provision/test_provision.py
python -I tools/crm_intake/tests/test_intake.py
python -I mock/customer_karte/test_sp_rest.py
python -I mock/customer_karte/test_karte.py
```
