# CRM P1 入力・検索改善の適用設計

> 状態: ローカルの設計・受入モデルのみ。SharePoint / Power Apps / Power Automate への実適用、公開、既存データ更新、権限変更は本書の範囲外。
>
> **HIGH 領域・独立レビュー必須**: `provisioning/schema/lists.json` を変更する。この PR はマージ前に、スキーマ差分・既存行互換性・採番競合処理を後続の独立レビュー対象にする。

## 変更内容

- `CustomersV1.CustomerStatus` の既定値を `見込み`、`RegisteredOn` の既定値を SharePoint 動的トークン `[today]` とする。既存行は更新しない。
- `Opportunities.OpportunityId` (`OPP-00001` 形式)、`WorkHistory.WorkId` (`W00001` 形式)、`AfterService.AfterServiceId` (`AS-0001` 形式) は、**テナント実装済みの自動採番ではない**。schema の `autoNumber.mode=tenant-adapter-retry-required` は、実アダプター/Flow が一意制約と競合再試行を実装するまで書込みを許可しない契約である。公開済み検証 v01 の読み取り取得物に合わせ、新規商談は `OPP-` + 最低5桁を使う。既存の4桁 `OPP-` 値は再採番しない。
- `tools/crm_intake/intake.py` は、新規入力で手入力IDを拒否し、Lookup の参照先業務キーから対応する `*Code` を設定する。片側だけの入力、参照不能、Lookup と Code の不一致は保存前に拒否する。
- 顧客カルテの REST 読取りは、`DedupState='通常'` のインデックス絞り込みを維持し、5,000件まで安全に検証した continuation URL を辿る。画面は100件ずつ段階表示するが、検索・「全N件」表示は取得済み全件を対象とする。5,000件を超える continuation はエラー表示して停止し、全件検索を装わない。

## 入力ゲートの契約

| 新規リスト | 必須整合ペア | IDの扱い |
|---|---|---|
| Opportunities | `CustomerId` Lookup / `CustomerCode` | テナントアダプター/Flowのみ。手入力禁止 |
| WorkHistory | `Customer` / `CustomerCode`、`Property` / `PropertyCode`、任意の `Opportunity` / `OpportunityCode` | テナントアダプター/Flowのみ。手入力禁止 |
| AfterService | `Customer` / `CustomerCode`、`Property` / `PropertyCode`、任意の `RelatedWork` / `RelatedWorkCode` | テナントアダプター/Flowのみ。手入力禁止 |

Lookup を選ぶと Code は参照先の業務キーで補完する。Code だけの入力または異なるCodeは、推測・自動修正せずエラーにする。

## 採番のテナント実装ゲート

`tools/crm_intake` はローカルの受入モデルであって、SharePoint の採番実装ではない。実アダプターまたは承認済み Flow は次をすべて満たすまで配備不可とする。

1. ID列に required / indexed / unique を設定し、作成リクエストから利用者入力のIDを除外する。
2. 同一ID形式の最大値を読み取り、候補を作成する。`UNIQUE_VIOLATION` または HTTP 409/一意制約エラー時は必ず最大値を再読取りする。
3. 初回+3回までだけ再試行し、4回連続競合時は `ID_ALLOCATION_RETRY_EXHAUSTED` として保存しない。Lookup/Code検証は毎試行で行う。
4. C2061 → B1056 → OPP-* → W* → AS-* の同時二重送信受入試験で、重複IDが0件・片側Codeが0件・競合失敗が可視化されることを確認する。ローカルの競合再試行テストはこの要件の証跡であり、テナント受入の代替ではない。

### WorkId の互換性・移行

既存規約は `^W[0-9]{4,}$` であり、サンプルには `W00001`、`W00584` 等の5桁IDがある。`width=5` は**最小ゼロ埋め幅**であり、`W99999` の次は切詰めず `W100000` とする。既存IDをリナンバリングしない。採番アダプターは active 行だけでなく、保留中の作成・削除/ロールバック記録または専用採番台帳を含む最大値を基準にして、削除済みIDを再利用しない。

## 顧客既定値、バックフィル、ロールバック（承認後のsandbox手順）

このPRでは以下を**実行しない**。実行者は独立レビュー、PO承認、sandboxのみの実行許可を取得し、全操作の前後で証跡を保存する。

1. 読み取り専用で `CustomerStatus` と `RegisteredOn` が空の item ID・既存値・`Created` をCSVへ退避し、件数とハッシュを承認記録に添付する。空でない値は対象外とする。
2. `CustomerStatus` の列既定値を `見込み`、`RegisteredOn` の列既定値を `[today]` に設定する。既定値は将来の新規行にのみ効き、既存行を変更しないことをサンプル作成で確認する。
3. 承認された退避CSVの行だけを更新する。`CustomerStatus` 空欄は `見込み`、`RegisteredOn` 空欄はその行の `Created` 日付（UTC/JST変換規約を監査記録に固定）を設定する。値の推測や上書き、全件一括更新は禁止する。
4. 読み戻して対象ID・更新値・件数が退避CSVと一致することを確認する。失敗または不一致なら停止する。
5. ロールバックは退避CSVに記録した「更新前は空欄」の対象IDだけに限定し、今回設定した2列を空欄へ戻す。列既定値も承認前の値へ戻し、更新前後CSVと実行ログを添付する。既存の非空値や他の列は変更しない。

## 5,000件上限とPower Apps委任

この顧客カルテは Power Apps データソースを使わない read-only REST 画面である。非委任の Power Apps 検索を代替として使うと結果が欠落し得るため、5,000件を超えた時はUIをエラーにして検索・件数表示を停止する。運用で5,000件超を扱うには、`CustomerId` 等のインデックス列によるサーバー側前方一致/完全一致検索を別設計・別受入試験で追加する。ページ上限超過、継続URL循環、他サイト継続URLも fail-closed とする。

## 適用前後の手順

1. 独立レビュワーが schema diff、既存 `OPP-` / `W` / `AS-` 値、既存のLookup–Code対を読み取り専用で確認する。
2. 上記バックフィル手順の退避CSV、対象件数、ロールバックCSVをPO承認する。
3. 承認済みsandboxでのみ既定値・バックフィルを適用し、列既定値と読み戻しを確認する。
4. Power Apps / Flow アダプターへ入力ゲートと採番時の一意制約リトライを実装し、C2061 → B1056 → 新規商談 → 新規工事 → 新規アフターの同時二重送信を含む受入試験を行う。
5. 顧客検索は5,000件以下で新規作成分を含む全件数、ID・氏名検索、`さらに100件表示`、0件表示を確認し、5,000件超で停止・絞り込み警告を表示することを確認する。SharePointの実機確認結果は別途記録する。

ローカル検証コマンド:

```powershell
python -I tools/provision/test_provision.py
python -I tools/crm_intake/tests/test_intake.py
python -I mock/customer_karte/test_sp_rest.py
python -I mock/customer_karte/test_karte.py
```
