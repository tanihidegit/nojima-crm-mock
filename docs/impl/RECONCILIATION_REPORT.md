# CRM 実装準備・PR群整合性照合レポート（Issue #22）

状態: **読み取り専用照合およびオフライン検証完了（テナント接続なし）**  
対象リポジトリ: [tanihidegit/nojima-crm-mock](https://github.com/tanihidegit/nojima-crm-mock) (Issue [#22](https://github.com/tanihidegit/nojima-crm-mock/issues/22))  
作成ブランチ: `tanihidegit/sandbox-readiness-v1`  
最終更新: 2026-11-17  
モデル: Gemini 3.8 Flash (Antigravity-only)

---

## 1. GitHub main および Draft PR #23〜#31 の現状照合

### 1.1 GitHub main 照合
- **HEAD Commit**: `b249d0304b4a760e19e696000ad23992512d4be1` ("Document published CRM home and navigation evidence")
- **最新状態**: クリーン。公開デモサイト `https://nojimak.sharepoint.com/sites/nojima-crm-mock` の記録を含む。

### 1.2 オープン Draft PR 群の詳細一覧

| PR # | タイトル | Base ブランチ | Head ブランチ (Head SHA) | 状態 | テスト状況 |
|---|---|---|---|---|---|
| **#23** | Docs: implementation feasibility + sandbox env plan | `main` | `impl/feasibility-20261117` (`4941c70`) | DRAFT | ドキュメントのみ。ゲート G1〜G9 全て BLOCKED |
| **#24** | Tools: guarded Lists provisioning | `main` | `impl/provisioning-20261117` (`a33efed`) | DRAFT | 28件 PASS。dry-run 既定、デモサイト拒否 |
| **#25** | Data: v1 data model decisions + Lists schema + seed | `main` | `impl/data-decisions-20261117` (`c6e8511`) | DRAFT | 15件 PASS。3 List（CustomersV1, Properties, WorkHistory） |
| **#26** | Docs: standard SharePoint views/karte/permissions spec | `main` | `impl/views-spec-20261117` (`e56a77d`) | DRAFT | 148件参照チェック PASS。要検証 24項目 |
| **#27** | Docs: sandbox E2E test plan + dependency/consent map | `main` | `impl/e2e-plan-20261117` (`58f9d4b`) | DRAFT | 16件 PASS。E2E 手順と前提ゲート EG1〜EG12 |
| **#28** | Docs: guarded synthetic seed loader design | `main` | `impl/loader-spec-20261117` (`a3cc5e0`) | DRAFT | ドキュメント / ローダー仕様チェック |
| **#29** | Design CRM referential integrity safeguards | `main` | `impl/ref-integrity-20261117` (`302d11c`) | DRAFT | 17件 PASS。参照整合性提案（Restrict は将来 v2 扱い） |
| **#30** | Data: expand deterministic CRM seed coverage | `main` | `impl/seed-v2-20261117` (`d93cfba`) | DRAFT | 18件 PASS。シード拡充 + `DedupState` 既定値 `通常` |
| **#31** | Tools: carry and apply Choice-field defaults | `impl/provisioning-20261117` | `tanihidegit/provision-default-v1` (`b9ff14c`) | DRAFT | 39件 PASS。Choice既定値 XML 生成、Lookup default 拒否 |

### 1.3 CI / ステータスチェック状況
- **GitHub Actions**: リポジトリ上に未設定（`gh run list` 0件、`gh pr checks` 全ブランチで "no checks reported"）。
- **検証方針**: 全 PR はローカルオフラインテストのみで担保されており、CI 未整備。

---

## 2. PR #31 の互換性および依存順序の検証結果

### 2.1 依存・スタッキング関係
- **PR #31** の Base ブランチは `impl/provisioning-20261117`（PR #24）であり、PR #24 のプロビジョニングツール群（`provision.py`, `Invoke-Provision.ps1`）を直接拡張している。
- **PR #30** は PR #25 のスキーマ（`provisioning/schema/lists.json`）を拡張し、`CustomersV1.DedupState` に `"default": "通常"` を追加している。
- **統合・適用順序**:
  1. ツール層: PR #24 → PR #31（PR #31 のマージにより Choice 既定値対応が有効化）
  2. スキーマ層: PR #25 → PR #30（PR #30 のマージにより `DedupState` 初期値「通常」が有効化）
  3. 実機実行時: PR #31 のツールを用いて PR #30 のスキーマを適用することで、初めて実機で Choice 既定値が反映される。

### 2.2 オフライン互換性検証（コード重複なし）
PR #31 のプランナー（`tools/provision/provision.py`）を以下の双方のスキーマに対して実行し、互換性を確認した：
1. **PR #25 スキーマ（`default` キーなし）**:
   - 結果: 正常終了（58ステップ生成）。`DedupState` は通常 Choice 列として処理され、エラーなし（後方互換性確認）。
2. **PR #30 スキーマ（`default: "通常"` あり）**:
   - 結果: 正常終了（58ステップ生成）。`DedupState` のステップに `'default': '通常'` が正しく引き渡されることを確認。
3. **PowerShell エグゼキューター（`Invoke-Provision.ps1`）検証**:
   - Choice 列に `default` がある場合のみ `<Default>通常</Default>` XML を生成し `Add-PnPFieldFromXml` を呼び出す。
   - Lookup 列に `default` が指定された場合は即時例外で拒否（`Plan value rejected: default not allowed on Lookup`）。
   - 選択肢に存在しない値が `default` に指定された場合は即時例外で拒否（`Plan value rejected (Choice default not in choices)`）。

### 2.3 テスト依存関係とフェイルクローズド（Fail-Closed）挙動
本リポジトリおよび他 PR 間の依存ファイルを検証するテスト（`tools/readiness/test_sandbox_readiness.py`）では、ポータビリティと安全性を確保するため以下の仕様で実装されている：

- **参照する依存ファイルと Git Refs**:
  1. `provisioning/schema/lists.json`（PR #30、ref: `origin/impl/seed-v2-20261117`）
  2. `tools/provision/provision.py`（PR #31、ref: `origin/tanihidegit/provision-default-v1`）
- **前提条件**:
  - テスト実行前に `git fetch origin` を実行し、上記 ref を取得していること。
- **可搬性とフェイルクローズド設計**:
  - 特定 PC に依存するローカル絶対パス（ドライブレター付きパスやユーザ固有ホームディレクトリ）を完全に排除。
  - リポジトリルート配下のワーキングツリーにファイルが存在する場合はそれを優先利用し、存在しない場合は `git -C <root> show <REF>:<PATH>` により取得。
  - 依存ファイルが取得できない場合（ファイル未取得、git 実行失敗、タイムアウト、空出力など）、テストをスキップしたり無検証でパス（サイレントパス）させることなく、必ずテストが明示的に FAIL する（フェイルクローズド挙動）。

---

## 3. PR #29 Restrict 削除制限の設計境界の維持

- **方針**: PR #29 の `RelationshipDeleteBehavior=Restrict` は **「スキーマ v2 将来提案」** として厳密に維持。
- **v1 スキーマへの非適用**:
  - `provisioning/schema/lists.json`（v1）の Lookup 列には `RelationshipDeleteBehavior` を追加しない。
  - プロビジョニングツール（PR #24 / #31）にもスキーマ外の削除制御を注入しない。
  - 実機サンドボックスでの親削除防止は、Phase 3 のカスタム権限レベル `Contribute-NoDelete`（V19）およびアプリ/UI 側の削除制限によって担保する。

---

## 4. 全オフラインテストの再実行サマリー

| テストスイート | 対象 PR | 実行件数 | 結果 | 所要時間 |
|---|---|---|---|---|
| `tools/provision/test_provision.py` | PR #31 (#24含む) | 39件 | **PASS** | 4.82s |
| `tools/seed/test_seed.py` | PR #25 | 15件 | **PASS** | 0.10s |
| `tools/seed/test_seed.py` (v2) | PR #30 | 18件 | **PASS** | 0.12s |
| `tools/specs/test_views_spec.py` | PR #26 | 148参照 (9ファイル) | **PASS** | 0.08s |
| `tools/e2e/test_check_plan_refs.py` | PR #27 | 16件 | **PASS** | 1.86s |
| `tools/integrity/test_referential_integrity.py` | PR #29 | 17件 | **PASS** | 0.20s |
| `tools/readiness/test_sandbox_readiness.py` | 本PR | 14件 | **PASS** | <0.20s |

---

## 5. 次工程（実機検証）への引き継ぎと安全停止

- **現状**: すべての成果物は docs およびオフラインツールとして準備完了。
- **停止条件**: テナントへの書込み、サイト作成、Lists作成、データ投入、権限/ライセンス変更は一切行わず安全停止。
- **実機移行に必要な PO 承認（G1〜G9）**:
  1. G1: 11/17 デモ完了確認
  2. G2: サンドボックスサイト新設の最終承認
  3. G3: 管理者同意方針の承認（手動UI作成推奨）
  4. G4: ライセンス適合性確認
  5. G5: 検証専用アカウントの選定
  6. G6: サイト所有者および検証メンバーの指名
  7. G7: 外部共有無効（OFF）の確認
  8. G8: スクリプト実行手順の承認
  9. G9: 環境撤去期限の合意
