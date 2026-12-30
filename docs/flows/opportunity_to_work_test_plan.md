# 商談→工事 遷移フロー 検証/テスト仕様

仕様: `docs/flows/opportunity_to_work_transition.md`。テストデータは架空データのみ。実行は検証用サイトのみ。

## 前提データ
- 顧客 C1001（物件 B0001 あり）/ C1002（物件 B0002 あり）/ 物件なしの顧客1件。商談は新規に作成する。
- 各ケース開始前に WorkHistory の件数と `OpportunityCode` 一覧を記録（比較用）。

## A. 単体（正常系）
| # | 操作 | 期待 |
|---|---|---|
| A1 | OPP(新築工事, C1001, Property=B0001) を Phase=`7.契約`, Outcome=`成約` に更新 | WorkHistory が**1件**増える。§4 の転記列が仕様どおり（Customer, Property, WorkType=`新築`, OpportunityPhase=`7.契約`, WorkClass=`通常`, Amount=EstimatedAmount, AssignedTo=SalesOwner, Source=`Opportunity転記`, WorkStatus=`デザイナー打合せ開始`, ContractStatus=`本契約`, ContractSignedOn=今日, Opportunity/OpportunityCode=元商談, RunId 付与） |
| A2 | WorkCategory=`リフォーム工事(100万円以上)` | WorkType=`内装リフォーム` |
| A3 | WorkCategory=`増改築工事` / `大規模リノベーション` | WorkType=`増改築` |
| A4 | WorkCategory=`小口工事(100万円未満)` | **作成されない**（対象外）。ログも出ない |
| A5 | Phase のみ `6`→`7`（Outcome=進行中） | 作成されない |

## B. 書き戻し
| # | 操作 | 期待 |
|---|---|---|
| B1 | A1 の後、元商談を開く | WorkId = 新 WorkHistory（LookupId 一致）。WorkHistory.Opportunity と相互に辿れる |
| B2 | WorkHistory.OpportunityCode と Opportunities.OpportunityId | 一致（ミラー） |
| B3 | Customer/CustomerCode、Property/PropertyCode | それぞれ Lookup と Code が一致 |

## C. 冪等
| # | 操作 | 期待 |
|---|---|---|
| C1 | A1 の商談を再保存（別項目の編集）／フロー再実行 | WorkHistory 件数**不変**（WorkId 設定済みスキップ） |
| C2 | 系統1 実行後に系統2（手動ボタン）を押す | 件数不変 |
| C3 | 系統1 と系統2 をほぼ同時に起動（同一商談、`WorkCreationLock` 配備環境） | `WorkCreationLock` の ETag 条件付き更新により**一方のみ成功**、他方は `LOCK_HELD` で冪等スキップ（系統2は「別の処理が実行中/完了」表示）。**最終的に WorkHistory は1件のみ**。ActivityLogs に失敗行なし |
| C3b | ロック列**未配備**の旧環境（フォールバック G1〜G5）で C3 を 10 回反復 | 非原子の窓があるため2件作成され得る。その場合 G5 はどの行も `WorkId` に採用せず、`DUPLICATE_WORKID` と `ActiveMatches` / `ManualReconciliationRequired` を記録し、担当者へ照合を要求する |
| C3k | `OpportunityCode` 一致が0件 / 1件 / 複数件の合成 fixture | 0件は通常作成し、1件はその行だけを復旧リンクする。複数件は作成/採用を停止し、`WorkId` を空のまま `DUPLICATE_WORKID` の決定的な診断ログを1件記録 |
| C3c | ロック取得の二重試行耐性: 同一商談で L2（ETag 条件付き更新）を2プロセスから同時に実行／ロック保持中に再実行 | 成功は1プロセスのみ（他は 412→`LOCK_HELD`）。保持中の再実行は作成なし。成功時に `LockToken` がちょうど +1 される |
| C3d | **fencing**: 保持者Aを L3（作成直後）で一時停止 → 期限(10分)超過後に保持者Bが奪取（`LockToken` +1、ETag 条件付き）→ Bが完了 → Aを再開 | A は L4/L5 で再取得した LockToken 不一致により `LOCK_FENCED` と判定され、自分の行を**削除せず廃棄マーク**（`Source='Opportunity転記(廃棄)'`／RunId `-ABANDONED`）。`WorkId` は B のコミット値のまま。**有効な WorkHistory は1件**、ActivityLogs に `ErrorCode=LOCK_FENCED` 1件 |
| C3e | 奪取後、Bが A の残した行を採用（行 ETag 条件付きで `-ADOPTED-T{T}` を付与）した状態で A が再開 | A の廃棄マーク更新は行 ETag 不一致（412）→ 行を再読取して `-ADOPTED-` を確認し**廃棄しない**（`LOCK_FENCED` のログのみ）。採用済み行は壊れず `WorkId` の参照先として有効。逆に A が先に廃棄済みなら B は `-ABANDONED` 行を採用しない。**同じ行で採用と廃棄が両方成功することはない** |
| C3f | 実装レビュー項目: 期限切れ奪取で `LockToken` を +1 せず上書きしていないか | L2 は期限切れ奪取でも +1 必須。+1 しないと旧保持者を fencing できない |
| C3g | LOCK_FENCED 発生後の状態検証（C3d の後） | A の WorkHistory は**削除されず**廃棄マークのみ付いて残る。B の WorkHistory が `Opportunities.WorkId` の**正式な参照先**。`WorkId` が廃棄行を指していないこと。後片付けスケジュールの抽出一覧（§7.1.3）に A の行が載り、PO 確認のうえ手動削除すると有効データに影響しない |
| C3h | **通常の商談更新による 412**: ロック保持中（L3〜L5 の間）に別ユーザーが商談のメモ欄などを編集して ETag を変える | L5 が 412 になる。**再試行の前に `WorkId` を再検証**し（null のまま）、`LockToken == T` かつ保持者が自分のため **LOCK_FENCED にならず**、バックオフ（1/2/3 秒、N=3 以内）後の再試行で成功しコミットされる。行は廃棄されず `LOCK_FENCED` ログなし。N 回超過時は `WRITEBACK_FAILED`（廃棄・削除なし）。**再試行時に `WorkId` が既に他の行を指していたら自分の書込みを中止し廃棄マーク**（C3j） |
| C3i | **後片付けの2段階**: 孤児行 X を日次バッチが検出（段階1: 行 ETag 条件付きで `-ABANDONED-SWEEP`）。その後、PO の削除前に C4 再実行が X の採用を試みる | 採用は廃棄マークを検出して**拒否**（`LOCK_FENCED` を記録、保持者は新規行を作って継続）。段階2で X を参照する `WorkId` は0件と再確認され、**参照切れなく安全に削除**される。段階1と採用が同時に起きても行 ETag により片方だけ成功し、採用された行は段階1でマークされず（412→参照ありで候補外）削除されない。参照が1件でもあれば削除せず警告を記録して次回バッチへ回る |
| C3j | 412 発生後の `WorkId` 再検証: 保持者Aの L5 が 412 になった間に、別経路（手動/他プロセス）が商談の `WorkId` に別の行 Y を書いた | A は再取得で `WorkId` が既に非null（Y）を検知し、**自分の書込みを中止**。A の WorkHistory は `-ABANDONED-WONRACE`（行 ETag 条件付き）にマークされ**削除されない**。ActivityLogs に `ErrorCode=WRITE_OBSOLETE` が1件。`WorkId` は Y のまま。`WorkId` が自分の行を指している場合は正常終了（廃棄しない） |
| C4 | WorkId をわざと空にして再実行（書き戻し失敗の模擬） | 既存 `OpportunityCode` を検出し**新規作成せず**書き戻しのみ |

## D. 失敗/欠損
| # | 状況 | 期待 |
|---|---|---|
| D1 | Property / PropertyCode 未設定（両方または片方） | 保存前に停止しWorkHistoryを作らない。ActivityLogs に `ActivityType=PropertyIssue`・`ErrorCode=PROPERTY_REQUIRED` を記録し、既存物件の照合/登録を人手確認へ回す |
| D2 | Lookup先削除/無効、PropertyCodeが存在しない、またはLookup/Code不一致 | 保存前に停止しWorkHistoryを作らない。ActivityLogs に `ActivityType=PropertyIssue`・`ErrorCode=PROPERTY_NOT_FOUND` を記録し、物件確認ビューで検出する。Opportunityの候補なし・同住所別建物は同様に自動解決せず人手判断へ |
| D6 | WorkHistory.Property / PropertyCodeの旧レコード空欄 | schema/contractは両列optionalのまま。旧行は変更せず読み込み/検証できる。標準ロック経路（L3）では既存検索より先に商談の顧客・確認済み物件検証を実行するため、商談側の物件参照が未設定のままでは未接続の旧物件空欄 WorkHistory を自動修正・自動リンクせず `PROPERTY_REQUIRED` で停止する |
| D3 | 物件の顧客≠商談の顧客 | **作成されない**。`ActivityType=その他`・`ErrorCode=PROPERTY_CUSTOMER_MISMATCH` を ActivityLogs に記録、商談の WorkId は空のまま |
| D4 | WorkHistory 作成を失敗させる（権限剥奪等の模擬） | `CREATE_FAILED` を記録。商談は不変。復旧後に系統2で再実行し1件作成 |
| D5 | 書き戻し失敗 | WorkHistory は残る。`WRITEBACK_FAILED` を記録。C4 の手順で復旧 |

## E. Edge（作成しない）
| # | 状況 | 期待 |
|---|---|---|
| E1 | Phase=`7.契約`, Outcome=`失注` | 作成なし |
| E2 | Phase=`7.契約`, Outcome=`契約解除` | 作成なし（既存工事があっても自動変更しない） |
| E3 | `成約` → `契約解除` に変更 | 既存 WorkHistory は**そのまま**。ロールバック手順書で人が判断 |
| E4 | `成約` → `進行中` に戻して再度 `成約` | WorkId 設定済みなら作成なし |

## F. オフライン（CI で回るもの）
- `python -m pytest tools/schema_diff tools/loader tools/provision tools/seed tools/sanity tools/e2e tools/migration tools/dq`
- サンプルの相互整合: Opportunities.WorkId ↔ WorkHistory.Opportunity、Property ↔ PropertyCode、顧客一致（`tools/seed/test_seed.py` で検証）。

## 合格基準
A–E 全ケース合格、ActivityLogs に想定外の失敗行がないこと、WorkHistory の `Source='Opportunity転記'` 行がすべて OpportunityCode を持つこと。
