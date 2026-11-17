# 合成シード・ローダー設計のオフライン検証記録（Issue #22）

状態: ローカルの静的検証のみ。ネットワーク、SharePoint、M365、認証、ローダー実装は使用していない。

実行コマンド（PR 作成前に再実行する）:

```text
python -I tools/loader_spec/check_loader_spec.py
python -I tools/loader_spec/test_check_loader_spec.py -v
```

期待結果:

- checker は、実装禁止、dry-run、厳密な sandbox URL、demo/誤綴り拒否、idempotency、rollback、redaction、A0〜A18/EG1〜EG12、V1〜V24 を検査する。
- checker は、参照する6つの上流ファイル（PR #23〜#27 由来）を git ref ではなく作業ツリーの同名パス（上流PRがマージ済みの場合）または同梱フィクスチャ `tools/loader_spec/fixtures/`（`--source-root` で指定）から読み、存在を確認したうえで、URL/G1、allowlist の exact-match 規約、schema の自然キー/親参照列、V1〜V24、EG12/A0〜A18 の契約も読取検査する。履歴 SHA を固定せず、参照先が設計前提から変われば fail にする。ネットワークやテナントには接続しない。
- unittest は7件。現行文書と参照契約を検証し、V 対応表、実装禁止マーカー、監査フィールド、秘匿化規約、参照先の V1〜V24 契約を意図的に壊した場合に検出できることを確認する。

実測結果は、commit SHA とともに PR コメントおよび Issue #22 に記録する。ここに URL 以外のサイト情報、seed 行、資格情報、実行ログを記録してはならない。

## 実測結果（2026-11-17、直接実行の再検証）

```text
OK loader design controls=13 mappings=24 source_refs=6
Ran 7 tests in 0.369s (verbose direct execution)
OK
```

`git diff --check` も成功した。直接実行は `if __name__ == "__main__"` の unittest main guard を通るため、テスト定義を import するだけではない。これは文書・ローカル checker の検査結果だけであり、ローダー、M365、SharePoint には一切接続していない。
