# PR379 独立レビューへの対応

対象は [Antigravityの全10指摘](https://github.com/tanihidegit/nojima-crm-mock/pull/379#issuecomment-8298568898)。
レビュー対象旧HEAD: `6deb1bb57b6ef9230d880c2e1837260b1378113a`。
修正は同じPRへ追加し、実装者と異なる同Antigravityへ再レビューを依頼する。
コード品質の是正と、実機/1月5日のNO-GO判定を分ける。実機操作・実データ書込み・ON・mergeは行わない。

## 全10件の対応表

| 指摘 | 旧HEADの確認・再現 | 修正・検証 |
| --- | --- | --- |
| BLOCKING-1 | JSON/harnessとも誤った`pagination`、上限100000。正式キーは公式例の`paginationPolicy` | 正式キーとLow対応上限5000へ統一。到達時は完全取得とみなさず停止。next、前後ItemCount/LastItemModifiedDate、取得件数を照合。回帰01〜05は4999/5000/5001件を実ページで取得し、未知キー/高すぎるpolicy/欠落/ドリフトを検出 |
| BLOCKING-2 | 旧contractのAfterService SELECTに未適用列がある | 正本schema/contract/hash/views/seed/loader fixtureと旧pinテストへの変更を全撤回。mainと同一。任意一意列は`proposals/afterservice_handover_request_key.json`へ隔離、承認false。現行契約は未適用列を参照しない。Flow08候補は列無し404で停止し、proposalは別HIGH PR・互換性検証・個別承認が必要 |
| MAJOR-1 | 旧harnessは`if(true,'ok',int('bad'))`で`ok`を返すlazy実装。公式資料がeagerを明示するというレビューの断定は下記の留保が必要 | lazyを実機仕様とする前提を撤回し、既定harnessは全引数を左から右へ評価する保守的モデル。lazyモードでも候補の同じ安全性を試験。必須項目・trim後空白・鮮度If通過後だけ、別Ifで日付変換。回帰06〜09で評価モデルとトリガー後空白ドリフトを検証 |
| MAJOR-2 | 旧否定系はwrites=0だけで、trigger不成立と本体skipを区別できない。旧fakeはschemaを省略しても一意列ありと捏造し、HTTP対象を固定していた | 回帰08〜21は有効triggerを固定し、後からドリフト/削除を起こして実際のGetItem・Summary到達を確認。schemaはfixtureへ明示、欠損は404。HTTPのsite/GUID/URI/引用ETagを検証。OData text eqとuniqueは大小文字を無視し、WDLの完全一致ゲートと区別 |
| MAJOR-3 | 正常レコードの旧dry-runで07/08両方eligibleCount=0を再現 | `condition(..., else_eligible=1)`をApplyのdry-runだけへ指定。Plan08追加。既定試験でSummaryのeligible=1/write=0と、本体到達を検証。不適格は従来どおりeligible=0 |
| MAJOR-4 | 先頭空白付きテストTitleで旧businessのwrite=1、同一ModifiedでETagだけ更新した工事でも旧write=1を合成再現 | schemaはInternalNameも完全一致。Titleはtrimしてscope判定。ETagはtrim後の強い引用形式・非空・埋込み引用/制御/空白なしを検証し、ヘッダーにもtrim値を使用。trigger/current双方ETagを必須化し一致検査、欠損時はModifiedのみへfallbackしない。回帰08〜21 |
| MINOR-1 | 旧CLIはopportunities件数だけ。正しい工事1件と顧客矛盾工事1件が混在しても旧理由はUNAPPROVED_DIRECT_CANDIDATE | 形式によらず3リスト全てのexpected件数を必須とし、計数manifestをsummaryへ保存。途中切れCSVを拒否。混在はCONFLICTING_DIRECT_WORK_EVIDENCEとして保留。監査テスト14件 |
| MINOR-2 | 旧repo内集計書に個人端末の絶対パスあり | `<outside-repo-scratch>`の匿名表記へ置換。実保存場所はrepo外の担当者向け報告でのみ管理 |
| MINOR-3 | 旧Flow08 purposeに一意キー・dry-run・事前検査の説明がない | Off/合成dry-run、最新工事/物件、未承認proposalの一意キーとInternalName/型/索引/一意検査を明記。bindingの必須列は現在の実機schemaでなく将来release条件であることも明記 |
| MINOR-4 | 旧WorkId239で合成Title264を再現 | WorkIdを230 UTF-16単位以下とし、最長Titleを255へ制限。231は本体skip。回帰22/23でASCII境界と補助文字115/116個を検証。fakeもUTF-16単位で検査 |

回帰番号は `tools/powerapps/tests/test_auto_linkage_review_regressions.py` のtest01〜test25を指す。24/25は閾値超過のページ単位overshootと、閾値未満でもnextがある場合の停止を追加検証する。
旧HEADの再現はGit objectから読んだ定義/harnessを合成データで実行したもので、実SharePointで再現したという意味ではない。
個票・認証情報・旧定義の再配備は使用しない。

## 公式根拠と断定の限界

- [公式pagination設定例](https://learn.microsoft.com/en-us/azure/logic-apps/logic-apps-exceed-default-page-size-with-pagination#workflow-definition---pagination)は`runtimeConfiguration.paginationPolicy.minimumItemCount`を示す。閾値はページ単位取得の目標であり、完全性の証明ではないため、候補は件数と前後metadataでも確認する。
- [Power Automate上限](https://learn.microsoft.com/en-us/power-automate/limits-and-config#looping-and-debatching-limits)はLowで5000、他profileで100000。今回の実アカウントのlicense/profileは未確認なのでLowへ合わせる。レビューの「この実アカウントでは必ずInvalidPaginationPolicy」という断定までは実機で確認していない。
- [WDL if公式資料](https://learn.microsoft.com/en-us/azure/logic-apps/expression-functions-reference#if)にあるのは評価順の説明であり、未選択分岐を必ず評価/必ず省略するという明記はない。この資料だけから実Power Automateの全分岐eagerを証明したとは扱わない。旧lazy前提にも根拠が不足していたため取り下げ、コードはどちらにも安全なaction分岐、テストは既定eagerと補助lazyの両方で検証する。実機評価モデルの観測は別承認の合成E2Eで行う。
- [SharePoint REST ETag](https://learn.microsoft.com/en-us/sharepoint/dev/sp-add-ins/working-with-lists-and-list-items-with-rest#using-etag-values-to-determine-document-and-list-item-versioning)はIF-MATCH不一致時の412を説明する。候補はwildcardや不正引用を送らず停止する。
- [SharePointの一意列](https://support.microsoft.com/en-us/sharepoint/lists/data-and-lists/create-list-relationships-by-using-lookup-columns)は一意性が大小文字を区別しないと説明する。fakeはASCIIコードのこの挙動を再現するが、全localeの照合順序や任意一意列の空値共存を証明しない。
- [単一行テキストの上限](https://support.microsoft.com/en-us/sharepoint/lists/data-and-lists/list-and-library-column-types-and-options)に合わせ、合成Titleも255以内にする。

## 検証・引き継ぎ

対象テストは構造11、既存graph実行24、レビュー回帰25、監査14。定義生成差分0と既存contract checkも確認する。
全体テストとUbuntu/Windows CIの最終結果、固定HEADはPR本文とrepo外の提出報告を正本とする。
正本schema/contract/fixtureがbase mainと同一であることをGit diffでも確認し、他担当のuntracked evidenceは変更もstageもしない。

**残るゲート:** 同Antigravityの独立再レビュー、別HIGH schema PRと空値/既存writer互換性、実triggerのETag出力、package/import/接続binding、合成E2E、PO個別承認。
229件の正本CSV待ちは別の上流課題であり、このコード修正の着手・検証を止める条件にはしない。
1月5日再開は引き続きNO-GO。実機変更・Flow ON・mergeはこの修正フェーズに含めない。
