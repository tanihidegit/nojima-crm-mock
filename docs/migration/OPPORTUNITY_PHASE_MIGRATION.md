# OpportunityPhase 移行: 5 段階 → Salesforce 準拠 7 段階

> [!CAUTION]
> **`WorkHistory.OpportunityPhase` は破壊的置換（旧5値を廃止し SF 7段階へ置換）。** PR #187（PO 承認済み Q2）で `provisioning/schema/lists.json` に反映済み。値名は `Opportunities.Phase` と同一（`1.資料請求/問い合わせ`〜`7.契約`）。本書は**本番 SharePoint への移行手順の正本**で、**§6.2〜§6.4（拡張選択肢の投入・正方向バッチ移行・旧値0件確認）が完了するまで PR #187 はマージ不可（マージ保留）**。全体像: [SALESFORCE_ALIGNMENT_1129](SALESFORCE_ALIGNMENT_1129.md)。旧「追加のみ・並走」案（§5 旧版）は撤回した。

## 1. 新 7 段階（SF 準拠）

| # | 新フェーズ | 状態 |
|---|---|---|
| 1 | 資料請求/問い合わせ | 見込み客入口 |
| 2 | 初回接客 | 商談開始 |
| 3 | 資金計画 | |
| 4 | 土地提案/決定 | |
| 5 | プラン申込/概算見積り | |
| 6 | プラン修正/本見積り | |
| 7 | 契約 | WorkHistory へ移行 |

**失注**は 7 段階に含まれない。SF では「クローズ済み」の結果区分に当たるため、フェーズ値ではなく**終了区分**（例: `Outcome` ＝ 失注）で保持する案とする（[SF_TERMINOLOGY_GAP](SF_TERMINOLOGY_GAP.md)）。列の新設要否は #34 の schema で決める。

## 2. 写像（旧 5 値 → 新 7 値）

| 旧（PR #101） | 新（既定） | 代替候補 | 判定ルール（案） | フラグ |
|---|---|---|---|:---:|
| 見込み | 1 資料請求/問い合わせ | 2 初回接客 | 接客記録（LastContactOn／LastContactNote）があれば 2 | 🔁 |
| 提案中 | 5 プラン申込/概算見積り | 3, 4 | 概算見積の有無・土地の決定有無で振り分け。判別不能は空欄保留 | ⚠️ 手動突合 |
| 商談中 | 6 プラン修正/本見積り | 5 | 本見積提示済みなら 6、未提示なら 5 | ⚠️ 手動突合 |
| 成約 | 7 契約 | — | `ContractStatus`／`ContractSignedOn` と整合確認 | ✅ |
| 失注 | 終了区分＝失注（フェーズは直前値を保持できれば保持） | — | 失注時点の直前フェーズが不明なら空欄 | 🔁 |

フラグ凡例は [LEGACY_FIELD_MAPPING_SF](LEGACY_FIELD_MAPPING_SF.md) に準じる。一対一にならない値は**推測で埋めず空欄で保留**し、PO が確認する。

### 2.1 旧 `失注` の移行先（Phase ではなく Opportunities.Outcome）
旧 `OpportunityPhase='失注'` は**新 SF 7段階に存在しない概念**で、`Opportunities.Outcome='失注'`（終了区分）と重複する。WorkHistory は契約後の工事の台帳であり、失注案件が WorkHistory に入っている場合は次の手順で後処理する。

| 手順 | 内容 |
|---|---|
| 1 抽出 | `OpportunityPhase = 失注` の WorkHistory を抽出（CAML: `<Where><Eq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">失注</Value></Eq></Where>`） |
| 2 商談の特定（照合ロジック） | 下表の優先順位で `Opportunities` を**1件に確定できたものだけ**を自動更新の対象にする。**時期の曖昧一致は自動更新しない（人手確認のみ）** |
| 3 失注理由 | `LostReason` を設定。旧 WorkHistory のメモ等から判断できれば該当値、**判断できなければ `その他`** とし、`NextActionNote` に「旧データからの移行（理由不明）」と記載（`LostReason` の選択肢は 融資不可/競合/家族の反対/計画中止/連絡不通/その他 の6値で、`不明(旧データからの移行)` という選択肢は無い。選択肢を増やさない） |
| 4 WorkHistory 側 | `OpportunityPhase` は**空欄**にする（契約に至っていないため。7段階のどれにも当てはめない） |
| 5 孤児・未特定（手動確認キュー） | 優先4/5 の行（対応商談が見つからない／絞れない）は、**PO がキューCSV（候補リスト付き）を見て**既存商談を選ぶか**失注の Opportunity を新規作成**して紐づける（`WorkId` を設定）。推測で既存商談に当てない。キューの行も **`WorkHistory.OpportunityPhase` は空欄にし、RunId の末尾に `-LOST-UNRESOLVED` を付けて追跡**する（旧値 `失注` はバックアップ CSV とキューの `OldPhase` 列に残る。旧値の専用列 `WorkHistory.LegacyOpportunityPhase` の追加は別PRで検討） |

| 優先 | 照合条件 | 扱い |
|---|---|---|
| 1 | `WorkHistory.Opportunity`（Lookup）が設定済み → その商談（`CustomerCode` 一致も確認） | 自動更新 |
| 2 | `WorkHistory.OpportunityCode` = `Opportunities.OpportunityId` の**完全一致で1件のみ**（`CustomerCode` 一致も確認） | 自動更新 |
| 3 | `CustomerCode` ＋ `WorkHistory.OpportunityExpectedCloseOn` = `Opportunities.ExpectedCloseOn`（**日付完全一致**）で1件のみ | 自動更新 |
| 4 | `CustomerCode` ＋ 時期範囲（`SalesRecordedOn` が `ExpectedCloseOn` の±90日）の候補 | **自動更新に使わない**。手動確認キューに**候補リスト（`Candidates` 列）**として出力し、PO が見て決める |
| 5 | どれも1件に絞れない（0件・複数件）／商談の `Outcome` が `成約`・`契約解除` で矛盾 | **手動確認キュー**（CSV `手動確認_LOSTRECORD_UNRESOLVED.csv`）。商談は更新しない |

**誤更新リスクを下げる原則**: **時期の曖昧一致（±日数）は自動更新に使わず、人手確認のみ**とする。キー（Lookup／OpportunityCode）か、日付の完全一致でしか商談を確定しない。

> **注意**: `WorkHistory.Opportunity`（Lookup）が空で、`OpportunityExpectedCloseOn` / `SalesRecordedOn` も無い旧データは**自動移行できず手動対応**になる（PnP サンプルは照合キー＝`CustomerId`/`CustomerCode`/`Opportunity` Lookup ID/`OpportunityCode`/`OpportunityExpectedCloseOn`/`StartDate`/`CompletedOn`/`SalesRecordedOn`/`RunId` をバックアップ・レポート・キューCSVに出力する）。

実装手段（§6.3 の I/II/III）ごとの扱い: **手段I** = フィルタで抽出して手作業（商談側は商談リストの UI で更新）。**手段II** = サンプルスクリプトを `-Mode Lost` で実行（上記の照合優先順位1〜5。特定成功（優先1〜3）は商談の `Outcome`/`LostReason=その他`/`NextActionNote` を更新、全 `失注` 行の `OpportunityPhase` を空欄化、特定失敗は RunId `-LOST-UNRESOLVED` ＋キューCSVへ。dry-run 既定）。**手段III** = フローで `失注` 分岐を「Phase 空欄化＋商談の Outcome/LostReason 更新」とする（別PR）。いずれも §6.4 の旧値0件確認に `失注` を含める。

## 3. 旧 6 値案（PR #152 設計）との関係

[OPPORTUNITIES_LIST_DESIGN](../roadmap/OPPORTUNITIES_LIST_DESIGN.md) の `Phase` 案（資料請求／初回提案／見積提示／交渉中／成約／失注）は同書自身が「確定値ではない・7 段階採否を PO が決める」と明記している。本書は **7 段階採用**を前提に、当該 6 値案を非推奨とする。

| 6 値案 | 新 7 段階 |
|---|---|
| 資料請求 | 1 資料請求/問い合わせ |
| 初回提案 | 2 初回接客〜4 土地提案/決定（要振分け） |
| 見積提示 | 5 プラン申込/概算見積り、6 プラン修正/本見積り |
| 交渉中 | 6 プラン修正/本見積り |
| 成約 | 7 契約 |
| 失注 | 終了区分＝失注 |

## 4. sandboxデータの値マッピング

対象: `dist/seed/sandbox/workhistory.csv`（28 行。依頼文の「30 件」とは差があり、リポジトリ実体を正とした）。

| 旧 OpportunityPhase | 件数 | 変換結果 |
|---|---:|---|
| （空） | 28 | **変換対象なし**（全行で未設定。旧 5 値の実データは無い） |

- 全行が `OpportunityPhase` 空・`ContractStatus` 空のため、**値変換は 0 件**。新列（またはフェーズ値）の投入後に、必要ならテスト用の商談行を seed に別途追加する（別 PR）。
- 検証は「空欄が空欄のまま維持される」ことと、将来追加するテスト行（旧 5 値 × 各 1 行）が上表どおり写ることで行う。

## 5. 旧列・旧選択肢の扱い（破壊的置換）

| 対象 | 方針 |
|---|---|
| `WorkHistory.OpportunityPhase` 列 | **残す**（列は削除・改名しない）。選択肢だけを旧5値から SF 7段階へ**置換** |
| 旧5値（見込み/提案中/商談中/成約/失注） | **廃止**。`失注` は Phase ではなく `Opportunities.Outcome` |
| 新7段階 | `Opportunities.Phase` と同一値。WorkHistory へは `7.契約` をそのまま転記 |
| `OpportunityExpectedCloseOn` | 変更なし |
| 並走用の新列/新 List | **作らない**（置換方式。ただし移行中のみ §6.2 の「拡張選択肢」を一時投入） |

SharePoint の Choice 列は、選択肢を削除/置換しても**既存アイテムの保存値は変わらず旧値のまま残る**（空欄化されない）。列書式・ビューは未知の値を灰で表示し、フィルターは新値に一致しない。したがって**縮小前に既存アイテムを新値へ上書き移行**しておく必要がある。なお選択肢の拡張・縮小は `Invoke-Provision.ps1` では行えず手動（§6.1）。

## 6. 本番移行手順（マージ前後の順序つき）

> [!WARNING]
> **マージ保留**: §6.5 の工程1〜9（件数集計・写像確定・拡張選択肢投入・正方向バッチ・件数検証・失注の後処理・保留キューの引渡し・旧値0件確認）が完了するまで、PR #187 は**マージ不可**（PO ゲート）。**選択肢の拡張・縮小は本PRのコード（`Invoke-Provision.ps1`）では行われない**（§6.1）。すべて運用の手動作業。

### 6.1 前提: Choice の拡張・縮小はプロビジョニングでは実施できない
`tools/provision/Invoke-Provision.ps1` は**既存フィールドを更新しない安全設計**で、既存列は `add_field ... skipped-exists` となり選択肢は変わらない（既存の列・リストの変更/削除を一切しない）。したがって PR #187 を適用（`lists.json` を更新）しても、**既存の本番 `OpportunityPhase` の選択肢は自動では置換・縮小されない**。選択肢の変更は次のいずれかの手段（以下「手段A/B/C」）で**手動**で行う。

| 手段 | 内容 | 担当/前提 | 所要 |
|---|---|---|---|
| **A（推奨）** | SharePoint のリスト設定 → 列（`OpportunityPhase`）の編集 → 「選択肢」を編集して追加/削除 | PO またはサイト管理者権限 | 2〜3分 |
| B | PowerShell PnP（PnP.PowerShell）で `Set-PnPField` を実行 | 管理者権限・PnP 接続（**未検証の例**。検証用サイトで先に試す） | 数分 |
| C | Microsoft Graph の列更新 `PATCH /sites/{site-id}/lists/{list-id}/columns/{column-id}` で `choice.choices` を更新 | Bearer token（`Sites.Manage.All` 相当）。**未検証の例** | 数分 |

手段Bの例（**検証用サイトで先に確認**。`Choices` に渡す配列は「更新後の完全な選択肢一覧」）:
```powershell
# 拡張選択肢（旧5値 + 新7段階）。縮小時は新7段階のみ（ロールバック時は旧5値のみ）を渡す
$choices = @('見込み','提案中','商談中','成約','失注',
             '1.資料請求/問い合わせ','2.初回接客','3.資金計画','4.土地提案/決定',
             '5.プラン申込/概算見積り','6.プラン修正/本見積り','7.契約')
Set-PnPField -List 'WorkHistory' -Identity 'OpportunityPhase' -Values @{ Choices = $choices }
```
手段Cの例（要点のみ。本文は更新後の完全な `choices`）:
```
PATCH https://graph.microsoft.com/v1.0/sites/{site-id}/lists/{list-id}/columns/{column-id}
Content-Type: application/json
{ "choice": { "choices": [ "見込み", ..., "7.契約" ], "allowTextEntry": false, "displayAs": "dropDownMenu" } }
```
**どの手段でも**、変更後に SharePoint の UI（列の設定画面）で選択肢が意図どおり反映されているかを**目視確認**し、スクリーンショットを保管する（変更前後）。

### 6.2 マージ前: 事前集計・写像確定・拡張選択肢の投入
1. **事前件数集計**（**工程5の前に必ず実施**）: 本番 WorkHistory で `OpportunityPhase` が入っているアイテムについて件数を CAML で確認（空欄は対象外）し、次を確定する。**未知値（写像表にない値）も数える**。
   - **A** = 旧 `OpportunityPhase` を持つ**全アイテム数**（旧5値 ＋ 写像表にない未知値 U）
   - **A_known** = 旧5値（見込み/提案中/商談中/成約/失注）のアイテム数。**A = A_known ＋ U**
   - **U** = 写像表にない未知値のアイテム数（Forward 保留に**完全に含まれる**）
   - **L** = 旧 `失注` の総数。**L = B ＋ C_lost**
   - **B** = Lost で商談を特定でき `Outcome` 更新＋空欄化した件数（§2.1 の優先1〜3）
   - **C_lost** = Lost で未特定のまま `手動確認_LOSTRECORD_UNRESOLVED.csv` に出た件数
   - **S** = Forward の `-SkipIds` で PO が個別判定した（旧5値のうち失注以外の）件数
   - **C_fwd** = **S ＋ U** = `手動確認_FORWARD_UNRESOLVED.csv` に出た件数（Forward の保留）
   - **C** = C_lost ＋ C_fwd
   - **新フェーズへ自動変換される件数 = A_known − B − C_lost − S = A − B − C**（S=0 なら **A_known − B − C_lost**。A_known から失注 L（=B＋C_lost）と PO 個別保留 S を除いた残りが正方向バッチで新7段階へ変換される。未知値 U は A_known に含まれないので式に現れない）
2. **移行写像の確定（PO と共同）**: §2 の対応表と §2.1（失注）を PO が承認し、本書を最新化する。判別不能な行は**推測で埋めず空欄で保留**し手動突合。
3. **バックアップ**: WorkHistory（と、失注の後処理で更新する Opportunities）を Excel/CSV へエクスポートして保管（行数を記録）。
4. **手段の選択**（§6.3）: 件数・権限から I/II を選ぶ（推奨 I。手段III は本PR範囲外）。
5. **拡張選択肢を投入**: §6.1 の手段A/B/C で `OpportunityPhase` を「旧5値 + 新7段階」（12値）に**追加**（追加のみ。既存データは影響を受けない）。UI で反映を目視確認。

### 6.3 マージ前: 正方向バッチ移行（旧→新）— 実行手段 I / II / III
**本PR（#187）のマージ前に、手段I または手段II で移行を完了させる**。手段III（Power Automate）は後続PRで、本ゲートの前提にしない。

| 手段 | 内容 | 使い分け | 所要 |
|---|---|---|---|
| **I（推奨・少量）** SharePoint UI 一括編集 | WorkHistory の対象が**およそ50件未満**なら、リストの「クイック編集」（グリッド表示）で `OpportunityPhase` を更新。旧値ごとにフィルタ（例: `見込み`）→ 写像先の新値を列へ貼り付け（先頭セルに入力してコピー→選択範囲へ貼り付け） | 件数が少なく、曖昧な値を人が判断しながら進めたい場合 | 10〜30分 |
| **II** PowerShell PnP バッチ（**未検証サンプル**） | PnP.PowerShell で WorkHistory を全件取得し、§2 の写像に従い `Set-PnPListItem` で更新。サンプル: [`powershell/migrate_opportunity_phase.ps1.sample`](powershell/migrate_opportunity_phase.ps1.sample)（既定 dry-run、`-Execute` で書込み、変更前 CSV バックアップ。**`-Mode Forward`**＝失注以外を新値へ（工程5）、**`-Mode Lost`**＝失注の照合・商談更新・空欄化・未特定のキュー出力（工程7〜8））。**管理者権限＋PnP モジュール＋検証用サイトでの事前テスト必須**。接続情報はスクリプトに含めない | 件数が多い（目安 50件以上）場合 | 100件で 2〜5分 |
| III Power Automate フロー（**別PR・本PR範囲外**） | 概要のみ: Scheduled（または手動）トリガー → Get items（WorkHistory、旧値フィルタ）→ Apply to each → 旧値で **Switch**（見込み→1/提案中→5/商談中→6/成約→7/失注→空欄＋商談更新）→ Update item。実体は「Power Automate フロー実装PR」として後続で投入 | 将来の定期移行・再実行用 | — |

**手段I（UI 一括編集）を選んだ場合の未知値 U・保留の扱い**: 手段II/III と異なり**自動の CSV 出力・RunId マーカー付与は行われない**ため、次の**手動管理**で手段II の「手動確認キュー」と同じ記録形式に揃える。
1. **事前エクスポート**: 移行前に、`OpportunityPhase` が入っている全アイテム（特に**未知値 U**＝§6.4 の CAML で抽出）を **Excel/CSV へエクスポートして保管**する（バックアップを兼ねる。列は ID・WorkId・CustomerCode・OpportunityPhase・OpportunityExpectedCloseOn・SalesRecordedOn・RunId を含める）。
2. **未知値 U の処理**（UI のクイック編集で1件ずつ）: (a) 内容を確認して**新7値のいずれかへ直接更新**する、または (b) 判断できなければ **`OpportunityPhase` を空欄化し、`RunId` の末尾に `-FORWARD-UNRESOLVED` を手入力**して追跡する（旧値は事前エクスポートに残る。専用列は別PRで検討）。
3. **保留（`-SkipIds` 相当・S）**: PO が UI 上で個別判断し、(b) と同様に空欄化＋RunId 末尾 `-FORWARD-UNRESOLVED` とする。旧失注の未特定行は `-LOST-UNRESOLVED`。いずれもエクスポートファイルの `Reason` 列に理由を記録する。
4. **キューの形式**: 手動対応分は、同梱のテンプレート [`templates/manual_unresolved_queue_template.csv`](templates/manual_unresolved_queue_template.csv)（手段II の `手動確認_FORWARD_UNRESOLVED.csv` / `手動確認_LOSTRECORD_UNRESOLVED.csv` と同じ列）に**手動で記入**して管理する（手動管理で統一）。C_fwd = S + U、C_lost の件数もこのファイルから数える。
5. 工程9 の確認（旧5値0件・未知値 U 0件）は手段I でも同じ CAML で行う。

どの手段でも実行ログ（件数サマリ、RunId/実行日時、実施者）を残し、§6.4 の確認結果とあわせて PO に報告する。**手段IIは未検証のため、実環境の前に検証用サイトで必ず試す**。

### 6.4 マージ前: 旧値0件の確認
旧5値（**`失注` を含む**）を使用しているアイテムが各値とも 0 件であることを CAML で確認する（**工程9**。あわせて **工程6** では新7値の合計 = A − B − C を同じ CAML 形式で確認する）（リストビューのフィルター、または検索クエリ。旧値ごとの件数も個別に確認）:
```xml
<Where><In><FieldRef Name="OpportunityPhase"/><Values>
  <Value Type="Choice">見込み</Value><Value Type="Choice">提案中</Value><Value Type="Choice">商談中</Value>
  <Value Type="Choice">成約</Value><Value Type="Choice">失注</Value>
</Values></In></Where>
```
結果が0件で、かつ新値の合計が移行対象件数と一致することを確認する（バックアップの件数と照合）。**この確認が取れるまで PR #187 をマージしない**。

**未知値 U の確認（事前集計＝工程1 と ゲート＝工程9 の両方）**: 旧5値でも新7値でもなく、空でもない `OpportunityPhase` を持つアイテムの件数。**事前集計（工程1）では U の件数、ゲート（工程9）では 0 件**であることを確認する。

```xml
<!-- 未知値 U = 空でなく、旧5値・新7値のどれでもない（工程1: 件数 U を記録 / 工程9: 0 件を確認） -->
<Where><And>
<And>
<And>
<And>
<And>
<And>
<And>
<And>
<And>
<And>
<And>
<And>
<IsNotNull><FieldRef Name="OpportunityPhase"/></IsNotNull><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">見込み</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">提案中</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">商談中</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">成約</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">失注</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">1.資料請求/問い合わせ</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">2.初回接客</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">3.資金計画</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">4.土地提案/決定</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">5.プラン申込/概算見積り</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">6.プラン修正/本見積り</Value></Neq>
</And><Neq><FieldRef Name="OpportunityPhase"/><Value Type="Choice">7.契約</Value></Neq>
</And></Where>
```

> CAML には `<Not>` 演算子が無いため、`<Not><In>…</In></Not>` ではなく **`<IsNotNull>` と、旧5値＋新7値それぞれの `<Neq>` を `<And>` で入れ子**にして表現する。工程9 では**新7値も除外**する（Forward 後は新値が入っているため、除外しないと新値が U として数えられる）。工程1（移行前）は新値が 0 件のため結果は同じ。`<Neq>` はインデックスされていない列では大規模リストで閾値に当たり得る（WorkHistory は小規模のため本一回限りの集計用途では許容。ビューとして常設しない）。SharePoint のビューフィルター UI で「OpportunityPhase が空でない」かつ「各値と等しくない」を AND で並べても同じ結果になる。

### 6.5 マージ運用順序（ゲート）と件数整合式
**件数整合式**（§6.2-1 の定義）:
- 旧値総数 **A** ＝ A_known ＋ U。A_known ＝ （新フェーズへ変換）＋ **B** ＋ **C_lost** ＋ **S**。したがって **変換件数 ＝ A_known − B − C_lost − S ＝ A − B − C**（C ＝ C_lost ＋ S ＋ U）。
- **工程6の期待**: 新7値の合計 ＝ **A_known − B − C_lost − S**（移行前に新値が0件の前提。事前に新値があれば加算）。
- **工程9の期待**（両方 0 でゲート成立）: ①**旧5値（失注含む）のアイテム数 = 0**（変換済み ＋ Lost 特定成功の空欄化 B ＋ Lost 未特定の空欄化 C_lost ＋ Forward の保留（S）の空欄化）、②**写像表にない未知値 U のアイテム数 = 0**（Forward 保留で空欄化）。

| # | 工程 | 時点 | 手段・期待値 |
|---|---|---|---|
| 1 | 事前件数集計（A, B, C を確定。旧5値それぞれ＋失注） | マージ前 | CAML（§6.2-1）。**工程5の前に必須** |
| 2 | 移行写像の確定（PO と共同。本書 §2・§2.1 を最新化） | マージ前 | PO 承認 |
| 3 | 実行手段の選択（件数・権限から I/II。推奨 I） | マージ前 | §6.3 |
| 4 | 拡張選択肢の投入（旧5値 + 新7段階） | マージ前 | §6.1 手段A/B/C |
| 5 | **正方向バッチ**: 新フェーズ移行対象（**A_known − B − C_lost − S** 件）を旧→新へ更新。Forward の保留（`-SkipIds` = S、写像表に無い未知値 = U）は**空欄化＋RunId `-FORWARD-UNRESOLVED`＋`手動確認_FORWARD_UNRESOLVED.csv`**（C_fwd = S＋U）。失注は触らない（スクリプトは A_known/U/S/L から期待値を計算して突合） | マージ前 | §6.3 手段I/II（II は `-Mode Forward`） |
| 6 | **検証**: 新7値の合計 = **A_known − B − C_lost − S**（= A − B − C） | マージ前 | CAML（新7値の `<In>`）。不一致なら工程5をやり直し（バックアップから照合） |
| 7 | **失注の後処理（B件）**: `WorkHistory.OpportunityPhase` を空欄化 ＋ 対応 Opportunity の `Outcome=失注`/`LostReason` 設定 | マージ前 | §2.1（II は `-Mode Lost`） |
| 8 | **保留キュー（C件）**: Forward の保留（`手動確認_FORWARD_UNRESOLVED.csv`）と Lost の未特定（`手動確認_LOSTRECORD_UNRESOLVED.csv`）の**両方が C 件の特定経路**。2つのキューCSVを PO へ渡す。**本工程では手を付けない**（PO が商談を紐づけ/新規作成するまで待つ。マージを止めない）。キュー行の `OpportunityPhase` は空欄にしてあり、旧値はバックアップ/キューの `OldPhase` に残る | マージ前 | キューCSV＋PO 確認待ち |
| 9 | **旧値0件の確認（全体）**: ①旧5値（失注含む）すべて 0 件 **かつ** ②写像表にない未知値 U も 0 件（両方 0 でゲート成立）。**Forward の `-SkipIds`／未知の旧値と Lost の未特定は、いずれも工程5・7で空欄化済み（RunId `-FORWARD-UNRESOLVED`／`-LOST-UNRESOLVED`）なので旧値として残らず**、このゲートが成立する（空欄化しないと保留が旧値のまま残り0件にならない）。B件は空欄化＋商談更新済み。新7値の合計は A − B − C のまま | マージ前 | §6.4 CAML |
| 10 | **PR #187 をマージ**（工程 1〜9 の完了を PO がゲート確認） | マージ | — |
| 11 | 選択肢の縮小（旧5値を削除し新7段階のみ。直前に旧値0件を再確認。**`Invoke-Provision.ps1` は縮小しない**） | マージ後 | §6.1 手段A/B/C |
| 12 | 事後確認: SharePoint で新7段階が正しく表示され、関連ダッシュボード/ビュー/列書式が動作する。保留キュー（C件）の進捗を PO に確認 | マージ後 | 目視＋§7 の観点 |

**数値例**: 旧値のあるアイテム A=125（旧5値 A_known=120、未知値 U=5）。うち旧失注 L=40（特定成功 B=35、未特定 C_lost=5）、PO 個別保留 S=3。→ C_fwd=S+U=3+5=8、C=C_lost+C_fwd=5+8=13。工程5の対象 = A_known−B−C_lost−S = 120−35−5−3 = **77 件**（= A−B−C = 125−35−13）、工程6の期待 = 新7値の合計 **77**、工程9の期待 = 旧5値 **0** かつ 未知値 **0**（B=35 は空欄化＋商談更新、C_lost=5・S=3・U=5 は空欄化し RunId マーカー付きで2つのキューへ）。

### 6.6 即時適用（緊急時のみ）
§6.5 の工程1〜9 を省いて PR #187 を先にマージした場合でも、**既存の本番選択肢は変わらない**（§6.1）ため、旧値のアイテムはそのまま残り、新値は選択肢に無いため書き込めない（遷移フローの `7.契約` 転記が失敗する）。緊急時は §6.2-4 の拡張選択肢の投入だけを先行し、PO ダッシュボードに「**非対応値アイテム**」ビュー（`OpportunityPhase` が新7値以外）を用意して、§6.3 の移行を後追いで行う。移行完了までフェーズ集計・フィルターは不正確になり得る。

### 6.7 ロールバック（新 → 旧に戻す場合）
**順序が重要**（選択肢を先に旧5値へ縮小すると、新値データが「非対応値」として残る）。次の順で行う。
1. **拡張選択肢（旧5値 + 新7段階）を投入**（§6.1 の手段A/B/C。既に拡張済みなら不要）。
2. **新→旧の逆移行**: §6.3 の手段I（UI 一括編集）または手段II（PnP バッチ。逆写像版を検証用サイトで先に確認。手段III のフローは別PR）で、既存 `WorkHistory.OpportunityPhase` を**逆写像**（新7段階→旧5値。`7.契約`→成約 など。1対多（例: 2〜6）はバックアップ（§6.2-3）の値を採用し、推測しない）で更新する。
3. **新値0件の確認**: 新7段階の値を使用しているアイテムが 0 件であることを CAML（§6.4 と同形で `<Values>` を新7段階にしたもの）で確認する。
4. **選択肢の縮小**: 手段A/B/C で選択肢から**新7段階を削除**し、旧5値のみに戻す（UI で目視確認）。
5. 完了後、GitHub の main も **revert PR** で戻す（`lists.json`・サンプル・ダッシュボード生成物ほか）。ロールバック用の revert PR は本PRのマージ前に作成して保持しておく。

## 7. 参考: 検証の観点
- 置換後に `OpportunityPhase` が新7値以外のアイテムが 0 件であること（ビュー「非対応値アイテム」が 0件）。
- `Opportunities.Phase` と WorkHistory の値が同一語彙であること（`7.契約` の転記が一致）。
- sandbox（`dist/seed/sandbox/workhistory.csv` 28 行）は全行空欄のため値変換は 0 件。
