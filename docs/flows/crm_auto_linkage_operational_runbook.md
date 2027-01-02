# Flow07/08 運用候補 v2 — Item306

2027-01-02。これは独立HIGHレビュー用のコードと手順です。保存済みlive定義は変更していません。
実リストへの列追加、実データ更新、import、publish、ON、接続・権限変更、PR mergeは含みません。
Flow09/10は直近オーナー決定の停止を維持し、本変更の対象外です。

## 現時点の判定

**1/5再開はNO-GO。** 商談269件の独立監査は新規linked 0 / already-linked 40 / unmatched 229。
229件は同一CustomerCodeの物件がなく、架空物件や氏名・住所類似による紐づけは行いません。
詳細は [集計証跡](../migration/ITEM306_RECONCILIATION_20270102.md)。40件の過去の更新者や更新前状態は未証明です。
本PRで229件を解決したとも、40件を今回書き込んだとも主張しません。

## v1からの変更

| 項目 | v2の動作 |
| --- | --- |
| 既定値 | `properties.state=Stopped`, `dryRun=true`, `dataScope=synthetic` |
| 合成データ | triggerと参照物件・商談のTitleに`[AUTO-LINK-TEST]`が必要。実行中の合成契約から既存実商談への更新を拒否 |
| 業務データ | `dataScope=business`時だけ通常Titleを受け付け、合成Titleを除外。未知のscopeは全件拒否 |
| 更新許可 | `dryRun=false`時だけ。既定のdry-runは読取りと件数Composeのみ |
| Flow07 | 契約を再取得しtriggerのID/Modified/ETag・状態・コードを再検証。親各1件を別Ifで確認後にだけ`first()`を評価 |
| Flow07の商談 | 最新商談のCustomerCode/PropertyCode/Property Lookup IDを物件と照合。WorkId設定済み、未知Phase/Outcome、失注・契約解除、既に成約済みを除外 |
| Flow07の書込み | trimした非空の強い引用形式ETagを検証し、`IF-MATCH`付きREST MERGE。Phase/Outcomeの2列だけ。412は失敗停止 |
| Flow08 | 最新工事のID/Modified/ETagと必須コードを確認後、別Ifで日付を評価。未来日は除外。物件各1件・顧客一致が必要 |
| Flow08の重複防止 | 既存RelatedWorkCodeが1件以上なら起票しない。別途一意列HandoverRequestKey=`FLOW08-HANDOVER:<WorkId>`を同一PostItemで設定 |
| Flow08の採番 | `paginationPolicy.minimumItemCount=5000`。返却件数が5000以上、nextあり、前後のItemCount/LastItemModifiedDate不一致、取得件数とItemCount不一致なら停止。AS-ID競合・int64上限でも停止 |
| Flow08の直前確認 | 工事を再取得しETag一致を確認してから作成。書込み後の工事変更は別リスト間トランザクションでは保護できない |
| タイトル・日付 | WorkIdは230 UTF-16単位以下で合成Titleを255以下へ制限。business時は接頭辞なし。JSTで引渡日から1暦月後を予定日にする |
| 履歴 | trigger/コネクタ/中間の個票出力はsecure inputs/outputs。Composeは件数・固定理由のみ |

元のSharePointサイトとList GUID、埋込み接続参照の参照値は維持します。別サイト・別接続への移送機能はありません。
[独立レビュー全10件への対応表](crm_auto_linkage_review_response.md) に根拠、旧HEAD再現、回帰テストを記録しています。
生成器 `python -I tools/powerapps/auto_linkage_release.py --write` は2本のローカルJSONだけを再生成します。
引数なしは生成差分検査です。HTTPクライアント、認証取得、import、ON機能はありません。

## 既存契約を保つ段階構成

本PRは正本schema、生成contract、schema期待hash、viewsのschema hash、既存seed/loader fixtureを変更しません。
未適用列が既存AfterServiceの`$select`へ追加されることはありません。
将来案の **HandoverRequestKey** は [提案JSON](proposals/afterservice_handover_request_key.json) に隔離し、
`approvedForDeployment=false`です。provisioning/contract生成器はこの提案を読みません。
提案はText、任意、indexed/unique、maxLength=255。RelatedWorkCodeは一意化しません。
列案の採用・正本schema/contract更新は別のHIGH PRと実機互換確認・個別承認へ分離します。

Flow08は実行時にHandoverRequestKeyとAfterServiceIdの列メタデータをGETし、
両方のInternalNameが完全一致し、Text・Indexed・EnforceUniqueValues=trueでなければ書込みへ進みません。
列が無い、権限不足、コネクタ失敗の場合も作成前に停止します。列の作成や設定変更は行いません。

**実機適用前の必須確認:** 任意一意列の空値について、既存の空値が複数あるリストへの追加、
手動受付や既存アプリがキーを省略して2件作成するケース、CSV/import時のnullと空文字をsandboxで確認すること。
これを未検証のまま「既存クライアント互換」としません。拒否が発生する場合は適用せず、
全書込み元の明示キー対応・既存行移行か専用claimリスト方式を別途設計・承認してください。
非空キーの一意性は [Microsoftの一意列仕様](https://support.microsoft.com/en-us/sharepoint/lists/data-and-lists/create-list-relationships-by-using-lookup-columns) を利用します。
個票の履歴保護は [secure inputs/outputs](https://learn.microsoft.com/en-us/power-automate/guidance/coding-guidelines/use-secure-inputs-outputs-triggers) に基づき、import後の実設定を確認します。

ページングは [正式なruntimeConfiguration.paginationPolicy](https://learn.microsoft.com/en-us/azure/logic-apps/logic-apps-exceed-default-page-size-with-pagination#workflow-definition---pagination) を使います。
[Power Automateの上限](https://learn.microsoft.com/en-us/power-automate/limits-and-config#looping-and-debatching-limits) はLowで5000、他profileで100000です。
実アカウントのライセンスは本作業で確認していないため、候補はLowでも保存可能な5000へ固定します。
閾値は全件取得の保証ではないため、5000件ちょうどでも安全側に停止し、将来の大規模化は別途IDカーソル方式を設計します。

## 必要な検証と承認

1. 実装者以外による固定HEADのHIGHレビュー。CIのUbuntu/Windows両方成功、定義再生成差分0、既存schema/contractに新列を混入していないことを確認。
2. POが対象environment/site/list、切替時間、責任者、後続商談→工事フロー、復旧責任者を個別承認。
   229件は正規の物件登録・顧客対応台帳を業務側が是正し、再exportで独立再分類。未解決を残して一括ONしない。
3. 読取りbackupをrepo外へ保存し、Source GUID、全ページ、件数、Modified/ETag、列定義、Flow定義、接続参照、実行履歴を記録。
   今回の最小列スナップショットは監査入力であり、全列復旧backupや履歴監査の代替ではない。
4. 旧07/08と後続・競合writerを止め、実行中runがないことを確認。権限・接続所有者は変更しない。
   列追加と一意設定は別HIGH PR・別承認で管理者が実施。既存AS-IDの重複・不正値、WorkId一意性、既存RelatedWorkCode多重を監査。
5. 既存solutionとFlow IDを確認し、定義をOffで更新する。JSONは参照定義であり、このPRはimport検証済みsolution ZIPを提供しない。
   既存packageへの組込み・接続binding・WDL/OpenAPI検証は実機ゲート。二重Flowを新規作成しない。
6. 合成データでまずdry-run。正常・不一致・欠損・失注・解除・既存工事・重複親・再保存・未知scope・混在Titleを実施。
   trigger/GetItem両方の`@odata.etag`の存在と引用形式を確認。欠損時はModifiedのみへfallbackせず保留する。
   Flow07でProperty Lookupの実出力形状、REST MERGEの2列差分・412を確認。
7. Flow08で同一工事を再保存、別AS-IDで同じHandoverRequestKeyを競合挿入、AS-ID単独競合、応答喪失を模擬。
   初回は最大1件、競合runは失敗停止、再試行時は既存キー照合で作成なしを確認。
   新列の空値共存試験、既存受付ありskip、月末・うるう年・JST日付境界、未来日、走査上限も確認。
8. 合成検証後Offへ戻し、backupと実行証跡を保存。全合成レコードを特定して管理者が承認済み手順で後片付け。
9. businessモードはOff状態で定義パラメータを明示変更し、最初はdryRun=true。
   パラメータはdefinition-levelで、run UIから任意入力できると仮定しない。binding台帳のfalseフラグも承認で整合。
   実行件数と対象が承認された後にのみ、管理者が1件canaryの書込みを別途承認・実施し、再保存で副作用ゼロを検証。
10. 全ゲートと独立readbackが完了するまで本番ONはNO-GO。Flow09/10をこの切替に巻き込まない。

## エラー・復旧

- 07の412、08の一意制約違反（HTTP statusは実環境で確認）、429/timeout/応答喪失は失敗のまま停止。
  自動再試行・キー削除・AS-ID変更での再作成は禁止。Run IDと件数を保存して管理者が同じキーを読取照合。
- 08の応答が失われても、サーバー側に作成済みなら次回はRelatedWorkCode/キー検索で停止する。
  ただし手動writerがキー無しで割り込む場合は一意キーの保護外。旧writer停止と保守窓の編集凍結を必須にする。
- 07は契約・物件と商談を一つのトランザクションで更新できない。08も工事と受付を跨ぐ原子性はない。
  読取り後の別リスト更新は残リスクとして受入テスト・短い編集凍結・監視で扱い、自動削除で帳尻を合わせない。
- 異常時は07/08をOffにし、run停止と生成受付・後続工事の有無を確認。07の2列復元は個別backupと現在ETagで管理者判断。
  後続工事・契約・受付の削除やWorkId解除は [既存rollback](opportunity_to_work_rollback.md) に従い別承認。
  新列を外すrollbackは先にv2の全writerを停止し、キーと受付を保全する。フロー定義だけを戻してONにしない。

## オフライン検証の範囲

`test_auto_linkage_e2e_cases.py` は実JSONを限定WDLインタープリターで実行し、合成サーバーで検索・条件・MERGE・Postを検証します。
未知の式・actionは失敗し、`and`/`or`の全引数を評価することで空配列firstの事故も検出します。
WDLの[if公式資料](https://learn.microsoft.com/en-us/azure/logic-apps/expression-functions-reference#if)は引数の左から右への評価順を記載していますが、未選択分岐の評価有無までは明記していません。
以前のlazy前提を取り下げ、harness既定は全引数を左から右へ評価する保守的モデルです。
加えてlazy-ifモードでも同じ候補の安全性を検証し、必須項目確認と日付変換をaction-level Ifで分離しています。
これは実テナントでのeager/lazy挙動を観測したという意味ではありません。
サーバーのETag・一意性・タイムアウト・nullable column挙動を証明するものではありません。
実機のOff状態と旧成功履歴は、v2のimport成功・E2E成功・本番稼働の証拠には使いません。

## 既存ソリューション更新用パッケージ（Flow07/08）

実機の読取り専用照合（`pac env fetch`、Default環境 `6688ec74-1f29-4f33-b0d1-95b704a57218`、2027-01-02）:

| 項目 | 実測値 |
|---|---|
| ソリューション | `NojimaCRM_AutoLinkage_Sandbox` v1.0.0.0 / Unmanaged |
| Publisher | `DefaultPublisherorg6d54f206`（prefix `new` / option prefix 10000） |
| Flow07 WorkflowId | `c99aca1e-6d61-56d0-88e2-9f4821f41839`（上記ソリューション所属・Draft） |
| Flow08 WorkflowId | `2600939b-4909-5543-92c8-24a07723eae5`（同・Draft） |
| Connection Reference | `new_sharedsharepointonline_9c18c`（shared_sharepointonline、同ソリューション所属） |

Flow07/08は単一ソリューションに所属しているため、同じUniqueName・WorkflowIdでimportすると新規重複フローではなく既存フローが更新されます。
パッケージはv1.0.0.1、Flow07/08とこのConnection Referenceのみを含み、Flow09/10/11や他ソリューションには触れません。
import後もDraft(Off)で、ONへの切替は本書の承認ゲート後に別途実施します。

- 生成: `python -X utf8 tools/powerapps/auto_linkage_package.py --build` → `dist/flows/NojimaCRM_AutoLinkage_Sandbox_1_0_0_1.zip`
- 構造検証: `--verify [ZIP]`（OPC Part URI、content types、solution/customizations、workflowId、connection reference、Draft、サンドボックスsite、破壊操作なし）
- 配備前検証: `--verify-deployment [ZIP]`（全パーツを現行 flow07/08 ソースJSONから再生成した内容とバイト単位で照合。改名・改ざん・余剰パーツ・ソース乖離は失敗）
- 既定（初回import用）: Stopped相当 / `dryRun=true` / `dataScope=synthetic`
- 初回パッケージ SHA-256: `170d666a58122dc3f6a4f4992ef576cabcdc6bdfa725fd3fb029b11c3958f1a4`

| mode | dryRun | dataScope | 出力先 |
|---|---|---|---|
| `default` | true | synthetic | `dist/flows/` |
| `synthetic-live` | false | synthetic | リポジトリ外の `--out` のみ |
| `business-dryrun` | true | business | 同上 |
| `business-live` | false | business | 同上 + `--confirm-business-write`（別途オーナー承認） |

非既定modeはファイル名にmode名（例 `_synthetic_live`）が必須で、リポジトリ内への出力は拒否されます。
検証時は同じ `--mode` を指定します。本パッケージ生成は読取りのみで、import・ON切替・実データ書込みは行いません。
