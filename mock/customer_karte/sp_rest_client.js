/**
 * SharePoint REST API Client & DataSource for Customer Karte
 *
 * 設計仕様:
 * 1. 同一オリジン (credentials: "same-origin") の SharePoint REST API (/_api/web/lists/...) から
 *    READ-ONLY GET でデータを取得する。書込み処理（登録・更新・削除・マージ等）は一切含まない。
 * 2. ガード:
 *    - 承認済みサンドボックス (https://nojimak.sharepoint.com/sites/nojima-crm-sandbox) 以外へのアクセスを遮断。
 *    - 特に旧幹部デモサイト (nojima-crm-mock) や本番サイトへのアクセスは即座に拒否し、画面にも表示しない (fail-closed)。
 *    - エラー表示はURLや顧客データを含まない固定メッセージ。
 * 3. 5000件閾値対策:
 *    - フィルター ($filter) はスキーマ (provisioning/schema/lists.json) でインデックス設定された列のみを使用。
 *    - 内部名 (internalName) に厳密に準拠 (表示名に依存しない)。
 * 4. レスポンス形式:
 *    - odata=nometadata (data.value) と odata=verbose (data.d.results) の両方を自動判別してパース。
 * 5. 安全なページング:
 *    - nextLink (@odata.nextLink または __next) は同一オリジン・同一サイトパスのみ許可し、他オリジンは拒否。
 * 6. OData 文字列エスケープ:
 *    - 単一引用符の重複エスケープによるインジェクション防止。
 */
(function(root, factory) {
  if (typeof define === 'function' && define.amd) {
    define([], factory);
  } else if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.SPRest = factory();
  }
}(typeof self !== 'undefined' ? self : this, function() {
  'use strict';

  var ALLOWED_ORIGIN = "https://nojimak.sharepoint.com";
  var ALLOWED_SITE_PATH = "/sites/nojima-crm-sandbox";
  var FORBIDDEN_KEYWORD = "nojima-crm-mock";

  /**
   * 実行環境・ロケーションの安全性を検査するガード関数
   */
  function isAllowedLocation(loc) {
    if (!loc) return false;
    var href = String(loc.href || "").toLowerCase();
    var origin = String(loc.origin || "").toLowerCase();
    var pathname = String(loc.pathname || "").toLowerCase();
    var protocol = String(loc.protocol || "").toLowerCase();

    // ローカル開発・テスト環境 (file://, localhost, 127.0.0.1) の判定
    if (origin === "null" || protocol === "file:" || origin.indexOf("localhost") >= 0 || origin.indexOf("127.0.0.1") >= 0) {
      return true;
    }

    // 旧デモサイトまたは禁止キーワードが含まれている場合は即座に拒否
    if (href.indexOf(FORBIDDEN_KEYWORD) >= 0) {
      return false;
    }

    // クラウド環境では承認済みサンドボックスのオリジンおよびパスと完全一致すること (大文字小文字は区別しない)
    if (origin !== ALLOWED_ORIGIN.toLowerCase()) {
      return false;
    }
    if (pathname.indexOf(ALLOWED_SITE_PATH.toLowerCase()) !== 0) {
      return false;
    }

    return true;
  }

  /**
   * OData クエリ値のエスケープ (シングルクォートのエスケープ)
   */
  function escapeODataString(val) {
    if (val === null || val === undefined) return "''";
    var s = String(val).replace(/'/g, "''");
    return "'" + s + "'";
  }

  /**
   * ページング URL (nextLink) の同一オリジン・同一サイトパス検証
   */
  function isSafeNextLink(nextUrl, baseOrigin, baseSitePath) {
    if (!nextUrl || typeof nextUrl !== "string") return false;
    var normOrigin = String(baseOrigin || "").toLowerCase();
    var normSitePath = String(baseSitePath || "").toLowerCase();
    
    // 禁止キーワードの検査
    if (nextUrl.toLowerCase().indexOf(FORBIDDEN_KEYWORD) >= 0) return false;

    // 相対URLの場合
    if (nextUrl.indexOf("/") === 0) {
      return nextUrl.toLowerCase().indexOf(normSitePath) === 0;
    }

    // 絶対URLの場合
    try {
      // URL パース (ブラウザ/Node互換)
      var protocolIdx = nextUrl.indexOf("://");
      if (protocolIdx < 0) return false;
      var rest = nextUrl.substring(protocolIdx + 3);
      var slashIdx = rest.indexOf("/");
      if (slashIdx < 0) return false;
      var origin = nextUrl.substring(0, protocolIdx + 3 + slashIdx).toLowerCase();
      var pathname = rest.substring(slashIdx).toLowerCase();

      if (origin !== normOrigin) return false;
      if (pathname.indexOf(normSitePath) !== 0) return false;
      return true;
    } catch (e) {
      return false;
    }
  }

  /**
   * REST API レスポンスからアイテム配列を抽出する
   */
  function parseRestItems(data) {
    if (!data) return [];
    // odata=nometadata 形式
    if (Array.isArray(data.value)) {
      return data.value;
    }
    // odata=verbose 形式
    if (data.d) {
      if (Array.isArray(data.d.results)) {
        return data.d.results;
      }
      if (Array.isArray(data.d)) {
        return data.d;
      }
    }
    return [];
  }

  /**
   * レスポンスから次ページリンクを抽出する
   */
  function parseNextLink(data) {
    if (!data) return null;
    if (data["@odata.nextLink"]) return data["@odata.nextLink"];
    if (data.d && data.d.__next) return data.d.__next;
    return null;
  }

  /**
   * SharePoint REST データソース
   */
  function SharePointRestDataSource(options) {
    options = options || {};
    this.loc = options.location || (typeof window !== 'undefined' ? window.location : null);
    this.fetchFn = options.fetch || (typeof window !== 'undefined' ? window.fetch.bind(window) : null);
    this.siteUrl = options.siteUrl || (this.loc ? (this.loc.origin + ALLOWED_SITE_PATH) : (ALLOWED_ORIGIN + ALLOWED_SITE_PATH));
    this.baseOrigin = options.baseOrigin || (this.loc ? this.loc.origin : ALLOWED_ORIGIN);
    this.baseSitePath = options.baseSitePath || ALLOWED_SITE_PATH;

    // ガードチェック
    if (!isAllowedLocation(this.loc)) {
      this.isBlocked = true;
      this.blockReason = "ACCESS_DENIED_UNAUTHORIZED_ENVIRONMENT";
    } else {
      this.isBlocked = false;
      this.blockReason = null;
    }
  }

  /**
   * 安全な READ-ONLY GET リクエストを実行する内部メソッド
   */
  SharePointRestDataSource.prototype._get = function(endpointUrl) {
    if (this.isBlocked) {
      return Promise.reject(new Error("アクセスが拒否されました。承認されたサンドボックス環境ではありません。"));
    }
    if (!this.fetchFn) {
      return Promise.reject(new Error("HTTPクライアントが利用できません。"));
    }

    var self = this;
    var headers = {
      "Accept": "application/json;odata=nometadata",
      "Cache-Control": "no-cache"
    };

    // 同一オリジン認証情報 (Cookie) のみを送信
    return this.fetchFn(endpointUrl, {
      method: "GET",
      headers: headers,
      credentials: "same-origin"
    }).then(function(res) {
      if (!res.ok) {
        throw new Error("データ取得に失敗しました (ステータス: " + res.status + ")");
      }
      return res.json();
    });
  };

  /**
   * 顧客一覧の取得 (CustomersV1)
   * 5000件閾値対策: インデックス列 DedupState eq '通常' でフィルタし NameNormalized 昇順でソート
   */
  SharePointRestDataSource.prototype.getCustomers = function() {
    var endpoint = this.siteUrl + "/_api/web/lists/getByTitle('CustomersV1')/items" +
      "?$select=Id,CustomerId,Title,CustomerType,CustomerStatus,SalesRep,Area,RegisteredOn,LastContactOn,NameNormalized,DedupState" +
      "&$filter=DedupState eq '通常'" +
      "&$top=100" +
      "&$orderby=NameNormalized asc";

    return this._get(endpoint).then(function(data) {
      var items = parseRestItems(data);
      return items.map(function(item) {
        return {
          id: item.CustomerId || ("C" + item.Id),
          name: item.Title || "—",
          kubun: item.CustomerType || "—",
          status: item.CustomerStatus || "—",
          sales: item.SalesRep || "—",
          addr: item.Area || "—",
          reg: item.RegisteredOn ? item.RegisteredOn.substring(0, 10) : "",
          last: item.LastContactOn ? item.LastContactOn.substring(0, 10) : "",
          rawId: item.Id
        };
      });
    });
  };

  /**
   * 特定顧客の関連データ取得 (Properties および WorkHistory)
   * 5000件閾値対策: インデックス列 CustomerCode で完全一致検索
   */
  SharePointRestDataSource.prototype.getCustomerDetails = function(customerId) {
    if (!customerId) {
      return Promise.resolve({ properties: [], projects: [] });
    }

    var escapedCid = escapeODataString(customerId);

    // 物件取得
    var propEndpoint = this.siteUrl + "/_api/web/lists/getByTitle('Properties')/items" +
      "?$select=Id,PropertyId,Title,CustomerCode,City,BuildingType,BuiltYear" +
      "&$filter=CustomerCode eq " + escapedCid +
      "&$top=100" +
      "&$orderby=PropertyId asc";

    // 工事履歴取得 (日付降順ソート)
    var workEndpoint = this.siteUrl + "/_api/web/lists/getByTitle('WorkHistory')/items" +
      "?$select=Id,WorkId,Title,CustomerCode,PropertyCode,WorkClass,WorkType,StartDate,CompletedOn,WorkStatus,Amount,AssignedTo" +
      "&$filter=CustomerCode eq " + escapedCid +
      "&$top=100" +
      "&$orderby=CompletedOn desc";

    var pProp = this._get(propEndpoint).then(function(data) {
      var items = parseRestItems(data);
      return items.map(function(item) {
        return {
          id: item.PropertyId || ("B" + item.Id),
          cid: item.CustomerCode || customerId,
          name: item.Title || "—",
          addr: item.City || "—",
          type: item.BuildingType || "—",
          year: item.BuiltYear || null
        };
      });
    }).catch(function() {
      // 物件リストが未作成またはエラー時の安全なフォールバック
      return [];
    });

    var pWork = this._get(workEndpoint).then(function(data) {
      var items = parseRestItems(data);
      return items.map(function(item) {
        return {
          id: item.WorkId || ("W" + item.Id),
          name: item.Title || "—",
          bid: item.PropertyCode || "—",
          start: item.StartDate ? item.StartDate.substring(0, 10) : "",
          end: item.CompletedOn ? item.CompletedOn.substring(0, 10) : "",
          state: item.WorkStatus || "—",
          rev: Number(item.Amount) || 0,
          workClass: item.WorkClass || "通常",
          workType: item.WorkType || "—",
          assignedTo: item.AssignedTo || "—"
        };
      });
    }).catch(function() {
      // 工事履歴リストが未作成またはエラー時の安全なフォールバック
      return [];
    });

    return Promise.all([pProp, pWork]).then(function(results) {
      return {
        properties: results[0],
        projects: results[1]
      };
    });
  };

  var REQUIRED_SCHEMA_FIELDS = {
    "CustomersV1": ["CustomerId", "Title", "CustomerType", "CustomerStatus", "SalesRep", "Area", "RegisteredOn", "LastContactOn", "NameNormalized", "DedupState"],
    "Properties": ["PropertyId", "Title", "CustomerCode", "City", "BuildingType", "BuiltYear"],
    "WorkHistory": ["WorkId", "Title", "CustomerCode", "PropertyCode", "WorkClass", "WorkType", "StartDate", "CompletedOn", "WorkStatus", "Amount", "AssignedTo"]
  };

  /**
   * 1クリック実機疎通セルフチェック (E2E Smoke)
   * サイト接続、3 Lists の疎通、必須内部名の存在を固定メッセージ (OK/NG) で判定。
   * 個人情報や顧客データ等のデータ値は一切出力・返却しない。
   */
  SharePointRestDataSource.prototype.runSelfCheck = function() {
    var self = this;
    var results = [];

    // 1. Site Environment Check
    var siteOk = false;
    if (this.loc) {
      var origin = String(this.loc.origin || "").toLowerCase();
      var pathname = String(this.loc.pathname || "").toLowerCase();
      var href = String(this.loc.href || "").toLowerCase();
      if (href.indexOf(FORBIDDEN_KEYWORD) < 0 && origin === ALLOWED_ORIGIN.toLowerCase() && pathname.indexOf(ALLOWED_SITE_PATH.toLowerCase()) === 0) {
        siteOk = true;
      }
    }
    results.push({
      id: "site",
      target: "Site Environment",
      status: siteOk ? "OK" : "NG",
      message: siteOk ? "サイト接続: 承認済みサンドボックス環境を確認 (OK)" : "サイト接続: 未承認のサイトまたはローカル環境です (NG)"
    });

    if (!siteOk) {
      // サイト未承認時はフェイルセーフで以降のチェックを中止
      results.push({
        id: "reachability",
        target: "Lists Reachability",
        status: "NG",
        message: "リスト疎通: サイト未承認のためチェックを中止しました (NG)"
      });
      results.push({
        id: "fields",
        target: "Field Internal Names",
        status: "NG",
        message: "フィールド定義: サイト未承認のためチェックを中止しました (NG)"
      });
      return Promise.resolve(results);
    }

    // 2. Lists Reachability & 3. Field Internal Names
    var listNames = ["CustomersV1", "Properties", "WorkHistory"];
    var checks = listNames.map(function(listName) {
      var endpoint = self.siteUrl + "/_api/web/lists/getByTitle('" + listName + "')/fields?$select=InternalName";
      return self._get(endpoint).then(function(data) {
        var items = parseRestItems(data);
        var existingFields = {};
        items.forEach(function(f) {
          if (f.InternalName) existingFields[f.InternalName] = true;
        });

        results.push({
          id: "list_" + listName,
          target: listName,
          status: "OK",
          message: "リスト疎通 [" + listName + "]: 正常 (OK)"
        });

        var required = REQUIRED_SCHEMA_FIELDS[listName] || [];
        var missing = required.filter(function(fn) { return !existingFields[fn]; });
        if (missing.length === 0) {
          results.push({
            id: "fields_" + listName,
            target: listName + " Fields",
            status: "OK",
            message: "フィールド定義 [" + listName + "]: 必須内部名を確認 (OK)"
          });
        } else {
          results.push({
            id: "fields_" + listName,
            target: listName + " Fields",
            status: "NG",
            message: "フィールド定義 [" + listName + "]: 必要な内部名が見つかりません (NG)"
          });
        }
      }).catch(function() {
        results.push({
          id: "list_" + listName,
          target: listName,
          status: "NG",
          message: "リスト疎通 [" + listName + "]: 接続失敗またはアクセス権限がありません (NG)"
        });
        results.push({
          id: "fields_" + listName,
          target: listName + " Fields",
          status: "NG",
          message: "フィールド定義 [" + listName + "]: リストに到達できないため確認できません (NG)"
        });
      });
    });

    return Promise.all(checks).then(function() {
      return results;
    });
  };

  return {
    isAllowedLocation: isAllowedLocation,
    escapeODataString: escapeODataString,
    isSafeNextLink: isSafeNextLink,
    parseRestItems: parseRestItems,
    parseNextLink: parseNextLink,
    SharePointRestDataSource: SharePointRestDataSource,
    REQUIRED_SCHEMA_FIELDS: REQUIRED_SCHEMA_FIELDS,
    ALLOWED_ORIGIN: ALLOWED_ORIGIN,
    ALLOWED_SITE_PATH: ALLOWED_SITE_PATH,
    FORBIDDEN_KEYWORD: FORBIDDEN_KEYWORD
  };
}));
