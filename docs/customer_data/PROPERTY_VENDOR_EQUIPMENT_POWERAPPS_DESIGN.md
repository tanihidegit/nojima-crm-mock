# 物件詳細：業者・設備入力（Power Apps 実装設計）

状態: 設計案。ローカルの `provisioning/schema/lists.json` と PR #257 のモック UI を照合。実 SharePoint / Power Apps へは接続せず、データ・権限・共有・公開の変更は行わない。

## 画面と配置

既存の物件詳細画面に「業者・設備」タブを追加し、物件ヘッダー直下に「概要 / 業者・設備 / 性能・仕様」のタブ列を置く。タブ内は選択中物件の件数、工種割当ギャラリー、設備ギャラリー、各「追加」ボタンで構成する。行はカテゴリ・業者/メーカー・仕様の1〜2行カードとし、詳細編集は右側パネルまたはモーダルに出して縦長を抑える。モバイルではカードを1列にする。

物件選択は既存画面の選択状態を受け継ぐ。全リスト取得後のクライアント絞り込みを避け、物件 Lookup を使った `Filter(SubcontractAssignments, Property.Id = varProperty.ID)` と `Filter(PropertyEquipment, Property.Id = varProperty.ID)` を基本とする。SharePoint Lookup の委任可否・実際の Power Apps 列参照形は環境で確認する。業者は `Vendors` の有効な既存行を表示名で選択、工種は `TradeSubcategory`（38工種＋その他）と `TradeCategory`（21択）の組、設備は `EquipmentCategory` の7択から選択する。工事は任意の `Work` Lookup を `WorkHistory` から選び、選択物件に属する工事だけを候補にする。工事未指定は許容。

38工種の割当行は保存済みレコードだけを既定表示する。未登録工種の空行は隠し、「未登録も表示」で必要時のみ空欄を表示する。レコードが存在して任意項目だけ空の場合は行を残し、その項目を「未入力」と表示する。設備は登録済みレコードのみ表示し、項目単位の空欄は同様に「未入力」とする。

## スキーマ対応

| リスト | 列と扱い |
|---|---|
| `Properties` | 主キー `PropertyId`、必須 `Customer` Lookup → `CustomersV1.CustomerId`。画面の `varProperty` は選択行（SharePoint `ID` と `PropertyId` を含む想定）。 |
| `Vendors` | 必須 `VendorId`, `VendorName`, `VendorNameNormalized`, `VendorType`, `Status`; 任意 `VendorRole`, `MainTrades`, `ContactPerson`, `Phone`, `Email`, `Notes`。業者選択は既存有効業者のみ。 |
| `SubcontractAssignments` | 必須 `AssignmentId`, `Property` Lookup → `Properties.PropertyId`, `PropertyCode`, `TradeCategory`, `Vendor` Lookup → `Vendors.VendorId`; 任意 `Work` Lookup → `WorkHistory.WorkId`, `WorkCode`, `AssignedOn`, `SpecSummary`, `TradeSubcategory`, `CustomerCode`, `WarrantyNote`, `RunId`。 |
| `PropertyEquipment` | 必須 `EquipmentId`, `Property` Lookup → `Properties.PropertyId`, `PropertyCode`, `EquipmentCategory`; 任意 `CustomerCode`, `WorkCode`（Work Lookup列なし）, `Manufacturer`, `Vendor` Lookup → `Vendors.VendorId`, `VendorCode`, `ModelSpec`, `WarrantyNote`, `RunId`。 |

Code列は表示・照合用の文字列であり Lookup の代用ではない。保存時はLookupレコードを渡し、対応するCode列も同一選択からセットする。Equipment の `WorkCode` は文字列列で、工事Lookupではない点に注意。

## Power Fx たたき台

以下は内部列名・フォーム型を仮置きした式。Power Apps が生成する Lookup のレコード形と `ID` / `Id` 表記を実環境で確認してから接続する。採番は既存最大値走査に依存せず、ID採番フロー等の確定方式が必要。

```powerfx
// 物件変更時
Set(varProperty, ThisItem);
Set(varPropertyCode, ThisItem.PropertyId);

// 業者候補（ComboBox.Items）
SortByColumns(Filter(Vendors, Status = "有効"), "VendorName")

// 工事候補（Work ComboBox.Items）
Filter(WorkHistory, Property.Id = varProperty.ID)

// 割当一覧（保存済みだけ。カテゴリ空行は既定非表示）
Filter(SubcontractAssignments, Property.Id = varProperty.ID)

// 新規保存例。cmbVendor / cmbWork / cmbTradeSubcategory 選択済み
Patch(SubcontractAssignments, Defaults(SubcontractAssignments), {
  Title: varProperty.Title & " / " & cmbTradeSubcategory.Selected.Value & " / " & cmbVendor.Selected.VendorName,
  AssignmentId: varAssignmentId,
  Property: varProperty,
  PropertyCode: varPropertyCode,
  Work: If(IsBlank(cmbWork.Selected), Blank(), cmbWork.Selected),
  WorkCode: If(IsBlank(cmbWork.Selected), Blank(), cmbWork.Selected.WorkId),
  TradeCategory: cmbTradeCategory.Selected.Value,
  TradeSubcategory: cmbTradeSubcategory.Selected.Value,
  Vendor: cmbVendor.Selected,
  VendorCode: cmbVendor.Selected.VendorId,
  CustomerCode: varProperty.CustomerCode,
  AssignedOn: dpAssignedOn.SelectedDate,
  SpecSummary: txtSpec.Text,
  WarrantyNote: txtWarranty.Text
});
Refresh(SubcontractAssignments)

// 設備追加/編集も同じ Patch パターン。Vendor 任意、Equipment に Work Lookup は作らない。
Patch(PropertyEquipment, If(varIsEdit, varEquipment, Defaults(PropertyEquipment)), {
  Title: varProperty.Title & " / " & cmbEquipmentCategory.Selected.Value,
  EquipmentId: varEquipmentId,
  Property: varProperty, PropertyCode: varPropertyCode,
  CustomerCode: varProperty.CustomerCode,
  EquipmentCategory: cmbEquipmentCategory.Selected.Value,
  Vendor: If(IsBlank(cmbVendor.Selected), Blank(), cmbVendor.Selected),
  VendorCode: If(IsBlank(cmbVendor.Selected), Blank(), cmbVendor.Selected.VendorId),
  Manufacturer: txtManufacturer.Text, ModelSpec: txtModelSpec.Text,
  WarrantyNote: txtWarranty.Text
});
Refresh(PropertyEquipment)
```

Choice列への `.Selected.Value`、Lookup列への `.Selected`、編集時の既存値初期化はコントロールと実列型に合わせる。編集保存は新規例と同じ列マップを既存レコードに `Patch` し、`IfError` で失敗表示、成功後に該当ギャラリーを再読込する。必須入力、参照先の有効状態、選択物件との整合を保存前に確認する。

## 既存アプリへの安全な追加順

1. 既存アプリの所有者・環境・データソース・画面遷移・フォーム列設定を読み取り確認し、現行版をエクスポートして復旧点を作る。
2. 開発用コピー/ソリューションで既存画面へタブとギャラリーを追加し、既存フォームの保存・ナビゲーションを壊さないことを確認する。新しいリスト接続は必要最小限にする。
3. 合成データで読み取り絞り込み、未入力表示、追加・編集・エラー表示を確認。委任警告、Lookup/Choice の実レコード形、ID発番・Title生成を検証する。
4. レビュー後、管理者・業務オーナー承認を得た手順で適用・公開し、必要な共有変更は別途承認範囲に限定する。本設計作業ではここまで実行しない。

## 未確定事項

- PR #257 はブラウザモックであり、追加/編集時は業者名を入力でき、未知業者をその場で登録する UI。既存 Vendor 選択限定の要件とは不一致。Vendor新規作成を別画面で許すか、VendorType/Status/Role の必須入力と採番をどう行うか未決。
- `WorkHistory` の物件 Lookup 列・実際の表示フォーム列・Power Apps 上の列名/型、および割当で工事未確定を許す運用を実機で確認する必要がある。
- `PropertyEquipment` に Work Lookup は定義されず `WorkCode` のみ。設備に工事紐付け UI を出すならスキーマ変更の要否を判断する。
- `Properties.CustomerCode` は schema に存在せず、`Customer` Lookup からコードを参照する形は実アプリで確認が必要。例中の `varProperty.CustomerCode` は未確定のため、Lookupからの値取得式へ置き換える。
- `TradeSubcategory` の正式38工種＋その他と `TradeCategory` 21択の対応表、ID採番、Title生成・重複防止、Choice の Patch 形式、Lookup 委任上限/索引、削除権限・競合時挙動は接続先・アプリ実装で確定する。
- PR #257 のモックは「未登録カテゴリ」表示も持つ。依頼方針の「空欄既定非表示」と両立させる切替仕様は画面レビューで確認する。

## 根拠

- 最新 `origin/main`: `7adc0efd8cbc537f2db19b5d07aa34d17b98bafa`。
- PR #257 head: `ce422152be75b9d3117b89f4e0c1d31c09638ec7`。差分は `mock/subcontractor_input/index.html` とその状態テスト等で、物件選択、概要/業者設備/性能タブ、一覧フィルタ、追加編集ダイアログ、未入力ラベルを確認。これはモックで SharePoint 接続実装ではない。
- 列定義・必須・Lookup先・Choice値: `provisioning/schema/lists.json`。
- 38工種と21分類: `docs/customer_data/customer_enriched_crosswalk.md`。
