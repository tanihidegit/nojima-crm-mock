# 顧客データ.xlsx → CustomersV1 インポート テスト計画

**状態:** 設計のみ。テスト用入力は独立に作成した架空データとし、実ブック/実顧客値から合成・転記しない。

## 目的と前提

列対応・値域・ID規則がPO/データ責任者承認済みになった後、取込実装の受入れに使う。承認前はdry-runのみで、CustomersV1への書込を合格条件に含めない。実行は隔離sandboxで行い、構造/列名、行数、エラーコード等だけを証跡に残す。

| ID | 観点 | 架空フィクスチャ/操作 | 合格条件 |
|---|---|---|---|
| UT-01 | 列マッピング | 承認済みクロスウォークの各Excel列に識別しやすい架空値を設定して変換 | 出力の各内部列、型、正規化結果が期待値と一致。未承認列は出力されない。 |
| UT-02 | 必須列・キー | 必須見出し欠落、空CustomerId、重複CustomerId、列名重複 | 書込ゼロで明示的エラー。エラーに個人値を含めない。 |
| UT-03 | Choice/型 | 有効な選択肢、不明Choice、空欄、日付境界/不正日付、文字長境界 | 有効値のみ通過。不正値は該当行を隔離し、部分書込なし（既定）。 |
| UT-04 | 名寄せ候補 | 正規化後同姓名、別電話/住所、同一電話または住所候補、複数候補、法人表記差 | 候補を検知して`重複候補`相当の確認へ送り、自動統合/自動更新しない。未承認の電話/住所は入力自体を拒否。 |
| ID-01 | 冪等性 | 同一ファイル指紋・同一RunIdで2回dry-run、および承認済みsandbox適用を2回 | 2回目の追加0件、既存重複0件。RunId/SourceRowKeyの照合が再現可能。 |
| ID-01a | 台帳の再実行 | 同一`(SourceRowKey, SourceRunId)`で`Action=applied`済みの行を再試行 | CustomersV1への再書込なし、`PlannedAction=スキップ`。 |
| ID-01b | 別RunIdの更新 | 同一SourceRowKeyで新しいSourceRunIdを発行し、変更済み架空顧客を適用 | 永久スキップせず更新。ImportVersionが1増え、CustomersV1.RunIdが新SourceRunIdに一致。台帳は別ペアで履歴保持。 |
| ID-01c | dry-runから適用 | 同一行をdry-runで記録後、承認済みsandbox適用を実施 | Actionが成功時のみ`applied`へ昇格し、`ImportedAt`は保持。TargetImportVersionが反映後版と一致。失敗時は`pending`/`failed`。 |
| ID-01d | 全ページ/一意性 | 対象ペアを2ページ目に置き、別RunIdの同一SourceRowKeyと同一ペア重複も含めてcreate/update入口を実行 | 全ページ取得後にペア一意性を検査し、同一ペア重複はcreate/update前に拒否する。別RunIdのペアは別履歴として許容する。 |
| ID-01e | 宛先不変 | 既存ペアの再試行候補でTargetCustomerIdを別の架空CustomerIdへ差替える | update callbackとCustomersV1 writeの両方が呼ばれず、宛先変更エラーとなる。 |
| ID-01f | ペア並行実行 | 同一ペアの二つのwriterが同時に作成しようとする | pair-scoped exclusive lockで列挙からcreate/update完了まで直列化する。RunId全体だけの排他を使わない。 |
| ID-02 | 入力並べ替え | 同一架空行を異なる行順に並べ替え | 同一顧客キーに対する操作分類とターゲット内容が一致。行番号にIDが依存しない。 |
| DF-01 | 既存更新 | 既存架空顧客の承認済み列を1つ変更、別列は空欄にする | 承認済み変更だけ更新し、空欄は既存値を消さない。CRM側編集競合は要確認で停止。 |
| DF-02 | 追加・削除候補 | 新規架空顧客追加、既存顧客を入力から除外 | 新規は追加候補、欠落顧客は削除候補レポートのみ。削除/無効化を実行しない。 |
| ER-01 | 文字コード | UTF-8 BOMあり/なし、CP932対応を承認時に指定、無効バイト列 | 仕様で許可した形式のみ正しく読める。文字化け/不正バイトを検知した場合は書込ゼロ。 |
| ER-02 | 不正構造 | シート名違い、ヘッダー行ずれ、空シート、数式エラー、非表示行、想定外の追加列 | fail-closedし、対象範囲を曖昧に処理しない。 |
| ER-03 | 部分失敗/再試行 | sandboxで一時的なスロットル/接続失敗、特定行の拒否を模擬 | RunIdで再開でき、再実行の重複0。未完了/失敗/成功件数が照合できる。 |
| ER-04 / T-5 | ExpectedPrior一致 | CustomersV1.ImportVersionを期待prior値のままにし、台帳にExpectedPrior/ExpectedNextが保存済み | 起動時reconciliationで未反映と判定し、Actionをfailedにして同一ペアで再試行できる。 |
| ER-05 / T-6 | CustomersV1成功後の台帳失敗 | pendingを書き、CustomersV1更新を成功させた直後に台帳Action更新を失敗させる | CustomersV1.ImportVersion=ExpectedNextかつRunId一致を起動時に検知し、Action=applied/TargetImportVersion=ExpectedNextへ補正する。 |
| ER-06 / T-7 | 同時実行・ETag競合 | 2実行で同じ顧客の同じETagを読み、片方を先に更新してもう片方をIf-Matchで実行 | 片方のみ成功し、他方は412/Action=conflict。再読込と新しい期待版で版を飛ばさず再試行する。 |
| ER-07 | stale版/再照合 | pendingのExpectedNextを超える版がCustomersV1にあり、RunIdが別実行 | 台帳をstaleにし自動appliedと誤認せず、最新版/ETagを取得して再判定する。 |
| ER-08 | 中断RunIdの再開/破棄 | RunId内にapplied/pending/failedを混在させ、中断後に再開または破棄 | 再開時は同一RunIdのapplied行のみスキップし未完了だけ処理。破棄後は新RunIdで実行。 |
| ER-09 | rollback | 適用済みの合成顧客を保存済み前版へ復元 | 旧値/ImportVersionを復元し、台帳は`rolled_back`。再実行は新SourceRunId。 |
| AU-01 | dry-run/ログ | dry-run実行とレポート検査 | dry-runはCustomersV1への書込なし。照合台帳への監査記録のみ`Action=dry-run`で許容。件数・行番号・匿名化コードのみで個人値/自由記述なし。 |
| AU-02 | 保持/権限 | 合成台帳行で権限・保持設定を確認 | 管理者Full、他役割Read。1年以上保持し、月次アーカイブ後に件数/キーが一致する。 |

## 終了判定

全必須テスト合格、schema再照合、既知未決事項の承認、バックアップ復旧リハーサル、管理者レビューを実装PRの受入条件とする。テスト証跡に実データ、原本ファイル、ハッシュ化していない顧客キーを保存しない。
