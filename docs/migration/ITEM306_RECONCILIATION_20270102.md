# Item306 商談→物件 再照合の集計証跡

2027-01-02 10:55–10:57 JST。Item305/306の引き継ぎとGitHub main `feef5e62e6d5a0639ca0c0c1c128ccdbc5fb26df`を照合。
この番号はOrca Itemであり、GitHub PR #305/#306とは異なります。mainのpush CI run 53224519442はsuccessでした。

## 認証済みread-only監査

公式Computer Useで既存ChromeからSharePoint REST GETの表示を読み、最小列のAtom feedをrepo外へ保存しました。
cookie/token取得、XHR intercept、既存browser終了、個票更新、Flow設定変更は行っていません。
入力はコード・Lookup ID・Outcome・Modifiedのみで、氏名・住所・電話・金額は取得していません。
ブラウザ画面の集計と、保存XMLを別経路でparseしたオフライン監査結果を照合しました。

| リスト | GUID | 取得件数 | nextリンク | SHA-256 |
| --- | --- | ---: | ---: | --- |
| Opportunities | a4717e2c-6ae4-4927-abcb-416e927bc396 | 269 | 0 | c41bd7c9aa31ffd7ab531461064db03fbc488cab48d4752c7d7281d439d3e947 |
| Properties | 274d16a4-25c7-426c-9df6-236f291cb48e | 1027 | 0 | 3621c3642f308786af065fdc63510ff9f0bd7d480e99afe7fa55861b9c7c77db |
| WorkHistory | 37f87192-e9ee-43cc-9260-83211c84a63e | 1066 | 0 | 081c86f4230e920e282a9ae64fdabbcd4128aac249102ea784571d11dad6f747 |

サイトは`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`。3リストを跨ぐ原子的snapshotではありません。
書込み前には保守窓で新たにexportし再監査する必要があります。今回の資料は復旧用全列backupではありません。

## 269件の重複なし分類

| 分類 | 件数 | 根拠 |
| --- | ---: | --- |
| linked | 0 | 今回のwriteは0。過去の作業者による書込みを新規実績に計上しない |
| already-linked | 40 | 商談PropertyCodeの物件が一意に存在、物件CustomerCode一致、商談Property Lookup IDも同じ物件 |
| unmatched | 229 | すべてNO_PROPERTY_FOR_CUSTOMER。同じCustomerCodeの物件が0件 |
| 合計 | 269 | 商談item ID・OpportunityIdがともに269個一意、分類間重複0 |

229件のOutcomeは失注173 / 成約46 / 進行中10。顧客コード空欄は0。
直接OpportunityCodeを指す工事のある未紐づけ商談は38件ですが、同顧客の実在物件へ繋がる根拠は0件。
既存40件のうち直接商談参照がある工事は1件で、その工事のPropertyCodeが空欄でした。
商談側のCode/Lookup/顧客一致は有効なのでalready-linkedに計上しますが、隣接工事側の未整備として保留します。
非空の工事コード・顧客コードと商談の矛盾は0件です。監査ツールは非空の矛盾があればunmatchedへ移します。
工事の文字列コードだけから物件を創作したり、複数商談を氏名の類似でまとめたりしません。
従来の台帳helperは成約だけを対象にするため、全269件の照合には新しい`audit_property_links.py`を使用します。

## Flow liveの証拠と限界

Default environment `Default-6688ec74-1f29-4f33-b0d1-95b704a57218` の詳細画面を10:57 JSTに確認。

| フロー | ID | 表示状態 | 表示された28日履歴 |
| --- | --- | --- | --- |
| 07 | c99aca1e-6d61-56d0-88e2-9f4821f41839 | オフ | 0件 |
| 08 | 2600939b-4909-5543-92c8-24a07723eae5 | オフ | 12/27 13:39成功3秒、13:41成功622msの2件 |

両方ともNojimaCRM_AutoLinkage_Sandbox solution内。詳細画面の一般警告は
「このフローには潜在的な問題があります。フロー チェッカー を開いて詳細を確認してください。」でした。
その後、共有Chrome担当がChecker詳細を読取確認し、コーディネーター経由の`msg_4c852570395b`で
**各エラー0・警告1、内容は「このフローはオフです」「オンにするまでトリガーされません。」のみ**と報告しました。
警告はOffの説明であり、定義エラーと解釈しません。この追加確認で編集・保存・有効化はありません。

live定義JSONの全export/version/parameter値は今回未取得です。repoのv2定義は未適用であり、
旧成功履歴をv2のE2E成功とはしません。Flow09/10は停止維持指示を確認し、操作していません。
旧workerの末尾transcriptは読取りましたが、取得はboundedで、過去全変更・承認の網羅確認にはなりません。
今回の書込み承認は仮定せず、40件の過去更新者と変更前backupは未証明です。

## 保存場所と再現

個票を含む入力・分類CSVはrepo外の次の場所です。`<outside-repo-scratch>`は担当者が別管理するローカル保存先を表します。

- `<outside-repo-scratch>/item306_opportunities_20270102.xml`
- `<outside-repo-scratch>/item306_properties_20270102.xml`
- `<outside-repo-scratch>/item306_works_20270102.xml`
- `<outside-repo-scratch>/item306_audit_20270102_run5/classification.csv`
- 同ディレクトリ`summary.json`。`--expected-opportunities 269`を明示したrun5/run6で完全一致。
  分類CSVのSHA-256は`8bb8bf10dc9d2fa6f0f32bc5c58531201d318c95788e9cec3a2d7dad0cd92df5`、
  summary JSONは同ディレクトリのファイルを参照（隣接工事の空欄件数1を含む）。

```powershell
python -I tools/opportunity_import/audit_property_links.py --opportunities <outside-repo-o.xml> --properties <outside-repo-p.xml> --works <outside-repo-w.xml> --expected-opportunities 269 --expected-properties 1027 --expected-works 1066 --out-dir <new-outside-repo-run-directory>
```

全Outcomeを対象にし、3リスト全てのmanifest件数不一致・欠損列・重複キー・ページ未完了を拒否。CSVも同じ必須列で利用可能です。
上記run5/run6は初回監査版で保存された履歴であり、今回のコード修正後に実データを再取得したという意味ではありません。
出力先が別worktreeを含むGitリポジトリ内なら拒否し、既存runは上書きしません。
一意な直接工事候補が将来見つかっても`UNAPPROVED_DIRECT_CANDIDATE`でunmatchedに残します。
一致する工事と顧客/物件が矛盾する工事が混在すれば`CONFLICTING_DIRECT_WORK_EVIDENCE`で保留します。
監査ツールにはCRM書込みや物件生成機能がありません。

**1/5再開判定: NO-GO。** 上流で229件の正規物件・顧客対応を是正し、固定HEADの独立HIGHレビュー、
新列・空値共存・package import・合成E2E・本番経路1件・冪等性・復旧証跡・個別PO承認が揃うまで停止を維持します。
具体的な手順は [Flow07/08運用候補runbook](../flows/crm_auto_linkage_operational_runbook.md) を参照。
