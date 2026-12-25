# Power Apps / SharePoint 突合監査（検証版）

実施日: 2026-12-24（Asia/Tokyo）  
対象アプリ: `野島建設CRM_顧客カルテ_検証v01`  
対象サイト: `nojima-crm-sandbox`  
方針: SharePoint 接続メタデータを列定義の根拠とし、アプリのエクスポートから画面、コントロール、`Items`、`Update`、`Patch`、`SubmitForm` を照合した。SharePoint スキーマ、権限、本番、旧デモ、実データは変更していない。

## 再現手順・証跡

1. Maker portal の対象アプリからパッケージをエクスポートした。
2. 読み取り専用の出力 `C:\Users\tanih\Downloads\nojima-crm-validation-audit-20261224_20261223224134.zip` を展開せずに確認し、内包 `.msapp` の `References\\DataSources.json` と `Src\\*.pa.yaml` を照合した。
3. Studio で `Screen1 > btnPropModalSave > OnSelect` を確認し、数式エラーがないことを確認した。変更後に保存し、公開操作を行った。実レコードは作成・更新していない。

## 接続済みデータソース別の確定表

「列」はアプリ接続メタデータ上の SharePoint 表示名（括弧内は内部名の要点）である。`○` はアプリが保存又は動的参照、`閲覧` は表示のみ、`—` はアプリから未扱い、`未検証` は SharePoint の選択肢文字列・順序を画面で全件列挙できていないため一致を断定していない。

|データソース / SharePoint リスト|必須列（型）|主な任意列（型）|画面・保存式|判定|
|---|---|---|---|---|
|顧客V1(検証用) / 顧客V1|顧客ID `CustomerId`（文字列）|タイトル、顧客区分（選択肢）、顧客ステータス（選択肢、既定: 見込み）、担当営業、所在地、登録日、最終接点日、顧客名(正規化)、名寄せ状態（既定: 通常）、統合先顧客ID、住所・電話、契約済フラグ、備考、フリガナ、紹介元顧客（ルックアップ）、顧客注意区分、RunId、最終接点メモ、ImportVersion|`Screen3 > Form2`。`CustomerId` は自動採番、顧客名(正規化)、ステータス、担当営業、所在地、電話、携帯、登録日、備考、注意区分、区分を `Update` → `SubmitForm(Form2)`|必須の顧客IDは○。紹介元・名寄せ・住所/郵便番号等は—。ステータス等の候補はハードコードで、SP全候補の文言・順序は未検証。顧客IDの文字列先頭取得採番は同時登録競合のリスク。|
|商談 / Opportunities|商談名 `Title`（文字列）、商談ID `OpportunityId`（文字列）、フェーズ `Phase`（選択肢、既定: 1.資料請求/問い合わせ）|取引先名（ルックアップ）、工事区分、担当営業、ヨミ管理（選択肢）、確度（数値）、完了予定日（日付）、希望時期・決定権者（選択肢）、金額（数値/通貨）、次回アクション、終了区分（既定: 進行中）、失注理由、契約日、顧客ID|`Screen2 > Form1`。取引先、商談名、フェーズ、工事区分、担当営業、確度、希望時期、決定権者、金額、次回アクションを `Form1.Updates`、`Button1` の `Patch(商談, Defaults(商談), Form1.Updates, {商談ID, 顧客ID})`|フェーズは○（後述）。必須3列は○。ヨミ管理、完了予定日、終了区分、失注理由、契約日は—。`Max(Filter(商談,...))` 採番は非委任・同時登録で重複し得る。決定権者の「その他（custom free text）」はSP選択肢への適合未検証。|
|物件 / 物件|物件ID `PropertyId`（文字列）、顧客ID(文字列) `CustomerCode`（文字列）、顧客（ルックアップ）、市区町村 `City`（文字列）|タイトル、住所、建物種別（選択肢）、延床面積、構法（選択肢）、戸数、保険、竣工年月日、築年帯（選択肢）、UA/Q値等、郵便番号、建物名、特記事項|`Screen1 > btnPropModalSave`。`Patch(物件, ..., {タイトル, 物件ID, 顧客:{Id,Value}, 顧客ID(文字列), 市区町村, 住所, 築年帯:{Value}, 竣工年月日, 特記事項})`|必須4列は○。今回、市区町村が必須なのに未入力でも Patch へ進む不一致を修正し、空欄時は `Set(varPropModalError, "市区町村を入力してください。")` で停止するようにした。建物種別等は—。築年帯は `Choices(物件.築年帯)` で動的参照、選択肢順はSP依存。|
|工事履歴 / 工事履歴|顧客ID(文字列)（文字列）、工事状況（選択肢）、工事履歴ID（文字列）、工事区分（選択肢）、顧客（ルックアップ）|タイトル、物件ID、担当者、工事種別、開始/完了日、金額、契約ID、発生元、物件（ルックアップ）|`Screen1` / 物件詳細のギャラリーで顧客ID・物件IDにより絞込|閲覧。アプリ内に登録フォーム、`Patch`、`SubmitForm` はないため、必須列の入力保存マッピングは機能欠落。|
|協力業者割当 / SubcontractAssignments|業者割当ID、物件（ルックアップ）、物件ID、工種（選択肢）、業者（ルックアップ）、業者ID|タイトル、顧客ID、詳細工種（選択肢）、仕様要約、工事（ルックアップ）、工事ID、割当日、保証メモ、RunId|`scrPropertyDetail` の割当モーダル。`Patch` で必須6列と任意列を `{Id,Value}` / `{Value}` の型で保存|必須列は○。`詳細工種` は候補外を「その他」に正規化するため、SPに「その他」が存在するか未検証。IDは文字列先頭取得採番で競合リスク。|
|業者マスタ / Vendors|業者ID、業者名、業者区分（選択肢）、ANDPAD ID（選択肢、既定: 無）、担当者又は代表|タイトル、取引先区分（選択肢）、主対応工種、電話/携帯、工種区分（選択肢）、インボイス、郵便番号、住所、メール、備考|`scrVendorRegister`。`Patch` で必須5列、任意列を保存。選択肢は `LookUp(Choices(...), Value=画面値)`|必須列は○。業者区分等の画面固定候補はSP全候補の文言・順序が未検証。`Max(ForAll(colVendorIdsRaw,...))` 採番はコレクション上の計算・同時登録で不安全。|
|設備メーカー仕様 / PropertyEquipment|設備ID、物件（ルックアップ）、物件ID、設備区分（選択肢）|タイトル、顧客ID、メーカー、仕様・型番、保証メモ、工事ID、メーカーマスタ（ルックアップ）、業者ID、RunId|`scrPropertyDetail` の設備モーダル。`Patch` で必須4列と顧客/工事/メーカー/仕様/保証を保存|必須列は○。設備区分は `Choices(設備メーカー仕様.設備区分)` で動的参照。IDは文字列先頭取得採番で競合リスク。|
|物件図面 / PropertyDrawings|（文書ライブラリ。アプリ側に必須入力フォームなし）|タイトル、物件ID、図面名、図面種別（選択肢）、説明、PropertyCode|物件詳細のギャラリーで表示・開く。アップロードはSharePoint画面を開く外部導線|閲覧/外部導線。アプリ内 `Patch`/`Update` はないため、登録マッピングは対象外。|
|商談区分マスタ / List2|タイトル、Category|SortOrder（数値）、IsActive（真偽、既定: true）|`scrMasterSettings`。ギャラリーを `Category` / `SortOrder` で表示、`Patch` でタイトル・Category・SortOrder・IsActiveを保存|必須列は○。`Category` は文字列の固定候補（フェーズ/工事区分/希望時期/決定権者）。並順の新規既定に `Max(Filter(...),SortOrder)` があり、委任限界を超えると重複順序の恐れ。今回データ変更は行っていない。|
|点検記録 / List3|タイトル、点検ID、物件（ルックアップ）、物件ID、点検種別（選択肢）、実施状況（選択肢、既定: 予定）|顧客ID、予定日、実施日、点検者、結果メモ、アフターサービスID、RunId|`scrPropertyDetail` の「点検・アフター」タブで `Filter(点検記録, 物件ID(文字列)=選択物件ID)`|閲覧。登録/更新画面・`Patch` はなく、必須列の入力保存マッピングは機能欠落。|

## 商談フェーズ（確定済み）

`Screen2 > Form1 > DataCardValue3.Items` は、SharePoint の単一選択肢と同じ表示名・順序で次の固定 `Table` を使用している。`Update = DataCardValue3.Selected`、フェーズ DataCard は必須であり、プレビューで7件を順番に確認済み（保存は実行していない）。

1. `1.資料請求/問い合わせ`
2. `2.初回接客`
3. `3.資金計画`
4. `4.土地提案/決定`
5. `5.プラン申込/概算見積り`
6. `6.プラン修正/本見積り`
7. `7.契約`

## 契約・アフター管理の全体検索結果

エクスポートした全画面・コントロール・データソースを検索した結果、契約管理の画面、導線、データソース、保存式は存在しない。アフター管理のデータソース、登録/更新画面、保存式も存在せず、`scrPropertyDetail` の「点検・アフター」は点検記録ギャラリーを読むだけである（フェーズ文言 `7.契約` は除外）。

|不足機能|必要な最小画面/マッピング|未実装とした根拠|
|---|---|---|
|契約管理|契約データソース接続後、契約ID、顧客/顧客ID、物件/物件ID、商談/商談ID、契約日、金額、状態を対象に表示・新規・編集画面とルックアップ型Patchを実装|契約リストの実スキーマが現アプリの接続定義に無く、仮定でデータソースや保存式を作るとSharePoint正を満たせない。|
|アフター管理|アフター管理データソース接続後、アフターサービスID、顧客・物件・契約の参照、受付/訪問/完了日、状態、内容、担当者を実スキーマに合わせて実装し、点検記録のアフターサービスIDと連係|現アプリには点検閲覧だけでアフター管理の接続・導線・保存先が無い。|

## 修正・公開・検証結果

|区分|内容|結果|
|---|---|---|
|修正済み|商談フェーズを7件のSharePoint正規値・表示順に統一|保存・公開済み。プレビューで候補順を確認。|
|修正済み|物件登録で必須 `市区町村` が空欄のまま `Patch` へ進む問題を停止条件で修正|Studio の数式エラーなしを確認して保存・公開操作済み。実データ保護のため、登録ボタンによるレコード作成テストは実施していない。|
|未修正|商談ID `OP-xxxx` の `Max(Filter(商談,...))`|非委任のため既定のデータ行上限より後の最大値を見落とし得る。並行登録では同じ番号を払い出すため、実データでは修正が必要。|
|未修正|顧客/物件/設備/割当/業者の文字列連番|`First(SortByColumns(...))` やローカル `Max` による採番で、並行登録時に競合し得る。|

## 商談IDの安全な移行案（データを変更せず提示）

SharePoint の組み込み `ID` はサーバー側で一意に払い出され、Power Apps の非委任 `Max` より安全である。推奨は、作成時は SharePoint に必要最小列だけを保存して戻り値の `ID` を使用し、表示用IDを `"OP-" & Text(作成レコード.ID, "000000")` とする方式である。

ただし現行では `商談ID` が必須で、作成前には組み込みIDを取得できない。そのため安全に実装するには、(a) 商談IDを必須解除し組み込みIDを主キー/表示キーへ移行、又は (b) Power Automate 等のサーバー側一意採番を採用し、作成前に安全な番号を返す設計が必要である。いずれもSharePointスキーマ又はフローの承認が必要なため、本検証アプリだけでは変更していない。

## 残る未検証事項とリスク

1. フェーズ以外の選択肢は接続メタデータで列型・既定値を確認したが、SharePoint 設定画面の候補全文・表示順までは列挙できていない。従って固定候補を使う顧客、業者、詳細工種、決定権者については「一致」と判定しない。
2. `Screen1` の顧客ギャラリーは `FirstN(..., 2000)`、商談コレクションは `ClearCollect(colDealsAll, 商談)` であり、件数が委任上限を超えると検索・関連商談表示が全件を対象にしない可能性がある。
3. 商談区分マスタの「フェーズ」は編集可能だが、商談登録画面のフェーズ候補はSharePoint正規値を固定しており、マスタを変えてもフェーズ入力候補には反映されない。マスタの直接更新は実データ変更に当たるため実行していない。

## 追補: 実SharePoint列設定で再照合した選択肢

2026-12-24 に `/_layouts/15/FldEdit.aspx?List={GUID}&Field={内部名}` を読み取り専用で開き、列名、候補の改行順、既定値を確認した。ラジオボタンの選択状態はアクセシビリティツリーで取得できないため、必須は接続メタデータの `required` と併記している。ここで「一致」は保存され得る候補値とその順で比較したもので、登録ボタンは押していない。

|リスト / 列|SharePointの候補（表示順）|既定値 / 必須|Power AppsのItems・保存|結果|
|---|---|---|---|---|
|顧客V1 / 顧客区分|個人、法人|既定なし / 任意|`Screen3 > ComboBox 顧客区分` は 個人、法人、`Form2.Update`|一致|
|顧客V1 / 顧客ステータス|OB、商談中、見込み、小口のみ|見込み / 任意|`Screen3 > ComboBox 顧客ステータス` は同順、`Form2.Update`|一致|
|顧客V1 / 顧客注意区分|故人、クレーマー、要注意|既定なし / 任意|`Screen3 > ComboBox 顧客注意区分` は同順、`Form2.Update`|一致|
|商談 / フェーズ|1.資料請求/問い合わせ、2.初回接客、3.資金計画、4.土地提案/決定、5.プラン申込/概算見積り、6.プラン修正/本見積り、7.契約|1.資料請求/問い合わせ / 必須|`Screen2 > DataCardValue3.Items` の固定Table、`Update=Selected`|一致・公開済み|
|物件 / 築年帯|築2年未満、2〜10年、10〜20年、20年以上、平成6年以前|既定なし / 任意|`Screen1 > ddPropAgeBand.Items=Choices(物件.築年帯)`、`Patch` は `{Value: Selected.Value}`|動的参照のため一致（候補はSP変更に追随）|
|業者マスタ / 業者区分|法人、個人事業主、未確認|既定なし / 必須|`scrVendorRegister > ddVendorType` の有効候補は同順。先頭の「（選択してください）」は入力検証用のUIプレースホルダーで保存対象外|保存候補は一致|
|業者マスタ / 取引先区分|協力業者、設備メーカー、建材・商社、その他|既定なし / 任意|`ddVendorRole` の有効候補は同順。先頭の「（未選択）」は保存対象外|保存候補は一致|
|業者マスタ / ANDPAD ID|有、無|無 / 必須|`ddVendorAndpad.Items` は 無、有。保存時は `LookUp(Choices(業者マスタ.'ANDPAD ID'), Value=_vAndpadVal)`|**順序不一致**。値の存在確認を経て保存されるため誤値書込みは防止されるが、UIはSPの表示順と異なる。|
|業者マスタ / 工種区分|解体、地質調査、仮設トイレ、ゴミ、基礎、電気、プレカット、配管、浄化槽、大工、仮設足場、レッカー、屋根、板金、サッシ、トップライト、シャッター、窓枠、住設機器、FRP、断熱、換気、建材、既製品建具、外壁、コーキング、塗装、クロス、左官・タイル、造付建具、照明器具、畳、クリーニング、外構、造園、カーポート、太陽光、造成、その他|既定なし / 任意|`colVendorTradeCatOptions` を利用する画面。今回のエクスポートからコレクション定義の完全列挙は得られなかった|**未確定**。Itemsの全候補・順をStudioで開いて同列と比較してから修正する。|

### ANDPAD ID順序差の安全な修正手順

2026-12-24 の再開時に、Studio の画面ナビゲーションとコントロール検索で `scrVendorRegister > conVendorScroll > conSec2Contact > ddVendorAndpad` を特定した。数式バーから現行 `Items = ["無", "有"]`、`Default = "無"`、数式エラーなしを再確認し、Power Platform CLI (`pac canvas download`) で取得した同時点の公開済み定義でも同じ式を確認した。保存式は `LookUp(Choices(業者マスタ.'ANDPAD ID'), Value = _vAndpadVal)` であり、候補の存在確認をして保存するため誤値の書込みは防止するが、表示順は不一致である。

数式エディターの自動操作は既存式に追記して構文エラーとなる挙動を示したため、誤式を保存せずブラウザーの再読み込み確認で破棄した。その後、Studio は「他のユーザーが編集のコントロールがあるため読み取り専用です」と表示して保存・公開操作が不能になった。従って `Items` を `["有", "無"]` に置換する変更、保存・公開、プレビューでの `有`→`無` の表示順証跡は**未実施**であり、編集ロックを解除したクリーンなStudioセッションでこの1件を再実行する必要がある。SharePoint、実データ、スキーマ、権限、本番、旧デモへの書込みはしていない。

## 契約・アフターを破綻なく実装する分割計画

現アプリの画面資産は `Screen1`（顧客・物件・商談・工事履歴の表示）、`Screen2`（商談登録）、`scrPropertyDetail`（設備・業者割当と点検記録の閲覧）、`scrVendorRegister`、`scrMasterSettings` のみである。契約のデータソース・画面・導線・保存式は存在せず、アフターも `scrPropertyDetail` の点検記録閲覧ギャラリー以外は存在しないため、単に2リストを接続するだけでは業務フローを完成できない。

|作業単位|既存資産の再利用|新規画面 / データマッピング|完了条件・依存|
|---|---|---|---|
|1. 読取スキーマ確定|`Screen1` の選択顧客・物件コンテキスト、既存の顧客/物件ルックアップ表現|契約リストの実在、内部名、必須、Choice全文、既定、Lookup参照先を読取。アフター管理も同様に確定|SharePointスキーマを変更せず接続定義だけを作る。契約リストが無ければ新設承認が前提。|
|2. 契約接続・一覧|`Screen1` の商談タブと物件選択|顧客→商談→契約の一覧。キーは商談ID/顧客ID(文字列)/物件ID(文字列)に加え、ルックアップが存在する場合は `{Id,Value}` を併記|商談から契約の紐付けが一意に追えること。キー未整備なら接続のみで保存を開始しない。|
|3. 契約登録/編集|`Form1` の必須判定、`Patch(..., Form.Updates, {...})` の構造|`scrContractDetail` と `frmContract`。契約ID、顧客/物件/商談、契約日、金額、状態を実スキーマどおりに入力。商談の終了区分/契約日と二重更新する場合は成功後の単一トランザクション設計を先に確定|実データ禁止下では必須未入力の停止・式エラーなし・プレビューだけを検証。|
|4. アフター接続・一覧|`scrPropertyDetail` の「点検・アフター」タブと点検記録の物件IDフィルター|`AfterService` 接続後、物件詳細にアフター一覧を追加。設計用リポジトリのアフター管理定義では必須がアフターID、顧客ID、物件ID、対応状況、種別、受付日、有償区分、対応要約であるため、実SPで同じことを確認してから使う|点検記録の `AfterServiceCode` とアフターIDの片方向参照を表示。実スキーマとの差があれば設計用定義を根拠に実装しない。|
|5. アフター登録/完了|既存の物件・顧客・工事履歴の選択結果|`scrAfterServiceDetail` と `frmAfterService`。顧客/物件/関連工事のキーとルックアップを同時保存。完了時に点検記録側を更新する要否は、二重書込み・失敗時不整合を避けるためPower Automate等のサーバー側処理を含め別設計|アフターの状態遷移と点検連携を、実データなしの必須検証で確認。|

設計用リポジトリの `tools/views_gen/fixtures/lists.json` にはアフター管理候補（対応状況: 未対応、調査中、手配中、対応中、完了、クローズ／種別: 定期点検、不具合・修繕、クレーム、保証請求、設備トラブル、その他／優先度: 高、中、低／有償区分: 無償、有償）がある。ただしこれは実SharePoint接続メタデータではないため、実装時は必ず作業単位1の実列設定を正とする。

## 商談ID: スキーマ変更なしで可能か

SharePointの組み込み `ID` は保存後にしか得られない一意値であり、現行の必須 `商談ID` を作成前に満たせない。そのため、Power Appsのみかつスキーマ変更なしで、非委任 `Max` と並行登録重複を完全に解消する方法はない。

スキーマを変えない代替は、既存の一意な連番払い出し用サーバー処理（Power Automate、Azure Function、Dataverse custom API等）が既に存在する場合に限り、作成前にその処理から `OP-xxxx` を取得してPatchすることだが、現アプリの接続・フロー定義には存在しない。新設する場合はフロー実行主体、排他制御、失敗時の番号欠番許容、監査ログを承認し、少なくともフロー接続作成の承認が必要である。これらが認められない場合の唯一の安全な選択は、競合し得る現行採番での実データ登録を停止し、組み込みIDを利用できるよう必須制約を変更する承認を得ることである。

---

## 最終追補（2026-12-24 10:30–10:48 JST）: 全選択肢列の完全照合・ANDPAD ID修正公開

### 実施方法（読み取り専用監査＋検証アプリのみ修正・公開）

1. SharePoint 検証サイト（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）に対し、読み取り専用 GET の REST API（`/_api/web/lists` および各リストの `/fields` スキーマ定義、`商談区分マスタ` の区分定義項目のみ）を実行し、接続済み全 10 リストの全 28 選択肢列（および未接続 CRM リストの選択肢列）の候補文字列・順序・既定値・必須・`FillInChoice` を全件取得した。顧客・業務レコードの取得および作成・更新・削除、スキーマ・権限・本番・旧デモへの変更は一切行っていない。
2. `pac canvas download` / `pac canvas unpack` により公開済みアプリ（`野島建設CRM_顧客カルテ_検証v01`, App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）の全 7 画面（`App` / `Screen1` / `Screen2` / `Screen3` / `scrPropertyDetail` / `scrVendorRegister` / `scrMasterSettings`）の `.fx.yaml` を展開し、全 28 選択肢列と 1 対 1 で突合した。
3. Power Apps Studio で編集ロックが自然解除されていること（`編集中`）を確認したうえで `ddVendorAndpad.Items` を修正し、App Checker・プレビュー確認後に検証アプリのみを保存・公開した。公開後に再度 `pac canvas download` / `unpack` を行い、公開版の実ソース差分を検証した。

### 全接続リスト（10リスト）・全選択肢列（28列）照合完了表

| # | リスト / 列（内部名） | SharePoint 実定義（表示順） | 既定値 / 必須 / FillIn | Power Apps 実装（画面・コントロール・Items/保存） | 判定 |
|---|---|---|---|---|---|
| 1 | 顧客V1 / 顧客区分 (`CustomerType`) | 個人、法人 | なし / 任意 / 不可 | `Screen3 > Form2 > ComboBox1`: 固定 `Table`（同順）、`Update=Selected` | 一致 |
| 2 | 顧客V1 / 顧客ステータス (`CustomerStatus`) | OB、商談中、見込み、小口のみ | 見込み / 任意 / 不可 | `Screen3 > Form2 > ComboBox1_1`: 固定 `Table`（同順）、新規既定 `見込み`、`Update=Selected` | 一致 |
| 3 | 顧客V1 / 名寄せ状態 (`DedupState`) | 通常、重複候補、統合済 | 通常 / 任意 / 不可 | アプリ未扱い（新規作成時は SP 既定 `通常` が適用） | 対象外（未扱い） |
| 4 | 顧客V1 / 契約済フラグ (`ContractedFlag`) | 契約済、未契約 | なし / 任意 / 不可 | アプリ未扱い | 対象外（未扱い） |
| 5 | 顧客V1 / 顧客注意区分 (`CustomerAlert`) | 故人、クレーマー、要注意 | なし（空） / 任意 / 不可 | `Screen3 > Form2 > ComboBox1_2`: 固定 `Table`（同順）、`Update=Selected` | 一致 |
| 6 | 商談 / フェーズ (`Phase`) | 1.資料請求/問い合わせ、2.初回接客、3.資金計画、4.土地提案/決定、5.プラン申込/概算見積り、6.プラン修正/本見積り、7.契約 | 1.資料請求/問い合わせ / 必須 / 可 | `Screen2 > Form1 > DataCardValue3`: 固定 `Table`（同順）、`Required=true`、`Update=Selected` | 一致・公開済み |
| 7 | 商談 / 工事区分 (`WorkCategory`) | 新築工事、増改築工事、大規模リノベーション、その他 | なし / 任意 / 可 | `Screen2 > Form1 > DataCardValue4`: 固定 `Table`（SP 正規 4 択・同順、`IsSearchable=false`）、`Update=Selected`（v51 で `商談区分マスタ` 参照から統一） | **修正・公開済み（v51）** |
| 8 | 商談 / ヨミ管理 (`YomiRank`) | A、B、C、D、未設定 | なし / 任意 / 不可 | アプリ未扱い | 対象外（未扱い） |
| 9 | 商談 / 希望時期 (`DesiredTiming`) | 半年以内、1年以内、2年以内、未定 | なし / 任意 / 可 | `Screen2 > Form1 > DataCardValue8`: 固定 `Table`（SP 正規 4 択・同順、`IsSearchable=false`）、`Update=Selected`（v51 で `商談区分マスタ` 参照から統一） | **修正・公開済み（v51）** |
| 10 | 商談 / 決定権者 (`DecisionMaker`) | 本人、妻、夫、夫婦、親族、法人代表、その他 | なし / 任意 / 可 | `Screen2 > Form1 > DataCardValue9`: 固定 `Table`（SP 正規 7 択・同順、`IsSearchable=false`）。`Update` の「その他（自由入力）」合成および `TextInput1.Visible` 連動を維持（v51 で統一） | **修正・公開済み（v51）** |
| 11 | 商談 / 終了区分 (`Outcome`) | 進行中、成約、失注、契約解除 | 進行中 / 任意 / 不可 | アプリ未扱い（新規作成時は SP 既定 `進行中` が適用） | 対象外（未扱い） |
| 12 | 物件 / 建物種別 (`BuildingType`) | 戸建て、店舗、その他 | なし / 任意 / 不可 | アプリ未扱い | 対象外（未扱い） |
| 13 | 物件 / 築年帯 (`BuiltAgeBand`) | 築2年未満、2〜10年、10〜20年、20年以上、平成6年以前 | なし / 任意 / 不可 | `Screen1 > ddPropAgeBand`: `Choices(物件.築年帯)` 動的参照、`Patch` で `{Value: Selected.Value}` | 一致（動的参照） |
| 14 | 物件 / 工法 (`ConstructionMethod`) | 内断熱、外断熱、W断熱、その他 | なし / 任意 / 不可 | `scrPropertyDetail` で `varSelectedProperty.工法.Value` を表示のみ | 閲覧のみ |
| 15 | 工事履歴 / 工事区分 (`WorkClass`) | 通常、小口 | なし / 必須 / 不可 | `Screen1` / `scrPropertyDetail` ギャラリーで表示のみ | 閲覧のみ |
| 16 | 工事履歴 / 工種 (`WorkType`) | 外壁・屋根、内装リフォーム、水回り、増改築、設備、補修・点検、その他、新築 | なし / 任意 / 不可 | `Screen1` / `scrPropertyDetail` ギャラリーで表示のみ | 閲覧のみ |
| 17 | 工事履歴 / 工事状況 (`WorkStatus`) | 図面確定、建築確認申請許可済み、デザイナー打合せ完了、発注会完了、着工、上棟、大工完了、引き渡し | なし / 必須 / 不可 | `Screen1` / `scrPropertyDetail` ギャラリーで表示のみ | 閲覧のみ |
| 18 | 工事履歴 / 登録元 (`Source`) | システム入力、過去取込 | なし / 任意 / 不可 | アプリ未扱い | 対象外（未扱い） |
| 19 | 協力業者割当 / 工種 (`TradeCategory`) | 解体、地質調査、仮設、基礎、電気、配管、大工、屋根、サッシ、住設、外壁、塗装、内装、外構、造園、太陽光、その他、FRP、断熱、換気、建材（21件） | なし / 必須 / 不可 | フィルター `ddFilterTrade` は `Choices(協力業者割当.工種)` 動的参照。保存 `ddAssignTrade`（`colTradeBase`＋`その他`）が生成する全 21 種が SP 全 21 種と完全一致 | 一致 |
| 20 | 協力業者割当 / 詳細工種 (`TradeSubcategory`) | 解体、地質調査、仮設トイレ、ゴミ、基礎、電気、プレカット、配管、浄化槽、大工、仮設足場、レッカー、屋根、板金、サッシ、トップライト、シャッター、窓枠、住設機器、FRP、断熱、換気、建材、既製品建具、外壁、コーキング、塗装、クロス、左官・タイル、造付建具、照明器具、畳、クリーニング、外構、造園、カーポート、太陽光、造成、その他（39件） | なし / 任意 / 不可 | `scrPropertyDetail.OnVisible` の `colTradeBase`（38工種）＋動的補完＋`その他`（計 39 件）が SP 39 件と文言・順序ともに完全一致。候補外フォールバック先 `"その他"` の実在も確定 | 一致 |
| 21 | 業者マスタ / 業者区分 (`VendorType`) | 法人、個人事業主、未確認 | なし / 必須 / 不可 | `scrVendorRegister > ddVendorType`: `["（選択してください）", "法人", "個人事業主", "未確認"]`、未選択停止チェックあり、保存時 `LookUp(Choices(...))` | 一致（先頭プレースホルダー除外） |
| 22 | 業者マスタ / ANDPAD ID (`Status`) | 有、無 | 無 / 必須 / 不可 | `scrVendorRegister > conVendorScroll > conSec2Contact > ddVendorAndpad`: 今回 `Items` を `["無", "有"]` → `["有", "無"]` に修正（`Default = "無"` は SP 既定と一致のため維持）。保存時 `LookUp(Choices(...))` | **修正・公開済み（v47）** |
| 23 | 業者マスタ / 取引先区分 (`VendorRole`) | 協力業者、設備メーカー、建材・商社、その他 | なし / 任意 / 不可 | `scrVendorRegister > ddVendorRole`: `["（未選択）", "協力業者", "設備メーカー", "建材・商社", "その他"]`、保存時 `"（未選択）"`→`Blank()`。初期表示は `Coalesce(varVendorRolePreset, "協力業者")` | 一致（先頭プレースホルダー除外） |
| 24 | 業者マスタ / 工種区分 (`VendorTradeCategory`) | 解体、地質調査、…、造成、その他（39件、詳細工種と同一） | なし / 任意 / 不可 | `scrVendorRegister.OnVisible` で `colVendorTradeCatOptions` に `{"（未選択）"}`＋`Choices(業者マスタ.工種区分)` を動的格納し `ddVendorTradeCat.Items` に設定（前回の「未確定」を解消） | 一致（動的参照） |
| 25 | 設備メーカー仕様 / 設備区分 (`EquipmentCategory`) | キッチン、UB、トイレ、洗面台、エコキュート、エアコン、その他 | なし / 必須 / 不可 | `scrPropertyDetail > ddEquipCat`: `Choices(設備メーカー仕様.設備区分)` 動的参照、`ddFilterEquipCat` も動的参照 | 一致（動的参照） |
| 26 | 物件図面 / 図面区分 (`DrawingCategory`) | 平面図、立面図、断面図、配置図、設備図、詳細図、その他 | なし / 任意 / 不可 | `scrPropertyDetail` 図面ギャラリーで表示のみ（アップロードは SharePoint 外部導線） | 閲覧のみ |
| 27 | 点検記録 / 点検種別 (`InspectionType`) | 3ヶ月点検、6ヶ月点検、12ヶ月点検、2年点検、3年点検、4年点検、最終巡回、クレーム、1ヶ月点検、5年点検、10年点検 | なし / 必須 / 不可 | `scrPropertyDetail`「点検・アフター」タブで表示のみ（`"クレーム"` 判定式あり、SP 候補に `"クレーム"` 実在を確認） | 閲覧のみ |
| 28 | 点検記録 / 実施状況 (`InspectionStatus`) | 予定、実施済、未実施、対象外 | 予定 / 必須 / 不可 | `scrPropertyDetail`「点検・アフター」タブで表示のみ | 閲覧のみ |

> 注: `商談区分マスタ`（`List2`）には SharePoint Choice 列は存在しない（`Category` は Text 列で、`scrMasterSettings > drpMsCategory` が `["フェーズ", "工事区分", "希望時期", "決定権者"]` を固定選択）。  
> ※1: 商談の `工事区分`・`希望時期`・`決定権者` は `scrMasterSettings`（管理者用マスタ設定画面）で管理する `商談区分マスタ` リストと連動しており、SharePoint 側 3 列とも `FillInChoice = true` が設定されている。Power Apps 側を一方的に SharePoint 固定候補へ切り替えると `scrMasterSettings` の運用設計を完全に無効化するため、本タスクでは変更せず残課題として明記した。

### ANDPAD ID 修正・検証・公開の証跡

- **編集ロック確認**: 2026-12-24 10:34 JST に Power Apps Studio で対象アプリを開き、ロックが自然解除され `(編集中)` 状態であることを確認した。前回セッションの未公開自動保存下書き（バージョン 46、`2026/12/24 9:28:04`）では `ddVendorAndpad.Items` に追記ミスによる構文エラー式 `["有", "無"]["無", "有"]` が残っていたため、全選択削除のうえ `["有", "無"]` に正確に置換した（`Default = "無"` は変更なし）。
- **App Checker 確認結果**:
  - 修正対象画面 `scrVendorRegister`（`ddVendorAndpad` 含む）: **数式エラー 0件・警告 0件**（数式バー表示「数式エラーはありません」、データ型 `Table`）。
  - アプリ全体の App Checker 内訳（本タスク以前からの既存項目）:
    - 既存数式エラー **7件**: すべて `scrPropertyDetail > lblDrawingsEmpty.Text` 由来（バージョン 45 以前から既存していた JSON コントロール定義断片の混入によるもの。本タスク対象外のため未変更）。
    - 既存委任警告 **7件**: `scrPropertyDetail` 2件（`lblInspHeader.Text` / `lblInspEmpty.Visible` の `CountRows`）、`Screen2` 1件（`Button1.OnSelect` の `Max`）、`scrMasterSettings` 4件（`txtMsSort.Default` の `Max`、`btnMsSave.OnSelect` の `ID`/`LookUp`）。
- **プレビュー検証証跡**:
  - Studio プレビュー（F5）で `scrVendorRegister` を表示し、`ANDPAD ID` ドロップダウン（`ddVendorAndpad`）の初期選択値が `無`、展開時の候補リストが **1番目 `有` → 2番目 `無`** の順で表示されることを確認した（登録ボタンは未押下、実データ未変更）。
- **保存・公開バージョンおよび時刻（検証アプリのみ）**:
  - 対象アプリ: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）
  - 公開バージョン: **バージョン 47**（変更済み `2026/12/24 10:46:08` JST、公開完了通知 `2026/12/24 10:47:22` JST、Power Apps リリース `3.26121.9`、バージョン一覧で **`ライブ`** を確認）
  - 公開後の実ソース差分検証: 公開直後に `pac canvas download` / `pac canvas unpack` で取得した公開版 `.fx.yaml` を修正前（バージョン 45）と比較し、`scrVendorRegister.fx.yaml` の `ddVendorAndpad.Items` が `=["無", "有"]` → `=["有", "無"]` に更新され、他 6 画面に差分がないことを確認した。

### 残課題と次アクション提案（スキーマ・データ・機能新設は未実施）

1. **商談 3 列（`工事区分`・`希望時期`・`決定権者`）のマスタ運用方針決定**:
   - 現状は SharePoint Choice 定義と `商談区分マスタ` の候補文言・件数が一致しておらず（`工事区分` は SP 4択 vs マスタ 5択、`希望時期` は SP 4択 vs マスタ 5択、`決定権者` は SP 7択 vs マスタ 5択）、さらに `商談区分マスタ` 内の `フェーズ`（旧 `営業1〜6`）も残存している。
   - 特に `工事区分`（`WorkCategory`）は商談→工事遷移仕様の分岐キーとなるため、① SharePoint Choice を正として `商談区分マスタ` データまたは `Screen2` 式（`Choices(商談.<列>)`）を統一するか、② 業務で使う候補体系を確定し SharePoint・`商談区分マスタ`・遷移仕様を一括整合させるかの承認が必要。
2. **既存数式エラー（`scrPropertyDetail > lblDrawingsEmpty.Text` の 7 件）の修復**:
   - 図面 0 件時の空表示ラベルに JSON 文字列が誤混入しているため、別タスクで通常の表示テキスト（例: `"この物件の図面はまだ登録されていません。"`）へ修復することを推奨。
3. **契約・アフター管理の未接続・未実装**:
   - 今回の SharePoint 全リスト棚卸しにより、`nojima-crm-sandbox` に **契約リストは未存在**であることを確定した。
   - 一方、**`アフター管理`（`AfterService`, GUID: `6d279634-c169-4acd-9e54-212dd861bd5a`）は実在**するがアプリ未接続。実 SharePoint の選択肢列 5 列は次のとおりであり、設計用 fixture（`tools/views_gen/fixtures/lists.json`）とは一部文言が異なるため、接続実装時は必ず実 SharePoint 定義を正とすること:
     - `対応状況` (`Status`, 必須, 既定 `未対応`): `未対応`, `返事待ち（見積り提示済）`, `手配済み（工事中、手配中）`, `完了（入金済）`, `期限超過`
     - `種別` (`Category`, 必須): `定期点検`, `不具合・修繕`, `クレーム`, `保証請求`, `設備トラブル`, `その他`
     - `優先度` (`Priority`, 任意, 既定 `中`): `高`, `中`, `低`
     - `保証種別` (`WarrantyType`, 任意): `火災`, `10年設備`, `20年長期`, `シロアリ`, `対象外`
     - `有償区分` (`IsBillable`, 必須, 既定 `無償`): `無償`, `有償発展`
4. **商談 ID の非委任 `Max` 採番および文字列連番の並行競合リスク**:
   - `Screen2 > Button1.OnSelect` の `Max(Filter(商談, StartsWith(商談ID, "OP-")), ...)` は App Checker でも委任警告が出ており、データ行上限超過時の見落とし・並行登録重複リスクがある。`商談ID` の必須解除＋SharePoint 組み込み `ID` 活用、または Power Automate によるサーバー側排他採番への移行を別承認タスクで進める必要がある。
5. **委任上限に関する既存リスク**:
   - `Screen1` の顧客ギャラリー（`FirstN(..., 2000)`）・商談コレクション（`ClearCollect(colDealsAll, 商談)`）および `scrPropertyDetail` / `scrMasterSettings` の既存委任警告（計 7 件）についても、データ件数増加に備えた委任対応計画が望ましい。

---

## 最終追補2（2026-12-24 11:13–11:34 JST）: 商談3列のSP正規Choice統一・`lblDrawingsEmpty.Text` 修復公開（v51）

オーナー承認（SharePoint 基準で Power Apps を統一＋既存エラー 7 件修復）に基づき、検証アプリ `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）のみを対象に以下 2 件を修正・検証・公開した。SharePoint スキーマ・`商談区分マスタ` を含む実データ・権限・本番・旧デモへの変更は一切行っていない。

### 修正内容（修正前 → 修正後）

| 対象 | コントロール / プロパティ | 修正前（v47） | 修正後（v51） | 補足 |
|---|---|---|---|---|
| 1a. 商談・工事区分 | `Screen2 > Form1 > 工事区分_DataCard1 > DataCardValue4` (`Items` / `IsSearchable`) | `ForAll(Sort(Filter(商談区分マスタ, Category = "工事区分", IsActive = true), SortOrder), {Value: Title})`（実行時 5 択: 新築/リフォーム/修繕・補修/小口工事/その他） | `Table({Value: "新築工事"}, {Value: "増改築工事"}, {Value: "大規模リノベーション"}, {Value: "その他"})` / `IsSearchable: =false` | SP 正規 4 択・同順。`Choices([@商談].工事区分)` では SP の `FillInChoice=true` により過去の自由値（`"リフォーム"` 等）が混入するため、`フェーズ`（`DataCardValue3`）と同じ正規値 `Table` 形式を採用。 |
| 1b. 商談・希望時期 | `Screen2 > Form1 > 希望時期_DataCard1 > DataCardValue8` (`Items` / `IsSearchable`) | `ForAll(Sort(Filter(商談区分マスタ, Category = "希望時期", IsActive = true), SortOrder), {Value: Title})`（実行時 5 択: 1〜3ヶ月以内/3〜6ヶ月以内/6ヶ月〜1年/1年以上/未定） | `Table({Value: "半年以内"}, {Value: "1年以内"}, {Value: "2年以内"}, {Value: "未定"})` / `IsSearchable: =false` | SP 正規 4 択・同順。`Choices([@商談].希望時期)` では過去の自由値（`"3〜6ヶ月以内"`）が混入するため正規値 `Table` 形式を採用。 |
| 1c. 商談・決定権者 | `Screen2 > Form1 > 決定権者_DataCard1 > DataCardValue9` (`Items` / `IsSearchable`) | `ForAll(Sort(Filter(商談区分マスタ, Category = "決定権者", IsActive = true), SortOrder), {Value: Title})`（実行時 5 択: 本人/配偶者/両親/夫婦共同/その他） | `Table({Value: "本人"}, {Value: "妻"}, {Value: "夫"}, {Value: "夫婦"}, {Value: "親族"}, {Value: "法人代表"}, {Value: "その他"})` / `IsSearchable: =false` | SP 正規 7 択・同順。既存の `TextInput1.Visible = DataCardValue9.Selected.Value = "その他"` および `決定権者_DataCard1.Update` の「その他（自由入力）」合成式をそのまま維持。 |
| 2. 既存数式エラー 7 件修復 | `scrPropertyDetail > lblDrawingsEmpty.Text` | `[{"btnTabInspection": ...}]`（コントロール定義 JSON 断片の誤混入により構文エラー 7 件発生） | `"この物件の施工図面はまだ登録されていません。"` | 点検タブ関連コントロール（`btnTabInspection`/`lblInspHeader`/`galPropInspection`/`lblInspEmpty`）は既に別コントロールとして正常配置済みであることを確認のうえ、空表示ラベル文言を `lblInspEmpty` と統一した表現へ修復。 |

> 技術メモ: クラシック ComboBox の `IsSearchable = true` のまま `Items` を差し替えると内部の `SearchItems` が旧参照のまま残るため、今回 3 列とも `IsSearchable = false`（4〜7 件の選択肢一覧を `Items` から直接描画、`SearchItems: =[]`）へ揃えた。なお `DefaultSelectedItems = Parent.Default`、`Update` 式（`DataCardValue4.Selected` / `DataCardValue8.Selected` / `決定権者_DataCard1.Update`）、および `Button1.OnSelect` の `Patch(商談, Defaults(商談), Form1.Updates, ...)` はすべて型一致・エラー 0 を確認済み。

### App Checker・プレビュー・公開・差分検証の証跡

- **App Checker 結果（アプリ全体）**:
  - **数式エラー: 0 件**（修正前の `scrPropertyDetail > lblDrawingsEmpty.Text` 由来エラー 7 件を完全解消し、エラーカテゴリ自体が 0 件）。
  - 既存委任警告: **7 件**（スコープ外のため未変更。内訳: `scrPropertyDetail` 2 件［`lblInspHeader.Text` / `lblInspEmpty.Visible`］、`Screen2` 1 件［`Button1.OnSelect` の `Max`］、`scrMasterSettings` 4 件［`txtMsSort.Default` / `btnMsSave.OnSelect`］）。
- **プレビュー検証証跡（登録ボタン未押下・実データ変更なし）**:
  - `Screen2`（商談登録）:
    - `工事区分`: `新築工事` → `増改築工事` → `大規模リノベーション` → `その他`（4 件、SP 正規順完全一致、過去 FillIn 値なし）。
    - `希望時期`: `半年以内` → `1年以内` → `2年以内` → `未定`（4 件、SP 正規順完全一致、過去 FillIn 値なし）。
    - `決定権者`: `本人` → `妻` → `夫` → `夫婦` → `親族` → `法人代表` → `その他`（7 件、SP 正規順完全一致）。さらに `"その他"` 選択時に自由記入欄 `TextInput1`（`"「その他」の内容を入力"`）が表示されることを確認。
  - `scrPropertyDetail`（物件詳細）:
    - 施工図面 0 件の物件（`B0032`）で `施工図面（0件）` の下に `"この物件の施工図面はまだ登録されていません。"` が正常表示され、`点検・アフター` タブも影響なく存在することを確認。
- **保存・公開バージョンと時刻（検証アプリのみ）**:
  - 対象アプリ: `野島建設CRM_顧客カルテ_検証v01`（App ID: `10158858-4777-463e-9f0d-d21a582b28d3`）
  - 公開バージョン: **バージョン 51**（変更済み `2026/12/24 11:32:17` JST、公開完了通知 `2026/12/24 11:33:26` JST、Power Apps リリース `3.26121.9`、バージョン一覧で **`ライブ`** 確認済み）。
- **公開後の `pac canvas download` 差分検証**:
  - 公開直後に `pac canvas download` / `unpack` でライブ版を取得し v47 と全 7 画面を diff 検証した結果、変更は `Screen2.fx.yaml`（`DataCardValue4` / `DataCardValue8` / `DataCardValue9` の `Items`・`IsSearchable`・`SearchItems`）および `scrPropertyDetail.fx.yaml`（`lblDrawingsEmpty.Text`）のみであり、他 5 画面（`App` / `Screen1` / `Screen3` / `scrMasterSettings` / `scrVendorRegister`）は完全無変更であることを確認。
- **編集ロック解放確認**:
  - 公開・バージョン確認後、Power Apps Studio の編集タブを離脱（`about:blank` 遷移）し、編集ロックを残さない状態で完了した（直後の Item #253 編集作業で競合しない状態）。

### 本ステップ完了後の残課題

1. **契約・アフター管理の接続・実装**（次ステップ Item #253 で物件詳細からのアフター登録に着手予定。契約リストは `nojima-crm-sandbox` に未存在）。
2. **`商談区分マスタ`（`scrMasterSettings`）の今後の整理**: 商談の `フェーズ`・`工事区分`・`希望時期`・`決定権者` すべてが SharePoint 正規 Choice 基準の `Table` へ統一されたため、`scrMasterSettings` の扱い（廃止または SharePoint Choice 側との整合・再設計）を別途検討。
3. **商談 ID の非委任 `Max` 採番・文字列連番競合リスクおよび既存委任警告 7 件の解消**。
