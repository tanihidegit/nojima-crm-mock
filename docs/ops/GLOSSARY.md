# 用語集（現場向け・営業／工事／設計）

- **対象**: 11/30 限定利用の指名利用者。
- **作成**: 2026-11-26（基準: `origin/main` = `3d381dd`）。
- **位置づけ**: [ROLE_USAGE_GUIDE.md](ROLE_USAGE_GUIDE.md) §7 の用語表を拡張した現場向けの用語集。**新しい定義・PO決定は作らない**。矛盾があれば原典（ROLE_USAGE_GUIDE・[LEGACY_TO_V1_MAPPING.md](../mapping/LEGACY_TO_V1_MAPPING.md)・各リストの列定義）が正。
- **書き方のルール**: 各用語に「このCRMでの意味」と「類義語／英語」を併記。原典に根拠がない事項は「**要PO確認**」、一般的な説明のみで原典に記載がないものは「（一般用語）」と明記する。
- **関連**: [FIELD_FAQ.md](FIELD_FAQ.md)・[CHEAT_SHEET.md](CHEAT_SHEET.md)

## 1. 業界用語（建設・リフォーム）

| # | 用語 | このCRMでの意味 | 類義語／英語 |
|---|---|---|---|
| 1 | 見込み | 顧客ステータス `見込み`。サンプルデータでは工事がない顧客。移行時は「工事実績なし・商談中なし」の顧客に導出（PO決定 #5） | 見込客／Prospect, Lead |
| 2 | 商談中 | 顧客ステータス `商談中`。**顧客ステータスの区分**で、Salesforce の商談フェーズ（提案・見積）ではない（商談フェーズは 11/30 後） | 商談／In negotiation |
| 3 | OB | 顧客ステータス `OB`。工事の実績がある顧客（移行時「工事実績あり→OB」） | オーナーOB・既存顧客／Past customer（一般用語。語源の社内定義は要PO確認） |
| 4 | 小口 | 工事区分 `小口`（`WorkClass`）。小規模工事の区分。**移行分は一律 `通常`**（PO決定 #4）。小口の金額基準は**要PO確認** | 小規模工事／Small job |
| 5 | 小口のみ | 顧客ステータス `小口のみ`。サンプルデータでは小口工事だけを持つ顧客。移行では付与しない | 小口顧客／Small-job-only customer |
| 6 | 通常（工事） | 工事区分 `通常`。旧データ移行分の既定値 | 一般工事／Standard job |
| 7 | 計画 | 工事状況 `計画`。着工前の区分（設計・計画段階を含むが、細かいフェーズは表せない） | 着工前／Planned |
| 8 | 施工中 | 工事状況 `施工中`。着工後・完成前 | 工事中／In progress |
| 9 | 完成引渡済 | 工事状況 `完成引渡済`。完成して顧客に引き渡し済み。`完成引渡日` を入れる運用 | 完工・竣工引渡／Completed & handed over |
| 10 | 完工（完成） | 工事が完成すること。このCRMでは `完成引渡済` と `完成引渡日` で表す。「完工」の社内定義の差は**要PO確認** | 竣工／Completion |
| 11 | 着工 | 工事を始めること。`着工日`（`StartDate`）に入れ、状況を `施工中` に | 工事開始／Construction start |
| 12 | 引渡し | 完成した物件を顧客に渡すこと。`完成引渡日` に対応 | 引き渡し／Handover |
| 13 | 工種 | 工事の種類（`WorkType`）。外壁・屋根／内装リフォーム／水回り／増改築／設備／補修・点検／その他。空欄許容 | 工事種別／Work type |
| 14 | 外壁・屋根 | 工種の選択肢の一つ | 外装／Exterior |
| 15 | 内装リフォーム | 工種の選択肢の一つ | 内装／Interior renovation |
| 16 | 水回り | 工種の選択肢の一つ（台所・浴室・トイレ等。具体範囲は一般用語） | 水まわり／Plumbing areas |
| 17 | 増改築 | 工種の選択肢の一つ。例題 C1003 の工事 W00003 の工種 | 増築・改築／Extension & renovation |
| 18 | 補修・点検 | 工種の選択肢の一つ（アフター管理そのものは 11/30 後） | メンテナンス／Repair & inspection |
| 19 | 建物種別 | 物件の種別（`BuildingType`）。戸建／マンション／アパート／店舗／事務所／工場・倉庫／その他 | 物件種別／Building type |
| 20 | 築年 | 物件の築年（`BuiltYear`） | 建築年／Year built |
| 21 | 物件 | 顧客に紐づく建物の情報（`Properties`）。顧客ごとに代表 1 件（PO決定 #1） | 不動産・現場／Property |
| 22 | 工事履歴 | 工事ごとの状況・担当・日付のリスト（`WorkHistory`） | 施工履歴／Work history |
| 23 | 顧客区分 | `CustomerType`。`個人`／`法人` | 個人・法人／Customer type |
| 24 | 担当営業 | 顧客の担当営業（`SalesRep`、テキスト） | 営業担当／Sales rep |
| 25 | 実績担当者 | 工事の実績上の担当者（`AssignedTo`、テキスト）。設計担当・プランナーと同一かは**未確認** | 工事担当／Assigned to |
| 26 | 設計担当 | 設計担当・設計進捗の列は**存在しない**（11/30 後、Issue #95） | プランナー・設計者／Designer |
| 27 | 最終接点日 | 顧客と最後に接点を持った日（`LastContactOn`）。現場が更新しうる唯一の連絡記録列（編集可否は要PO確認） | 最終連絡日／Last contact date |
| 28 | 売上計上日 | `SalesRecordedOn`。`CompletedOn` とは別項目。定義のみで実機未適用（11/30 後） | 計上日／Sales recognition date |
| 29 | 売上計上額 | `Amount`。検証用の金額で売上の正本ではない | 金額／Amount |
| 30 | 名寄せ | 重複顧客を整理すること（`DedupState`）。`通常`／`重複候補`／`統合済` | 重複統合／Deduplication |
| 31 | 合成データ | 全行「(架空)」の検証用データ。実顧客データではない | 架空データ・ダミー／Synthetic data |

## 2. システム用語（このCRMの画面・列・運用）

| # | 用語 | このCRMでの意味 | 類義語／英語 |
|---|---|---|---|
| 32 | C番号（CustomerId） | 顧客ID。`C`+4 桁（例 C1003）。顧客V1 の必須項目 | 顧客コード／Customer ID |
| 33 | 物件ID（PropertyId） | `B`+4 桁（例 B0001） | 物件コード／Property ID |
| 34 | 工事ID（WorkId） | `W`+5 桁（例 W00001）。旧工事IDは別名保持（PO決定 #3） | 工事番号／Work ID |
| 35 | 顧客V1 | 顧客リスト（`CustomersV1`、表示名「顧客V1(検証用)」） | 顧客マスタ／Customers V1 |
| 36 | Lookup（参照列） | 他リストの行を参照する列（`Customer`・`Property`）。表示のみで、選択による連動絞り込みはしない | 参照・ルックアップ／Lookup column |
| 37 | ボードビュー | カードを列（Choice 値）ごとに並べる表示。ボード 2 本（顧客ステータス別・工事状況別）。**ドラッグは値の書き換え** | かんばん・ボード／Board view, Kanban |
| 38 | カード | ボード上の 1 件（1 顧客または 1 工事） | タイル／Card |
| 39 | ビュー | リストの表示のしかた（列・並び・絞り込みの組合せ）。sandbox で適用確認済みはボード 2 本のみ | 一覧表示／View |
| 40 | 既定ビュー | リストを開いたとき最初に出るビュー。標準リストの既定ビューを使う。このCRMでの既定ビューの指定内容は**要PO確認** | デフォルトビュー／Default view |
| 41 | 提案ビュー | `provisioning/views/views.json` にある案のビュー（担当営業別・進行中の工事・顧客別物件等）。sandbox への適用は**未確認／PO 承認が前提** | 候補ビュー／Proposed view |
| 42 | 列フィルター | 列ヘッダーから値で絞り込む標準機能。閲覧のみで元データは変わらない | 絞り込み／Column filter |
| 43 | 顧客カルテ | 公開済みページ「顧客カルテ（検証用）.aspx」。標準リスト Web パーツ版 | 顧客詳細ページ／Customer karte |
| 44 | 選択解除 | カルテで選んだ顧客を外して全件表示に戻す操作。標準 Web パーツ版では **UNVERIFIED** | 選択クリア／Deselect |
| 45 | 連動 | 顧客を選ぶと物件・工事が絞られること。**このCRMではしない**（Lookup 表示のみ） | 連携絞り込み／Linked filtering |
| 46 | 下書き（未公開） | ホームページ・ダッシュボードページは下書きで未公開。公開前は利用者は開けない | ドラフト／Draft (unpublished) |
| 47 | Excel 雛形 | `CRM_役割別ダッシュボードv1_架空.xlsx`。営業・工事・設計の見本シート。売上の正本ではない | テンプレート・ひな形／Excel template |
| 48 | Excel v2 | 売上の正本。旧 Lists と併せて売上の正とする | 売上台帳／Excel v2 (sales source of truth) |
| 49 | 方式A | 旧 5 Lists は READ-ONLY 連携のまま新 3 Lists を限定利用する方式（PO決定 #2） | — |
| 50 | READ ONLY | 閲覧のみ。編集・追加・削除・公開・設定変更・権限変更をしない | 読み取り専用／Read-only |
| 51 | sandbox | 承認済みの検証用サイト `nojima-crm-sandbox`。旧デモ `nojima-crm-mock` とは別 | 検証環境／Sandbox |
| 52 | 旧デモ | `nojima-crm-mock`。開かない・触らない | レガシーデモ／Legacy demo |
| 53 | 登録元（Source） | `システム入力`／`過去取込` | 入力元／Source |
| 54 | 実行ID（RunId） | 取込実行の識別子（部分ロールバック用）。実機未適用（11/30 後） | ラン識別子／Run ID |
| 55 | 11/30 後 | 商談・契約・粗利・アフター・設計担当・`SalesRecordedOn` 等の将来項目（Issue #95） | 次フェーズ／Post-11/30 phase |
| 56 | FEEDBACK_LOG | 気付き・改善点を 1 件 1 行で書く記録先（[FEEDBACK_LOG.md](FEEDBACK_LOG.md)） | フィードバック記録／Feedback log |
| 57 | P1／P2／P3 | 問い合わせの緊急度。P1 データ消失・権限誤用、P2 画面が見えない、P3 操作の疑問（[SUPPORT_RUNBOOK_1130.md](SUPPORT_RUNBOOK_1130.md) §3） | 優先度／Priority |
| 58 | PO | 現状、問い合わせ窓口・判断・承認・実施をすべて担う責任者（1 名体制） | プロダクトオーナー／Product owner（一般用語。呼称の社内定義は ESCALATION_MATRIX を参照） |
| 59 | ROM | 幹部の権限区分。閲覧のみ（Read Only Member） | 閲覧者／Read-only member |
| 60 | 要PO確認 | 原典で未確定の事項。推測で運用せず PO の確認を待つ印 | 要確認／Needs PO decision |

## 3. M365 固有用語（SharePoint 等）

| # | 用語 | このCRMでの意味 | 類義語／英語 |
|---|---|---|---|
| 61 | SharePoint | このCRMの土台。リスト・ページ・ファイルを置くサイト基盤 | SharePoint Online |
| 62 | サイト | `nojima-crm-sandbox` のようなまとまり単位。URL で識別（アドレスバーで旧デモと区別） | Site／サイトコレクション |
| 63 | Lists（リスト） | 表形式のデータ。顧客V1・物件・工事履歴の 3 リストが本体 | Microsoft Lists／SharePoint list |
| 64 | リスト項目 | リストの 1 行（1 顧客・1 物件・1 工事） | 行・アイテム／List item |
| 65 | 列 | リストの項目欄（テキスト・Choice・日付・Lookup など） | カラム・フィールド／Column |
| 66 | Choice 列（選択肢列） | 決まった選択肢から選ぶ列（顧客ステータス・工事状況など）。選択肢の追加・変更はスキーマ変更（HIGH） | 選択肢／Choice column |
| 67 | 必須列 | 空欄で保存できない列。`CustomerId` 等。`CompletedOn` は必須ではない | Required column |
| 68 | ドキュメントライブラリ | ファイル（Excel 等）を置く場所。Excel 雛形の置き場として想定するが、sandbox への配置は 2026-11-25 時点で未実施 | Document library |
| 69 | Site Assets | サイト用の資産置き場。旧 `.html` カルテ方式は REST 接続不可のため対象外 | サイトのアセット |
| 70 | モダンページ | 現行の SharePoint ページ形式。モバイルでは自動で 1 列に縦積み（設計時点の想定） | Modern page |
| 71 | Web パーツ | ページに置く部品。カルテは標準のリスト Web パーツ版 | Web part |
| 72 | 外部共有 | サイトを組織外へ共有すること。**本CRMでは外部公開しない**。匿名リンクが見つかれば高重大度として PO に連絡 | 共有リンク・ゲスト共有／External sharing |
| 73 | メンバー／所有者／閲覧者 | SharePoint のサイト権限の一般的な区分（本CRMでの割当は要PO確認。役割は ESCALATION_MATRIX §1 参照）。付与・変更は PO の個別承認のみ | Members / Owners / Visitors |
| 74 | ごみ箱 | 削除した項目の復元先。復元の手順・実績は**未検証（要PO確認）** | Recycle bin |
| 75 | 条件付き書式（列書式） | 列やビューの見た目の設定。モバイルでは表現が限定的（設計時点の想定） | Column/view formatting |
| 76 | MFA（多要素認証） | サインイン時の追加認証。扱いは組織の IT 規定に従う（要PO確認） | Multi-factor authentication |
| 77 | 管理者同意 | アプリが権限を要求したときの管理者承認。**求められても承認しない**（PO へ連絡） | Admin consent |
| 78 | Excel（ブラウザ版） | ブラウザで開く Excel。計算前に空表示に見えることがある（未確認） | Excel for the web |
| 79 | SharePoint モバイルアプリ／モバイル Web | スマホからの利用手段。11/30 は PC ブラウザ前提 | SharePoint mobile app |
