/* ダッシュボード実データ連動プロトタイプ共通ロジック(vanilla JS・外部通信なし) */
var Live = (function () {
  var P95_WORK_FIELDS = ["OpportunityPhase", "ContractStatus", "AfterServiceStatus"];
  var COLORS = ["#2563eb", "#0d9488", "#d97706", "#7c3aed", "#db2777", "#65a30d", "#0891b2", "#64748b"];
  var ST_COLOR = { "OB": "#0d9488", "商談中": "#2563eb", "見込み": "#d97706", "小口のみ": "#64748b",
                   "図面確定": "#94a3b8", "建築確認申請許可済み": "#64748b", "デザイナー打合せ完了": "#7c3aed", "発注会完了": "#d97706",
                   "着工": "#2563eb", "上棟": "#0891b2", "大工完了": "#65a30d", "引き渡し": "#0d9488" };
  // WorkStatus(工事状況)8フェーズ。着工前=PRE_PHASES / 施工中=BUILD_PHASES / 完了=DONE_PHASE
  var PRE_PHASES = ["図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"];
  var BUILD_PHASES = ["着工", "上棟", "大工完了"];
  var DONE_PHASE = "引き渡し";
  var PHASE_ORDER = PRE_PHASES.concat(BUILD_PHASES, [DONE_PHASE]);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function normalize(d) {
    // Issue #95 の新列は #95 適用前なので値を持たない扱い(空欄)に正規化する
    d.work_history.forEach(function (w) { P95_WORK_FIELDS.forEach(function (k) { w[k] = ""; }); });
    return d;
  }

  function load() {
    return normalize(JSON.parse(document.getElementById("live-data").textContent));
  }

  function countBy(rows, key) {
    var m = {};
    rows.forEach(function (r) { var k = r[key] || "(未設定)"; m[k] = (m[k] || 0) + 1; });
    return Object.keys(m).map(function (k) { return [k, m[k]]; })
      .sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : 1); });
  }

  // 基準月: ?month=YYYY-MM 指定が無ければデータ内の最新 LastContactOn の月(決定的な表示のため)
  function baseMonth(customers, search) {
    var q = /[?&]month=(\d{4}-\d{2})/.exec(search || "");
    if (q) return q[1];
    return customers.map(function (c) { return c.LastContactOn || ""; }).sort().pop().slice(0, 7);
  }

  function kpis(d, month) {
    var w = d.work_history;
    return {
      month: month,
      customers: d.customers.length,
      // 「今月の新規顧客」は登録日列が JSON に無いため LastContactOn で代替(ダミー)
      newThisMonth: d.customers.filter(function (c) { return (c.LastContactOn || "").slice(0, 7) === month; }).length,
      inProgress: w.filter(function (x) { return BUILD_PHASES.indexOf(x.WorkStatus) >= 0; }).length,
      completed: w.filter(function (x) { return x.WorkStatus === DONE_PHASE; }).length,
      planned: w.filter(function (x) { return PRE_PHASES.indexOf(x.WorkStatus) >= 0; }).length,
      works: w.length,
      oppPhaseFilled: w.filter(function (x) { return x.OpportunityPhase; }).length
    };
  }

  // 工事に顧客の属性(地域/顧客名)を Lookup 解決で付与
  function worksWithCustomer(d) {
    var byId = {};
    d.customers.forEach(function (c) { byId[c.CustomerId] = c; });
    return d.work_history.map(function (w) {
      var c = byId[w.CustomerId] || {};
      return Object.assign({}, w, { Area: c.Area, CustomerTitle: c.Title });
    });
  }

  function kpiTile(label, value, sub) {
    return '<div class="kpi"><div class="kpi-l">' + esc(label) + '</div><div class="kpi-v">' + esc(value) +
      '</div>' + (sub ? '<div class="kpi-s">' + esc(sub) + '</div>' : '') + '</div>';
  }

  // 横棒グラフ(SVG)。pairs=[[label,count],...]
  function barChart(pairs, opts) {
    opts = opts || {};
    var rowH = 28, left = opts.left || 96, w = 400, right = 30, h = pairs.length * rowH + 8;
    var max = Math.max.apply(null, pairs.map(function (p) { return p[1]; }).concat([1]));
    var s = '<svg viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc(opts.label || "棒グラフ") + '">';
    pairs.forEach(function (p, i) {
      var y = i * rowH + 4, bw = Math.round((w - left - right) * p[1] / max);
      var col = ST_COLOR[p[0]] || COLORS[i % COLORS.length];
      s += '<text x="' + (left - 8) + '" y="' + (y + 15) + '" text-anchor="end" class="ax">' + esc(p[0]) + '</text>' +
        '<rect x="' + left + '" y="' + y + '" width="' + Math.max(bw, p[1] ? 2 : 0) + '" height="20" rx="3" fill="' + col + '"></rect>' +
        '<text x="' + (left + bw + 6) + '" y="' + (y + 15) + '" class="val">' + p[1] + '</text>';
    });
    return s + '</svg>';
  }

  // ドーナツ(SVG)。中央に合計
  function donut(pairs, opts) {
    opts = opts || {};
    var total = pairs.reduce(function (a, p) { return a + p[1]; }, 0), r = 62, cx = 80, cy = 80, circ = 2 * Math.PI * r, off = 0;
    var s = '<svg viewBox="0 0 330 160" role="img" aria-label="' + esc(opts.label || "ドーナツグラフ") + '">';
    pairs.forEach(function (p, i) {
      var len = circ * p[1] / total, col = ST_COLOR[p[0]] || COLORS[i % COLORS.length];
      s += '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="none" stroke="' + col + '" stroke-width="26" ' +
        'stroke-dasharray="' + len.toFixed(2) + ' ' + (circ - len).toFixed(2) + '" stroke-dashoffset="' + (-off).toFixed(2) +
        '" transform="rotate(-90 ' + cx + ' ' + cy + ')"></circle>';
      off += len;
      s += '<rect x="170" y="' + (14 + i * 24) + '" width="12" height="12" rx="2" fill="' + col + '"></rect>' +
        '<text x="190" y="' + (24 + i * 24) + '" class="ax">' + esc(p[0]) + ' ' + p[1] + '件</text>';
    });
    return s + '<text x="' + cx + '" y="' + (cy + 2) + '" text-anchor="middle" class="tot">' + total +
      '</text><text x="' + cx + '" y="' + (cy + 20) + '" text-anchor="middle" class="ax">合計</text></svg>';
  }

  function table(headers, rows) {
    return '<div class="tw"><table><thead><tr>' + headers.map(function (h) { return '<th>' + esc(h) + '</th>'; }).join("") +
      '</tr></thead><tbody>' + rows.map(function (r) {
        return '<tr>' + r.map(function (c) { return '<td>' + esc(c) + '</td>'; }).join("") + '</tr>';
      }).join("") + '</tbody></table></div>';
  }

  function card(title, body, note, wide) {
    return '<section class="card' + (wide ? ' wide' : '') + '"><h2>' + esc(title) + '</h2>' + body +
      (note ? '<p class="note">' + esc(note) + '</p>' : '') + '</section>';
  }

  var P95_NOTE = "#95適用後に反映(OpportunityPhase 等の新列は現状 0件/空欄)";

  function nav(active) {
    var items = [["dash_live_company.html", "会社全体"], ["dash_live_sales.html", "営業"], ["dash_live_work.html", "工事"]];
    return '<nav>' + items.map(function (i) {
      return '<a href="' + i[0] + '"' + (i[0] === active ? ' class="on"' : '') + '>' + i[1] + '</a>';
    }).join("") + '</nav>';
  }

  return { normalize: normalize, load: load, countBy: countBy, baseMonth: baseMonth, kpis: kpis, PRE_PHASES: PRE_PHASES, BUILD_PHASES: BUILD_PHASES, DONE_PHASE: DONE_PHASE, PHASE_ORDER: PHASE_ORDER,
           worksWithCustomer: worksWithCustomer, kpiTile: kpiTile, barChart: barChart, donut: donut,
           table: table, card: card, esc: esc, nav: nav, P95_NOTE: P95_NOTE };
})();
if (typeof module !== "undefined") { module.exports = Live; }
