# docs/legacy_link — 旧CRM READ-ONLY連携・売上ダッシュボード統合設計

- **課題番号**: Issue #60 (Lane C - Item 3) / Master #22
- **所有パス**: `docs/legacy_link/`

## ドキュメント一覧

1. **[LEGACY_READONLY_LINK.md](LEGACY_READONLY_LINK.md)**
   - 新顧客カルテから旧CRM（商談/契約/ToDo）をREAD-ONLY参照するアーキテクチャ設計書
   - 同一テナント（`nojimak.sharepoint.com`）境界と旧幹部デモサイト（`nojima-crm-mock`）の保護原則（READS only, never writes）
   - 5大リスク評価（デモデータ裏更新、権限差異、クロスサイトREST同一オリジンCookie認証、5000件閾値、結合キー差異）
   - 代替方式の比較評価（案A: 直接REST読取、案B: ダッシュボード維持＋ディープリンク、案C: 定期バッチコピーの却下理由）
   - 11/30限定実利用に向けた推奨構成（最小で安全なステップ）と明示的にやらないこと（what is explicitly NOT done）
   - 売上ダッシュボード（Excel v2, `POWERQUERY_SETUP_v2.md`）の保全性（4/1〜3/31会計年度、完成引渡時一括計上の仕様維持）
   - PO判断を要する決定事項一覧
