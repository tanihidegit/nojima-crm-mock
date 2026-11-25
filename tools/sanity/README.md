# 11/30 直前サニティチェック（preflight_1130）

11/29 夜〜11/30 朝のロールアウト直前に、**リポジトリのローカルファイルが期待状態か**を一発で確認する。
**実通信なし・SharePoint 変更なし・書込みなし**（`--md` 指定時のレポート出力のみ）。標準ライブラリのみ、追加依存なし。

## 使い方

```
python tools/sanity/preflight_1130.py              # 人間可読
python tools/sanity/preflight_1130.py --json       # 機械可読（summary + results）
python tools/sanity/preflight_1130.py --md out.md  # Markdown レポートを書く
python tools/sanity/preflight_1130.py --sample-rows 28   # サンプルCSVの期待件数を変える（既定30）
```

終了コード: FAIL が1件でもあれば `1`、なければ `0`（SKIP は `0` を妨げない）。

## 11/29 夜の手順

1. 最新 `main` を取得し、作業ツリーがきれいな状態で実行する。
2. 結果で判断する。
   - **全項目 PASS（SKIP なし）** → サニティ上は go。ロールアウトチェックリスト（`docs/go-nogo/ROLLOUT_CHECKLIST_1130.md`）へ進む。
   - **FAIL あり** → 下表の分類に従って対処。**即対応が残るうちは go にしない**。
   - **SKIP あり** → 対象ファイル自体が無い。意図したものか確認する（意図しなければ FAIL と同等に扱う）。

## チェック項目と失敗時の分類

| ID | 確認内容 | FAIL の分類 | FAIL のときの対処 |
|---|---|---|---|
| C1 | `provisioning/schema/lists.json` の Contract hash（canonical JSON の sha256）が基準と一致 | 即対応 | スキーマが基準から変わっている。意図した変更か差分を確認し、意図どおりなら独立レビュー後に `EXPECTED_CONTRACT_HASH` を更新 |
| C2 | `provisioning/sample/*.csv` が各 30 件 | 事前対応 | サンプルの件数を揃える、または意図した件数なら `--sample-rows` で確認 |
| C3 | `docs/go-nogo/EVIDENCE_MATRIX.md` の §0-A に 11/25 実機結果（V1: 30件 PASS・V2: E2E 4/4 PASS・V3: ボード30件 PASS）がある | 事前対応 | §0-A を実機結果で更新する（証跡がないものを PASS にしない） |
| C4 | `ROLE_USAGE_GUIDE.md`・`ROLLOUT_CHECKLIST_1130.md`・`QUICKSTART_FOR_PO.md` が存在 | 即対応 | 欠けた文書を復旧する |
| C5 | `docs/*/*APPLY_PROCEDURE_PO_APPROVAL.md` の見出しに「承認」と「ロールバック」がある | 承認セクション欠落＝承認待ち / ロールバック欠落＝事前対応 | 該当手順書に承認ゲート・ロールバック節を追加（PO 承認前の手順書は未実行のまま） |
| C6 | `tools/views/formatters/*.json` が列書式スキーマに適合し、選択肢が `lists.json` と一致 | 事前対応 | 該当 JSON を修正（`tools/views/tests/test_formatters.py` と同じ判定） |
| C7 | `.env`・`credentials*`・`client_secret*`・`*.pfx/.pem/.p12/.key` などがリポジトリ（追跡＋未追跡）に無い | 即対応 | 該当ファイルを取り除く（履歴に入っていたら資格情報を失効・再発行する） |
| C8 | PR #101 で追加した 9 列（型・indexed・選択肢・任意）が定義どおり。#106 の列書式の対象列（OpportunityPhase 等）を含む | 即対応 | `lists.json` の該当列を確認する |

`.env.example` / `.sample` / `.template` は C7 の対象外。

## 出力の読み方

```
[PASS] C1 …
[FAIL] C2 … 
PASS=7 FAIL=1 SKIP=0 → 要対処
  事前対応: C2 …
```

分類は `即対応`（今すぐ直す・直るまで go しない）／`事前対応`（ロールアウト前に直す準備作業）／`承認待ち`（PO の承認が要る）。

## 既知の注意

- C2 は仕様の既定（各 30 件）で判定する。`provisioning/sample/` は 13/20/20 件、`dist/seed/sandbox/` は 28 件で、実機投入分（30 件）とは別物。実機の件数を確認するものではない。
- このスクリプトは「ローカルファイルの状態」だけを見る。SharePoint 実機の状態（件数・ビュー・権限）は確認しない。
- C1 の基準は `main` `0ffd88d` 時点。スキーマ変更 PR をマージしたら更新が必要。

## テスト

```
python -I tools/sanity/tests/test_preflight.py
```

一時ディレクトリへ必要ファイルを複製して壊すため、本物のツリーの状態に依存しない。`python tools/ci/run_all_tests.py` に `sanity_preflight` として登録済み。
