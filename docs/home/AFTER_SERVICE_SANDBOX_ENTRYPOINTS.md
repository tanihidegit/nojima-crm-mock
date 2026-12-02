# AfterService sandbox entry points (2026-12-02)

## Scope

Added navigation to the existing AfterService list in the `nojima-crm-sandbox` SharePoint site only. The destination follows the list path established by merged PR #199:

`/sites/nojima-crm-sandbox/Lists/AfterService/AllItems.aspx`

## Changes made in SharePoint

- Added `AfterService` to the site's top navigation after `商談`.
- Added `アフター管理` to the `CRM メニュー` Quick Links grid, before `顧客V1（検証用）`.
- Both links point to `https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/AfterService/AllItems.aspx`.

## Verification

On 2026-12-02, the sandbox home page was opened in Chrome and checked after saving. The rendered page showed the `AfterService` top navigation item and five CRM menu cards, including `アフター管理`; the accessibility tree confirmed the destination URL for both links. The page editor reported `変更が保存されました`.

The SharePoint page and navigation are external browser-side state and are not stored in this repository. This record documents that state; no list items, permissions, credentials, secrets, or production site were changed. No browser-side steps remain for the requested presentation update.
