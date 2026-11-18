# docs/verify — サンドボックス実機検証計画

- **課題番号**: Master #22, Lane C #60
- **所有パス**: `docs/verify/`

## ドキュメント一覧

1. **[SANDBOX_VERIFICATION_PLAN.md](SANDBOX_VERIFICATION_PLAN.md)**
   - サンドボックス環境（`https://nojimak.sharepoint.com/sites/nojima-crm-sandbox`）における合成データ実機検証計画および運用手順書（オペレータークリックレベル＋コマンド）
   - 登録検証（顧客/物件/工事履歴、必須制約、Lookup、重複挙動）
   - 一意制約挙動（`EnforceUniqueValues`、Index-before-Unique順序制約、5,000件閾値）
   - 検索・Lookup正当性検証
   - 権限設計（Owner / Staff / ReadOnly グループ、外部共有禁止）
   - 監査（アイテムバージョン履歴、バリューフリーJSONL監査ログ）
   - バックアップ・復元・リカバリ（ごみ箱復元、Lists削除禁止ルール、RunIdタグ設計とスキーマ変更提案）
   - E2E検証項目（V1〜V24）とエビデンスフォーマット

2. **[blank_results.json](blank_results.json)**
   - `tools/e2e_record/record.py` 互換のブランク検証結果記録テンプレート（V1〜V24、Validation OK確認済み）
