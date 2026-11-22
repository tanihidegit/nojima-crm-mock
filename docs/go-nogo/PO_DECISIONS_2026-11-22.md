# PO決定差分パケット — 2026-11-22

- **対象**: Issue #60 / Master Issue #22、11/27 GO/NO-GO と 11/30 限定利用
- **位置付け**: 既存の [GO/NO-GO 基準書](../go_nogo/GO_NOGO_1127.md) と [履歴上のPO決定パケット](https://github.com/tanihidegit/nojima-crm-mock/blob/558d1b6/docs/po/PO_DECISION_PACKET.md) の**差分一覧**。後者は現在の `main` には存在しない履歴資料であり、既存の決定票を再定義・再実装しない。
- **事実の基準**: GitHub `main`（確認 SHA: `8f65703`）および [Issue #60 の 2026-11-22 独立 QA 記録](https://github.com/tanihidegit/nojima-crm-mock/issues/60#issuecomment-7071164513)。テナント状態、ライセンス、権限付与のうち明示的な証跡がないものは **未確認**。
- **安全境界**: 実顧客データ、旧デモ、本番、権限・資格情報の変更、実通信は PO/管理者の明示承認なしには実施しない。

## PO決定一覧

| # | 決定項目 | 事実 | 影響 | 選択肢 | 推奨案（既存資料に基づく） | 期限 | 停止中の作業 |
|---:|---|---|---|---|---|---|---|
| 1 | 物件の初期生成・粒度 | 旧データに物件がなく、[mapping §9](../mapping/LEGACY_TO_V1_MAPPING.md#9-po確認事項未決事項確認チェックリスト) は代表物件自動生成を暫定案とする。 | `Properties` と `WorkHistory` の紐付け・初期投入。 | A 顧客ごとに代表1件 / B 工事名等から複数推測 / C 空欄許可。 | **A**。推測による誤登録を避け、追加は手動登録。 | 11/24、初回投入前 | 初期 seed の確定・投入。 |
| 2 | 商談・契約・ToDo の Phase 1/2 方針 | [mapping §5・§9](../mapping/LEGACY_TO_V1_MAPPING.md#5-旧crm機能の統合方式比較商談契約todo売上ダッシュボード) は方式A（旧5 Lists READ-ONLY、新3 Listsでカルテ）を推奨。 | 二重登録、既存ダッシュボード、12月以降の設計。 | A Phase 1 は READ-ONLY 連携 / B 新Listsへ拡張 / C 別CRM・Excel。 | **A を11/30まで採用**し、Phase 2 は限定利用評価後に決定。 | 11/24 | 新Listsへの商談・契約・ToDo追加、Power Query接続切替。 |
| 3 | 工事履歴 ID | [mapping §9](../mapping/LEGACY_TO_V1_MAPPING.md#9-po確認事項未決事項確認チェックリスト) は旧 `P...` を `W`+5桁へ標準化する暫定案。 | `WorkHistory`、検索、旧ID追跡。 | A 旧ID維持 / B `W00001` 化＋旧ID保持 / C 契約ID+枝番。 | **B**。新スキーマの連番を統一し、旧IDは別名で保持。 | 11/24 | 変換仕様・seed 確定。 |
| 4 | WorkClass / WorkType 初期値 | 旧データには判定根拠がない。mapping は移行分の `WorkClass=通常` を暫定案とする。 | 必須列、集計・検索の意味。 | A 金額閾値 / B 一律通常 / C 手動分類台帳。 | **B**。根拠のない分類をしない。工種の推測可否は **未確認** なので、推測しない値・空欄許容を合わせて決める。 | 11/24 | WorkHistory の初期投入。 |
| 5 | CustomerStatus 算出 | mapping は「完了工事あり→OB、商談中→商談中、その他→見込み」を暫定案とする。旧商談の実値・優先順位は **未確認**。 | 顧客検索・カルテ表示・営業運用。 | A 既存ルールで導出 / B 一律見込み / C 手動判定。 | **A**、ただし旧値を実機で照合できない場合は **C** に切替。 | 11/24 | CustomersV1 初期値確定。 |
| 6 | 売上計上日と CompletedOn | [mapping §9](../mapping/LEGACY_TO_V1_MAPPING.md#9-po確認事項未決事項確認チェックリスト) は同一扱いを暫定案とする。会計方針の実証跡は **未確認**。 | 売上集計、将来の列追加、Power Query。 | A 同一扱い / B `SalesRecordedOn` 追加 / C Power Queryのみ保持。 | **決定済み（2026-11-22 変更）: 売上計上日と CompletedOn は別項目**（B/C 相当）。A は破棄、会計責任者確認は不要。独立列を保持し一致検査はしない。**列追加は設計方針のみ**: `lists.json`（HIGH）の別PR・提案で、独立レビューと初回live前のPO/管理者承認が必要。 | 11/24 | 売上系の新Lists連携・移行（列追加の承認後）。 |
| 7 | 旧Lists の閲覧範囲・重複表示 | [既存 GO/NO-GO §2.2](../go_nogo/GO_NOGO_1127.md#22-1127までにクローズすべき-po-決定事項全11項目) は、旧側を READ-ONLY とし、工事は新側に一本化する案を記録。閲覧権限の実設定は **未確認**。 | 旧デモ保全、二重表示、利用者のアクセス。 | A 指名利用者へ旧側閲覧のみ / B 旧側を表示しない / C 旧側を編集可能にする。 | **A（最小人数・READ-ONLY）** とし、工事は新側のみ。C は安全境界に反するため採用しない。 | 11/25、限定利用者確定前 | 旧連携表示の有効化、利用者案内。 |
| 8 | RunId・名寄せビュー | 既存 GO/NO-GO は `RunId` 列追加と `DedupState != 統合済` を未決としている。実機スキーマとの差分は **未確認**。 | 部分ロールバック、重複顧客の表示。 | A 両方採用 / B 片方のみ / C 後続化。 | **A**。ただし列追加は権限変更を伴うため、初回 live 前の PO/管理者承認後だけ実施。 | 11/24 | スキーマ最終化、標準ビュー設定。 |
| 9 | sandbox 資格情報・PnP 経路 | [ACCESS_CHECKLIST](../realclient/ACCESS_CHECKLIST.md) は、段階Aに sandbox 所有者の対話サインイン、PnP `ClientId`、管理者同意確認を要求し、すべて未実施・未確認とする。 | Lists 作成・ビュー/列設定の実機作業。 | A PnP 対話サインイン / B POが手動UIで作成 / C テナント全体権限。 | **A**、同意不可なら **B**。C は採用しない。資格情報はリポジトリ・チャット・ログに記録しない。 | 11/24 | 段階Aの live 実行。 |
| 10 | `Sites.Selected` と Graph seed | ACCESS_CHECKLIST は sandbox 専用アプリ、`Sites.Selected` のみ、sandbox 1件のみ `write`、短期トークンと pin SHA 承認を要求する。付与方法・効き方・他サイト非到達は **未確認**。 | 合成53行の投入、誤サイト書込み防止。 | A 最小権限+pin / B 手動CSV / C `Sites.ReadWrite.All` 等の広域権限。 | **A**。管理者が read-only で他サイト非到達を記録できない場合は **B**。C は採用しない。 | 11/24 | Graph による seed 投入。 |
| 11 | 初回 live GO | ACCESS_CHECKLIST は段階A/Bそれぞれに PO の明示的 first-live 承認、dry-run、承認参照、撤去期限を要求する。 | 実通信・サンドボックス変更、撤去責任。 | A 両段階を承認 / B Aのみ / C 延期。 | **A は EG1/G2、pin/SHA、dry-run、合成データ限定、実行者1名、撤去期限が揃う場合のみ**。未達は C。 | 11/24 | `-Execute`、`load --execute`、実機E2E。 |
| 12 | カルテの配置方式（標準ページ / SiteAssets） | Issue #60 の独立QAでは、公開済み標準Listページは合成データで部分PASS。一方、`SiteAssets/crm_karte/index.html?datasource=sp` は、同パスに既存ファイルがあるが、隔離 iframe（`origin=null`）表示のため REST 接続不可と実機確認済み（Issue #60 issuecomment-7072230243）。**PO決定 2026-11-22: 標準のリストWebパーツ版を MVP とする（A 確定）。B は MVP 対象外**。 | 1画面UX、セルフチェック、配置に伴う書込み。 | A 公開済み標準Listページを限定利用の基準にする / B SiteAssets UIを追加配置 / C SPFx。 | **A**。B は [配置手順](../qa/SP_REST_KARTE_DEPLOY.md) の PO承認後に別ゲートで実施、C は管理者承認が必要なため停止継続。 | 11/25 | SiteAssets アップロード、カルテUI E2E、SPFx 配布。 |
| 13 | 公開済み標準ページの運用可否 | Issue #60 は「顧客カルテ（検証用）.aspx」が発行済み、C1001/C1002の紐付けはPASSと記録。公開者・公開承認の経緯は **未確認**。また標準Webパーツの未選択時全件表示は別記録で注意点。 | 11/30の利用範囲、閲覧者への過剰表示。 | A 現状のまま限定利用 / B 下書きへ戻す・公開停止 / C SiteAssets UIを待つ。 | **A は PO が公開状態と未選択時の表示を許容すると確認できる場合のみ**。確認不能なら B。 | 11/25 | 利用者展開、公開後QAの完了宣言。 |

## 追加確定（2026-11-22、[Issue #60 コメント](https://github.com/tanihidegit/nojima-crm-mock/issues/60)）

- [MIGRATION_SEED_SPEC §10](../mapping/MIGRATION_SEED_SPEC.md) A〜F は**推奨案で確定**（D は #6 変更により不要）。
- #6 は上表のとおり変更（暫定案の破棄）。標準Webパーツ版の受入基準案・連動なし運用（合成データのみで11/30）は推奨どおり承認。既存 `SiteAssets/crm_karte/index.html` は無改変で参考扱い、公開ページの公開は追認。
- 未決: #9 の実行、#10・#11（資格情報・権限・初回live）、`SalesRecordedOn` 列追加の承認（#11・RunId と同時の見込み）。

## GO/NO-GO への反映

上表の #1〜#8 は既存の「全11項目」の決定票に記録し、#9〜#13 は access / initial-live / UI配置の追加ゲートとして Issue #22 に承認参照を残す。期限までに未決、または未確認を確認済みとして扱う必要が生じた場合は **NO-GO** とし、旧Lists・既存ダッシュボードを無変更で継続する。これは新たな承認記録ではなく、POが選択・署名（Issueコメント等）するための差分台帳である。
