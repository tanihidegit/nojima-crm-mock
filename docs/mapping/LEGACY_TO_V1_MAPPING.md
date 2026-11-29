# 旧CRM 5 Lists × 新3 Lists 移行マッピング・統合計画書

- **文書ID**: DOC-MAPPING-LEGACY-V1-001
- **対象課題**: Issue #60 (Lane C) / Master #22
- **作成日**: 2026-11-18
- **対象環境**:
  - 検証環境: `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`（新3 Lists、合成データのみ）
  - 旧デモ環境: `https://nojimak.sharepoint.com/sites/nojima-crm-mock`（READ-ONLY、変更禁止・資格情報なし）
- **安全境界**:
  - 合成データ・架空データのみ使用（実顧客データ・個人情報の投入・取得・外部送信は厳禁）。
  - 旧幹部デモサイトおよび本番サイトは完全READ-ONLY。
  - ログ・出力は件数・IDのみとし、顧客名・個人情報・セル値を一切出力しない。

---

## 1. 背景と目的

野島建設CRMシステムでは、2026-11-30の限定実利用、および2026-11-27のPO最終GO/NO-GO判定に向けて、新アーキテクチャに基づく「新3 Lists」（顧客V1、物件、工事履歴）のプロビジョニングとカルテUIの開発が進められている。
一方で、これまで幹部デモおよび現場試行で使用されてきた「旧CRM 5 Lists」（顧客、商談、契約、工事、ToDo）には、過去の商談・契約・工事・タスクデータが蓄積されており、Power Query v2（`野島建設CRM_売上ダッシュボード_v2.xlsx`）による売上集計・経営ダッシュボードが稼働している。

本ドキュメントは、以下の課題を解決するための移行マッピングおよび機能統合計画を定義する：
1. **旧5 Listsから新3 Listsへのデータ移行マッピング**: 列単位の対応、型変換、Lookup関係の解決、ID採番・衝突回避ルールの明確化。
2. **旧CRM機能の統合方式比較**: 商談・契約・ToDo・売上ダッシュボードを新環境でどのように扱うか（方式A/B/Cの比較検討と推奨）。
3. **二重登録・データ破壊防止策と段階計画**: 11/30限定実利用と12月以降の本格稼働を見据えたフェーズ分け、ロールバック手順。
4. **PO確認事項の明確化**: 推測による設計判断を排除し、POの承認を要する未決事項をリスト化。

---

## 2. 全体アーキテクチャとデータフロー

### 2.1 新旧エンティティ関連図

```mermaid
erDiagram
    %% 旧CRM 5 Lists (幹部デモ・Power Query v2)
    LEGACY_CUSTOMER ||--o{ LEGACY_DEAL : "顧客ID (文字列)"
    LEGACY_DEAL ||--o{ LEGACY_CONTRACT : "商談ID (文字列)"
    LEGACY_CUSTOMER ||--o{ LEGACY_CONTRACT : "顧客ID (文字列)"
    LEGACY_CONTRACT ||--o{ LEGACY_PROJECT : "契約ID (文字列)"
    LEGACY_TODO }o--|| LEGACY_CUSTOMER : "関連ID (顧客/商談/工事)"

    %% 新3 Lists (顧客カルテ・物件・工事履歴)
    CUSTOMERS_V1 ||--o{ PROPERTIES : "CustomerId (Lookup)"
    CUSTOMERS_V1 ||--o{ WORK_HISTORY : "CustomerId (Lookup)"
    PROPERTIES ||--o{ WORK_HISTORY : "PropertyId (Lookup, 任意)"

    LEGACY_CUSTOMER {
        string 顧客ID PK
        string 顧客名
        string 顧客区分
        string 担当営業
        string 所在地
        date 登録日
    }

    LEGACY_DEAL {
        string 商談ID PK
        string 商談名
        string 顧客ID FK
        string フェーズ
        currency 見込金額
        string 担当営業
        date 受注予定日
    }

    LEGACY_CONTRACT {
        string 契約ID PK
        string 商談ID FK
        string 顧客ID FK
        date 契約日
        currency 当初契約金額
        currency 変更契約額
    }

    LEGACY_PROJECT {
        string 工事ID PK
        string 工事名
        string 契約ID FK
        date 着工日
        date 完成引渡日
        string 工事状況
        string 実績担当者
        currency 最終売上計上額
        date 売上計上日
    }

    LEGACY_TODO {
        string ToDo PK
        string 関連種別
        string 関連ID FK
        string 担当者
        date 期限
        string 状況
        string 優先度
    }

    CUSTOMERS_V1 {
        string CustomerId PK "一意インデックス"
        string Title "顧客名"
        choice CustomerType "個人/法人"
        choice CustomerStatus "OB/商談中/見込み/小口のみ"
        string SalesRep "担当営業"
        string Area "所在地"
        datetime RegisteredOn "登録日"
        datetime LastContactOn "最終接点日"
        string NameNormalized "顧客名(正規化)"
        choice DedupState "名寄せ状態"
        string MergedIntoId "統合先顧客ID"
    }

    PROPERTIES {
        string PropertyId PK "一意インデックス"
        string Title "物件名"
        lookup Customer FK "CustomersV1.CustomerId"
        string CustomerCode "顧客ID(文字列)"
        string City "市区町村"
        choice BuildingType "建物種別"
        number BuiltYear "築年"
    }

    WORK_HISTORY {
        string WorkId PK "一意インデックス"
        string Title "工事名"
        lookup Customer FK "CustomersV1.CustomerId"
        string CustomerCode "顧客ID(文字列)"
        lookup Property FK "Properties.PropertyId"
        string PropertyCode "物件ID(文字列)"
        string ContractCode "契約ID(文字列)"
        choice WorkClass "通常/小口"
        choice WorkType "工種"
        datetime StartDate "着工日"
        datetime CompletedOn "完成引渡日"
        choice WorkStatus "図面確定/建築確認申請許可済み/デザイナー打合せ完了/発注会完了/着工/上棟/大工完了/引き渡し"
        currency Amount "売上計上額"
        string AssignedTo "実績担当者"
        choice Source "システム入力/過去取込"
    }
```

### 2.2 主要なアーキテクチャ差分
1. **リレーションの実現方式**:
   - 旧Lists: 全て単一行テキストによる文字列ID結合（Lookup列不使用）。
   - 新Lists: SharePoint Lookup列（`CustomerId`, `PropertyId`）を正規結合キーとし、検索・表示用および二重整合性担保として文字列コード列（`CustomerCode`, `PropertyCode`）を併設。
2. **物件（Property）エンティティの新設**:
   - 旧Lists: 物件テーブルが存在せず、工事名や商談名に物件情報が暗黙に含まれていた。
   - 新Lists: 顧客に紐づく「物件（Properties）」が独立エンティティとして定義され、工事履歴が物件を参照する。
3. **契約・商談・ToDoのスコープ差**:
   - 旧Lists: 商談(Deals)、契約(Contracts)、ToDoが独立リストとして存在。
   - 新Lists: 顧客カルテ中心（顧客＋物件＋工事履歴の3 Lists）。契約は工事履歴の属性（`ContractCode`）として一部のみ保持され、商談・ToDoは新スキーマには未定義。

---

## 3. 列単位移行マッピング仕様（旧5 Lists × 新3 Lists）

移行区分の定義：
- `1:1マッピング`: 旧列が新列と完全または単純な型変換で1対1に対応。
- `変換マッピング`: 複数の旧列やマスタ情報から計算・生成・コード変換して格納。
- `新設補完（初期値）`: 新スキーマで新設された列であり、移行ルールまたはデフォルト値を適用。
- `対応先なし（新スキーマ対象外）`: 新3 Listsには格納先がない列（旧Lists維持またはPhase 2検討）。

### 3.1 顧客（旧: 顧客 / customers.csv → 新: CustomersV1）

| 旧列名 | 旧型 | 新内部名 | 新表示名 | 新型 | 必須 | 移行区分 | 変換・補完ルール / 備考 |
|---|---|---|---|---|:---:|:---:|---|
| 顧客ID | Text | `CustomerId` | 顧客ID | Text | ○ | 1:1マッピング | 主キー。一意性担保。形式: `C\d{3,}`（例: `C001`） |
| 顧客名 | Text (Title) | `Title` | タイトル | Text | ○ | 1:1マッピング | 顧客名（個人名/法人名）。SharePoint既定列 |
| 顧客区分 | Choice | `CustomerType` | 顧客区分 | Choice | - | 1:1マッピング | 選択肢: `個人`, `法人`（旧値と完全一致） |
| 担当営業 | Text (User) | `SalesRep` | 担当営業 | Text | - | 1:1マッピング | 氏名テキスト（例: `佐藤一郎`） |
| 所在地 | Text | `Area` | 所在地 | Text | - | 1:1マッピング | 市区町村レベルの所在地 |
| 登録日 | Date | `RegisteredOn` | 登録日 | DateTime | - | 1:1マッピング | 日付（`YYYY-MM-DD`） |
| (なし) | - | `CustomerStatus` | 顧客ステータス | Choice | - | 新設補完 | 選択肢: `OB`, `商談中`, `見込み`, `小口のみ`。<br>※完了工事あり→`OB`、商談中あり→`商談中`、その他→`見込み`（PO確認事項 #5・確定。詳細は [移行・seed変換仕様 §4](MIGRATION_SEED_SPEC.md#4-customerstatus導出--決定-5)） |
| (なし) | - | `LastContactOn` | 最終接点日 | DateTime | - | 新設補完 | 旧データ移行時は空欄、または最新工事完成日/最新ToDo期限を採用（PO決定の対象外。[移行・seed変換仕様 §10](MIGRATION_SEED_SPEC.md#10-po確認が必要な残件) の残件） |
| (なし) | - | `NameNormalized` | 顧客名(正規化) | Text | - | 変換マッピング | 検索・名寄せ用。全角英数→半角、全角スペース除去、大文字→小文字、法人格（株式会社等）除去 |
| (なし) | - | `DedupState` | 名寄せ状態 | Choice | - | 新設補完 | デフォルト値: `通常`（選択肢: `通常`, `重複候補`, `統合済`） |
| (なし) | - | `MergedIntoId` | 統合先顧客ID | Text | - | 新設補完 | 初期移行時は空欄（`null`） |

---

### 3.2 物件（新設: Properties）

旧5 Listsには「物件」独立テーブルが存在しないため、旧データ移行時は**顧客IDごとに代表物件を1件自動生成**する（プロビジョナルルール）。

| 旧参照元 | 旧列名 / 算出元 | 新内部名 | 新表示名 | 新型 | 必須 | 移行区分 | 変換・補完ルール / 備考 |
|---|---|---|---|---|:---:|:---:|---|
| (生成) | 顧客IDから採番 | `PropertyId` | 物件ID | Text | ○ | 変換マッピング | 規則: `B` + 顧客IDの数字部（例: `C001` → `B0001`）。主キー・一意 |
| 顧客 | 顧客名 + 物件サフィックス | `Title` | タイトル | Text | ○ | 変換マッピング | 例: `{顧客名} 物件1(架空)` または `{顧客名} 本社/自宅` |
| 顧客 | 顧客ID | `Customer` | 顧客 | Lookup | ○ | 変換マッピング | `CustomersV1.CustomerId` へのLookup参照 |
| 顧客 | 顧客ID | `CustomerCode` | 顧客ID(文字列) | Text | ○ | 1:1マッピング | 検索・整合性検証用文字列コード（Lookupと完全一致必須） |
| 顧客 | 所在地 | `City` | 市区町村 | Text | ○ | 1:1マッピング | 顧客の所在地（例: `さいたま市`）を引き継ぐ |
| 顧客 | 顧客区分から推定 | `BuildingType` | 建物種別 | Choice | - | 変換マッピング | 選択肢: `戸建`, `マンション`, `アパート`, `店舗`, `事務所`, `工場・倉庫`, `その他`。<br>顧客区分=`個人`→`戸建`、`法人`→`事務所` または `その他`（PO確認事項 #1・確定。建物種別の推定は PO決定の対象外で残件） |
| (なし) | - | `BuiltYear` | 築年 | Number | - | 新設補完 | 旧データに存在しないため空欄（`null`） |

---

### 3.3 契約（旧: 契約 / contracts.csv → 新: WorkHistory / 一部非保持）

| 旧列名 | 旧型 | 新格納先リスト | 新内部名 | 新型 | 必須 | 移行区分 | 変換・補完ルール / 備考 |
|---|---|---|---|---|:---:|:---:|---|
| 契約ID | Text (Title) | WorkHistory | `ContractCode` | Text | - | 1:1マッピング | 工事履歴に契約コードとして保持（例: `K001`） |
| 商談ID | Text | (なし) | - | - | - | 対応先なし | 新スキーマに直接格納先なし。方式A（旧Lists維持）で保持 |
| 顧客ID | Text | WorkHistory | `Customer` / `CustomerCode` | Lookup / Text | ○ | 解決キー | 工事(projects.csv)から顧客IDを特定するためのLookup結合キー |
| 契約日 | Date | (なし) | - | - | - | 対応先なし | 新スキーマに契約日列なし。方式Aで参照 |
| 当初契約金額 | Currency | (なし) | - | - | - | 対応先なし | 新スキーマに直接列なし（WorkHistoryには最終売上計上額 `Amount` のみ保持） |
| 変更契約額 | Currency | (なし) | - | - | - | 対応先なし | 同上 |
| (最終契約額) | Calculated | (なし) | - | - | - | 対応先なし | Power Query v2側で `当初 + 変更` を計算 |

---

### 3.4 工事（旧: 工事 / projects.csv → 新: WorkHistory）

| 旧列名 | 旧型 | 新内部名 | 新表示名 | 新型 | 必須 | 移行区分 | 変換・補完ルール / 備考 |
|---|---|---|---|---|:---:|:---:|---|
| 工事ID | Text | `WorkId` | 工事履歴ID | Text | ○ | 1:1マッピング | 主キー。一意性担保。形式: `W00001` 旧ID `P001` は別名として保持（PO確認事項 #3・確定: **`W`+5桁へ標準化**） |
| 工事名 | Text (Title) | `Title` | タイトル | Text | ○ | 1:1マッピング | 工事名（例: `青山邸 リフォーム`） |
| 契約ID | Text | (解決キー) | - | - | - | 解決キー | contracts.csv を参照し、`顧客ID` を特定するキー |
| (契約経由) | 契約.顧客ID | `Customer` | 顧客 | Lookup | ○ | 変換マッピング | contracts.csv 経由で取得した顧客IDに基づくLookup |
| (契約経由) | 契約.顧客ID | `CustomerCode` | 顧客ID(文字列) | Text | ○ | 変換マッピング | 上記顧客ID文字列（Lookup値と完全一致必須） |
| (物件生成) | 顧客ID対応物件 | `Property` | 物件 | Lookup | - | 変換マッピング | 当該顧客に生成された `Properties.PropertyId` へのLookup |
| (物件生成) | 顧客ID対応物件 | `PropertyCode` | 物件ID(文字列) | Text | - | 変換マッピング | 上記物件ID文字列 |
| 契約ID | Text | `ContractCode` | 契約ID | Text | - | 1:1マッピング | 契約IDを文字列として保持（例: `K001`） |
| (なし) | - | `WorkClass` | 工事区分 | Choice | ○ | 新設補完 | 選択肢: `通常`, `小口`。<br>必須列。旧データ移行時は`通常`（PO確認事項 #4・確定） |
| (なし) | - | `WorkType` | 工種 | Choice | - | 変換マッピング | 選択肢: `外壁・屋根`, `内装リフォーム`, `水回り`, `増改築`, `設備`, `補修・点検`, `その他`。<br>**PO確認事項 #4 により推測しない（空欄許容）**。〔旧暫定案: 工事名からキーワード判定（例: "リフォーム"→`内装リフォーム`、"外壁"→`外壁・屋根`、"新築"→`その他`/`増改築`）〕 |
| 着工日 | Date | `StartDate` | 着工日 | DateTime | - | 1:1マッピング | 日付（`YYYY-MM-DD`） |
| 完成引渡日 | Date | `CompletedOn` | 完成引渡日 | DateTime | - | 1:1マッピング | 日付（`YYYY-MM-DD`）。施工中は空欄 |
| 工事状況 | Choice | `WorkStatus` | 工事状況 | Choice | ○ | 値変換マッピング（8フェーズ化） | 選択肢: `図面確定`, `建築確認申請許可済み`, `デザイナー打合せ完了`, `発注会完了`, `着工`, `上棟`, `大工完了`, `引き渡し`。旧値は 旧`計画`→`図面確定` / 旧`施工中`→`着工` / 旧`完成引渡済`→`引き渡し` に変換（`tools/mapping/legacy_to_seed.py`。旧値は粒度が粗いため、実際のフェーズは移行後に手で更新） |
| 最終売上計上額 | Currency | `Amount` | 売上計上額 | Currency | - | 1:1マッピング | 金額数値。施工中は空欄 |
| 実績担当者 | Text (User) | `AssignedTo` | 実績担当者 | Text | - | 1:1マッピング | 担当者氏名（例: `佐藤一郎`） |
| 売上計上日 | Date | (なし) | - | - | - | 対応先なし（別項目） | 新スキーマに列なし。**`CompletedOn` とは別の項目**（PO決定 #6、2026-11-22 変更確定）。`SalesRecordedOn` 相当の独立列を追加する設計方針（列追加は `lists.json`=HIGH・独立レビュー・初回live前のPO/管理者承認が必要な別PR・提案）。それまで seed へは出力しない |
| (なし) | - | `Source` | 登録元 | Choice | - | 新設補完 | 選択肢: `システム入力`, `過去取込`。<br>旧データ移行時は `過去取込` を設定 |

---

### 3.5 商談（旧: 商談 / deals.csv → 新3 Lists: 対応先なし）

| 旧列名 | 旧型 | 新3 Listsでの扱い | 理由・方針 |
|---|---|---|---|
| 商談ID | Text | 対応先なし | 新3 Listsは顧客カルテ（工事履歴）に特化しており、商談リストは未定義 |
| 商談名 | Text (Title) | 対応先なし | 方式Aにより、旧デモサイトの商談ListをREAD-ONLYで参照 |
| 顧客ID | Text | 対応先なし | 将来のPhase 2（方式B）で商談Listを新設する際に移行検討 |
| フェーズ | Choice | 対応先なし | 同上 |
| 見込金額 | Currency | 対応先なし | 同上 |
| 担当営業 | Text (User) | 対応先なし | 同上 |
| 受注予定日 | Date | 対応先なし | 同上 |

---

### 3.6 ToDo（旧: ToDo / todos.csv → 新3 Lists: 対応先なし）

| 旧列名 | 旧型 | 新3 Listsでの扱い | 理由・方針 |
|---|---|---|---|
| ToDo | Text (Title) | 対応先なし | 新3 Listsに対象リストなし |
| 関連種別 | Choice | 対応先なし | 選択肢: `顧客`, `商談`, `工事` |
| 関連ID | Text | 対応先なし | 方式Aにより、旧Lists維持または新カルテUI上にリンク配置 |
| 担当者 | Text (User) | 対応先なし | 同上 |
| 期限 | Date | 対応先なし | 同上 |
| 状況 | Choice | 対応先なし | 同上 |
| 優先度 | Choice | 対応先なし | 同上 |

---

## 4. ID採番ルール・衝突回避・Lookup解決経路

### 4.1 採番体系とプレフィックス規約

| エンティティ | 旧ID体系 (SPEC.md) | 新ID体系 (lists.json / fixtures) | 移行時の推奨採番ルール | 衝突回避策 |
|---|---|---|---|---|
| 顧客 | `C001`〜 (英字C + 3桁以上) | `C1001`〜 (英字C + 4桁以上) | 旧IDをそのまま維持（`C001`）または4桁ゼロ埋め（`C0001`） | 新規採番は `C2000` 以降とし、過去取込データ（`C001`〜`C0999`）と分離 |
| 物件 | (旧なし) | `B0001`〜 (英字B + 4桁) | 顧客ID対応採番: `B` + 顧客番号（例: `C001` → `B0001`） | `B` プレフィックスを一意維持。新規手動登録物件は `B5000` 以降 |
| 工事履歴 | `P001`〜 (英字P + 3桁) | `W00001`〜 (英字W + 5桁) | 案1: `W` + 5桁連番（`W00001`）<br>案2: 旧工事ID維持（`P001`） | 新規登録工事は `W10000` 以降。旧工事を `W` 変換する場合、マッピング表を保持 |
| 契約 | `K001`〜 (英字K + 3桁) | `ContractCode` 列（文字列） | 旧IDをそのまま `ContractCode` に格納（`K001`） | 単一文字列属性のため衝突なし |
| 商談 | `D001`〜 (英字D + 3桁) | (新スキーマ未保持) | 旧Lists内でのみ維持 | - |

### 4.2 Lookup結合経路と孤児参照（Dangling）検出

新3 Listsの参照整合性を保つため、移行処理において以下のLookup経路を解決し、孤児データをフェイルクローズ（検出時に即時停止）する：

```text
[projects.csv (旧工事)]
      │
      │ 契約ID (例: K001)
      ▼
[contracts.csv (旧契約)] ──(契約IDが存在しない場合: DANGLING_CONTRACT エラー)
      │
      │ 顧客ID (例: C001)
      ▼
[customers.csv (旧顧客)] ──(顧客IDが存在しない場合: DANGLING_CUSTOMER エラー)
      │
      ├──────────────────────────────┐
      │                              │
      ▼                              ▼
[CustomersV1 (新顧客)]         [Properties (新物件)]
  - CustomerId = C001            - PropertyId = B0001
                                 - Customer = C001
      │                              │
      │ Lookup (必須)                │ Lookup (任意)
      └──────────────┬───────────────┘
                     ▼
             [WorkHistory (新工事履歴)]
               - WorkId = W00001 (または P001)
               - Customer = C001
               - CustomerCode = "C001"
               - Property = B0001
               - PropertyCode = "B0001"
               - ContractCode = "K001"
```

#### 孤児検出ルール:
1. **工事 → 契約 孤児**: `projects.csv` の `契約ID` が `contracts.csv` に存在しない行はエラー (`DANGLING_CONTRACT`)。
2. **契約 → 顧客 孤児**: `contracts.csv` の `顧客ID` が `customers.csv` に存在しない行はエラー (`DANGLING_CUSTOMER`)。
3. **物件 → 顧客 孤児**: 自動生成された物件の `Customer` が `CustomersV1` に存在しない場合はエラー (`LOOKUP_TARGET_UNRESOLVED`)。
4. **一貫性検証**: `CustomerCode` と `Customer`（Lookup先ID）、`PropertyCode` と `Property`（Lookup先ID）が1文字の狂いもなく完全一致することを検証。

---

## 5. 旧CRM機能の統合方式比較（商談・契約・ToDo・売上ダッシュボード）

旧CRMの既存機能（商談管理、契約管理、ToDo管理、およびPower Query v2売上ダッシュボード）を新環境へどのように統合するか、3つの方式を比較評価する。

### 5.1 方式の比較評価

| 評価項目 | 方式A: 旧Lists READ-ONLY連携（★推奨） | 方式B: 新Lists拡張（商談/契約/ToDo追加） | 方式C: 一括移行（ビッグバン） |
|---|---|---|---|
| **概要** | 旧5 Listsは読み取り専用で維持。新カルテは新3 Listsで稼働し、旧データはリンク/参照表示。Power Query v2ダッシュボードは無変更継続 | 新Listsスキーマに商談・契約・ToDoを追加プロビジョニングし、全データを新Listsへ移行。ダッシュボード接続先も切替 | 旧環境を即時停止し、全5 Listsを新環境へ完全再構築・一括インポート |
| **11/30限定実利用の確実性** | **極めて高い（◎）**<br>既存の動作中システムに影響を与えず、新カルテの検証に集中可能 | **低い（△）**<br>スキーマ変更、プロビジョニング、Power Query全面修正、テスト工数が肥大化 | **極めて危険（×）**<br>11/27のPO判断までに全機能の安定稼働と移行検証を完了することは困難 |
| **二重登録・データ破壊リスク** | **ゼロ（◎）**<br>旧ListsをREAD-ONLY化することで、現場の誤更新・不整合を物理的に防止 | **中〜高（▲）**<br>移行期間中に旧環境と新環境の両方に入力される二重登録リスク | **極めて高い（×）**<br>旧データ破壊や切り戻し不能の障害リスク大 |
| **売上ダッシュボードへの影響** | **影響なし（◎）**<br>`野島建設CRM_売上ダッシュボード_v2.xlsx` のクエリはそのまま継続稼働 | **改修大（▲）**<br>5本のPower Queryクエリ、列名（OData_…）、結合条件の全面再設計・再検証が必要 | **停止リスク（×）**<br>移行失敗時に経営ダッシュボードが参照不能となる |
| **工数・複雑度** | **最小（◎）**<br>所有パス内のマッピング定義・変換ツールのみで完結 | **大（▲）**<br>Lists設計・権限設計・UI改修・BI改修の全域に波及 | **最大（×）**<br>全社的移行リハーサルとダウンタイム調整が必要 |

### 5.2 推奨方式: 「方式A（READ-ONLY連携）」の詳細

**結論: 11/30の限定実利用に向けては「方式A」を強く推奨する。**

#### 二重登録・データ破壊を避ける具体的施策:
1. **旧Listsの権限保護（READ-ONLY化）**:
   - 旧デモサイト（`nojima-crm-mock`）の旧5 Listsの権限を、一般ユーザーに対して「閲覧のみ（Read-Only）」に変更。
   - 現場担当者による旧Listsへの新規入力・編集を物理的に遮断し、データの分岐・不整合を防止。
2. **正本（System of Record）の明確な分離**:
   - **過去実績・売上ダッシュボードの正本**: 引き続き旧Lists（READ-ONLY）が保持し、Power Query v2は旧Listsから売上を集計。
   - **顧客カルテ・物件・工事履歴の正本**: 新サイト（`nojima-crm-sandbox`）の新3 Listsが正本となり、カルテUIからの更新・閲覧を検証。
3. **カルテUIからの連携**:
   - 新カルテ画面上に、旧契約・商談・ToDoへの「参照リンク（ディープリンク）」または読み取り専用ビューを表示。

---

## 6. 段階的移行計画（ロードマップ）

```mermaid
flowchart TD
    subgraph Phase1["Phase 1: 11/30 限定実利用 (方式A)"]
        P1_1["旧5 ListsをREAD-ONLY化"] --> P1_2["Power Query v2 ダッシュボード継続稼働"]
        P1_3["旧データから新3 Listsへ初期シード投入 (tools/mapping)"] --> P1_4["顧客カルテUI (新3 Lists) の限定実利用・検証"]
        P1_2 -.-> P1_5["二重登録なし・既存業務影響ゼロ"]
        P1_4 -.-> P1_5
    end

    subgraph Gate["11/27 PO最終GO/NO-GO判定"]
        G1{"カルテ検証結果 &<br/>PO確認事項合意"}
    end

    subgraph Phase2["Phase 2: 12月以降 本格統合 (方式Bへ移行)"]
        P2_1["PO合意に基づくスキーマ拡張<br/>(商談/契約/ToDo追加 or カルテ強化)"] --> P2_2["新Listsへの全機能統合・Power Query接続切替"]
        P2_2 --> P2_3["旧Lists完全アーカイブ・新CRM一本化"]
    end

    Phase1 --> Gate
    Gate -- GO --> Phase2
    Gate -- NO-GO / 延期 --> Rollback["ロールバック<br/>(新Listsパージ・旧環境運用継続)"]
```

### 6.1 Phase 1（〜11/30 限定実利用）: 方式Aの適用
- **目標**: 11/27のPO最終GO/NO-GO判定を通過し、11/30に顧客カルテ（新3 Lists）の限定実利用を安全に開始する。
- **タスク**:
  1. `tools/mapping/legacy_to_seed.py` を用いて、架空旧CSVから新3 Lists seed形式への変換・整合性チェックを実施。
  2. 新3 Lists（顧客V1、物件、工事履歴）へ安全にシードデータを投入。
  3. 旧5 ListsをREAD-ONLY化し、Power Query v2ダッシュボードの集計値（FY2025 8.8M / FY2026 63M）の不変性を担保。
  4. 現場スタッフによる新カルテUIの操作性・検索性・表示検証。

### 6.2 Phase 2（12月〜 本格統合）: 方式Bへの発展
- **目標**: PO確認事項の決定に基づき、商談・契約・ToDo機能の新システムへの完全統合、または運用方針の確立。
- **タスク**:
  1. PO確認事項（商談・契約エンティティの要否、物件マスタの管理方針）の確定。
  2. 必要に応じた新Listsスキーマの拡張（例: 商談Lists、契約Listsのプロビジョニング）。
  3. Power Query v2のデータソースを新Listsへ切り替えるクエリ更新（`tools/build_v2.ps1` の拡張）。
  4. 旧Listsの完全アーカイブ（エクスポート保全）。

---

## 7. ロールバック手順と切り戻し基準

万一、新3 Listsの運用やデータ投入において不整合や障害が発生した場合のロールバック方針を定義する。

### 7.1 切り戻し基準
- 新3 Listsへの投入データに重大な破損・Lookup不整合が発見された場合。
- 11/27のPO最終判定において「NO-GO」と判断された場合。
- カルテUIの操作に起因して現場業務に支障が出た場合。

### 7.2 ロールバック手順
方式Aを採用しているため、**旧デモサイト・旧5 Lists・Power Query v2ダッシュボードは完全に独立・無傷**である。
1. **新環境の利用停止**: カルテUIへのアクセスを停止（案内画面の表示）。
2. **新Listsの安全なパージ**:
   - `tools/loader` または管理スクリプトを用いて、検証サイト（`nojima-crm-sandbox`）の新3 Lists内の投入データをパージ（Lists本体は削除せず、アイテムのみクリア）。
3. **旧運用の継続**:
   - 旧ListsのREAD-ONLY制限を解除（必要に応じて）。
   - Power Query v2ダッシュボード（`野島建設CRM_売上ダッシュボード_v2.xlsx`）による集計・更新をそのまま継続。
4. **影響範囲**:
   - 既存の売上集計・経営ダッシュボードには一切のダウンタイムやデータ損失が発生しない。

---

## 8. 旧デモサイトのListsスキーマ確認・スナップショット取得手順

本作業において、旧幹部デモサイト（`https://nojimak.sharepoint.com/sites/nojima-crm-mock`）のListsスキーマ確認は、**資格情報が存在しないため直接接続による確認は行わない（READ-ONLY原則）**。
将来、実環境でのスキーマ検証が必要となった場合は、PR #59 で実装されたオフライン差分検証ツール `tools/schema_diff` を使用し、以下の手順で安全にスナップショットを取得・検証する。

### 8.1 スナップショット取得手順（オペレーター向け・READ-ONLY）
※ 資格情報を持つSharePoint管理者がブラウザまたはGraph Explorer上で実施する。

#### 方法1: Microsoft Graph API（推奨・GETのみ）
1. Graph Explorer（`https://developer.microsoft.com/graph/graph-explorer`）にサインイン。
2. 以下のREAD-ONLYリクエストを実行（`Sites.Read.All` 権限）：
   ```http
   GET https://graph.microsoft.com/v1.0/sites/{site-id}/lists?$expand=columns
   ```
3. レスポンスJSONを `evidence/snapshots/actual_schema_graph.json` として保存。

#### 方法2: SharePoint REST API（ブラウザタブで直接実行）
1. 対象サイトにサインインしたブラウザで以下のURLを開く（GETのみ）：
   ```http
   https://nojimak.sharepoint.com/sites/nojima-crm-mock/_api/web/lists/getbyurl('Lists/List')/fields?$select=InternalName,Title,TypeAsString,Required,Indexed,EnforceUniqueValues,Choices,DefaultValue,LookupList,LookupField,Hidden,ReadOnlyField&$format=json
   ```
2. レスポンスを `tools/schema_diff` の `sharepoint-rest` 形式に整形して保存。

### 8.2 オフライン差分検証の実行（PR #59 再利用）
取得したスナップショットと新スキーマ定義（`provisioning/schema/lists.json`）をオフラインで比較：
```bash
python -I tools/schema_diff/schema_diff.py --snapshot evidence/snapshots/actual_schema.json --schema provisioning/schema/lists.json
```
- 終了コード `0`: 完全一致。
- 終了コード `1`: 差異あり（`COLUMN_MISSING`, `TYPE_MISMATCH` 等を値を出力せずレポート）。

---

## 9. PO確認事項（未決事項・確認チェックリスト）

以下の項目は、設計者の推測で決定せず、PO（プロダクトオーナー）の判断・合意を得るべき重要事項である。

> **2026-11-22 更新（PO決定 #1〜#8 確定）**: PO が「推奨案で確定」と回答した（[Issue #60 コメント](https://github.com/tanihidegit/nojima-crm-mock/issues/60) 「PO決定 #1〜#8 確定」、台帳: [PO_DECISIONS_2026-11-22.md](../go-nogo/PO_DECISIONS_2026-11-22.md)）。
> 本表の No.1〜6 は台帳 #1, #2, #3, #4, #5, #6 に対応する（台帳 #7 旧Listsの閲覧範囲、#8 RunId・名寄せビューは本表になく、下の「追加確定事項」に記載）。
> **2026-11-22 追加確定**: No.6 は「売上計上日と `CompletedOn` は**別の項目**」へ変更（暫定案Aの破棄。会計責任者確認は不要）。独立列を保持し一致検査はしない。列追加は別PR・提案（HIGH・独立レビュー・初回live前承認）。[MIGRATION_SEED_SPEC §10](MIGRATION_SEED_SPEC.md) A〜F も推奨案で確定。
> 確定内容に基づく変換手順は [MIGRATION_SEED_SPEC.md](MIGRATION_SEED_SPEC.md) を正とする。

| No | 確認項目 / 論点 | 選択肢 | 暫定ルール（本設計） / 推奨 | 影響範囲 | PO判断 |
|:---:|---|---|---|---|:---:|
| 1 | **物件（Properties）の生成ルールと管理粒度**<br>旧データに物件が存在しないため、どのように物件を初期登録・管理するか？ | A: 顧客ごとに「顧客名 本社/自宅」として代表物件を1件自動生成<br>B: 工事名・商談名から物件名を推測・抽出して複数物件生成<br>C: 物件登録は必須とせず、空欄を許可する | **確定: A（2026-11-22）**<br>（推測によるデータ破壊を防ぎ、顧客と1:1の代表物件を作成。追加物件は手動登録） | Properties, WorkHistory | [x] 確定 |
| 2 | **商談・契約・ToDoの統合方針（方式A vs B）**<br>11/30以降、商談・契約・ToDoを新Listsへ追加するか、旧Lists運用のままカルテ連携とするか？<br>【注記 2026-11-23】選択肢Cの「別CRM」にSalesforceは含めない（廃止予定・Issue #60 PO決定）。11/30後の置き場は[役割別ダッシュボード案](../dashboard/ROLE_DASHBOARDS_PROPOSAL.md) §2・§6 | A: 方式A（旧Lists READ-ONLY維持＋カルテ連携）<br>B: 方式B（12月以降に新Listsへ商談・契約・ToDoを追加）<br>C: 他ツール（Excelや別CRM）へ移行 | **確定: Phase 1 は方式A（旧5 Lists READ-ONLY連携）。Phase 2 は限定利用評価後に決定（2026-11-22）**<br>（11/30の実利用成功を最優先） | 全体構成, Power Query | [x] 確定 |
| 3 | **工事履歴IDの採番体系**<br>旧工事ID（`P001`〜）を新工事履歴ID（`WorkId`）へどう引き継ぐか？ | A: 旧IDをそのまま維持（`P001`）<br>B: 新プレフィックス＋ゼロ埋め（`W00001`）へ変換し、旧IDは別名保持<br>C: 契約ID＋枝番 | **確定: B（2026-11-22）**<br>（新スキーマのフォーマット整合性と将来の連番管理を統一） | WorkHistory, 検索UI | [x] 確定 |
| 4 | **工事区分（WorkClass）および工種（WorkType）の初期値**<br>旧工事データに存在しない必須列 `WorkClass`（通常/小口）の判定基準は？ | A: 金額基準（例: 500万円以上は通常、未満は小口）<br>B: 旧データ移行分は一律「通常」とし、備考等で管理<br>C: 手動で分類台帳を作成 | **確定: B。工種は推測せず空欄許容（2026-11-22）**<br>（架空データは全件大型工事のため一律「通常」で問題なし） | WorkHistory | [x] 確定 |
| 5 | **顧客ステータス（CustomerStatus）の算出ルール**<br>新設列 `CustomerStatus`（OB/商談中/見込み/小口のみ）の初期判定基準は？ | A: 工事実績あり→`OB`、商談中あり→`商談中`、その他→`見込み`<br>B: 一律「見込み」<br>C: 手動判定 | **確定: A。旧値を実機照合できない場合は C（手動判定）へ切替（2026-11-22）**<br>（旧工事・商談のステータスから論理的に導出可能） | CustomersV1, カルテ表示 | [x] 確定 |
| 6 | **売上計上日と完成引渡日（CompletedOn）の同期**<br>新スキーマに「売上計上日」列がないが、`CompletedOn` と同一扱いで良いか？ | A: 同一扱いとする（引渡し＝売上計上）<br>B: WorkHistory に `SalesRecordedOn` 列を追加<br>C: Power Query側でのみ管理 | **変更確定: 別項目として保持（B/C 相当。A 同一扱いは破棄、2026-11-22）**<br>売上計上日を独立列（`SalesRecordedOn` 相当）として保持し、`CompletedOn` との一致検査はしない。列追加は `lists.json`（HIGH）の別PR・提案で、独立レビューと初回live前のPO/管理者承認が必要 | WorkHistory, Power Query | [x] 確定（変更） |

### 追加確定事項（PO決定台帳 #7・#8、2026-11-22）

| 台帳No | 決定 | 備考 |
|:---:|---|---|
| 7 | **A**: 旧Listsは指名利用者の閲覧のみ・READ-ONLY。工事は新側に一本化。編集可は不採用 | 閲覧権限の実設定は未確認。権限変更は別途PO/管理者承認 |
| 8 | **A**: `RunId` 列・名寄せビュー（`DedupState != 統合済`）を採用 | **列追加は初回live前のPO/管理者承認後のみ**。承認前は列を追加しない |

### 追加列（Issue #95 スキーマ拡張 第1弾、2026-11-25・HIGH・要独立レビュー・**実機未適用**）

Salesforce 廃止の移行に向け、`lists.json` へ**追加のみ**で次の 9 列を定義した（既存列の型・名前・必須性・選択肢・索引・一意性は無変更）。すべて任意（必須なし）で、**今回の移行・変換では空欄を既定とする**（`tools/mapping` と seed はこれらの列を埋めない。CSV には列見出しだけが出て値は空欄）。

| List | 列（内部名） | 型 | 選択肢（空欄許容） | 索引 | 既定 |
|---|---|---|---|:---:|---|
| WorkHistory | `OpportunityPhase`（商談フェーズ） | Choice | 見込み／提案中／商談中／成約／失注 | - | 空欄 |
| WorkHistory | `OpportunityExpectedCloseOn`（商談見込日） | DateTime | - | ✓ | 空欄 |
| WorkHistory | `ContractStatus`（契約状況） | Choice | 未契約／仮契約／本契約／完了／解約 | - | 空欄 |
| WorkHistory | `ContractSignedOn`（契約日） | DateTime | - | ✓ | 空欄 |
| WorkHistory | `PlannerName`（プランナー） | Text | - | ✓ | 空欄 |
| WorkHistory | `DesignerName`（デザイナー） | Text | - | ✓ | 空欄 |
| WorkHistory | `AfterServiceStatus`（アフター対応状況） | Choice | 対応不要／対応中／完了／再訪予定 | - | 空欄 |
| WorkHistory | `AfterCompletedOn`（アフター完了日） | DateTime | - | - | 空欄 |
| CustomersV1 | `LastContactNote`（最新連絡メモ） | Note（複数行） | - | - | 空欄 |

- 旧5 Lists／Salesforce の実項目との対応は**未確定**（Salesforce の実項目は未提供）。商談フェーズ等の選択肢値は暫定で、Salesforce 実値の確認後に**追加**で調整する（既存値は変更しない）。
- 実機適用は初回live承認（#11）後。適用は `add_field` / `set_index` のみ（削除なし）。
- 別項目の保持方針（No.6 の `SalesRecordedOn`）・`RunId`（#8）とは独立で、互いに矛盾しない。

---

## 10. 実データ移行前確認チェックリスト

将来、実顧客データおよび本番台帳を投入する前に必ず確認・クリアすべき前提条件：

- [ ] **1. 台帳の出所と正本確認**:
  - 投入するCSV/Excelの出所（どのシステム、誰がいつエクスポートしたものか）が特定され、正本であることが承認されているか。
- [ ] **2. 個人情報・機密情報の取扱い同意**:
  - 個人情報保護方針および社内コンプライアンスに基づくデータ投入許可が得られているか（テスト環境への投入制限の確認）。
- [ ] **3. 重複データ（名寄せ）の事前精査**:
  - 同一顧客（同名・同一住所・電話番号類似）の重複レコードが事前抽出され、名寄せ方針が確定しているか。
- [ ] **4. 文字コードと特殊文字の検証**:
  - 実データが CP932 / UTF-8 のいずれで出力されているか。外字・環境依存文字・制御文字（改行・タブ・NULL文字）が含まれていないか。
- [ ] **5. IDの一意性と欠落チェック**:
  - 顧客ID、工事ID、契約IDに重複がないか。IDが空欄の行が存在しないか。
- [ ] **6. 孤児参照（Dangling Lookup）の事前排除**:
  - 工事に紐づく契約、契約に紐づく顧客が存在しないレコードがゼロ件であることをスクリプトで事前検証したか。
- [ ] **7. 金額および日付の論理整合性**:
  - 着工日 ≦ 完成引渡日 となっているか。金額が負数（値引き・変更以外）や文字列になっていないか。

### 10.1 ActivityLogs（活動履歴）のマッピング方針（Issue #95 Sprint 1・HIGH・要独立レビュー・**実機未適用**）

連絡・訪問・商談の履歴を残す**新 List** `ActivityLogs`（表示名「活動履歴」）を `lists.json` に**追加のみ**で定義した。既存 3 List（CustomersV1／Properties／WorkHistory）の列・順序・選択肢・索引・ビューは**無変更**（`tools/contract/tests` が既存列の指紋で固定）。

| # | 列（内部名） | 表示名 | 型 | 必須 | 索引 | 備考 |
|---|---|---|---|:---:|:---:|---|
| - | `Id` | ID | 自動採番 | - | - | SharePoint 標準。業務キー列は持たない |
| - | `Title` | 件名 | 1行テキスト | ✓ | - | 活動の件名（標準列。`lists.json` には書かない） |
| 1 | `ActivityType` | 活動種別 | Choice | ✓ | - | 訪問／電話／メール／商談／契約／その他 |
| 2 | `ActivityDateTime` | 発生日時 | DateTime | ✓ | ✓ | 時刻付き |
| 3 | `AssignedTo` | 担当者 | Person（`User`） | ✓ | - | 実在ユーザーに解決できること |
| 4 | `CustomerId` | 顧客ID | Lookup → `CustomersV1.CustomerId` | ✓ | ✓ | |
| 5 | `WorkId` | 関連工事ID | Lookup → `WorkHistory.WorkId` | - | ✓ | 任意（工事に紐づく活動のみ） |
| 6 | `DurationMinutes` | 所要時間(分) | Number（0〜720） | - | - | `min`=0／`max`=720 |
| 7 | `Summary` | 内容 | Note（複数行・最大10000文字） | - | - | `maxLength`=10000 |
| 8 | `NextActionDate` | 次のアクション予定日 | DateTime | - | - | |
| 9 | `NextActionNote` | 次のアクションメモ | Note（最大2000文字） | - | - | `maxLength`=2000 |
| 10 | `Outcome` | 成果 | Choice | - | - | 成果あり／情報収集／不在／継続／その他 |

- **参照**: 顧客は必須の Lookup（`CustomerId`）、工事は任意の Lookup（`WorkId`）。Properties／WorkHistory にある `CustomerCode` のような**テキスト複製列は持たない**（名前どおり Lookup 列そのものを索引する）。`WorkId` を入れる場合、その工事は同じ顧客のものでなければならない（`loader` が `WORK_CUSTOMER_MISMATCH` で拒否）。
- **今回の移行・変換では ActivityLogs を出力しない**: `tools/mapping`（旧→seed 変換）は ActivityLogs を生成しない。旧5 Lists／Salesforce の活動・ToDo・商談メモとの項目対応は**未確定**（Salesforce の実項目は未提供）。確定後に別 Issue／別 PR（HIGH）で「変換規則の追加」として扱う。
- **`LastContactNote`／`LastContactOn` との関係**: 追加済みの `CustomersV1.LastContactNote`（最新連絡メモ・第1弾）は無変更で残す。`LastContactOn` を ActivityLogs から集計するかは未決（既定は手入力のまま。Sprint 計画の判断ポイント）。
- **担当者（Person）**: 移行時は表示名→実在ユーザーの突合が必要。解決できない行は取込を保留し、推測で埋めない。seed／sample の `AssignedTo` は架空の表示名（実在ユーザーに解決されない）なので、**実機の Person 列へは、サンドボックスに該当ユーザーを用意するまで投入しない**。
- **日時**: CSV は ISO-8601（秒まで・タイムゾーンなし。例 `2026-10-05T10:30:00`）。実機でのタイムゾーン扱い（サイト時刻）は適用時に確認する（未検証）。
- **値の上限**: `DurationMinutes` 0〜720、`Summary` 10000 文字、`NextActionNote` 2000 文字は、contract（`validate_item`）と loader の検証で強制する。`lists.json` の `min`／`max`／`maxLength` は ActivityLogs の新列にだけ付く任意キー。**プロビジョニング（`provision.py`／`Invoke-Provision.ps1`）はこれらを列設定へ反映しない**ため、実機適用時は列の検証設定（数値の最小・最大）を別途確認する（適用前の課題。#11 承認後の手順に含める）。
- **選択肢**: 暫定値（PO 指定どおり）。変更は**追加のみ**（既存値を変えない）。
- **dry-run 計画（`provision.py`）**: 追加は `create_list` 1 ＋ `add_field` 10 ＋ `set_index` 3（`ActivityDateTime`／`CustomerId`／`WorkId`）のみ。**削除・改名・既存列の変更は 0**。`schema_diff` の修正計画も `create_list` ＋ `add_column`（10 列）のみで、`destructive: false`。
- **実機適用**: 初回 live 承認（#11）後。本 PR では適用しない。**ロールバック**: ActivityLogs List を削除すれば戻る（他の List から ActivityLogs を参照していないため、既存 List に影響しない）。
- **loader の扱い**: `tools/loader` は ActivityLogs の CSV を**検証し dry-run 計画に載せる**（`wouldCreate: 0`・`executeSupported: false`）が、`execute()` では**書き込まない**（実クライアント未対応・#11 承認前）。書込対応は別 PR（HIGH）。
