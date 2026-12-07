# モック遷移マップ(自動生成スナップショット)

> `python -I tools/mock_nav/validate_links.py --write-docs` で再生成。手編集しない。
> 起点: `home/mocks/home_v2.html`。起点からの最短ホップ数で階層化(HTML→HTML の相対リンクのみ)。

## 階層(テキスト)

### ホーム(ホップ 0)

- `home/mocks/home_v2.html` → `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mocks/dash_area.html`, `dashboard/mocks/dash_company.html`, `dashboard/mocks/dash_monthly.html`, `home/mocks/landing_design.html`, `home/mocks/landing_sales.html`, `home/mocks/landing_work.html`, `karte/mocks/karte_v2_proposal.html`

### ランディング/一次遷移(ホップ 1)

- `dashboard/mock/dashboard_design.html` → `dashboard/mock/dashboard_admin_payments.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mock/index.html`, `dashboard/mock/pipeline_afterservice_poc.html`
- `dashboard/mock/dashboard_sales.html` → `dashboard/mock/dashboard_admin_payments.html`, `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mock/index.html`, `dashboard/mock/pipeline_afterservice_poc.html`
- `dashboard/mock/dashboard_work.html` → `dashboard/mock/dashboard_admin_payments.html`, `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/index.html`, `dashboard/mock/pipeline_afterservice_poc.html`
- `dashboard/mocks/dash_area.html` → `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mocks/dash_company.html`, `dashboard/mocks/dash_monthly.html`
- `dashboard/mocks/dash_company.html` → `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mocks/dash_area.html`, `dashboard/mocks/dash_monthly.html`
- `dashboard/mocks/dash_monthly.html` → `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mocks/dash_area.html`, `dashboard/mocks/dash_company.html`
- `home/mocks/landing_design.html` → `dashboard/mock/dashboard_design.html`, `home/mocks/home_v2.html`
- `home/mocks/landing_sales.html` → `dashboard/mock/dashboard_sales.html`, `home/mocks/home_v2.html`
- `home/mocks/landing_work.html` → `dashboard/mock/dashboard_work.html`, `home/mocks/home_v2.html`
- `karte/mocks/karte_v2_proposal.html` → `karte/mocks/karte_mvp_workaround.html`

### 詳細/二次遷移(ホップ 2)

- `dashboard/mock/dashboard_admin_payments.html` → `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mock/index.html`, `dashboard/mock/pipeline_afterservice_poc.html`
- `dashboard/mock/index.html` → `dashboard/mock/dashboard_admin_payments.html`, `dashboard/mock/dashboard_design.html`, `dashboard/mock/dashboard_sales.html`, `dashboard/mock/dashboard_work.html`, `dashboard/mock/pipeline_afterservice_poc.html`
- `dashboard/mock/pipeline_afterservice_poc.html`
- `karte/mocks/karte_mvp_workaround.html` → `karte/mocks/karte_v2_proposal.html`

### 起点から到達できないモック

- `analytics/mocks/monthly_kpi.html`
- `analytics/mocks/segment_analysis.html`
- `dashboard/live/dash_live_activity.html`
- `dashboard/live/dash_live_after.html`
- `dashboard/live/dash_live_company.html`
- `dashboard/live/dash_live_contract.html`
- `dashboard/live/dash_live_opportunity.html`
- `dashboard/live/dash_live_properties.html`
- `dashboard/live/dash_live_sales.html`
- `dashboard/live/dash_live_work.html`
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
- `home/mocks/home_v2_mobile.html`
- `home/mocks/home_v3.html`
- `home/mocks/home_v3_mobile.html`
- `home/post_change_CollabHome_canvas.html`
- `home/pre_change_CollabHome_canvas.html`
- `karte/prototype/karte_v2_local.html`
- `karte/prototype/mocks/karte_v3_unified.html`
- `kpi/mocks/kpi_dashboard.html`
- `mobile/mocks/dashboard_mobile.html`
- `mobile/mocks/home_mobile.html`
- `mobile/mocks/karte_mobile.html`
- `mobile-app/mocks/pwa_activity.html`
- `mobile-app/mocks/pwa_customer.html`
- `mobile-app/mocks/pwa_home.html`
- `monitoring/mocks/monitor_1130.html`
- `notifications/mocks/notification_sample_email.html`
- `notifications/mocks/notification_sample_teams.html`
- `presentations/1127_EXEC_DECK.html`
- `presentations/1127_EXEC_DECK_VISUAL.html`
- `presentations/1127_ONE_PAGER.html`
- `sales_activity/mocks/activity_log.html`
- `sales_activity/mocks/activity_report.html`

## 遷移図(mermaid / GitHub 上でレンダリング。外部 CDN 不使用)

```mermaid
graph LR
  n_docs_analytics_mocks_monthly_kpi_html["analytics/mocks/monthly_kpi.html"]
  n_docs_analytics_mocks_segment_analysis_html["analytics/mocks/segment_analysis.html"]
  n_docs_dashboard_live_dash_live_activity_html["dashboard/live/dash_live_activity.html"]
  n_docs_dashboard_live_dash_live_after_html["dashboard/live/dash_live_after.html"]
  n_docs_dashboard_live_dash_live_company_html["dashboard/live/dash_live_company.html"]
  n_docs_dashboard_live_dash_live_contract_html["dashboard/live/dash_live_contract.html"]
  n_docs_dashboard_live_dash_live_opportunity_html["dashboard/live/dash_live_opportunity.html"]
  n_docs_dashboard_live_dash_live_properties_html["dashboard/live/dash_live_properties.html"]
  n_docs_dashboard_live_dash_live_sales_html["dashboard/live/dash_live_sales.html"]
  n_docs_dashboard_live_dash_live_work_html["dashboard/live/dash_live_work.html"]
  n_docs_dashboard_live_src_activity_html["dashboard/live/src/activity.html"]
  n_docs_dashboard_live_src_after_html["dashboard/live/src/after.html"]
  n_docs_dashboard_live_src_company_html["dashboard/live/src/company.html"]
  n_docs_dashboard_live_src_contract_html["dashboard/live/src/contract.html"]
  n_docs_dashboard_live_src_opportunity_html["dashboard/live/src/opportunity.html"]
  n_docs_dashboard_live_src_properties_html["dashboard/live/src/properties.html"]
  n_docs_dashboard_live_src_sales_html["dashboard/live/src/sales.html"]
  n_docs_dashboard_live_src_work_html["dashboard/live/src/work.html"]
  n_docs_dashboard_live_v2_dash_live_v2_activity_html["dashboard/live-v2/dash_live_v2_activity.html"]
  n_docs_dashboard_live_v2_dash_live_v2_after_html["dashboard/live-v2/dash_live_v2_after.html"]
  n_docs_dashboard_live_v2_dash_live_v2_area_html["dashboard/live-v2/dash_live_v2_area.html"]
  n_docs_dashboard_live_v2_dash_live_v2_company_html["dashboard/live-v2/dash_live_v2_company.html"]
  n_docs_dashboard_live_v2_dash_live_v2_contract_html["dashboard/live-v2/dash_live_v2_contract.html"]
  n_docs_dashboard_live_v2_dash_live_v2_design_html["dashboard/live-v2/dash_live_v2_design.html"]
  n_docs_dashboard_live_v2_dash_live_v2_monthly_html["dashboard/live-v2/dash_live_v2_monthly.html"]
  n_docs_dashboard_live_v2_dash_live_v2_opportunity_html["dashboard/live-v2/dash_live_v2_opportunity.html"]
  n_docs_dashboard_live_v2_dash_live_v2_properties_html["dashboard/live-v2/dash_live_v2_properties.html"]
  n_docs_dashboard_live_v2_dash_live_v2_sales_html["dashboard/live-v2/dash_live_v2_sales.html"]
  n_docs_dashboard_live_v2_dash_live_v2_work_html["dashboard/live-v2/dash_live_v2_work.html"]
  n_docs_dashboard_live_v2_src_shell_html["dashboard/live-v2/src/shell.html"]
  n_docs_dashboard_mock_dashboard_admin_payments_html["dashboard/mock/dashboard_admin_payments.html"]
  n_docs_dashboard_mock_dashboard_design_html["dashboard/mock/dashboard_design.html"]
  n_docs_dashboard_mock_dashboard_sales_html["dashboard/mock/dashboard_sales.html"]
  n_docs_dashboard_mock_dashboard_work_html["dashboard/mock/dashboard_work.html"]
  n_docs_dashboard_mock_index_html["dashboard/mock/index.html"]
  n_docs_dashboard_mock_pipeline_afterservice_poc_html["dashboard/mock/pipeline_afterservice_poc.html"]
  n_docs_dashboard_mocks_dash_area_html["dashboard/mocks/dash_area.html"]
  n_docs_dashboard_mocks_dash_company_html["dashboard/mocks/dash_company.html"]
  n_docs_dashboard_mocks_dash_monthly_html["dashboard/mocks/dash_monthly.html"]
  n_docs_home_mocks_home_v2_html["home/mocks/home_v2.html"]
  n_docs_home_mocks_home_v2_mobile_html["home/mocks/home_v2_mobile.html"]
  n_docs_home_mocks_home_v3_html["home/mocks/home_v3.html"]
  n_docs_home_mocks_home_v3_mobile_html["home/mocks/home_v3_mobile.html"]
  n_docs_home_mocks_landing_design_html["home/mocks/landing_design.html"]
  n_docs_home_mocks_landing_sales_html["home/mocks/landing_sales.html"]
  n_docs_home_mocks_landing_work_html["home/mocks/landing_work.html"]
  n_docs_home_post_change_CollabHome_canvas_html["home/post_change_CollabHome_canvas.html"]
  n_docs_home_pre_change_CollabHome_canvas_html["home/pre_change_CollabHome_canvas.html"]
  n_docs_karte_mocks_karte_mvp_workaround_html["karte/mocks/karte_mvp_workaround.html"]
  n_docs_karte_mocks_karte_v2_proposal_html["karte/mocks/karte_v2_proposal.html"]
  n_docs_karte_prototype_karte_v2_local_html["karte/prototype/karte_v2_local.html"]
  n_docs_karte_prototype_mocks_karte_v3_unified_html["karte/prototype/mocks/karte_v3_unified.html"]
  n_docs_kpi_mocks_kpi_dashboard_html["kpi/mocks/kpi_dashboard.html"]
  n_docs_mobile_mocks_dashboard_mobile_html["mobile/mocks/dashboard_mobile.html"]
  n_docs_mobile_mocks_home_mobile_html["mobile/mocks/home_mobile.html"]
  n_docs_mobile_mocks_karte_mobile_html["mobile/mocks/karte_mobile.html"]
  n_docs_mobile_app_mocks_pwa_activity_html["mobile-app/mocks/pwa_activity.html"]
  n_docs_mobile_app_mocks_pwa_customer_html["mobile-app/mocks/pwa_customer.html"]
  n_docs_mobile_app_mocks_pwa_home_html["mobile-app/mocks/pwa_home.html"]
  n_docs_monitoring_mocks_monitor_1130_html["monitoring/mocks/monitor_1130.html"]
  n_docs_notifications_mocks_notification_sample_email_html["notifications/mocks/notification_sample_email.html"]
  n_docs_notifications_mocks_notification_sample_teams_html["notifications/mocks/notification_sample_teams.html"]
  n_docs_presentations_1127_EXEC_DECK_html["presentations/1127_EXEC_DECK.html"]
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html["presentations/1127_EXEC_DECK_VISUAL.html"]
  n_docs_presentations_1127_ONE_PAGER_html["presentations/1127_ONE_PAGER.html"]
  n_docs_sales_activity_mocks_activity_log_html["sales_activity/mocks/activity_log.html"]
  n_docs_sales_activity_mocks_activity_report_html["sales_activity/mocks/activity_report.html"]
  n_docs_analytics_mocks_monthly_kpi_html --> n_docs_analytics_mocks_segment_analysis_html
  n_docs_analytics_mocks_monthly_kpi_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_analytics_mocks_segment_analysis_html --> n_docs_analytics_mocks_monthly_kpi_html
  n_docs_analytics_mocks_segment_analysis_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_dashboard_live_dash_live_activity_html --> n_docs_dashboard_live_dash_live_after_html
  n_docs_dashboard_live_dash_live_activity_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_activity_html --> n_docs_dashboard_live_dash_live_contract_html
  n_docs_dashboard_live_dash_live_activity_html --> n_docs_dashboard_live_dash_live_opportunity_html
  n_docs_dashboard_live_dash_live_activity_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_live_dash_live_activity_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_after_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_after_html --> n_docs_dashboard_live_dash_live_contract_html
  n_docs_dashboard_live_dash_live_after_html --> n_docs_dashboard_live_dash_live_opportunity_html
  n_docs_dashboard_live_dash_live_after_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_live_dash_live_after_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_company_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_live_dash_live_company_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_contract_html --> n_docs_dashboard_live_dash_live_after_html
  n_docs_dashboard_live_dash_live_contract_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_contract_html --> n_docs_dashboard_live_dash_live_opportunity_html
  n_docs_dashboard_live_dash_live_contract_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_live_dash_live_contract_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_opportunity_html --> n_docs_dashboard_live_dash_live_after_html
  n_docs_dashboard_live_dash_live_opportunity_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_opportunity_html --> n_docs_dashboard_live_dash_live_contract_html
  n_docs_dashboard_live_dash_live_opportunity_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_live_dash_live_opportunity_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_activity_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_after_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_contract_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_opportunity_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_live_dash_live_properties_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_sales_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_sales_html --> n_docs_dashboard_live_dash_live_work_html
  n_docs_dashboard_live_dash_live_work_html --> n_docs_dashboard_live_dash_live_company_html
  n_docs_dashboard_live_dash_live_work_html --> n_docs_dashboard_live_dash_live_sales_html
  n_docs_dashboard_mock_dashboard_admin_payments_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mock_dashboard_admin_payments_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mock_dashboard_admin_payments_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mock_dashboard_admin_payments_html --> n_docs_dashboard_mock_index_html
  n_docs_dashboard_mock_dashboard_admin_payments_html --> n_docs_dashboard_mock_pipeline_afterservice_poc_html
  n_docs_dashboard_mock_dashboard_design_html --> n_docs_dashboard_mock_dashboard_admin_payments_html
  n_docs_dashboard_mock_dashboard_design_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mock_dashboard_design_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mock_dashboard_design_html --> n_docs_dashboard_mock_index_html
  n_docs_dashboard_mock_dashboard_design_html --> n_docs_dashboard_mock_pipeline_afterservice_poc_html
  n_docs_dashboard_mock_dashboard_sales_html --> n_docs_dashboard_mock_dashboard_admin_payments_html
  n_docs_dashboard_mock_dashboard_sales_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mock_dashboard_sales_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mock_dashboard_sales_html --> n_docs_dashboard_mock_index_html
  n_docs_dashboard_mock_dashboard_sales_html --> n_docs_dashboard_mock_pipeline_afterservice_poc_html
  n_docs_dashboard_mock_dashboard_work_html --> n_docs_dashboard_mock_dashboard_admin_payments_html
  n_docs_dashboard_mock_dashboard_work_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mock_dashboard_work_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mock_dashboard_work_html --> n_docs_dashboard_mock_index_html
  n_docs_dashboard_mock_dashboard_work_html --> n_docs_dashboard_mock_pipeline_afterservice_poc_html
  n_docs_dashboard_mock_index_html --> n_docs_dashboard_mock_dashboard_admin_payments_html
  n_docs_dashboard_mock_index_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mock_index_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mock_index_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mock_index_html --> n_docs_dashboard_mock_pipeline_afterservice_poc_html
  n_docs_dashboard_mocks_dash_area_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mocks_dash_area_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mocks_dash_area_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mocks_dash_area_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_dashboard_mocks_dash_area_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_dashboard_mocks_dash_company_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mocks_dash_company_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mocks_dash_company_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mocks_dash_company_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_dashboard_mocks_dash_company_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_dashboard_mocks_dash_monthly_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_dashboard_mocks_dash_monthly_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_dashboard_mocks_dash_monthly_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_dashboard_mocks_dash_monthly_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_dashboard_mocks_dash_monthly_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_home_mocks_home_v2_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_home_mocks_home_v2_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_home_mocks_home_v2_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_home_mocks_home_v2_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_home_mocks_home_v2_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_home_mocks_home_v2_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_home_mocks_home_v2_html --> n_docs_home_mocks_landing_design_html
  n_docs_home_mocks_home_v2_html --> n_docs_home_mocks_landing_sales_html
  n_docs_home_mocks_home_v2_html --> n_docs_home_mocks_landing_work_html
  n_docs_home_mocks_home_v2_html --> n_docs_karte_mocks_karte_v2_proposal_html
  n_docs_home_mocks_home_v2_mobile_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_home_mocks_home_v2_mobile_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_home_mocks_home_v2_mobile_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_home_mocks_home_v2_mobile_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_home_mocks_home_v2_mobile_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_home_mocks_home_v2_mobile_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_home_mocks_home_v3_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_home_mocks_home_v3_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_home_mocks_home_v3_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_home_mocks_home_v3_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_home_mocks_home_v3_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_home_mocks_home_v3_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_home_mocks_home_v3_html --> n_docs_home_mocks_landing_design_html
  n_docs_home_mocks_home_v3_html --> n_docs_home_mocks_landing_sales_html
  n_docs_home_mocks_home_v3_html --> n_docs_home_mocks_landing_work_html
  n_docs_home_mocks_home_v3_html --> n_docs_karte_mocks_karte_v2_proposal_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_home_mocks_landing_design_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_home_mocks_landing_sales_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_home_mocks_landing_work_html
  n_docs_home_mocks_home_v3_mobile_html --> n_docs_karte_mocks_karte_v2_proposal_html
  n_docs_home_mocks_landing_design_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_home_mocks_landing_design_html --> n_docs_home_mocks_home_v2_html
  n_docs_home_mocks_landing_sales_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_home_mocks_landing_sales_html --> n_docs_home_mocks_home_v2_html
  n_docs_home_mocks_landing_work_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_home_mocks_landing_work_html --> n_docs_home_mocks_home_v2_html
  n_docs_karte_mocks_karte_mvp_workaround_html --> n_docs_karte_mocks_karte_v2_proposal_html
  n_docs_karte_mocks_karte_v2_proposal_html --> n_docs_karte_mocks_karte_mvp_workaround_html
  n_docs_mobile_mocks_dashboard_mobile_html --> n_docs_mobile_mocks_home_mobile_html
  n_docs_mobile_mocks_dashboard_mobile_html --> n_docs_mobile_mocks_karte_mobile_html
  n_docs_mobile_mocks_home_mobile_html --> n_docs_mobile_mocks_dashboard_mobile_html
  n_docs_mobile_mocks_home_mobile_html --> n_docs_mobile_mocks_karte_mobile_html
  n_docs_mobile_mocks_karte_mobile_html --> n_docs_mobile_mocks_dashboard_mobile_html
  n_docs_mobile_mocks_karte_mobile_html --> n_docs_mobile_mocks_home_mobile_html
  n_docs_mobile_app_mocks_pwa_activity_html --> n_docs_mobile_app_mocks_pwa_customer_html
  n_docs_mobile_app_mocks_pwa_activity_html --> n_docs_mobile_app_mocks_pwa_home_html
  n_docs_mobile_app_mocks_pwa_customer_html --> n_docs_mobile_app_mocks_pwa_activity_html
  n_docs_mobile_app_mocks_pwa_customer_html --> n_docs_mobile_app_mocks_pwa_home_html
  n_docs_mobile_app_mocks_pwa_home_html --> n_docs_mobile_app_mocks_pwa_activity_html
  n_docs_mobile_app_mocks_pwa_home_html --> n_docs_mobile_app_mocks_pwa_customer_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_presentations_1127_EXEC_DECK_html --> n_docs_karte_mocks_karte_v2_proposal_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_dashboard_mock_dashboard_design_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_dashboard_mock_dashboard_sales_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_dashboard_mock_dashboard_work_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_dashboard_mocks_dash_area_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_dashboard_mocks_dash_company_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_dashboard_mocks_dash_monthly_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_home_mocks_home_v2_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_home_mocks_home_v2_mobile_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_home_mocks_landing_design_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_home_mocks_landing_sales_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_home_mocks_landing_work_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_karte_mocks_karte_v2_proposal_html
  n_docs_presentations_1127_EXEC_DECK_VISUAL_html --> n_docs_karte_prototype_karte_v2_local_html
  n_docs_sales_activity_mocks_activity_log_html --> n_docs_sales_activity_mocks_activity_report_html
  n_docs_sales_activity_mocks_activity_report_html --> n_docs_sales_activity_mocks_activity_log_html
```
