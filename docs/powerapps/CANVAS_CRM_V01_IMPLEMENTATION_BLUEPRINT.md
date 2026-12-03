# Canvas CRM v0.1 実装ブループリント

> **状態: docs-only・LOW** — 本書は GitHub 上の設計照合結果です。Power Apps 実機作成・公開・権限変更の許可を与えるものではありません。PO承認後に適用してください。

## 制約

- M365 標準ライセンスのみ、追加コスト0円。
- SharePoint 標準コネクタのみを使用。Premium コネクタおよび Dataverse カスタムテーブルは使用しない。
- 対象データは SharePoint Lists。個人情報の表示範囲とアプリ共有権限は PO 承認・運用方針に従う。

## v0.1 の範囲

最小構成は `CustomersV1 → Properties → WorkHistory`。商談、アフター管理、フロー起動を v0.1 の対象に含めない。正本は `provisioning/schema/lists.json` と `docs/karte/KARTE_V2_DESIGN.md`、`docs/customer_data/CUSTOMER_RECORD_ARCHITECTURE.md`、`docs/impl/DATA_MODEL_DECISIONS.md`。

### 画面

1. **顧客検索・一覧**: 顧客台帳を検索して選択。顧客業務キーは `CustomerId`。
2. **顧客詳細**: 選択した顧客の詳細を表示。
3. **関連物件**: 選択顧客の `Properties` を表示。
4. **工事履歴タイムライン**: 選択顧客の `WorkHistory` を日付順で表示。必要なら選択物件でさらに絞る。
5. **全表示クリア**: 選択顧客・物件および検索入力をクリアし、一覧を初期状態に戻す。

### データ接続順

1. SharePoint サイト `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox` に接続。
2. `CustomersV1` を追加。
3. `Properties` を追加。
4. `WorkHistory` を追加。

サイト接続は実装時に PO 承認を得て行う。本書作成時の実環境アクセスはしていない。

## 委任を考慮した絞り込み

`CustomerCode` と `PropertyCode` は `Properties` / `WorkHistory` 上で索引済みのテキスト列。ID の完全一致に `=` を使い、SharePoint Lookup 列を直接フィルターしない。

```powerfx
// galProperties.Items — varCustomer.CustomerId が空なら空集合
Filter(Properties, CustomerCode = varCustomer.CustomerId)

// galWorkHistory.Items — 顧客IDで絞る
Filter(WorkHistory, CustomerCode = varCustomer.CustomerId)

// 選択物件も指定された場合（物件IDは Properties.PropertyId）
Filter(WorkHistory,
    CustomerCode = varCustomer.CustomerId &&
    PropertyCode = varProperty.PropertyId
)
```

上記は委任可能な列・演算子を使う設計案であり、アプリ実機で委任警告と 500/2000件超の挙動を確認するまでは委任保証ではない。初期表示では未選択状態を明示し、全件一覧を誤って読み込まない。

### Lookup とコード列の整合ルール

- `Properties.Customer` は `CustomersV1.CustomerId` を参照し、`Properties.CustomerCode` は同じ `CustomerId` 値を保持する。
- `WorkHistory.Customer` と `CustomerCode` も同様に一致させる。
- `WorkHistory.Property` と `PropertyCode` は同じ `Properties.PropertyId` を指す。過去行では両列が任意であるため空値を許容し、存在する片方だけからもう片方を推測・自動補完しない。
- 新規作成・更新機能を追加する場合、Lookup とテキストコードを同時に設定し、同値・参照先の一致を検証する。v0.1 は参照表示のみとし、書き込みは行わない。
- ID は業務キーであり SharePoint アイテム数値 ID と混同しない。

## 成約から工事履歴を作る責務

成約後の `WorkHistory` 作成と商談への `WorkId` 書き戻しは既存設計の Flow-Core に委譲する（`docs/flows/opportunity_to_work_power_automate_design.md`、`docs/flows/opportunity_to_work_transition.md`）。Canvas 側で工事履歴を二重作成しない。フロー実体が実環境に存在しないことは Item #75 の棚卸しで確認済みであり、本書は作成や起動を許可しない。

## Phase 2 の前提条件

`Opportunities`（商談）、`AfterService`（アフター管理）または Power Automate 連携に進む前に、次を満たす。

- [ ] PO 承認後、PR #207 等の承認済み scoped provisioning で実機スキーマを SSOT に追従させ、変更後の列・Lookup・索引・一意制約を再確認する。
- [ ] 環境方針（Default を使うか開発環境を用意するか）とソリューション方針を確定する。
- [ ] M365 標準ライセンス、SharePoint 標準コネクタ、共有対象ユーザーの権限を確認する。
- [ ] SharePoint リストが 500 件および 2000 件を超える条件を用意し、`CustomerCode` / `PropertyCode` の等値フィルター、画面の初期状態、検索・並び替えを検証する。委任警告がないことと、先頭範囲外の行も結果に含まれることを確認する。
- [ ] Canvas が商談→工事履歴のフロー責務を重複実装しないこと、フロー再実行で二重作成されないことを承認済み設計と照合する。
- [ ] 実装・公開・権限付与は別途 PO 承認と変更手順に従う。

## 参照

- `evidence/powerapps-sandbox-inventory-20261203.md`
- `provisioning/schema/lists.json`
- `docs/karte/KARTE_V2_DESIGN.md`
- `docs/customer_data/CUSTOMER_RECORD_ARCHITECTURE.md`
- `docs/impl/DATA_MODEL_DECISIONS.md`
- `docs/flows/opportunity_to_work_power_automate_design.md`
- `docs/flows/opportunity_to_work_transition.md`
