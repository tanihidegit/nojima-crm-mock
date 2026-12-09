# 顧客データ拡充クロスウォーク（LOW・オフライン設計）

この設計は令和5年度ワークブックの全78列を候補源とし、`CustomersV1`、`Properties`、`WorkHistory`、`Vendors`、`SubcontractAssignments`、`PropertyEquipment` の6リストへ変換する案である。対象外・見出しなし列は隔離し、実値を推測・出力しない。実運用前に列見出しとHIGH側リスト契約を照合し、列位置を固定する。

## 78列の対応とルール

|列|見出し・領域|行先|変換|
|---|---|---|---|
|A/B/L/N/BL/BZ|無見出し6列|なし|意味を推測せず未使用。内容はログにも出さない|
|1顧客基本|氏名・顧客名|CustomersV1.Title / NameNormalized|既存XW1キー生成と既存変換を維持。正規化名はNFKC、空白圧縮、casefold|
|連絡先|郵便番号|CustomersV1.PostalCode|文字列として保持、NFKC、空白除去、数字7桁を`NNN-NNNN`に正規化。先頭ゼロ保持、不一致は隔離|
|連絡先|住所|CustomersV1.Address / Properties.StreetAddress|住所全文をAddressへ。Areaは既存の市区町村抽出のみ。物件住所の正規化住所は判定できない場合空欄|
|連絡先|電話・携帯|CustomersV1.Phone / MobilePhone|NFKC、数字・先頭+・内線を安全に扱えない場合要確認。表示形式を推測しない|
|連絡先|備考|CustomersV1.CustomerNotes|原文候補として移送する設計だが、dry-runは件数のみ|
|完成・契約根拠|完成年月日、明示的契約状態|CustomersV1.ContractedFlag|Choice `契約済` / `未契約`、required=false、indexed=true。完成年月日は候補根拠として人手確認。完成日だけから契約済を自動推定しない。根拠なし・矛盾時は空欄|
|物件|郵便番号・住所・建物名|Properties.PostalCode / StreetAddress / AddressNormalized / BuildingName|PostalCode規則を適用。住所重複統合は人手承認までしない|
|性能|玄関向・工法・保険・特記事項|Properties.EntranceDirection / ConstructionMethod / InsuranceInfo / PropertyNotes|語句の推測置換をせず原列対応、dry-runでは非空件数のみ|
|性能|延床面積・UA値・Q値・AC換算値・SR台数|Properties.TotalFloorAreaTsubo / UaValue / QValue / AcConversionValue / SrUnitCount|NFKC、桁区切り・既知単位除去後に有限の非負数のみ受理。曖昧値、範囲、単位不明、負数は隔離し値を出さない|
|工事|工事日・工事名・工事状況等|WorkHistory|既存12列のマッピングを維持。契約金額をWorkHistory.Amountへ入れない。Amountは売上計上額として別の根拠データがある場合だけ設定|
|協力業者|工種列の業者候補|Vendors / SubcontractAssignments|列見出しでTradeSubcategoryを決定し、複数業者セルを分割。業者名の名寄せはNFKC・空白正規化後の候補提示まで。法人格除去や同一業者統合はしない|
|設備|キッチン・UB・トイレ・洗面台・エコキュート・エアコン・その他のメーカー/仕様|PropertyEquipment|各カテゴリについてメーカーまたは仕様がある場合に候補レコード。メーカー候補の同一性を自動統合しない|
|残余|その他の見出し付き列|未確定隔離|意味と所有者が確定するまでリストへ書かない|

上表は意味ベースの全78列クロスウォークであり、A/B/L/N/BL/BZの未見出し列を含む。列挿入・結合セルで位置が変わり得るため、本設計の実装は見出しベースで認識し、固定列位置を仮定しない。未認識の見出しはカウント対象外とする。

## リスト契約・キー

`CustomersV1` は既存14列を保持し、`PostalCode`, `Address`, `Phone`, `MobilePhone`, `CustomerNotes`, `ContractedFlag`, `ReferredByCustomerId` を追加する。`Properties` は既存12列（PostalCode, StreetAddress, AddressNormalized, BuildingNameを含む）に `EntranceDirection`, `TotalFloorAreaTsubo`, `ConstructionMethod`, `UaValue`, `QValue`, `AcConversionValue`, `SrUnitCount`, `InsuranceInfo`, `PropertyNotes` を追加する。`Vendors` は既存5列に `VendorRole`（協力業者/設備メーカー/建材・商社/その他）, `MainTrades`, `ContactPerson`, `Phone`, `Email`, `Notes` を追加する。

`SubcontractAssignments` は既存10列、21択TradeCategory、39択TradeSubcategory（38工種＋その他）、CustomerCode、WarrantyNote、RunId。`PropertyEquipment` はEquipmentId, Property, PropertyCode, CustomerCode, WorkCode, EquipmentCategory（キッチン/UB/トイレ/洗面台/エコキュート/エアコン/その他）, Manufacturer, Vendor, VendorCode, ModelSpec, WarrantyNote, RunId。

業務IDは `contract.py` のキー契約に合わせ、顧客 `C{:04d}`、物件 `B{:04d}`、業者 `V{:04d}`、協力業者割当 `SA-{:04d}`、設備 `EQ-{:04d}` を使う。各リストの既存最大番号に1を加えて採番し、初期番号はそれぞれC1001、B0001、V0001、SA-0001、EQ-0001。顧客の元行照合キーは `excel_dry_run._convert_row()` が作る不透明な `XW1-<20HEX>` とし、`CustomerImportLedger.SourceRowKey` にだけ保持する。再実行ではSourceRowKeyと台帳のTargetCustomerIdLookupIdから同じ顧客を特定する。計画時にバックアップを指定すれば、そのスナップショットから既存最大番号と既存の複合キーを読み、適用時と同じIDを予定表示する。

既存の `CustomersV1` / `Properties` でRunIdが空/Noneのベースライン行は、台帳の有無にかかわらず保護対象とし、PATCH/DELETEおよび既存IDを使う関連レコード作成を拒否する。台帳が指す顧客もRunIdが空なら書き込み前に拒否する。顧客の再実行照合は `CustomerImportLedger.SourceRowKey` と `TargetCustomerIdLookupId` を使い、failed/pending等の未解決行はfail-closedとする。新規採番IDが既存IDと衝突した場合も書き込み前に拒否する。物件は対象顧客コード、業者はVendorNameNormalized、割当は(PropertyCode, TradeSubcategory, VendorCode)、設備は(PropertyCode, EquipmentCategory)で再利用判定する。

Titleは顧客名をそのまま保存する。物件は氏名末尾に「様邸」を付け、すでに「様」なら「邸」だけを補う。割当は「物件タイトル / 工種 / 業者名」、設備は「物件タイトル / 設備カテゴリ」とし、255文字を上限とする。これらのタイトル・氏名・住所・電話・業者名・メーカー名は計画、バックアップ要約、適用結果の標準出力には含めない。

## 38工種と正式21択分類

`TradeCategory` の選択肢はHIGH schema契約と一致する21択である: `解体`, `地質調査`, `仮設`, `基礎`, `電気`, `配管`, `大工`, `屋根`, `サッシ`, `住設`, `外壁`, `塗装`, `内装`, `外構`, `造園`, `太陽光`, `その他`, `FRP`, `断熱`, `換気`, `建材`。

|TradeSubcategory|TradeCategory|TradeSubcategory|TradeCategory|
|---|---|---|---|
|解体|解体|地質調査|地質調査|
|仮設トイレ|仮設|ゴミ|仮設|
|基礎|基礎|電気|電気|
|プレカット|大工|配管|配管|
|浄化槽|配管|大工|大工|
|仮設足場|仮設|レッカー|仮設|
|屋根|屋根|板金|屋根|
|サッシ|サッシ|トップライト|サッシ|
|シャッター|サッシ|窓枠|サッシ|
|住設機器|住設|FRP|FRP|
|断熱|断熱|換気|換気|
|建材|建材|既製品建具|内装|
|外壁|外壁|コーキング|外壁|
|塗装|塗装|クロス|内装|
|左官・タイル|内装|造付建具|内装|
|照明器具|電気|畳|内装|
|クリーニング|内装|外構|外構|
|造園|造園|カーポート|外構|
|太陽光|太陽光|造成|外構|

現場のS〜BD列は連続する38工種ブロックとして列見出しを検証し、NFKC、長音・半角カナ等を正規化した上で規定順の38工種へ対応づける。ルビ等の付加表記で見出し文字列が一致しない列も、38列ブロック全体を検出して欠落させない。複数候補ウィンドウが同点の場合は先頭位置を採用し、マッチ列が閾値未満ならマッピングせず隔離する。セル内の区切りは `・`, `/`, `／`, `,`, `、`, 改行。分割後の空要素は無視し、未知値・不確実な表記は隔離。業者名の表記ゆれ統合は人手承認が必要。1セルに複数業者がある場合は業者候補ごとに割当候補を作る。

## オフライン dry-run 安全性

`python -m tools.customer_import.enriched_dry_run --workbook <path>` は読み取り専用で、標準出力へ集計JSONのみを出す。氏名・住所・金額・備考・業者名・メーカー名・仕様・セル値を出力せず、失敗時も固定エラーコードのみ。集計項目は顧客総行/変換可能/隔離/連絡先非空数、物件性能の数値成功/要確認と文字列非空数、業者候補数/分割件数/割当見積/21分類・38詳細別件数、設備カテゴリ別予定数とメーカー/仕様有無、ユニークメーカー候補数。

`ContractedFlag` はChoiceの定義値のみを許容し、実データdry-runでは値を出力しない。JSON生成後にキー・値が許可スキーマ/カテゴリ/整数だけであることを検査する。合成78列のテストのみで変換、正規化、隔離、分割、設備抽出と漏えい防止を検証する。外部接続、SharePoint/M365/Graph、書き込み・出力ファイル保存は行わない。

## 段階投入ツール `sp_enriched_apply.py`

`plan` はオフラインで入力ハッシュ、件数、業務連番IDのみを表示し、PIIを出力しない。例: `python -m tools.customer_import.sp_enriched_apply plan --workbook <xlsx> --run-id <run-id> --limit 5 --backup-file <private-backup.json>`。`--backup-file` は任意で、省略時はC1001/B0001/V0001/SA-0001/EQ-0001から予定する。業者の法人格が明示されない場合は既定で `vendor_type_review` に隔離される。`--default-vendor-type "法人"` または `--default-vendor-type "個人事業主"` を明示した計画だけ登録候補に含める。Item #172 方針を使う場合は `--vendor-policy unconfirmed` を明示し、法人格なし業者を `VendorType="未確認"` で取り込む。ライブ適用では Vendors の選択肢に「未確認」が存在することを事前確認する。住所から市区町村を抽出できない顧客は物件作成を隔離し、推測したCityを設定しない。

バックアップは指定サイト・7つのList GUIDを渡し、外部NTFSロック、承認、固定pin、トークン等の全ガードを通した上で実行する: `python -m tools.customer_import.sp_enriched_apply backup --execute --pin <pin.json> --pin-sha256 <sha256> --approval PO-APPROVED:<ref> --backup-file <private-backup.json> --customers-list-id <guid> --properties-list-id <guid> --history-list-id <guid> --ledger-list-id <guid> --vendors-list-id <guid> --assignments-list-id <guid> --equipment-list-id <guid>`。投入時は同じpin/リストGUIDと、作成済みバックアップの`--backup-sha256`、`plan`で得た`--input-sha256`、`--workbook`、`--run-id`を`apply --execute`へ渡す。段階投入は `--limit 5` のように顧客件数で制限する。すべての更新はETag必須である。RunIdが空/Noneの既存顧客・物件はベースライン保護対象であり、台帳・複合キーによる再利用は管理対象行の照合に限る。業務連番IDの既存行をプレフィックスだけで管理対象と判断しない。

同じ`run-id`で再実行する場合、台帳が`applied`の顧客は`--limit`の対象から除外し、次の未処理顧客へ段階を進める。別`run-id`ではSourceRowKeyで台帳管理下の既存顧客を特定し、連絡先に差分がある場合だけETag付きPATCHを行う。必須`Properties.City`を推測できない住所空欄顧客は物件作成を`city_missing_review`に隔離し、法人格を明示できず`--default-vendor-type`もない業者は`vendor_type_review`に隔離する。
