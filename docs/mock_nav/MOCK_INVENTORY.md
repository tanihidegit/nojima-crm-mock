# モック HTML インベントリ(自動生成スナップショット)

> `python -I tools/mock_nav/validate_links.py --write-docs` で再生成。手編集しない。
> 実通信なし・架空データのモック群の相互リンク一覧(HTML→HTML の相対リンクのみ)。

- HTML ファイル数: 67
- HTML→HTML リンク(重複除く): 156
- 検証した相対リンク: 260 / 対象外(外部・絶対・動的): 34
- エラー: 0 / 既知リンク切れ(baseline): 0 / 警告(未参照): 33

## 一覧

| ファイル | 被リンク数 | 発リンク数 | 発リンク先 |
|---|---:|---:|---|
| `analytics/mocks/monthly_kpi.html` | 1 | 2 | `analytics/mocks/segment_analysis.html`<br>`dashboard/mocks/dash_monthly.html` |
| `analytics/mocks/segment_analysis.html` | 1 | 2 | `analytics/mocks/monthly_kpi.html`<br>`dashboard/mocks/dash_area.html` |
| `dashboard/live/dash_live_activity.html` | 1 | 6 | `dashboard/live/dash_live_after.html`<br>`dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_contract.html`<br>`dashboard/live/dash_live_opportunity.html`<br>`dashboard/live/dash_live_sales.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_after.html` | 4 | 5 | `dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_contract.html`<br>`dashboard/live/dash_live_opportunity.html`<br>`dashboard/live/dash_live_sales.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_company.html` | 7 | 2 | `dashboard/live/dash_live_sales.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_contract.html` | 4 | 5 | `dashboard/live/dash_live_after.html`<br>`dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_opportunity.html`<br>`dashboard/live/dash_live_sales.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_opportunity.html` | 4 | 5 | `dashboard/live/dash_live_after.html`<br>`dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_contract.html`<br>`dashboard/live/dash_live_sales.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_properties.html` | 0 | 7 | `dashboard/live/dash_live_activity.html`<br>`dashboard/live/dash_live_after.html`<br>`dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_contract.html`<br>`dashboard/live/dash_live_opportunity.html`<br>`dashboard/live/dash_live_sales.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_sales.html` | 7 | 2 | `dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_work.html` |
| `dashboard/live/dash_live_work.html` | 7 | 2 | `dashboard/live/dash_live_company.html`<br>`dashboard/live/dash_live_sales.html` |
| `dashboard/live/src/activity.html` | 0 | 0 | — |
| `dashboard/live/src/after.html` | 0 | 0 | — |
| `dashboard/live/src/company.html` | 0 | 0 | — |
| `dashboard/live/src/contract.html` | 0 | 0 | — |
| `dashboard/live/src/opportunity.html` | 0 | 0 | — |
| `dashboard/live/src/properties.html` | 0 | 0 | — |
| `dashboard/live/src/sales.html` | 0 | 0 | — |
| `dashboard/live/src/work.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_activity.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_after.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_area.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_company.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_contract.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_design.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_monthly.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_opportunity.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_properties.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_sales.html` | 0 | 0 | — |
| `dashboard/live-v2/dash_live_v2_work.html` | 0 | 0 | — |
| `dashboard/live-v2/src/shell.html` | 0 | 0 | — |
| `dashboard/mock/dashboard_admin_payments.html` | 4 | 5 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mock/index.html`<br>`dashboard/mock/pipeline_afterservice_poc.html` |
| `dashboard/mock/dashboard_design.html` | 14 | 5 | `dashboard/mock/dashboard_admin_payments.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mock/index.html`<br>`dashboard/mock/pipeline_afterservice_poc.html` |
| `dashboard/mock/dashboard_sales.html` | 14 | 5 | `dashboard/mock/dashboard_admin_payments.html`<br>`dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mock/index.html`<br>`dashboard/mock/pipeline_afterservice_poc.html` |
| `dashboard/mock/dashboard_work.html` | 14 | 5 | `dashboard/mock/dashboard_admin_payments.html`<br>`dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/index.html`<br>`dashboard/mock/pipeline_afterservice_poc.html` |
| `dashboard/mock/index.html` | 4 | 5 | `dashboard/mock/dashboard_admin_payments.html`<br>`dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mock/pipeline_afterservice_poc.html` |
| `dashboard/mock/pipeline_afterservice_poc.html` | 5 | 0 | — |
| `dashboard/mocks/dash_area.html` | 9 | 5 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html` |
| `dashboard/mocks/dash_company.html` | 8 | 5 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_monthly.html` |
| `dashboard/mocks/dash_monthly.html` | 9 | 5 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html` |
| `home/mocks/home_v2.html` | 4 | 10 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html`<br>`home/mocks/landing_design.html`<br>`home/mocks/landing_sales.html`<br>`home/mocks/landing_work.html`<br>`karte/mocks/karte_v2_proposal.html` |
| `home/mocks/home_v2_mobile.html` | 1 | 6 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html` |
| `home/mocks/home_v3.html` | 0 | 10 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html`<br>`home/mocks/landing_design.html`<br>`home/mocks/landing_sales.html`<br>`home/mocks/landing_work.html`<br>`karte/mocks/karte_v2_proposal.html` |
| `home/mocks/home_v3_mobile.html` | 0 | 10 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html`<br>`home/mocks/landing_design.html`<br>`home/mocks/landing_sales.html`<br>`home/mocks/landing_work.html`<br>`karte/mocks/karte_v2_proposal.html` |
| `home/mocks/landing_design.html` | 4 | 2 | `dashboard/mock/dashboard_design.html`<br>`home/mocks/home_v2.html` |
| `home/mocks/landing_sales.html` | 4 | 2 | `dashboard/mock/dashboard_sales.html`<br>`home/mocks/home_v2.html` |
| `home/mocks/landing_work.html` | 4 | 2 | `dashboard/mock/dashboard_work.html`<br>`home/mocks/home_v2.html` |
| `home/post_change_CollabHome_canvas.html` | 0 | 0 | — |
| `home/pre_change_CollabHome_canvas.html` | 0 | 0 | — |
| `karte/mocks/karte_mvp_workaround.html` | 1 | 1 | `karte/mocks/karte_v2_proposal.html` |
| `karte/mocks/karte_v2_proposal.html` | 6 | 1 | `karte/mocks/karte_mvp_workaround.html` |
| `karte/prototype/karte_v2_local.html` | 1 | 0 | — |
| `karte/prototype/mocks/karte_v3_unified.html` | 0 | 0 | — |
| `kpi/mocks/kpi_dashboard.html` | 0 | 0 | — |
| `mobile/mocks/dashboard_mobile.html` | 2 | 2 | `mobile/mocks/home_mobile.html`<br>`mobile/mocks/karte_mobile.html` |
| `mobile/mocks/home_mobile.html` | 2 | 2 | `mobile/mocks/dashboard_mobile.html`<br>`mobile/mocks/karte_mobile.html` |
| `mobile/mocks/karte_mobile.html` | 2 | 2 | `mobile/mocks/dashboard_mobile.html`<br>`mobile/mocks/home_mobile.html` |
| `mobile-app/mocks/pwa_activity.html` | 2 | 2 | `mobile-app/mocks/pwa_customer.html`<br>`mobile-app/mocks/pwa_home.html` |
| `mobile-app/mocks/pwa_customer.html` | 2 | 2 | `mobile-app/mocks/pwa_activity.html`<br>`mobile-app/mocks/pwa_home.html` |
| `mobile-app/mocks/pwa_home.html` | 2 | 2 | `mobile-app/mocks/pwa_activity.html`<br>`mobile-app/mocks/pwa_customer.html` |
| `monitoring/mocks/monitor_1130.html` | 0 | 0 | — |
| `notifications/mocks/notification_sample_email.html` | 0 | 0 | — |
| `notifications/mocks/notification_sample_teams.html` | 0 | 0 | — |
| `presentations/1127_EXEC_DECK.html` | 0 | 7 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html`<br>`karte/mocks/karte_v2_proposal.html` |
| `presentations/1127_EXEC_DECK_VISUAL.html` | 0 | 13 | `dashboard/mock/dashboard_design.html`<br>`dashboard/mock/dashboard_sales.html`<br>`dashboard/mock/dashboard_work.html`<br>`dashboard/mocks/dash_area.html`<br>`dashboard/mocks/dash_company.html`<br>`dashboard/mocks/dash_monthly.html`<br>`home/mocks/home_v2.html`<br>`home/mocks/home_v2_mobile.html`<br>`home/mocks/landing_design.html`<br>`home/mocks/landing_sales.html`<br>`home/mocks/landing_work.html`<br>`karte/mocks/karte_v2_proposal.html`<br>`karte/prototype/karte_v2_local.html` |
| `presentations/1127_ONE_PAGER.html` | 0 | 0 | — |
| `sales_activity/mocks/activity_log.html` | 1 | 1 | `sales_activity/mocks/activity_report.html` |
| `sales_activity/mocks/activity_report.html` | 1 | 1 | `sales_activity/mocks/activity_log.html` |

## 未参照(孤立)HTML

- `dashboard/live/dash_live_properties.html`
- `dashboard/live/src/activity.html`
- `dashboard/live/src/after.html`
- `dashboard/live/src/company.html`
- `dashboard/live/src/contract.html`
- `dashboard/live/src/opportunity.html`
- `dashboard/live/src/properties.html`
- `dashboard/live/src/sales.html`
- `dashboard/live/src/work.html`
- `dashboard/live-v2/dash_live_v2_activity.html`
- `dashboard/live-v2/dash_live_v2_after.html`
- `dashboard/live-v2/dash_live_v2_area.html`
- `dashboard/live-v2/dash_live_v2_company.html`
- `dashboard/live-v2/dash_live_v2_contract.html`
- `dashboard/live-v2/dash_live_v2_design.html`
- `dashboard/live-v2/dash_live_v2_monthly.html`
- `dashboard/live-v2/dash_live_v2_opportunity.html`
- `dashboard/live-v2/dash_live_v2_properties.html`
- `dashboard/live-v2/dash_live_v2_sales.html`
- `dashboard/live-v2/dash_live_v2_work.html`
- `dashboard/live-v2/src/shell.html`
- `home/mocks/home_v3.html`
- `home/mocks/home_v3_mobile.html`
- `home/post_change_CollabHome_canvas.html`
- `home/pre_change_CollabHome_canvas.html`
- `karte/prototype/mocks/karte_v3_unified.html`
- `kpi/mocks/kpi_dashboard.html`
- `monitoring/mocks/monitor_1130.html`
- `notifications/mocks/notification_sample_email.html`
- `notifications/mocks/notification_sample_teams.html`
- `presentations/1127_EXEC_DECK.html`
- `presentations/1127_EXEC_DECK_VISUAL.html`
- `presentations/1127_ONE_PAGER.html`

## リンク切れ(新規エラー)

- なし

## 既知のリンク切れ(baseline・既存モックは無変更のため別 Issue で修正)

- なし
