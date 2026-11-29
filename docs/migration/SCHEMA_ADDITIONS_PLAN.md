# Salesforce 廃止に向けたスキーマ追加計画（案・11/30 後）

> [!CAUTION]
> **案のみ（docs）。** `provisioning/schema/lists.json`・`tools/`・`schema/` は変更しない。列の実機適用、Salesforce 退避、実データ投入はいずれも PO／管理者の個別承認が必要（初回 live は #11）。本書の列名・型は**提案**で、テナント実機とは未突合。

> [!NOTE]
> **2026-11-25 進捗（第1弾）**: 商談・契約・設計担当・アフターのうち、**WorkHistory へ 8 列・CustomersV1 へ 1 列**を `lists.json` に追加のみで定義する PR を提出した（HIGH・要独立レビュー・**実機未適用**。列表は [LEGACY_TO_V1_MAPPING §9](../mapping/LEGACY_TO_V1_MAPPING.md)）。本書 §1.1〜1.4 のうち新 List（`Opportunities`／`Contracts`／`AfterService`）、原価・粗利率、`Properties` への担当者列は**未着手**で、本書は引き続き案。上の「`lists.json` は変更しない」は本PR前の状態を指す。

- **追跡**: [Issue #95](https://github.com/tanihidegit/nojima-crm-mock/issues/95)（[11/30後] Salesforce廃止の移行計画）の本文を詳細化するもの。
- **根拠**: PO決定 2026-11-23（Salesforce 廃止・SharePoint＋Lists＋Excel で代替）、[ROLE_DASHBOARDS_PROPOSAL.md](../dashboard/ROLE_DASHBOARDS_PROPOSAL.md) §2（新Listsで代替できない要素の一覧）、[POWER_BI_EVAL_NOTE.md](../dashboard/POWER_BI_EVAL_NOTE.md)。
- **現行スキーマ（`lists.json`、main `cb22bca`）**: CustomersV1（CustomerId・CustomerType・CustomerStatus・SalesRep・Area・RegisteredOn・LastContactOn・NameNormalized・DedupState・MergedIntoId・RunId）／Properties（PropertyId・Customer・CustomerCode・City・BuildingType・BuiltYear・RunId）／WorkHistory（WorkId・Customer・CustomerCode・Property・PropertyCode・ContractCode・WorkClass・WorkType・StartDate・CompletedOn・WorkStatus・Amount・AssignedTo・Source・SalesRecordedOn・RunId）。`SalesRecordedOn`・`RunId` は定義済み・**実機未適用**。
- **Salesforce の実画面・項目定義は本環境から参照できていない**。下記の列は ROLE_DASHBOARDS_PROPOSAL の推定に基づく。**着手前に PO が Salesforce の実項目（レポート／オブジェクト一覧）を提供して突合する**ことを前提とする。

## 1. 追加が必要なもの（列案）

型は SharePoint の標準列型での案。必須は最小にし、移行分は空欄を許容する（#4 の方針と同じ）。

### 1.1 商談（新 List `Opportunities` 案。新規リスト）

| 列（案） | 型 | 備考 |
|---|---|---|
| OpportunityId | 1行テキスト（一意、`O`+5桁案） | 工事ID（`W`+5桁）と同様。旧IDは別名列で保持 |
| Customer / CustomerCode | Lookup＋テキスト | 既存の Properties／WorkHistory と同じ作り |
| Property / PropertyCode | Lookup＋テキスト（空欄可） | |
| Phase | 選択肢 | 値は Salesforce の実フェーズ（提案・見積等）に合わせる。**要確認** |
| Amount | 通貨 | 見込金額 |
| ExpectedOn | 日付 | 見込日 |
| SalesRep | 1行テキスト（または担当者列） | 顧客V1.SalesRep と整合 |
| SourceSystem / SourceId | テキスト | 旧 Salesforce の ID（退避・突合用） |
| RunId | テキスト | 移行バッチ識別（#8 の方針と同じ） |

### 1.2 契約・原価（新 List `Contracts` 案、または WorkHistory 拡張。選択は PO）

| 列（案） | 型 | 備考 |
|---|---|---|
| ContractCode | 既存列を再利用 | WorkHistory.ContractCode と一致 |
| ContractAmount | 通貨 | 契約額（WorkHistory.Amount は売上計上額。意味を分けて保持） |
| CostAmount | 通貨 | 原価 |
| GrossMarginRate | 計算列 | `(契約額−原価)/契約額`。**0 除算と空欄の扱いを定義**。計算列が使えない場合は Excel/Power BI 側で計算 |

> 粗利は原価データの出どころ（Salesforce にあるか、別帳票か）が**未確認**。無ければこの列群は着手しない。

### 1.3 設計担当（既存 List への列追加案）

| 追加先 | 列（案） | 型 |
|---|---|---|
| Properties（または WorkHistory） | Planner（物件プランナー） | 担当者（または 1行テキスト） |
| 同上 | Designer（デザイナー） | 同上 |

WorkHistory.AssignedTo（実績担当者）との関係は**未確認**（同一人物か別役割か）。まず Properties 側に置く案を推奨（プランナー別・デザイナー別は物件起点の集計）。

### 1.4 アフター（新 List `AfterService` 案）

| 列（案） | 型 | 備考 |
|---|---|---|
| AfterId | 1行テキスト（一意） | |
| Customer / Property / WorkId | Lookup＋コード | 工事に紐付け |
| Status | 選択肢 | 対応状況（値は Salesforce 実値に合わせる） |
| ReceivedOn / CompletedOn | 日付 | 完了日 |
| Cost | 通貨 | 粗利率算出用（1.2 の原価と二重にならないよう定義） |

### 1.5 既存の保留列

`SalesRecordedOn`（WorkHistory）・`RunId`（3 List）: #89 で定義済み。**1.1〜1.4 と同じタイミングで実機適用を検討**（#11・列適用の承認と同時。PO決定済み）。

### 1.6 `Properties.BuildingType` 列の整理（2026-11-29 PO決定・11/30後）

物件は基本的に住宅のみのため建物種別分けは不要（11/30 MVP では物件種別ボードを削除）。列自体は互換性維持のため11/30前は残し、11/30後に廃止または用途再定義（住宅前提）を検討する。`lists.json` 変更を伴う HIGH 領域のため独立レビュー必須（#95）。

## 2. 依存関係と順序

```
[11/27 GO] → [11/30 限定利用の立ち上がり] → [#11 初回live承認]
   → (A) Salesforce 実項目の提供・突合（PO）
   → (B) スキーマ最終化（本書 §1 を確定版に）＝ lists.json 変更PR（HIGH）
   → (C) 独立レビュー（§3）
   → (D) 実機適用（段階A/B、PnP 対話サイン or 手動UI。#9 の経路）
   → (E) Salesforce 退避（合成/テストで dry-run → 実データは個別承認）→ 新Listsへマッピング
   → (F) ダッシュボードの破線ダミー指標を新列から自動計算へ切替
   → (G) Power BI PoC（別タスク化可、(D) 後ならいつでも）
```

- **ブロッカー**: #11 未承認のうちは (D) 以降に進めない。(A)〜(C) は docs／PR までなら承認前でも可（live・実データ無し）。
- 既存 3 List への列追加は、既存の件数・ビュー・ボードに影響しないこと（空欄許容・既定ビュー不変）を適用前後で確認する。
- 名寄せ: 顧客の突合は CustomersV1 の DedupState／NameNormalized を使う（新たな名寄せ基準を作らない）。旧 Lists（方式A・READ-ONLY）との関係は [LEGACY_TO_V1_MAPPING](../mapping/LEGACY_TO_V1_MAPPING.md) を正とする。
- 実データ（Salesforce 退避）は個人情報を含む。取扱同意・出所確認は mapping 第 10 章のチェックリストに準ずる（全項目 PASS が前提）。

## 3. 独立レビュー手配案

`lists.json` とマッピング／移行ツールは HIGH 領域。次の体制を提案する（PO が決める）。

| 対象 | レビュー | 形 |
|---|---|---|
| 列案（本書 §1）の業務妥当性 | 営業・工事・設計の現場担当 各 1 名 | Salesforce の実画面と本書の列を突合（PO 経由） |
| `lists.json` 変更PR | 作成者と**別エージェント／別人**（例: Codex ワーカー＋人間の目視）。レビュー記録を PR に残す | HIGH：記録のない merge はしない |
| 移行・マッピング変換 | 同上。dry-run の件数・欠損・重複レポートを添付 | 実データは使わず合成で |
| 実機適用手順 | PO／管理者が手順書を読んで承認（適用前記録・ロールバックつき） | 既存の適用手順書の型に合わせる |

過去の HIGH PR（#83・#87・#88・#89）の独立レビュー成立は未確認（EVIDENCE_MATRIX）。**同じ棚卸しの対象に本件も加える**。

## 4. Power BI PoC のスコープ（別タスク化可）

目的: 「Excel（手動更新）→ BI（自動更新・スライサー）」の価値と運用負荷を合成データで確認する。[POWER_BI_EVAL_NOTE.md](../dashboard/POWER_BI_EVAL_NOTE.md) の前提（すべて**当テナントで未確認**）を満たす場合のみ着手。

| 区分 | 内容 |
|---|---|
| 前提の確認 | M365 管理センターで Power BI ライセンス（作成者・閲覧者）を PO が確認／SharePoint リスト接続の可否／共有範囲 |
| In scope | 合成データのみ。新 Lists（顧客V1・物件・工事履歴＋追加列があれば商談・アフター）に接続し、役割別 3 ページ（営業・工事・設計）を 1 レポートに。年度別売上・担当別件数・築年数別・フェーズ別（列があれば）・粗利率（原価があれば）。スライサー（担当・年度） |
| Out of scope | 実データ、外部公開（Web公開）、自動メール配信、既存 Excel v2 の置換、旧デモへの接続 |
| 成功基準 | 数値が Excel 雛形・Lists と一致（照合表）／閲覧者がドラッグ等の編集をできない／更新が自動で反映／権限（リスト閲覧とレポート共有）の設計が文書化できる |
| 判断 | PoC 結果をもとに PO が「Excel 継続 / Power BI 本採用」を決定 |
| 工数感 | 作成者の学習（モデル設計・DAX）が主。11/30 後の Excel 運用と並走 |

## 5. PO が決める点（推奨つき）

| # | 論点 | 推奨 |
|---|---|---|
| 1 | Salesforce の実項目一覧（オブジェクト・レポート）を提供する／担当者を決める | 提供する。これが無いと列案を確定できない |
| 2 | 契約・原価を新 List にするか WorkHistory 拡張か | 契約は新 List（原価の有無を確認後）。原価データが無ければ粗利は保留 |
| 3 | プランナー／デザイナーの置き場 | Properties に列追加 |
| 4 | 商談フェーズの値 | Salesforce の実フェーズに合わせる（案を作らない） |
| 5 | 着手時期 | 11/30 限定利用の結果を見てから。#11 承認を同時に判断 |
| 6 | Power BI PoC を並行するか | ライセンス確認が取れたら (D) 後に並走。取れなければ見送り |
