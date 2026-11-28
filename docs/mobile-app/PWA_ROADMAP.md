# PWA ロードマップ（提案・PO 判断待ち）

> 状態: 計画案。日付は目安で、PO 承認までは確定しない。本書は docs のみ。Issue は下記の起票案を PO 確認後に作成する。
> 設計の詳細: [`PWA_DESIGN.md`](PWA_DESIGN.md)

## 1. 全体像

| 時期 | フェーズ | 内容 | PWA |
|---|---|---|---|
| ～11/30 | **MVP（限定利用）** | SharePoint モバイル Web で運用（[モバイル対応方針](../mobile/MOBILE_SUPPORT_POLICY.md)） | **なし** |
| 12月上旬 | Phase 0: 判断 | 現場フィードバックの集計、配信元・費用・権限の方針確認 | 判断のみ |
| 12月中旬～下旬 | Phase 1: PoC-A（閲覧） | 合成データで PWA を試作。ホーム画面追加・顧客検索・顧客カルテ閲覧・キャッシュ表示 | PoC |
| 1月上旬～中旬 | Phase 2: PoC-B（記録） | 活動の記録・オフライン送信待ち・Entra ID 認証の実機確認 | PoC |
| 1月下旬 | Phase 3: 判定 | go / no-go（採用・Power Apps へ切替・見送り）。結果を PO に報告 | 判定 |

11/30 の MVP に PWA は含めない。11/30 後に現場の「外出先で見たい」実態を確認してから着手する。

## 2. 各フェーズの完了条件

| フェーズ | 完了条件 |
|---|---|
| Phase 0 | 配信元の方針（Azure の利用可否・費用）が決まる。端末内の個人情報の取扱い方針に PO が合意する。PoC に使う環境が決まる |
| Phase 1 | iOS Safari・Android Chrome の実機でホーム画面追加でき、オフライン時に「キャッシュ表示」が出る。**合成データのみ**使用 |
| Phase 2 | Entra ID でサインインでき、活動が ActivityLogs（検証用）に記録される。送信待ちの再送で二重登録が起きない |
| Phase 3 | 利用者 3〜5 名の評価、再ログイン頻度、通知の要否が揃い、go/no-go が判断できる |

## 3. 前提・依存

- ActivityLogs・商談/契約列は Issue #95 のスキーマ追加が前提（[営業活動ログ設計案](../sales_activity/ACTIVITY_LOG_DESIGN.md)）。
- Graph 権限・管理者同意・Conditional Access の変更は HIGH 領域。PO 承認と情報システムの作業が別途必要。
- PoC は検証用環境のみ。本番の顧客データは使わない。

## 4. Issue 起票案（PO 確認後に作成）

| # | タイトル案 | 内容 | 時期 |
|---|---|---|---|
| 1 | PWA: 配信元・費用・個人情報の方針確認（Phase 0） | Azure Static Web Apps 等の利用可否、端末内保存の可否、Power Apps との比較 | 12月上旬 |
| 2 | PWA: PoC-A 閲覧（ホーム・顧客検索・カルテ・キャッシュ） | manifest / Service Worker の実装、iOS・Android 実機確認（合成データ） | 12月中旬～下旬 |
| 3 | PWA: PoC-B 記録（活動の記録・送信待ち・Entra ID 認証） | MSAL.js、ActivityLogs 連動、冪等キーでの再送 | 1月上旬～中旬 |
| 4 | PWA: 通知の技術検証（Web Push / Power Automate 比較） | iOS 16.4 以降の挙動確認。通知本文に個人情報を入れない | 1月 |
| 5 | PWA: go/no-go 判定レポート | 評価結果・費用・保守負荷・代替案（Power Apps）の比較 | 1月下旬 |

各 Issue には `Refs #95 #60 #22` を付ける。

## 5. やらないこと

- 11/30 の MVP への PWA の混入。
- ネイティブアプリ（React Native / Flutter）の開発（要件が確定するまで）。
- 本番データでの PoC。権限・Conditional Access の変更を PoC の名目で先行すること。
