# Salesforce移行マッピング（案）— Issue #13

状態: 設計案（docsのみ）。Salesforce環境・エディション・契約は**未確認**。移行完了までSharePointがSource of Truth。架空データのみ。**[仮定]**/**[Q]**はPO確認要。

## 1. 方針
- SharePoint Lists設計時点から「載せ替え可能」に保つ（業務IDを外部IDに、1行1レコード、正規化済み値、履歴を捨てない）。
- 標準オブジェクト優先、足りない部分のみカスタムオブジェクト。
- 切替は一括か段階かを[Q1]で決定。二重入力を避けるため、**移行時点でSharePoint側を読み取り専用化**する案 [仮定]。

## 2. オブジェクト・マッピング
| 本設計 | Salesforce | 備考 |
|---|---|---|
| 顧客（個人） | **Account**（Person Account）または Account+Contact | Person Accountは有効化後に無効化不可。**要判断 [Q2]** |
| 顧客（法人） | Account + Contact(担当者) | |
| 顧客ステータス(OB等) | Account.Customer_Status__c (選択リスト) | カスタム項目 |
| 物件 | **Property__c**(カスタム、Account参照) | [仮定] |
| 商談 | **Opportunity** | フェーズ→StageName、受注予定日→CloseDate、見込金額→Amount |
| 契約 | **Contract**(標準) またはカスタム | 当初額/変更額/最終額のカスタム項目が必要。**標準Contractは組織での有効化（ページレイアウト・項目・タブ設定）が必要**。足りるか検証 [Q3] |
| 工事 | **Project__c**(カスタム) | 売上計上は契約額と別項目 [Q4] |
| 小口工事 | Project__c のRecordType または SmallWork__c | [Q5] |
| 協力業者 | **Account**(RecordType=協力業者) または Vendor__c | 顧客と混在させない方が検索・権限は安全 [仮定] |
| 施工業者履歴 | **ProjectAssignment__c**(Project×Vendorの関連オブジェクト) | |
| アフター対応 | **Case**(標準) | 工事への参照項目を追加 |
| 点検 | **Inspection__c**(カスタム) または Work Order | Work OrderはField Service等のライセンス要否を確認 |
| ToDo | **Task**(標準、WhatIdで関連付け) | 関連種別→WhatId。**Project__c等のカスタムオブジェクトをWhatIdに使うには、そのオブジェクトで「活動を許可」を有効化**する必要あり。Legacy IDはToDoID付与の可否に依存(DATA_MODEL Q14) |

## 3. 項目マッピング（主要・抜粋）
| 元(List.列) | 先 |
|---|---|
| 顧客.顧客ID | Account.Legacy_Customer_Id__c (**External ID, Unique**) |
| 顧客.タイトル | Account.Name |
| 顧客.顧客区分(個人/法人、既存列) | Account.Customer_Type__c / RecordType |
| 顧客.顧客ステータス(OB等、新列) | Account.Customer_Status__c |
| 顧客.所在地 | BillingAddress（正規化済みを都道府県/市区町村/番地に分割）|
| 顧客.電話(正規化) | Account.Phone + Phone_Normalized__c |
| 顧客.担当営業 | Account.OwnerId（ユーザーマッピング表が必要）|
| 顧客.登録日 | Account.Legacy_Created_Date__c（CreatedDateへ過去値投入は権限設定が必要）|
| 顧客.統合先顧客ID | 統合済は移行対象外とし、旧IDをAccount.Legacy_Merged_Ids__cに保持 |
| 商談.商談ID | Opportunity.Legacy_Deal_Id__c (External ID) |
| 商談.フェーズ | StageName（見込/提案/見積/受注/失注 の対応表）|
| 契約.契約ID | Contract.Legacy_Contract_Id__c |
| 契約.当初/変更/最終 | Initial_Amount__c / Change_Amount__c / Final_Amount__c(数式) |
| 工事.工事ID | Project__c.Legacy_Project_Id__c |
| 工事.会計年度 | 数式項目（4月開始。Salesforce側の会計年度設定との整合を確認 [Q6]）|
| ToDo | Task (Subject/ActivityDate/Status/Priority/WhatId) |

## 4. 外部ID戦略
- 全オブジェクトに `Legacy_<X>_Id__c` を **External ID + Unique** で作成。SharePointの業務ID(C001等)をそのまま設定。
- 親子の紐付けは**外部IDによるUpsert**（親を外部IDで参照）で行い、SalesforceのIDを事前に知る必要をなくす。**再実行しても重複しない(冪等)**。
- SharePoint標準ID(内部連番)は使わない（再作成で変わり得る）。
- 統合済（旧ID）は存続IDへ、統合履歴(ID_AND_DEDUP.md §4)の対応表で解決。
- 移行後もLegacy IDは保持（旧資料・メールとの突合せ用）。

## 5. 移行順序（親→子）
0. 事前: ユーザー/ロール/権限セット、選択リスト値、RecordType、Person Account可否の確定。**名寄せをSharePoint側で先に完了**。
1. 協力業者
2. 顧客（Account/Contact）
3. 物件
4. 商談
5. 契約
6. 工事・小口工事
7. 施工業者履歴
8. 点検・アフター(Case)
9. ToDo(Task)、ドキュメントリンク
各段階: サンドボックスで試行 → 件数・金額合計突合せ（SPEC.mdの整合チェックと同様に会計年度別の売上合計を突合）→ 本番。

## 6. 検証・ロールバック
件数一致、FY別売上合計一致、外部ID重複0、孤児(親なし)0、サンプル目視、ユーザーマッピング漏れ0。ロールバックは外部IDによる一括削除とSharePointの読み取り専用解除。

## 7. リスク
| # | リスク | 対策 |
|---|---|---|
| R1 | Person Account採否は後戻り不可 | 早期にPO判断。サンドボックスで検証 |
| R2 | 重複を持ち込む | 移行前の名寄せ完了を必須条件に |
| R3 | 日本語の氏名・住所の正規化不足 | 正規化列を移行し、Salesforce側の重複ルールも併用 |
| R4 | 契約額/売上・会計年度のずれ | 金額列の分離維持、FY検算 |
| R5 | ユーザー不一致で所有者が欠落 | 事前マッピング表、未マップは暫定所有者 |
| R6 | 作成日・更新日の過去値保持 | 移行用権限を一時付与するか、Legacy日付項目で保持 |
| R7 | ライセンス/エディション費用 | 要件確定後に見積り（本docsでは未確認）|
| R8 | データ量・API制限 | ~1,000件規模では小さいが、バルク分割ロードを前提 |
| R9 | 二重運用期間の不整合 | 移行時点でSharePointを読み取り専用化 |
| R10 | 個人情報の委託・国外保管 | 社内規程・契約確認（PERMISSIONS.md Q5）|

## 8. Open Questions（PO向け）
1. 移行を実施するか、時期・予算・Salesforceエディションは決まっているか。
2. Person Accountを使うか（個人顧客が多数、法人の担当者との混在）。
3. 契約は標準Contractで管理するか、商談/工事に統合するか。
4. 売上計上（完成引渡時一括）をSalesforce上でも管理するか。
5. 小口工事・点検・協力業者の運用形態（Field Service導入有無）。
6. 会計年度(4〜3月)の扱い、レポート要件。
7. 移行する過去データの範囲と取得元（本docsでは実データを確認していない）。
