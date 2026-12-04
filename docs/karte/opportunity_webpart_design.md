# 顧客カルテ 商談一覧Webパーツ 設計

- **状態**: 設計案（docs のみ）。SharePoint 実機反映は別作業（Antigravity 復帰後）。**schema.json / lists.json は変更しない**（既存 `Opportunities.CustomerId` Lookup を利用）。
- **関連**: [Issue #60](https://github.com/tanihidegit/nojima-crm-mock/issues/60)（カルテ連動）、#109（11/30 MVP 残課題#3: カルテへの商談連携）。[KARTE_MVP_WORKAROUND.md](KARTE_MVP_WORKAROUND.md)・[KARTE_V2_DESIGN.md](KARTE_V2_DESIGN.md) と整合。手順は [runbook](opportunity_webpart_runbook.md)、検証は [test_plan](opportunity_webpart_test_plan.md)。
- **注意**: SharePoint の画面表記・挙動は実機未確認のものを「想定・要実機確認」と書く。

## 1. 目的

顧客カルテ画面に、**当該顧客の商談レコード一覧**を標準リストWebパーツで表示する。工事履歴と並べ、商談→工事の流れを1画面で追えるようにする。

## 2. 前提（`provisioning/schema/lists.json` の実測）

| リスト | 列（内部名） | 備考 |
|---|---|---|
| `Opportunities` | `OpportunityId`(Text, unique)、`CustomerId`(**Lookup→CustomersV1.CustomerId**、必須)、`CustomerCode`(Text, indexed, 必須)、`Phase`、`Outcome`、`LostReason`、`WorkCategory`、`SalesOwner`(Text)、`ExpectedCloseOn`、`EstimatedAmount`(Number)、`NextActionNote`(Note)、`WorkId`(Lookup→WorkHistory) | 追加列は不要 |
| `CustomersV1` | `CustomerId`（C番号, Text, unique） | カルテの顧客キー |

- `Phase`（SF準拠7段階）: `1.資料請求/問い合わせ` / `2.初回接客` / `3.資金計画` / `4.土地提案/決定` / `5.プラン申込/概算見積り` / `6.プラン修正/本見積り` / `7.契約`。
- `Outcome`: `進行中` / `成約` / `失注` / `契約解除`。`LostReason` は失注時のみ（本Webパーツの表示項目には含めない）。
- 既存ビュー `進行中の商談` / `フェーズ別商談` / `顧客別商談` / `終了商談一覧` は**変更しない**。本Webパーツ用は新規ビュー `カルテ用商談`（runbook §1）。

## 3. 配置

- 顧客カルテの既存**工事履歴Webパーツと同じセクション（ゾーン）**に置く。
- **推奨順序（上→下）**: ①顧客情報（顧客V1）→ ②物件 → ③**商談**（本Webパーツ）→ ④工事履歴。
  - 理由: 業務の流れ（商談→契約→工事）に一致。成約商談は `WorkId` で工事へつながる。
  - 代替: 工事履歴の直下。工事・設計が日常的に見る画面なら工事履歴を上に維持してよい。**どちらにするかは PO 判断**（本書の推奨は③）。
- 既存の顧客情報・物件・工事履歴の構成は変更しない（セクション追加のみ）。

## 4. 表示項目・ソート

| 列 | 内部名 | 補足 |
|---|---|---|
| 商談ID | `OpportunityId` | 既存の列書式でリンク（§6.3） |
| フェーズ | `Phase` | 色付きバッジ（§6.1） |
| 終了区分 | `Outcome` | 状態アイコン付き（§6.2） |
| 商談所有者 | `SalesOwner` | |
| 完了予定日 | `ExpectedCloseOn` | |
| 見込金額 | `EstimatedAmount` | 桁区切り |
| 工事区分 | `WorkCategory` | |
| 次アクション・メモ | `NextActionNote` | 長文は省略表示 |

**既定ソート**: `Outcome='進行中'` を上位、同順位内は `ExpectedCloseOn` 降順。

標準ビューは列ごとの並べ替えで、「進行中を先頭」という条件付き順序は単一の並べ替えでは指定できない。次の順で実現を試みる（要実機確認）:

1. `Outcome` でグループ化し、グループ内を `ExpectedCloseOn` 降順。Choice 列のグループ順が選択肢定義順（進行中, 成約, 失注, 契約解除）になるか、文字列順になるかを**実機で確認**する。
2. グループ順が合わなければ `ExpectedCloseOn` 降順のみとし、進行中の識別は Outcome 書式（§6.2）の視認で代替する。

行数の目安は1顧客あたり数件〜十数件。ビューの項目数上限は 30 を推奨。

## 5. フィルタ（現在のカルテ対象顧客）

### 5.1 CAML

顧客で絞るビュー用 CAML（`[CurrentCustomerID]` は**プレースホルダー**で、SharePoint のビュー設定には書けない。実値は現在の顧客V1 の**リスト項目ID**に置き換わる想定）:

```xml
<Where>
  <Eq>
    <FieldRef Name='CustomerId' LookupId='TRUE'/>
    <Value Type='Lookup'>[CurrentCustomerID]</Value>
  </Eq>
</Where>
<OrderBy>
  <FieldRef Name='Outcome'/>
  <FieldRef Name='ExpectedCloseOn' Ascending='FALSE'/>
</OrderBy>
```

注意点:

- `LookupId='TRUE'` の値は顧客V1 の**項目ID（整数）**で、C番号（`C1003`）ではない。
- C番号で絞る場合は `CustomerCode`（Text・indexed）を使う: `<Eq><FieldRef Name='CustomerCode'/><Value Type='Text'>C1003</Value></Eq>`。
- 標準ビューは「現在の顧客」を保持できないため、動的に値を渡す手段が §5.2 で必要。

### 5.2 動的連動方式の3案（Issue #60 と整合）

先に**混同しやすい2つの仕組みを区別**する。

| 仕組み | 何をするか | 値の出どころ | 列の型の注意 |
|---|---|---|---|
| 動的フィルター（Webパーツ接続） | 顧客V1 Webパーツで選んだ行の値を、商談Webパーツに自動で渡す | 選択行の列値（`CustomerId`=C番号, Text） | 商談側 `CustomerId` は **Lookup**（内部は項目ID整数）で、C番号(Text)とは型が合わない場合がある。Text の `CustomerCode` を接続先にする方が確実（いずれも要実機確認） |
| URLフィルター（固定値） | URL に列名と値を付けて表示時に絞る（`?FilterField1=CustomerCode&FilterValue1=C1003` 想定・要実機確認） | URL に埋めた固定値（カルテごとに人が指定） | `CustomerCode`（Text）なら直接指定できる。Lookup を値で絞る場合は表示値/ID の扱いが異なる |

前者は「自動連動」、後者は「固定値の絞り込み」で、**後者は動的連動ではない**。以下の段A/Bはこの区別に沿う。

| 段 | 名称 | 方式 | 技術ポイント | メリット | デメリット | 推奨タイミング |
|---|---|---|---|---|---|---|
| A | 動的フィルター | 顧客V1 Webパーツの選択行から商談Webパーツへ、Webパーツ接続（動的フィルター）で値を渡す | 接続先は Text の `CustomerCode` を第一候補、Lookup の `CustomerId` は型不一致の可能性（C番号 ≠ 項目ID）。Webパーツ間連動は #60 で不確実と記録済み | 手動操作なしの自動連動 | 実機で成立するか未確認。成立しても複数選択=和集合などの挙動が読みにくく、設定の説明が難しい | 段Bで運用開始後、実機で検証。成立を確認できたら恒久移行先の候補 |
| B | CustomerCode 手動フィルター | 商談Webパーツの列ヘッダー `CustomerCode` で C番号を選ぶ（[KARTE_MVP_WORKAROUND.md](KARTE_MVP_WORKAROUND.md) §2.1/2.2/2.4 と同じ操作）。必要ならURLフィルター（固定値）で共有 | `CustomerCode` は Text・indexed で、列フィルターもURLフィルターも直接使える | 設定が単純。11/30 MVP で稼働でき、既存回避策と同一操作。URL共有も容易 | 自動連動ではなく、毎回の手動操作・解除が必要。顧客V1の選択とは連動しない | **短期推奨（MVP限定利用）** |
| C | SPFx / Power Apps（v2） | 顧客選択に連動して、データ取得（REST/Graph）と表示を自作 | 開発・配備・保守の工数が大きい。SPFx の配備は管理者関与（[KARTE_V2_DESIGN.md](KARTE_V2_DESIGN.md) §2） | 完全自動連動、選択解除、UI を柔軟に作れる | 開発コスト大。配備権限・属人化への備えが必要 | 恒久対応（11/30後・本PR対象外） |

**PO選択基準**

- 早期稼働を優先（MVP限定利用） → **段B**。
- 自動連動を試す余地がある → 段Bで開始しつつ**段Aを実機検証**。
- 正式リリース後の恒久対応を見据える → **段C**。

**結論（推奨実装順）**: 段Bで開始 → 段Aは次段階で実機検証 → 段Cは恒久対応。ビュー `カルテ用商談` 自体は顧客条件を持たない。段Aの成否は runbook §4 で記録する。段Aが不成立でも段Bで運用でき、既存回避策と矛盾しない。

## 6. JSON 列書式（案）

既存の書式JSONは `provisioning/views/column_formatting/` にある。Phase・Outcome 用は**新規案**で、本PRではファイルを追加せず設計に記載のみ（適用時に runbook §3 で貼り付ける）。

### 6.1 Phase 色付きバッジ（7段階）

| Phase | 背景色 |
|---|---|
| `1.資料請求/問い合わせ` | `#E8EEF7` |
| `2.初回接客` | `#DCEBF9` |
| `3.資金計画` | `#D1F0F0` |
| `4.土地提案/決定` | `#DDF2D9` |
| `5.プラン申込/概算見積り` | `#FFF3C8` |
| `6.プラン修正/本見積り` | `#FFE2C2` |
| `7.契約` | `#D6F0DC` |

色だけに頼らず、フェーズ名の文字を必ず併記する。文字色は可読性のため一律 `#201F1E`。

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json",
  "elmType": "span",
  "txtContent": "@currentField",
  "style": {
    "padding": "2px 8px",
    "border-radius": "10px",
    "font-weight": "600",
    "color": "#201F1E",
    "background-color": "=if(startsWith(@currentField,'1.'),'#E8EEF7',if(startsWith(@currentField,'2.'),'#DCEBF9',if(startsWith(@currentField,'3.'),'#D1F0F0',if(startsWith(@currentField,'4.'),'#DDF2D9',if(startsWith(@currentField,'5.'),'#FFF3C8',if(startsWith(@currentField,'6.'),'#FFE2C2',if(startsWith(@currentField,'7.'),'#D6F0DC','#F3F2F1')))))))"
  }
}
```

### 6.2 Outcome 状態アイコン

| Outcome | 表示 |
|---|---|
| `進行中` | ⚪ 進行中 |
| `成約` | ✅ 成約 |
| `失注` | ❌ 失注 |
| `契約解除` | ⚠ 契約解除 |

```json
{
  "$schema": "https://developer.microsoft.com/json-schemas/sp/v2/column-formatting.schema.json",
  "elmType": "span",
  "txtContent": "=if(@currentField=='進行中','⚪ 進行中',if(@currentField=='成約','✅ 成約',if(@currentField=='失注','❌ 失注',if(@currentField=='契約解除','⚠ 契約解除',@currentField))))"
}
```

絵文字の表示は端末・フォントで異なる場合がある（要実機確認）。崩れる場合は文字ラベルのみにする。

### 6.3 商談詳細へのリンク

`OpportunityId` には既存の `Opportunities.OpportunityId.column.json`（`DispForm.aspx?ID=` へ遷移）をそのまま適用する。新規作成は不要。

## 7. 空状態

- 該当0件のとき、標準リストWebパーツは既定の空メッセージを出す（文言は**要実機確認**）。リストWebパーツの空状態文言は標準範囲ではカスタムできない。
- 代替: Webパーツ直下に**テキストWebパーツ**で「商談レコードなし（該当する商談がない場合は何も表示されません）」と注記する。
- 受入基準: 商談がない顧客で、行が表示されず他顧客の行も出ないこと（test_plan T2）。

## 8. 権限

| 役割 | 商談 |
|---|---|
| 営業 | 編集可 |
| 工事・設計 | 閲覧のみ |

- 権限の付与・変更は**別PR**（provisioning の Permissions 指定）。本PRでは設定しない。
- Webパーツの表示はリストの権限に従う。工事・設計に閲覧権限があることを別PRで確認する。

## 9. 既存docsとの整合

| 既存docs | 整合 |
|---|---|
| KARTE_MVP_WORKAROUND §5 | 「商談・契約・アフター状況 → #95（schema追加）後」とある。本設計は**既存の `Opportunities` リスト**を使うため、**商談一覧に限り #95 を待たず**表示できる。連絡メモ（`LastContactNote`）・契約・アフター状況は引き続き #95。本PRで同 §5 に追記 |
| KARTE_V2_DESIGN §1/§3 | v2 の「OpportunityPhase→…」は `WorkHistory` の新列（#95）前提。本設計は `Opportunities` を参照し矛盾しない（v2 の段Cでも同じ列を使える） |
| #60 | 動的連動は不確実 → 段A/B/C（§5.2） |

## 10. 未確認・PO確認

- 段A（動的フィルター）が実機で成立するか。
- `Outcome` グループ化の並び順、進行中を上位にできるか。
- 配置順（§3 推奨③ か 工事履歴直下か）。
- 空状態の文言、絵文字の表示。
- 工事・設計の閲覧権限（別PR）。
