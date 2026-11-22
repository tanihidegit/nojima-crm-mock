# 旧CRM 5 Lists × 新3 Lists 移行マッピング・統合計画 ドキュメント

- **課題番号**: Issue #60 (Lane C) / Master #22
- **所有パス**: `docs/mapping/`

## ドキュメント一覧

1. **[LEGACY_TO_V1_MAPPING.md](LEGACY_TO_V1_MAPPING.md)**
   - 旧5 Lists (顧客/商談/契約/工事/ToDo) × 新3 Lists (顧客V1/物件/工事履歴) の列単位対応表
   - ID採番体系・衝突回避・Lookup解決経路
   - 旧CRM機能の統合方式比較（方式A/B/Cの比較検討、二重登録防止、ロールバック手順）
   - 段階的移行計画（11/30限定実利用 → 12月本格統合）
   - 旧デモサイトのスキーマ確認（READ-ONLY原則および PR #59 `tools/schema_diff` による検証手順）
   - PO確認事項一覧（未決事項・確認チェックリスト）

2. **[MIGRATION_SEED_SPEC.md](MIGRATION_SEED_SPEC.md)**
   - PO決定 #1〜#8（2026-11-22確定）に基づく移行・seed変換仕様（#6は「売上計上日と完成引渡日は別項目」に変更確定。列追加は別PR・提案）、`tools/mapping` との整合確認結果、PO確認が必要な残件

3. **[PRE_MIGRATION_CHECKLIST.md](../../tools/mapping/PRE_MIGRATION_CHECKLIST.md)**
   - 実データ投入前確認チェックリスト（台帳の出所・重複・項目検証）
