# UI連動メモ（設計案のみ・実装なし）

詳細: `docs/flows/opportunity_to_work_transition.md`。本書は画面案で、仕様確定後に別PRで実装する。

## 1. 商談詳細「工事へ移行」ボタン（案）
- 配置: 商談詳細ヘッダー右上、`編集` の左。
- 表示条件: `Phase='7.契約' AND Outcome='成約' AND WorkId 未設定`。WorkId 設定済みは「工事を開く」リンクに置換。
- 動作: 押下で確認（「工事履歴を1件作成します」）→ 系統2を実行 → 完了後に新工事へ遷移。失敗時は ActivityLogs 記録を案内。
- 小口（`小口工事(100万円未満)`）はボタン無効＋「小口は別導線」の注記。

```
[商談 OPP-0007  新築工事]            [工事へ移行] [編集]
 フェーズ: 7.契約   終了区分: 成約    工事: 未作成  ← 作成済みなら「W00006 を開く」
```

## 2. 「成約済み(工事未作成)」ビュー（CAML案、Opportunities）
既存ビュー同様 `<Neq>` は使わない。WorkId 未設定は `<IsNull>`。

```xml
<Where><And>
  <And>
    <Eq><FieldRef Name="Phase"/><Value Type="Choice">7.契約</Value></Eq>
    <Eq><FieldRef Name="Outcome"/><Value Type="Choice">成約</Value></Eq>
  </And>
  <IsNull><FieldRef Name="WorkId"/></IsNull>
</And></Where>
<OrderBy><FieldRef Name="ExpectedCloseOn"/></OrderBy>
```
Phase/Outcome/WorkId はいずれもインデックス済み。表示列: Title, OpportunityId, CustomerCode, WorkCategory, SalesOwner, EstimatedAmount（Lookup 列は12以下）。
フロー取りこぼしの日次チェック用（0件が正常）。ビュー追加は仕様確定後に lists.json の views へ（別PR）。

## 3. 工事詳細「元商談」リンク（案）
- 基本情報セクションに「元商談: OPP-0007（新築工事 / 成約）」をリンク表示（`Opportunity` Lookup。空なら「—（過去取込）」）。
- 「物件」「顧客」のリンクを同じ並びに置き、商談↔工事↔顧客↔物件を1画面で辿れるようにする。
- 元商談が `契約解除` の場合は赤バッジ「商談契約解除」を表示（自動で工事は変更しない）。
