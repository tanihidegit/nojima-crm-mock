#!/usr/bin/env python3
"""SharePoint REST DataSource Tests for Customer Karte (Issue #60 / #22).

実行方法:
    python mock/customer_karte/test_sp_rest.py

検証内容:
1. 静的セキュリティ検査 (READ-ONLY GET 厳格準拠, POST/PATCH/DELETE 禁止, same-origin 認証)
2. ロケーションガード検査 (承認済み sandbox 許可, 旧デモサイト nojima-crm-mock 拒否, fail-closed)
3. OData クエリ文字列エスケープ (インジェクション防止)
4. レスポンス形式解析 (odata=nometadata と odata=verbose 両対応)
5. 安全なページング検証 (nextLink の同一オリジン・同一サイトパス検査, 他オリジン拒否)
6. Fake Fetch によるデータ取得・マッピング・0件・同名顧客・Lookup欠損・XSS耐性テスト
7. 変異テスト (Mutant Tests)
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
JS_CLIENT = Path(os.environ.get("CRM_SP_REST_JS", HERE / "sp_rest_client.js")).resolve()
INDEX_HTML = Path(os.environ.get("CRM_KARTE_HTML", HERE / "index.html")).resolve()


class StaticSecurityChecks(unittest.TestCase):
    """静的セキュリティおよび書込み禁止検査"""

    def setUp(self):
        self.js_src = JS_CLIENT.read_text(encoding="utf-8")
        self.html_src = INDEX_HTML.read_text(encoding="utf-8")

    def test_no_write_http_methods(self):
        """POST, PATCH, DELETE, PUT などの書込み用HTTPメソッド呼出しが含まれていないこと"""
        write_pattern = re.compile(r'method\s*:\s*["\'](POST|PATCH|DELETE|PUT)["\']', re.IGNORECASE)
        self.assertIsNone(
            write_pattern.search(self.js_src),
            "sp_rest_client.js に書込みメソッドが含まれてはいけません (READ-ONLY GET 厳守)"
        )
        self.assertIsNone(
            write_pattern.search(self.html_src),
            "index.html に書込みメソッドが含まれてはいけません (READ-ONLY GET 厳守)"
        )

    def test_same_origin_credentials(self):
        """同一オリジン Cookie 認証 (credentials: 'same-origin') が指定されていること"""
        self.assertIn(
            'credentials: "same-origin"',
            self.js_src,
            "sp_rest_client.js で credentials: 'same-origin' が必須です"
        )

    def test_sandbox_origin_and_path_defined(self):
        """承認済み sandbox オリジンおよびサイトパスが厳格に定義されていること"""
        self.assertIn("https://nojimak.sharepoint.com", self.js_src)
        self.assertIn("/sites/nojima-crm-sandbox", self.js_src)
        self.assertIn("nojima-crm-mock", self.js_src)

    def test_no_hardcoded_bearer_tokens(self):
        """Bearer トークンや API キーのハードコードが存在しないこと"""
        token_pattern = re.compile(r'Bearer\s+[A-Za-z0-9\-_=]+', re.IGNORECASE)
        self.assertIsNone(token_pattern.search(self.js_src))
        self.assertIsNone(token_pattern.search(self.html_src))

    def test_static_badge_and_selfcheck_elements_in_html(self):
        """index.html に可視の読み取り専用バッジおよびセルフチェックパネルの要素が存在すること"""
        self.assertIn('id="ds-badge"', self.html_src)
        self.assertIn('data-testid="datasource-badge"', self.html_src)
        self.assertIn('id="sec-selfcheck"', self.html_src)
        self.assertIn('id="btn-selfcheck"', self.html_src)
        self.assertIn('id="selfcheck-results"', self.html_src)
        # SharePoint サンドボックス配備時のデフォルト有効化と無言フォールバック禁止の確認
        self.assertIn('var requestedDs = isServedFromSandbox ? "sp" : "local";', self.html_src)
        self.assertIn('function renderSpErrorState(', self.html_src)
        self.assertIn('var projects=spDs ? D.projects.slice()', self.html_src)
        self.assertIn("MAX_CUSTOMER_RESULTS=5000", self.html_src)
        self.assertIn("Power Apps の非委任検索を使用しないでください", self.html_src)


class NodeUnitAndIntegrationTests(unittest.TestCase):
    """Node.js ランタイムを利用した詳細単体テストおよび Fake Fetch テスト"""

    @classmethod
    def setUpClass(cls):
        # Node.js の存在確認
        try:
            r = subprocess.run(["node", "-v"], capture_output=True, text=True, check=True)
            cls.node_version = r.stdout.strip()
        except Exception:
            raise unittest.SkipTest("Node.js が見つからないため Node ランタイムテストをスキップします")

    def run_node_script(self, test_script_code):
        """Node スクリプトを実行し、JSON 出力結果を検証するヘルパー"""
        wrapped = f"""
        const SPRest = require({json.dumps(str(JS_CLIENT.resolve()))});
        const assert = require('assert');

        (async () => {{
            try {{
                {test_script_code}
                console.log(JSON.stringify({{ success: true }}));
            }} catch (err) {{
                console.error(err.stack || err);
                console.log(JSON.stringify({{ success: false, error: String(err.message || err) }}));
                process.exit(1);
            }}
        }})();
        """
        r = subprocess.run(["node", "-e", wrapped], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, f"Node script failed:\nSTDOUT:\n{r.stdout}\nSTDERR:\n{r.stderr}")
        res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(res.get("success"), res.get("error"))

    def test_location_guard_permitted_environments(self):
        """承認済み sandbox 環境およびローカル開発環境が正しく許可されること"""
        script = """
        // 承認済み sandbox (大文字小文字揺れも含む)
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-sandbox/SiteAssets/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/index.html"
        }), true);
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://NOJIMAK.sharepoint.com",
            pathname: "/Sites/Nojima-CRM-Sandbox/SiteAssets/crm_karte/index.html",
            href: "https://NOJIMAK.sharepoint.com/Sites/Nojima-CRM-Sandbox/SiteAssets/crm_karte/index.html"
        }), true);

        // ローカル開発環境 (file://, localhost, 127.0.0.1)
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "null",
            protocol: "file:",
            pathname: "/C:/Users/test/index.html",
            href: "file:///C:/Users/test/index.html"
        }), true);

        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "http://localhost:8080",
            protocol: "http:",
            pathname: "/index.html",
            href: "http://localhost:8080/index.html"
        }), true);
        """
        self.run_node_script(script)

    def test_location_guard_rejected_environments(self):
        """旧デモサイト (nojima-crm-mock) や未承認サイトが厳格に拒否されること (fail-closed)"""
        script = """
        // 旧デモサイト (nojima-crm-mock)
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-mock/SiteAssets/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-mock/SiteAssets/index.html"
        }), false);

        // 他オリジン (悪意のあるサイト)
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://evil-sharepoint.com",
            pathname: "/sites/nojima-crm-sandbox/index.html",
            href: "https://evil-sharepoint.com/sites/nojima-crm-sandbox/index.html"
        }), false);

        // 同一オリジンだが異なるサイトパス (本番サイト等)
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-production/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-production/index.html"
        }), false);

        // null / 空
        assert.strictEqual(SPRest.isAllowedLocation(null), false);
        assert.strictEqual(SPRest.isAllowedLocation({}), false);
        """
        self.run_node_script(script)

    def test_odata_string_escaping(self):
        """OData クエリのエスケープ処理がシングルクォートやインジェクションを無害化すること"""
        script = """
        // 通常文字列
        assert.strictEqual(SPRest.escapeODataString("C001"), "'C001'");
        
        // シングルクォート入り文字列
        assert.strictEqual(SPRest.escapeODataString("O'Connor"), "'O''Connor'");

        // OData インジェクション攻撃文字列
        assert.strictEqual(SPRest.escapeODataString("C001' or 1=1 --"), "'C001'' or 1=1 --'");

        // null および undefined
        assert.strictEqual(SPRest.escapeODataString(null), "''");
        assert.strictEqual(SPRest.escapeODataString(undefined), "''");
        """
        self.run_node_script(script)

    def test_parse_rest_dual_formats(self):
        """odata=nometadata (value配列) と odata=verbose (d.results配列) の両方を正常に抽出できること"""
        script = """
        // odata=nometadata 形式
        const noMeta = { value: [{ Id: 1, Title: "顧客A" }, { Id: 2, Title: "顧客B" }] };
        const items1 = SPRest.parseRestItems(noMeta);
        assert.strictEqual(items1.length, 2);
        assert.strictEqual(items1[0].Title, "顧客A");

        // odata=verbose 形式
        const verbose = { d: { results: [{ Id: 10, Title: "顧客X" }] } };
        const items2 = SPRest.parseRestItems(verbose);
        assert.strictEqual(items2.length, 1);
        assert.strictEqual(items2[0].Title, "顧客X");

        // 空データ / 異常形式
        assert.deepStrictEqual(SPRest.parseRestItems(null), []);
        assert.deepStrictEqual(SPRest.parseRestItems({}), []);
        """
        self.run_node_script(script)

    def test_safe_nextlink_validation(self):
        """nextLink の同一オリジン・同一サイトパス検証 (他オリジン拒否, nojima-crm-mock 拒否)"""
        script = """
        const baseOrigin = "https://nojimak.sharepoint.com";
        const baseSitePath = "/sites/nojima-crm-sandbox";

        // 正常な相対パス
        assert.strictEqual(SPRest.isSafeNextLink("/sites/nojima-crm-sandbox/_api/web/lists/getByTitle('CustomersV1')/items?$skiptoken=100", baseOrigin, baseSitePath), true);

        // 正常な絶対URL
        assert.strictEqual(SPRest.isSafeNextLink("https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/_api/web/lists/getByTitle('CustomersV1')/items?$skiptoken=100", baseOrigin, baseSitePath), true);

        // 他オリジン (拒否)
        assert.strictEqual(SPRest.isSafeNextLink("https://attacker.com/sites/nojima-crm-sandbox/api", baseOrigin, baseSitePath), false);

        // 禁止キーワード (nojima-crm-mock) 含有 (拒否)
        assert.strictEqual(SPRest.isSafeNextLink("https://nojimak.sharepoint.com/sites/nojima-crm-mock/api", baseOrigin, baseSitePath), false);

        // サイトパス不一致 (拒否)
        assert.strictEqual(SPRest.isSafeNextLink("https://nojimak.sharepoint.com/sites/other-site/api", baseOrigin, baseSitePath), false);

        // 不正スキーム (javascript:, data: 等) (拒否)
        assert.strictEqual(SPRest.isSafeNextLink("javascript:alert(1)", baseOrigin, baseSitePath), false);
        """
        self.run_node_script(script)

    def test_fake_fetch_datasource_end_to_end(self):
        """Fake Fetch を用いた DataSource のデータ取得、マッピング、0件、Lookup欠損、XSSデータの処理"""
        script = """
        const mockResponses = {
            "CustomersV1": {
                value: [
                    {
                        Id: 101,
                        CustomerId: "C101",
                        Title: "山田 太郎<script>alert(1)</script>", // XSS文字列
                        CustomerType: "個人",
                        CustomerStatus: "OB",
                        SalesRep: "佐藤一郎",
                        Area: "さいたま市",
                        RegisteredOn: "2026-01-15T00:00:00Z",
                        LastContactOn: "2026-11-10T00:00:00Z",
                        NameNormalized: "やまだ たろう",
                        DedupState: "通常"
                    },
                    {
                        Id: 102,
                        CustomerId: "C102",
                        Title: "山田 太郎", // 同名顧客
                        CustomerType: "法人",
                        CustomerStatus: "商談中",
                        SalesRep: "鈴木花子",
                        Area: "川越市",
                        RegisteredOn: "2026-02-01T00:00:00Z",
                        LastContactOn: "2026-11-12T00:00:00Z",
                        NameNormalized: "やまだ たろう",
                        DedupState: "通常"
                    }
                ]
            },
            "Properties": {
                value: [
                    {
                        Id: 201,
                        PropertyId: "B201",
                        Title: "山田邸",
                        CustomerCode: "C101",
                        City: "さいたま市大宮区",
                        BuildingType: "戸建",
                        BuiltYear: 2010
                    }
                ]
            },
            "WorkHistory": {
                value: [
                    {
                        Id: 301,
                        WorkId: "W301",
                        Title: "外壁塗装工事",
                        CustomerCode: "C101",
                        PropertyCode: "B201",
                        WorkClass: "通常",
                        WorkType: "外壁・屋根",
                        StartDate: "2026-05-10T00:00:00Z",
                        CompletedOn: "2026-06-15T00:00:00Z",
                        WorkStatus: "引き渡し",
                        Amount: 1500000,
                        AssignedTo: "佐藤一郎"
                    }
                ]
            }
        };

        const fakeFetch = async (url, options) => {
            assert.strictEqual(options.method, "GET");
            assert.strictEqual(options.credentials, "same-origin");
            assert.strictEqual(options.headers["Accept"], "application/json;odata=nometadata");

            for (const [listName, res] of Object.entries(mockResponses)) {
                if (url.includes(`getByTitle('${listName}')`)) {
                    // C102 の場合は Lookup 欠損 (物件・工事履歴なし) を模倣
                    if ((listName === "Properties" || listName === "WorkHistory") && url.includes("'C102'")) {
                        return { ok: true, json: async () => ({ value: [] }) };
                    }
                    return { ok: true, json: async () => res };
                }
            }
            return { ok: false, status: 404 };
        };

        const loc = {
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-sandbox/SiteAssets/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/index.html"
        };

        const ds = new SPRest.SharePointRestDataSource({
            location: loc,
            fetch: fakeFetch
        });

        assert.strictEqual(ds.isBlocked, false);

        // 1. 顧客一覧取得
        const customers = await ds.getCustomers();
        assert.strictEqual(customers.length, 2);
        assert.strictEqual(customers[0].id, "C101");
        assert.strictEqual(customers[0].name, "山田 太郎<script>alert(1)</script>"); // エスケープされず生データ保持 (描画時にtextContentで安全化)
        assert.strictEqual(customers[1].id, "C102");

        // 2. 正常顧客詳細 (Properties + WorkHistory)
        const d1 = await ds.getCustomerDetails("C101");
        assert.strictEqual(d1.properties.length, 1);
        assert.strictEqual(d1.properties[0].id, "B201");
        assert.strictEqual(d1.projects.length, 1);
        assert.strictEqual(d1.projects[0].id, "W301");
        assert.strictEqual(d1.projects[0].rev, 1500000);

        // 3. Lookup 欠損顧客 (物件・工事履歴 0件)
        const d2 = await ds.getCustomerDetails("C102");
        assert.strictEqual(d2.properties.length, 0);
        assert.strictEqual(d2.projects.length, 0);

        // 4. 不許可ロケーション時の fail-closed 検証
        const blockedLoc = {
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-mock/SiteAssets/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-mock/SiteAssets/index.html"
        };
        const blockedDs = new SPRest.SharePointRestDataSource({ location: blockedLoc, fetch: fakeFetch });
        assert.strictEqual(blockedDs.isBlocked, true);
        await assert.rejects(async () => {
            await blockedDs.getCustomers();
        }, /承認されたサンドボックス環境ではありません/);
        """
        self.run_node_script(script)

    def test_customer_list_follows_only_safe_continuation_pages(self):
        script = """
        let calls = 0;
        const loc = { origin: "https://nojimak.sharepoint.com", pathname: "/sites/nojima-crm-sandbox/SiteAssets/index.html", href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/index.html" };
        const ds = new SPRest.SharePointRestDataSource({ location: loc, fetch: async (url) => {
          calls += 1;
          if (calls === 1) {
            assert.ok(url.includes("$top=5000"));
            return { ok: true, json: async () => ({ value: [{ Id: 1, CustomerId: "C2001", Title: "一件目" }], "@odata.nextLink": "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/_api/web/lists/getByTitle('CustomersV1')/items?$skiptoken=next" }) };
          }
          assert.ok(url.includes("$skiptoken=next"));
          return { ok: true, json: async () => ({ value: [{ Id: 2, CustomerId: "C2002", Title: "二件目" }] }) };
        }});
        const rows = await ds.getCustomers();
        assert.strictEqual(calls, 2);
        assert.deepStrictEqual(rows.map(x => x.id), ["C2001", "C2002"]);
        """
        self.run_node_script(script)

    def test_customer_list_fails_closed_above_5000_with_delegation_warning(self):
        script = """
        let calls = 0;
        const loc = { origin: "https://nojimak.sharepoint.com", pathname: "/sites/nojima-crm-sandbox/SiteAssets/index.html", href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/index.html" };
        const rows = Array.from({length: 5000}, (_, i) => ({ Id: i + 1, CustomerId: "C" + String(i + 1).padStart(4, "0"), Title: "上限検証" }));
        const ds = new SPRest.SharePointRestDataSource({ location: loc, fetch: async () => {
          calls += 1;
          return { ok: true, json: async () => ({ value: rows, "@odata.nextLink": "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/_api/web/lists/getByTitle('CustomersV1')/items?$skiptoken=more" }) };
        }});
        await assert.rejects(async () => ds.getCustomers(), /5,000件.*Power Apps の非委任検索/);
        assert.strictEqual(calls, 1);
        assert.strictEqual(SPRest.MAX_CUSTOMER_RESULTS, 5000);
        """
        self.run_node_script(script)

    def test_mutant_and_boundary_cases(self):
        """変異テスト (境界ケース・異常系)"""
        script = """
        // 1. getCustomerDetails に null / undefined / 空文字を渡した場合
        const ds = new SPRest.SharePointRestDataSource({
            location: {
                origin: "https://nojimak.sharepoint.com",
                pathname: "/sites/nojima-crm-sandbox/index.html"
            },
            fetch: async () => ({ ok: true, json: async () => ({ value: [] }) })
        });
        const emptyRes = await ds.getCustomerDetails("");
        assert.deepStrictEqual(emptyRes, { properties: [], projects: [] });

        // 2. parseNextLink の境界値
        assert.strictEqual(SPRest.parseNextLink(null), null);
        assert.strictEqual(SPRest.parseNextLink({}), null);
        assert.strictEqual(SPRest.parseNextLink({ "@odata.nextLink": "https://test" }), "https://test");
        assert.strictEqual(SPRest.parseNextLink({ d: { __next: "https://test-verbose" } }), "https://test-verbose");

        // 3. 許可URLの後ろに細工されたパラメータやフラグメント
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-sandbox/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/index.html?param=value#hash"
        }), true);
        """
        self.run_node_script(script)

    def test_self_check_all_ok(self):
        """セルフチェック: 承認済みサイト・全3リスト疎通・必須内部名が全て揃っている場合全項目OKとなること"""
        script = """
        const schema = SPRest.REQUIRED_SCHEMA_FIELDS;
        const fakeFetch = async (url) => {
            for (const listName of ["CustomersV1", "Properties", "WorkHistory"]) {
                if (url.includes(`getByTitle('${listName}')/fields`)) {
                    const fields = schema[listName].map(fn => ({ InternalName: fn }));
                    return { ok: true, json: async () => ({ value: fields }) };
                }
            }
            return { ok: false, status: 404 };
        };

        const ds = new SPRest.SharePointRestDataSource({
            location: {
                origin: "https://nojimak.sharepoint.com",
                pathname: "/sites/nojima-crm-sandbox/SiteAssets/index.html",
                href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/index.html"
            },
            fetch: fakeFetch
        });

        const results = await ds.runSelfCheck();
        assert.strictEqual(results.length, 7); // site(1) + [CustomersV1, Properties, WorkHistory] * 2(list + fields)
        results.forEach(r => {
            assert.strictEqual(r.status, "OK", `Check failed: ${r.target} - ${r.message}`);
            assert.strictEqual(typeof r.message, "string");
            // データ値を含まない固定メッセージ検証 (顧客IDや個人情報等の動的値がないこと)
            assert.doesNotMatch(r.message, /C00|B00|W00|青山|山田|¥/);
        });
        """
        self.run_node_script(script)

    def test_self_check_unauthorized_site_fails_safe(self):
        """セルフチェック: 未承認サイトやローカル環境では安全にNGとなり通信を中断すること"""
        script = """
        let fetchCalled = false;
        const fakeFetch = async () => {
            fetchCalled = true;
            return { ok: true, json: async () => ({ value: [] }) };
        };

        const ds = new SPRest.SharePointRestDataSource({
            location: {
                origin: "http://localhost:8080",
                pathname: "/index.html",
                href: "http://localhost:8080/index.html"
            },
            fetch: fakeFetch
        });

        const results = await ds.runSelfCheck();
        assert.strictEqual(fetchCalled, false, "未承認サイトでAPI通信を行ってはいけません");
        assert.strictEqual(results[0].status, "NG");
        assert.strictEqual(results[1].status, "NG");
        assert.strictEqual(results[2].status, "NG");
        assert.match(results[0].message, /未承認のサイトまたはローカル環境です/);
        """
        self.run_node_script(script)

    def test_self_check_missing_field_or_unreachable(self):
        """セルフチェック: 内部名の欠損やリスト接続失敗時に正確にNGを判定すること"""
        script = """
        const schema = SPRest.REQUIRED_SCHEMA_FIELDS;
        const fakeFetch = async (url) => {
            if (url.includes("getByTitle('CustomersV1')/fields")) {
                // CustomersV1 は正常
                const fields = schema["CustomersV1"].map(fn => ({ InternalName: fn }));
                return { ok: true, json: async () => ({ value: fields }) };
            }
            if (url.includes("getByTitle('Properties')/fields")) {
                // Properties は BuiltYear が欠損
                const fields = schema["Properties"].filter(fn => fn !== "BuiltYear").map(fn => ({ InternalName: fn }));
                return { ok: true, json: async () => ({ value: fields }) };
            }
            if (url.includes("getByTitle('WorkHistory')/fields")) {
                // WorkHistory は 500 エラー
                return { ok: false, status: 500 };
            }
            return { ok: false, status: 404 };
        };

        const ds = new SPRest.SharePointRestDataSource({
            location: {
                origin: "https://nojimak.sharepoint.com",
                pathname: "/sites/nojima-crm-sandbox/SiteAssets/index.html",
                href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/index.html"
            },
            fetch: fakeFetch
        });

        const results = await ds.runSelfCheck();
        const siteRes = results.find(r => r.id === "site");
        const propFieldRes = results.find(r => r.id === "fields_Properties");
        const workListRes = results.find(r => r.id === "list_WorkHistory");
        const workFieldRes = results.find(r => r.id === "fields_WorkHistory");

        assert.strictEqual(siteRes.status, "OK");
        assert.strictEqual(propFieldRes.status, "NG");
        assert.match(propFieldRes.message, /必要な内部名が見つかりません/);
        assert.strictEqual(workListRes.status, "NG");
        assert.strictEqual(workFieldRes.status, "NG");
        """
        self.run_node_script(script)

    def test_resolve_sandbox_context_preview_and_iframe_cases(self):
        """SharePoint HTMLプレビュー (about:srcdoc / blob: / iframe) の判定とガード検証"""
        script = r"""
        // 1. about:srcdoc (allow-same-origin なし / opaque null origin) -> 無言のローカルフォールバック禁止フラグが立つこと
        const ctxOpaque = SPRest.resolveSandboxContext({
            location: { href: "about:srcdoc", origin: "null", protocol: "about:", hostname: "", pathname: "srcdoc", search: "", hash: "" },
            windowOrigin: "null",
            inIframe: true,
            parentAccessible: false,
            referrer: ""
        });
        assert.strictEqual(ctxOpaque.isLocalDirect, false);
        assert.strictEqual(ctxOpaque.isServedFromSandbox, false);
        assert.strictEqual(ctxOpaque.isOpaquePreviewSandbox, true);
        assert.strictEqual(SPRest.isAllowedLocation(ctxOpaque.effectiveLocation), false);

        // 2. about:srcdoc (allow-same-origin あり / parent が承認済み sandbox) -> sandbox 自動有効化
        const ctxSameOriginSrcdoc = SPRest.resolveSandboxContext({
            location: { href: "about:srcdoc", origin: "null", protocol: "about:", hostname: "", pathname: "srcdoc", search: "", hash: "" },
            windowOrigin: "https://nojimak.sharepoint.com",
            inIframe: true,
            parentAccessible: true,
            parentLocation: {
                href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/SiteAssets/crm_karte/index.html?datasource=sp",
                origin: "https://nojimak.sharepoint.com",
                hostname: "nojimak.sharepoint.com",
                pathname: "/sites/nojima-crm-sandbox/SiteAssets/crm_karte/index.html",
                protocol: "https:",
                search: "?datasource=sp",
                hash: ""
            }
        });
        assert.strictEqual(ctxSameOriginSrcdoc.isServedFromSandbox, true);
        assert.strictEqual(ctxSameOriginSrcdoc.isOpaquePreviewSandbox, false);
        assert.strictEqual(ctxSameOriginSrcdoc.isForbidden, false);
        assert.strictEqual(SPRest.isAllowedLocation(ctxSameOriginSrcdoc.effectiveLocation), true);

        // 3. SharePoint OneDrive/AllItems ビューア URL (?id=/sites/nojima-crm-sandbox/...) 経由の iframe
        const ctxViewerId = SPRest.resolveSandboxContext({
            location: { href: "blob:https://nojimak.sharepoint.com/11111111-2222-3333-4444-555555555555", origin: "https://nojimak.sharepoint.com", protocol: "blob:", hostname: "", pathname: "/11111111-2222-3333-4444-555555555555", search: "", hash: "" },
            windowOrigin: "https://nojimak.sharepoint.com",
            inIframe: true,
            parentAccessible: true,
            parentLocation: {
                href: "https://nojimak.sharepoint.com/_layouts/15/onedrive.aspx?id=%2Fsites%2Fnojima-crm-sandbox%2FSiteAssets%2Fcrm_karte%2Findex.html",
                origin: "https://nojimak.sharepoint.com",
                hostname: "nojimak.sharepoint.com",
                pathname: "/_layouts/15/onedrive.aspx",
                protocol: "https:",
                search: "?id=%2Fsites%2Fnojima-crm-sandbox%2FSiteAssets%2Fcrm_karte%2Findex.html",
                hash: ""
            }
        });
        assert.strictEqual(ctxViewerId.isServedFromSandbox, true);
        assert.strictEqual(SPRest.isAllowedLocation(ctxViewerId.effectiveLocation), true);

        // 4. 旧デモサイト (nojima-crm-mock) が parent/referrer に含まれる場合は即座に拒否
        const ctxForbiddenParent = SPRest.resolveSandboxContext({
            location: { href: "about:srcdoc", origin: "null", protocol: "about:", hostname: "", pathname: "srcdoc", search: "", hash: "" },
            windowOrigin: "https://nojimak.sharepoint.com",
            inIframe: true,
            parentAccessible: true,
            parentLocation: {
                href: "https://nojimak.sharepoint.com/sites/nojima-crm-mock/SiteAssets/index.html",
                origin: "https://nojimak.sharepoint.com",
                hostname: "nojimak.sharepoint.com",
                pathname: "/sites/nojima-crm-mock/SiteAssets/index.html",
                protocol: "https:",
                search: "",
                hash: ""
            }
        });
        assert.strictEqual(ctxForbiddenParent.isForbidden, true);
        assert.strictEqual(ctxForbiddenParent.isServedFromSandbox, false);

        // 5. prefix 衝突 (/sites/nojima-crm-sandbox-evil) を拒否
        assert.strictEqual(SPRest.isAllowedLocation({
            origin: "https://nojimak.sharepoint.com",
            pathname: "/sites/nojima-crm-sandbox-evil/SiteAssets/index.html",
            href: "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox-evil/SiteAssets/index.html"
        }), false);

        // 6. about:srcdoc 時の runSelfCheck が明確にサンドボックス不可 NG を返すこと
        let fetchCalled = false;
        const dsOpaque = new SPRest.SharePointRestDataSource({
            sandboxContext: ctxOpaque,
            fetch: async () => { fetchCalled = true; return { ok: true, json: async () => ({}) }; }
        });
        const scRes = await dsOpaque.runSelfCheck();
        assert.strictEqual(fetchCalled, false);
        assert.strictEqual(scRes[0].status, "NG");
        assert.match(scRes[0].message, /about:srcdoc \/ origin: null/);
        """
        self.run_node_script(script)


def _find_browser():
    if os.environ.get("CRM_SKIP_BROWSER_TESTS") == "1":
        return None
    env = os.environ.get("CRM_TEST_BROWSER")
    if env and Path(env).exists():
        return env
    cands = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    ]
    for c in cands:
        if Path(c).exists():
            return c
    for n in ("msedge", "google-chrome", "chromium", "chrome"):
        p = shutil.which(n)
        if p:
            return p
    return None


@unittest.skipUnless(_find_browser(), "SKIP: Edge/Chrome が見つからないため実ブラウザ iframe テストをスキップ")
class BrowserIframeSandboxTests(unittest.TestCase):
    """実ブラウザ (Edge/Chrome headless) で SharePoint HTMLプレビュー相当の srcdoc iframe 挙動を検証"""

    def test_opaque_srcdoc_iframe_blocks_silent_local_fallback(self):
        browser = _find_browser()
        html_src = INDEX_HTML.read_text(encoding="utf-8")
        # テスト用プローブ: iframe 内スクリプト実行後の状態を親へ postMessage で通知
        probe_script = (
            "<script>"
            "try {"
            "var b = document.getElementById('ds-badge');"
            "var ep = document.getElementById('sp-error-panel');"
            "var cl = document.getElementById('custlist');"
            "var btn = document.getElementById('btn-selfcheck');"
            "if (btn) btn.click();"
            "Promise.resolve().then(function(){"
            "var sc = document.getElementById('selfcheck-results');"
            "window.parent.postMessage({"
            "badge: b ? b.textContent : '',"
            "errorPanel: ep ? ep.textContent : '',"
            "custlist: cl ? cl.textContent : '',"
            "selfcheck: sc ? sc.textContent : ''"
            "}, '*');"
            "});"
            "} catch (e) {"
            "window.parent.postMessage({ err: String(e) }, '*');"
            "}"
            "</script></body>"
        )
        iframe_doc = html_src.replace("</body>", probe_script)
        # HTML属性エスケープして sandbox="allow-scripts" (allow-same-origin なし) で読み込む
        import html as html_mod
        host_html = (
            "<!doctype html><html><body>"
            "<pre id='probe-out'>PENDING</pre>"
            "<script>"
            "window.addEventListener('message', function(ev){"
            "document.getElementById('probe-out').textContent = JSON.stringify(ev.data);"
            "});"
            "</script>"
            f"<iframe sandbox='allow-scripts' srcdoc=\"{html_mod.escape(iframe_doc, quote=True)}\"></iframe>"
            "</body></html>"
        )

        prof = tempfile.mkdtemp(prefix="sp_rest_iframe_")
        try:
            host_path = Path(prof) / "host.html"
            host_path.write_text(host_html, encoding="utf-8")
            # 負荷の高いCI(Ubuntu)で postMessage が時間内に間に合わず PENDING のまま出力される
            # 間欠的失敗があるため、仮想時間バジェットを広げ、PENDING の場合のみ再試行する。
            m, dom, raw_payload = None, "", "PENDING"
            for attempt in range(3):
                cmd = [
                    browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                    "--user-data-dir=" + prof, "--virtual-time-budget=10000", "--dump-dom", host_path.as_uri()
                ]
                r = subprocess.run(cmd, capture_output=True, timeout=90)
                dom = r.stdout.decode("utf-8", "replace")
                m = re.search(r'<pre id="probe-out">(.*?)</pre>', dom, re.S)
                self.assertIsNotNone(m, f"probe-out missing in DOM: {dom[:400]}")
                raw_payload = html_mod.unescape(m.group(1))
                if raw_payload != "PENDING":
                    break
            self.assertNotEqual(raw_payload, "PENDING", f"iframe did not postMessage; dom={dom[:500]}")
            payload = json.loads(raw_payload)
            self.assertNotIn("err", payload)
            # 無言の LocalSynthetic (C001 / 青山 恒一) 表示が行われないこと
            self.assertNotIn("青山 恒一", payload["custlist"])
            self.assertNotIn("C001", payload["custlist"])
            self.assertIn("SharePoint REST (接続エラー)", payload["badge"])
            self.assertIn("about:srcdoc", payload["errorPanel"])
            self.assertIn("inIframe=true", payload["errorPanel"])
            self.assertIn("parentAccessible=false", payload["errorPanel"])
            # startupBlocked でも「自己診断を実行」ボタンが動作して NG 理由を出力すること
            self.assertIn("about:srcdoc / origin: null", payload["selfcheck"])
        finally:
            shutil.rmtree(prof, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
