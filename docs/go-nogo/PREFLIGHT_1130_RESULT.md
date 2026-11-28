# 11/30 前日最終チェック（preflight_1130）実行結果

- **実行日**: 2026-11-29（11/30 ロールアウト前日）
- **基準**: `origin/main` = `ccb49c3`（#168 merge 時点）
- **実行**: `python tools/sanity/preflight_1130.py`（`--json` / `--md` でも実行）。ローカルのみ・実通信なし・SharePoint 変更なし・書込みなし（標準ライブラリのみ）
- **ツール自体のテスト**: `python -m pytest tools/sanity/tests` → 32 passed
- **終了コード**: 0

## 結果サマリー

**PASS=8 / FAIL=0 / SKIP=0 → サニティ上は問題なし**

| ID | 確認内容 | 結果 | 詳細 |
|---|---|---|---|
| C1 | `lists.json` の Contract hash が基準と一致 | PASS | sha256=`08fc5a0ad6e1…` 一致 |
| C2 | `provisioning/sample/*.csv` が各30件 | PASS | customers / properties / work_history 各 30 件 |
| C3 | EVIDENCE_MATRIX §0-A に 11/25 実機結果（V1〜V3） | PASS | 30件・E2E 4/4・ボード30件 |
| C4 | ROLE_USAGE_GUIDE / ROLLOUT_CHECKLIST_1130 / QUICKSTART_FOR_PO が存在 | PASS | 3 件存在 |
| C5 | 適用手順書に「承認」「ロールバック」見出し | PASS | 8 本すべて |
| C6 | 列書式 JSON がスキーマ適合・選択肢一致 | PASS | 3 本 |
| C7 | `.env`・credentials・鍵ファイルがリポジトリに無い | PASS | なし |
| C8 | PR #101/#106 の列定義が一致 | PASS | #101 の 9 列が定義どおり |

## この結果が言えないこと（過大に読まない）

- 本ツールは**リポジトリ内のローカルファイルの状態**だけを見る。SharePoint 実機（件数・更新日時・権限・ビュー）の状態は確認していない。実機の READ-ONLY 確認は [ROLLOUT_CHECKLIST_1130](ROLLOUT_CHECKLIST_1130.md) §2・[DAY_OF_TIMELINE_1130](DAY_OF_TIMELINE_1130.md) の 11/30 朝の手順で PO が行う。
- C3 は「§0-A に記載がある」ことの確認であり、実機結果の再検証ではない。
- **GitHub Actions（offline-tests）は課金／支出上限により未起動**（ジョブが 0 ステップで failure。コードの失敗ではない）。代わりにローカルで preflight とそのテスト（32 件）を実行した。CI の緑は PASS の根拠に数えない。

## 前日時点で残る事項（preflight の範囲外）

| 項目 | 状態 |
|---|---|
| QA E1（閲覧者権限） | UNVERIFIED。PO 記録（Issue #60、2026-11-28）により、MVP 初期は管理者 PO 1 名のみの利用のため 12 月のユーザー追加時に確認 |
| QA F（外部共有） | PASS（組織内限定、匿名／ゲストリンクなし。同記録） |
| 緊急連絡先 | [EMERGENCY_CONTACTS_1130](EMERGENCY_CONTACTS_1130.md) は書式のみ。実値は PO 手元の別紙（リポジトリに書かない）。記入状況は PO が確認 |
| GitHub CI | 課金問題で未起動（上記） |

## 再実行

```
python tools/sanity/preflight_1130.py            # 人間可読
python tools/sanity/preflight_1130.py --json
python tools/sanity/preflight_1130.py --md out.md
```

11/30 朝に main が更新されていた場合は、最新 `main` で再実行すること（FAIL が出たら [tools/sanity/README.md](../../tools/sanity/README.md) の分類に従う）。
