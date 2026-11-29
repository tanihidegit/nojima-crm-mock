/* ダッシュボード v2 共通ロジック(vanilla JS・外部通信なし)。
   集計と描画は DOM 非依存の純関数(HTML 文字列を返す)。node からも検証できる。 */
var V2 = (function () {
  var SERIES = ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"];
  // 意味を持つ区分は固定色(色だけに頼らずラベルも併記する)
  var TONE = { "OB": "s2", "商談中": "s1", "見込み": "s3", "小口のみ": "s8", "図面確定": "s8", "建築確認申請許可済み": "s8", "デザイナー打合せ完了": "s3", "発注会完了": "s3",
               "着工": "s1", "上棟": "s1", "大工完了": "s4", "引き渡し": "s2",
               "失注": "s5", "成約": "s2", "解約": "s5", "1.資料請求/問い合わせ": "s3", "2.初回接客": "s3", "3.資金計画": "s3", "4.土地提案/決定": "s1", "5.プラン申込/概算見積り": "s1", "6.プラン修正/本見積り": "s1", "7.契約": "s2", "完了": "s2", "対応中": "s1", "再訪予定": "s3", "対応不要": "s8" };
  // WorkStatus(工事状況)8フェーズ。着工前=PRE_PHASES / 施工中=BUILD_PHASES / 完了=DONE_PHASE
  var PRE_PHASES = ["図面確定", "建築確認申請許可済み", "デザイナー打合せ完了", "発注会完了"];
  var BUILD_PHASES = ["着工", "上棟", "大工完了"];
  var DONE_PHASE = "引き渡し";
  var WORK_STATUSES = PRE_PHASES.concat(BUILD_PHASES, [DONE_PHASE]);
  var PHASES = ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"];
  var FUNNEL = ["1.資料請求/問い合わせ", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]; // ダミー4段階(SF 7段階のうち代表)
  var CONTRACTS = ["未契約", "仮契約", "本契約", "完了", "解約"];
  var AFTERS = ["対応不要", "対応中", "完了", "再訪予定"];
  var COUNTED = { "本契約": 1, "完了": 1 }; // 成約金額に含める契約状況(仮契約・解約は除く)
  var TYPES = ["訪問", "電話", "メール", "商談", "契約"];
  var DAY = 86400000;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function icon(name, cls) {
    return '<svg class="ic' + (cls ? " " + cls : "") + '" aria-hidden="true" focusable="false"><use href="#i-' + name + '"></use></svg>';
  }
  function color(label, i) {
    return "var(--" + (TONE[label] || (/^その他/.test(label) ? "s7" : SERIES[i % SERIES.length])) + ")";
  }

  /* ---------- 集計(DOM 非依存) ---------- */
  function countBy(rows, key) {
    var m = {};
    rows.forEach(function (r) { var k = r[key] || "(未設定)"; m[k] = (m[k] || 0) + 1; });
    return Object.keys(m).map(function (k) { return [k, m[k]]; })
      .sort(function (a, b) { return b[1] - a[1] || (a[0] < b[0] ? -1 : 1); });
  }
  function fixed(rows, key, order) {
    return order.map(function (k) { return [k, rows.filter(function (r) { return r[key] === k; }).length]; });
  }
  function sum(xs) { return xs.reduce(function (a, b) { return a + b; }, 0); }
  function ym(s) { return (s || "").slice(0, 7); }
  function days(a, b) { return Math.round((Date.parse(b) - Date.parse(a)) / DAY); }
  function addDays(s, n) { return new Date(Date.parse(s) + n * DAY).toISOString().slice(0, 10); }

  // 基準月: ?month=YYYY-MM 指定が無ければデータ内の最新 LastContactOn の月(決定的な表示のため)
  function baseMonth(customers, search) {
    var q = /[?&]month=(\d{4}-\d{2})/.exec(search || "");
    if (q) return q[1];
    return customers.map(function (c) { return c.LastContactOn || ""; }).sort().pop().slice(0, 7);
  }
  // 終端月までの直近 n か月(古い順)
  function monthList(endMonth, n) {
    var out = [], y = Number(endMonth.slice(0, 4)), mo = Number(endMonth.slice(5, 7));
    for (var i = n - 1; i >= 0; i--) {
      var t = y * 12 + (mo - 1) - i;
      out.push(Math.floor(t / 12) + "-" + ("0" + (t % 12 + 1)).slice(-2));
    }
    return out;
  }
  function monthSeries(rows, field, months, weight) {
    var m = {};
    rows.forEach(function (r) { var k = ym(r[field]); if (k) m[k] = (m[k] || 0) + (weight ? weight(r) : 1); });
    return months.map(function (k) { return [k, m[k] || 0]; });
  }
  function worksWithCustomer(d) {
    var byId = {};
    d.customers.forEach(function (c) { byId[c.CustomerId] = c; });
    return d.work_history.map(function (w) {
      var c = byId[w.CustomerId] || {};
      return Object.assign({}, w, { Area: c.Area, CustomerTitle: c.Title, CustomerStatus: c.CustomerStatus });
    });
  }
  function kpis(d, month) {
    var w = d.work_history, st = function (g) { return w.filter(function (x) { return g.indexOf(x.WorkStatus) >= 0; }).length; };
    return {
      month: month, customers: d.customers.length, works: w.length, properties: d.properties.length,
      touchedThisMonth: d.customers.filter(function (c) { return ym(c.LastContactOn) === month; }).length,
      inProgress: st(BUILD_PHASES), completed: st([DONE_PHASE]), planned: st(PRE_PHASES)
    };
  }
  // 失注は「提案中」まで到達した扱い(ダミー定義)
  function funnel(rows) {
    return FUNNEL.map(function (s, i) {
      return [s, rows.filter(function (r) {
        var p = r.ContractStatus === "解約" ? 1 : FUNNEL.indexOf(r.OpportunityPhase);
        return p >= i;
      }).length];
    });
  }
  // 成約率 = 成約 /(成約+失注)。分母0は null
  function winRate(rows) {
    var w = rows.filter(function (r) { return r.OpportunityPhase === "7.契約" && r.ContractStatus !== "解約"; }).length;
    var l = rows.filter(function (r) { return r.ContractStatus === "解約"; }).length;
    return w + l ? w / (w + l) : null;
  }
  function counted(rows) {
    return rows.filter(function (r) { return COUNTED[r.ContractStatus] && r.ContractSignedOn && r.Amount !== ""; });
  }
  function openElapsed(rows, ref) {
    return rows.filter(function (r) { return r.AfterServiceStatus === "対応中" || r.AfterServiceStatus === "再訪予定"; })
      .map(function (r) { return { WorkId: r.WorkId, Title: r.Title, status: r.AfterServiceStatus, days: days(r.CompletedOn, ref) }; })
      .sort(function (a, b) { return b.days - a.days || (a.WorkId < b.WorkId ? -1 : 1); });
  }
  // 平均対応日数 = アフター完了日 − 完成日 の平均。完了0件は null
  function avgResponse(rows) {
    var xs = rows.filter(function (r) { return r.AfterServiceStatus === "完了" && r.AfterCompletedOn && r.CompletedOn; })
      .map(function (r) { return days(r.CompletedOn, r.AfterCompletedOn); });
    return xs.length ? sum(xs) / xs.length : null;
  }
  function ageBucket(builtYear, refYear) {
    var a = refYear - Number(builtYear);
    return a < 20 ? "築20年未満" : a < 40 ? "築20〜39年" : a < 60 ? "築40〜59年" : "築60年以上";
  }
  var AGE_ORDER = ["築20年未満", "築20〜39年", "築40〜59年", "築60年以上"];

  // 上位 n 件 + 残りを「その他(k)」にまとめる(縦に長くなりすぎないように)
  function topN(pairs, n, unit) {
    if (pairs.length <= n + 1) return pairs;
    var rest = pairs.slice(n);
    return pairs.slice(0, n).concat([["その他(" + rest.length + (unit || "") + ")", sum(rest.map(function (p) { return p[1]; }))]]);
  }
  function yen(n) { return "¥" + Number(n).toLocaleString("ja-JP"); }
  function man(n) { return Math.round(n / 10000).toLocaleString("ja-JP") + "万円"; }
  function pct(x) { return x == null ? "—" : Math.round(x * 1000) / 10 + "%"; }
  function oku(n) { return (n / 100000000).toFixed(2) + "億円"; }

  /* ---------- 描画部品(HTML/SVG 文字列) ---------- */
  function emptyState(msg) {
    return '<div class="empty">' + icon("search") + '<span>' + esc(msg || "該当するデータがありません") + '</span></div>';
  }
  function kpiTile(o) {
    var s = "";
    if (o.spark && o.spark.length > 1) {
      var max = Math.max.apply(null, o.spark.concat([1])), n = o.spark.length;
      var pts = o.spark.map(function (v, i) { return (i * 80 / (n - 1)).toFixed(1) + "," + (26 - 24 * v / max).toFixed(1); }).join(" ");
      s = '<svg class="spark" viewBox="0 0 80 28" aria-hidden="true"><polyline points="' + pts + '" fill="none" stroke="var(--s1)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></polyline></svg>';
    }
    return '<div class="kpi' + (o.tone ? " t-" + o.tone : "") + '"><div class="l">' + icon(o.icon || "chart") + '<span>' + esc(o.label) + '</span></div>' +
      '<div class="v">' + esc(o.value) + (o.unit ? '<small>' + esc(o.unit) + '</small>' : "") + '</div>' +
      (o.sub ? '<div class="s">' + esc(o.sub) + '</div>' : "") + s + '</div>';
  }
  function kpiRow(tiles) { return '<div class="kpis">' + tiles.map(kpiTile).join("") + '</div>'; }
  function card(title, body, o) {
    o = o || {};
    return '<section class="card' + (o.wide ? " wide" : "") + '"><h2>' + (o.icon ? icon(o.icon) : "") + esc(title) + '</h2>' + body +
      (o.note ? '<p class="note">' + esc(o.note) + '</p>' : "") + '</section>';
  }
  function dummyWarn() {
    return '<p class="warn">' + icon("warning") + '<span>#95列(商談・契約・アフター)はダミー値です。実データは Issue #11 承認後に実機から流れます。</span></p>';
  }
  function table(headers, rows, numCols) {
    numCols = numCols || [];
    if (!rows.length) return emptyState();
    return '<div class="tw"><table><thead><tr>' + headers.map(function (h, i) {
      return '<th' + (numCols.indexOf(i) >= 0 ? ' class="n"' : "") + '>' + esc(h) + '</th>';
    }).join("") + '</tr></thead><tbody>' + rows.map(function (r) {
      return '<tr>' + r.map(function (c, i) { return '<td' + (numCols.indexOf(i) >= 0 ? ' class="n"' : "") + '>' + esc(c) + '</td>'; }).join("") + '</tr>';
    }).join("") + '</tbody></table></div>';
  }
  function select(id, label, options, value) {
    return '<label>' + esc(label) + '<select data-f="' + id + '">' + options.map(function (o) {
      return '<option value="' + esc(o) + '"' + (o === value ? " selected" : "") + '>' + esc(o) + '</option>';
    }).join("") + '</select></label>';
  }

  // 横棒。pairs=[[label,count],...]。ゼロ件の区分も表示する
  function bars(pairs, o) {
    o = o || {};
    if (!pairs.length) return emptyState();
    var rowH = 28, left = o.left || 96, w = 400, right = 56, h = pairs.length * rowH + 8, fmt = o.fmt || String;
    var max = Math.max.apply(null, pairs.map(function (p) { return p[1]; }).concat([1]));
    var s = '<svg class="chart" viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc(o.label || "棒グラフ") + '">';
    var maxCh = Math.floor((left - 8) / 12.5); // ラベルが左に切れないよう長い名前は省略(全文は title)
    pairs.forEach(function (p, i) {
      var y = i * rowH + 4, bw = Math.round((w - left - right) * p[1] / max), lb = p[0].length > maxCh ? p[0].slice(0, maxCh - 1) + "…" : p[0];
      s += '<text x="' + (left - 8) + '" y="' + (y + 15) + '" text-anchor="end" class="ax"><title>' + esc(p[0]) + '</title>' + esc(lb) + '</text>' +
        '<rect x="' + left + '" y="' + y + '" width="' + Math.max(bw, p[1] ? 2 : 0) + '" height="20" rx="4" fill="' + color(p[0], i) + '"><title>' + esc(p[0]) + ': ' + esc(fmt(p[1])) + '</title></rect>' +
        '<text x="' + (left + bw + 6) + '" y="' + (y + 15) + '" class="val">' + esc(fmt(p[1])) + '</text>';
    });
    return s + '</svg>';
  }
  // ドーナツ。中央に合計。合計0でも空の輪を描く
  function donut(pairs, o) {
    o = o || {};
    var total = sum(pairs.map(function (p) { return p[1]; })), r = 62, cx = 80, cy = 80, circ = 2 * Math.PI * r, off = 0;
    var s = '<svg class="chart" viewBox="0 0 330 160" role="img" aria-label="' + esc(o.label || "ドーナツグラフ") + '">' +
      '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="none" stroke="var(--crm-muted)" stroke-width="26"></circle>';
    pairs.forEach(function (p, i) {
      var len = total ? circ * p[1] / total : 0;
      if (len > 0) {
        s += '<circle cx="' + cx + '" cy="' + cy + '" r="' + r + '" fill="none" stroke="' + color(p[0], i) + '" stroke-width="26" ' +
          'stroke-dasharray="' + len.toFixed(2) + ' ' + (circ - len).toFixed(2) + '" stroke-dashoffset="' + (-off).toFixed(2) +
          '" transform="rotate(-90 ' + cx + ' ' + cy + ')"><title>' + esc(p[0]) + ': ' + p[1] + '件</title></circle>';
        off += len;
      }
      s += '<rect x="170" y="' + (14 + i * 24) + '" width="12" height="12" rx="3" fill="' + color(p[0], i) + '"></rect>' +
        '<text x="190" y="' + (24 + i * 24) + '" class="ax">' + esc(p[0]) + ' ' + p[1] + '件</text>';
    });
    return s + '<text x="' + cx + '" y="' + (cy + 4) + '" text-anchor="middle" class="tot">' + total +
      '</text><text x="' + cx + '" y="' + (cy + 24) + '" text-anchor="middle" class="val">合計</text></svg>';
  }
  // 縦棒(月次・日次)。labelOf で軸ラベル、every で間引き
  function columns(pairs, o) {
    o = o || {};
    if (!pairs.length) return emptyState();
    var w = o.w || 480, h = 190, base = 150, n = pairs.length, slot = (w - 20) / n, bw = Math.min(26, slot * 0.7), fmt = o.fmt || String;
    var max = Math.max.apply(null, pairs.map(function (p) { return p[1]; }).concat([1]));
    var s = '<svg class="chart" viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc(o.label || "縦棒グラフ") + '">' +
      '<line class="grid-l" x1="10" y1="' + base + '" x2="' + (w - 10) + '" y2="' + base + '"></line>';
    pairs.forEach(function (p, i) {
      var bh = Math.round(112 * p[1] / max), x = 10 + i * slot + (slot - bw) / 2, cx = (x + bw / 2).toFixed(1);
      s += '<rect x="' + x.toFixed(1) + '" y="' + (base - bh) + '" width="' + bw.toFixed(1) + '" height="' + bh + '" rx="3" fill="var(--' + (o.tone || "s1") + ')"><title>' + esc(p[0]) + ': ' + esc(fmt(p[1])) + '</title></rect>';
      if (p[1] && (o.values !== false)) s += '<text x="' + cx + '" y="' + (base - bh - 5) + '" text-anchor="middle" class="mut">' + esc(fmt(p[1])) + '</text>';
      if (i % (o.every || 1) === 0 || i === n - 1) s += '<text x="' + cx + '" y="' + (base + 16) + '" text-anchor="middle" class="mut">' + esc(o.labelOf ? o.labelOf(p[0]) : p[0]) + '</text>';
    });
    return s + '</svg>';
  }
  // 折れ線(2本まで)。series=[{name,tone,pairs}]。軸ラベルは先頭系列から
  function lines(series, o) {
    o = o || {};
    var w = o.w || 480, h = 190, base = 150, left = 24, n = series[0].pairs.length, step = n > 1 ? (w - left - 16) / (n - 1) : 0;
    var max = Math.max.apply(null, [1].concat([].concat.apply([], series.map(function (s) { return s.pairs.map(function (p) { return p[1]; }); }))));
    var s = '<svg class="chart" viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + esc(o.label || "折れ線グラフ") + '">' +
      '<line class="grid-l" x1="' + left + '" y1="' + base + '" x2="' + (w - 8) + '" y2="' + base + '"></line>' +
      '<line class="grid-l" x1="' + left + '" y1="' + (base - 112) + '" x2="' + (w - 8) + '" y2="' + (base - 112) + '" stroke-dasharray="3 4"></line>' +
      '<text x="2" y="' + (base - 108) + '" class="mut">' + max + '</text>';
    series.forEach(function (se, k) {
      var pts = se.pairs.map(function (p, i) { return (left + i * step).toFixed(1) + "," + (base - 112 * p[1] / max).toFixed(1); });
      s += '<polyline points="' + pts.join(" ") + '" fill="none" stroke="var(--' + se.tone + ')" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"' + (k ? ' stroke-dasharray="6 4"' : "") + '></polyline>';
      se.pairs.forEach(function (p, i) {
        s += '<circle cx="' + (left + i * step).toFixed(1) + '" cy="' + (base - 112 * p[1] / max).toFixed(1) + '" r="3.5" fill="var(--' + se.tone + ')"><title>' + esc(se.name) + ' ' + esc(p[0]) + ': ' + p[1] + '</title></circle>';
      });
    });
    series[0].pairs.forEach(function (p, i) {
      s += '<text x="' + (left + i * step).toFixed(1) + '" y="' + (base + 16) + '" text-anchor="middle" class="mut">' + p[0].slice(5) + '月</text>';
    });
    series.forEach(function (se, k) {
      s += '<line x1="' + (w / 2 - 110 + k * 120) + '" y1="182" x2="' + (w / 2 - 88 + k * 120) + '" y2="182" stroke="var(--' + se.tone + ')" stroke-width="2.5"' + (k ? ' stroke-dasharray="6 4"' : "") + '></line>' +
        '<text x="' + (w / 2 - 82 + k * 120) + '" y="186" class="mut">' + esc(se.name) + '</text>';
    });
    return s + '</svg>';
  }

  /* ---------- 画面定義 ---------- */
  // 各関数は {title, lead, chips, body} を返す。c = {month, ref, f(フィルタ値)}
  var pages = {};

  pages.company = function (d, c) {
    var k = kpis(d, c.month), w = worksWithCustomer(d), months = monthList(c.month, 6);
    var spark = monthSeries(d.work_history, "CompletedOn", months).map(function (p) { return p[1]; });
    var prog = w.filter(function (x) { return BUILD_PHASES.indexOf(x.WorkStatus) >= 0; });
    return {
      title: "会社全体", lead: "顧客と工事の現在地を、ひと目で。基準月 " + k.month + "(?month=YYYY-MM で変更可)",
      chips: [{ icon: "customer", label: "顧客", value: k.customers }, { icon: "construction", label: "工事", value: k.works }, { icon: "property", label: "物件", value: k.properties }],
      body: kpiRow([
        { icon: "customer", label: "顧客数", value: k.customers, sub: "customers" },
        { icon: "phone", label: "今月の接触顧客", value: k.touchedThisMonth, sub: "LastContactOn が基準月" },
        { icon: "construction", label: "進行中工事", value: k.inProgress, sub: "着工〜大工完了", tone: "warn" },
        { icon: "check", label: "完成工事", value: k.completed, sub: "引き渡し", tone: "ok", spark: spark },
        { icon: "calendar", label: "着工前工事", value: k.planned, sub: "図面確定〜発注会完了" }]) +
        '<div class="grid">' +
        card("顧客ステータス別", donut(countBy(d.customers, "CustomerStatus"), { label: "顧客ステータス別" }), { icon: "customer" }) +
        card("工事ステータス別", donut(countBy(d.work_history, "WorkStatus"), { label: "工事ステータス別" }), { icon: "construction" }) +
        card("工種別(件数)", bars(countBy(d.work_history, "WorkType"), { label: "工種別" }), { icon: "tool" }) +
        card("地域別 顧客数", bars(topN(countBy(d.customers, "Area"), 8, "地域"), { label: "地域別", left: 100 }), { icon: "map-pin" }) +
        card("進行中工事一覧", table(["WorkId", "工事名", "顧客", "地域", "工種"],
          prog.map(function (x) { return [x.WorkId, x.Title, x.CustomerTitle, x.Area, x.WorkType]; })), { icon: "construction", wide: true }) + '</div>'
    };
  };

  pages.sales = function (d, c) {
    var reps = ["すべて"].concat(countBy(d.customers, "SalesRep").map(function (p) { return p[0]; }).sort());
    var sts = ["すべて"].concat(countBy(d.customers, "CustomerStatus").map(function (p) { return p[0]; }).sort());
    var f = c.f || {}, rep = f.rep || "すべて", st = f.status || "すべて";
    var rows = d.customers.filter(function (x) { return (rep === "すべて" || x.SalesRep === rep) && (st === "すべて" || x.CustomerStatus === st); });
    return {
      title: "営業", lead: "担当者ごとの顧客数とステータスの内訳。",
      chips: [{ icon: "role", label: "担当者", value: reps.length - 1 }, { icon: "customer", label: "顧客", value: d.customers.length }],
      body: kpiRow([
        { icon: "role", label: "担当者数", value: reps.length - 1 }, { icon: "customer", label: "顧客数", value: d.customers.length },
        { icon: "deal", label: "商談中", value: d.customers.filter(function (x) { return x.CustomerStatus === "商談中"; }).length, tone: "warn" },
        { icon: "check", label: "OB顧客", value: d.customers.filter(function (x) { return x.CustomerStatus === "OB"; }).length, tone: "ok" }]) +
        '<div class="grid">' +
        card("担当者別 顧客数", bars(countBy(d.customers, "SalesRep"), { label: "担当者別", left: 80 }), { icon: "role" }) +
        card("顧客ステータス別", donut(countBy(d.customers, "CustomerStatus"), { label: "顧客ステータス別" }), { icon: "customer" }) +
        card("顧客リスト(" + rows.length + "件)",
          '<div class="tools">' + icon("filter") + select("rep", "担当", reps, rep) + select("status", "ステータス", sts, st) + '</div>' +
          table(["ID", "顧客名", "種別", "ステータス", "担当", "地域", "最終接触"],
            rows.map(function (x) { return [x.CustomerId, x.Title, x.CustomerType, x.CustomerStatus, x.SalesRep, x.Area, x.LastContactOn]; })), { icon: "customer", wide: true }) + '</div>'
    };
  };

  pages.work = function (d, c) {
    var w = worksWithCustomer(d), k = kpis(d, c.month);
    var sts = ["すべて"].concat(WORK_STATUSES), st = (c.f || {}).status || "すべて";
    var rows = w.filter(function (x) { return st === "すべて" || x.WorkStatus === st; });
    return {
      title: "工事", lead: "工事の進み具合を状況・工種・担当で見る。",
      chips: [{ icon: "construction", label: "工事", value: k.works }, { icon: "tool", label: "施工中", value: k.inProgress }],
      body: kpiRow([
        { icon: "construction", label: "工事数", value: k.works }, { icon: "tool", label: "施工中", value: k.inProgress, tone: "warn" },
        { icon: "check", label: "引き渡し", value: k.completed, tone: "ok" }, { icon: "calendar", label: "着工前", value: k.planned }]) +
        '<div class="grid">' +
        card("工事ステータス別", donut(countBy(d.work_history, "WorkStatus"), { label: "工事ステータス別" }), { icon: "construction" }) +
        card("工種別", bars(countBy(d.work_history, "WorkType"), { label: "工種別" }), { icon: "tool" }) +
        card("担当別 工事数", bars(countBy(d.work_history, "SalesRep"), { label: "担当別", left: 80 }), { icon: "role" }) +
        card("工事一覧(" + rows.length + "件)",
          '<div class="tools">' + icon("filter") + select("status", "ステータス", sts, st) + '</div>' +
          table(["WorkId", "工事名", "顧客", "工種", "状況", "着工", "完成", "担当"],
            rows.map(function (x) { return [x.WorkId, x.Title, x.CustomerTitle, x.WorkType, x.WorkStatus, x.StartDate, x.CompletedOn, x.SalesRep]; })), { icon: "construction", wide: true }) + '</div>'
    };
  };

  pages.design = function (d, c) {
    var w = worksWithCustomer(d), pm = {}, refY = Number(c.ref.slice(0, 4));
    d.properties.forEach(function (p) { pm[p.PropertyId] = p; });
    var plan = w.filter(function (x) { return PRE_PHASES.indexOf(x.WorkStatus) >= 0; }).map(function (x) {
      var p = pm[x.PropertyId] || {};
      return Object.assign({}, x, { BuildingType: p.BuildingType || "(未設定)", BuiltYear: p.BuiltYear, Age: p.BuiltYear ? refY - Number(p.BuiltYear) : null });
    }).sort(function (a, b) { return a.StartDate < b.StartDate ? -1 : 1; });
    var soon = plan.filter(function (x) { var n = days(c.ref, x.StartDate); return n >= 0 && n <= 30; }).length;
    var old = plan.filter(function (x) { return x.Age != null && x.Age >= 40; }).length;
    var next = monthSeries(plan, "StartDate", monthList(addMonths(ym(c.ref), 5), 6)); // 着工予定月(基準月から6か月)
    return {
      title: "設計", lead: "これから着工する工事と、設計で気を付けたい築年・用途を整理。",
      chips: [{ icon: "document", label: "着工前", value: plan.length }, { icon: "warning", label: "築40年以上", value: old }],
      body: kpiRow([
        { icon: "document", label: "着工前工事", value: plan.length, sub: "WorkStatus=図面確定〜発注会完了" },
        { icon: "calendar", label: "30日以内に着工", value: soon, sub: "基準日 " + c.ref, tone: soon ? "warn" : "" },
        { icon: "warning", label: "築40年以上の物件", value: old, sub: "着工前工事の対象", tone: old ? "danger" : "" },
        { icon: "role", label: "設計担当割当", value: 0, sub: "DesignerName は #95適用後" }]) +
        '<div class="grid">' +
        card("着工予定(今後6か月)", columns(next, { label: "着工予定月別", labelOf: function (m) { return m.slice(5) + "月"; } }), { icon: "calendar" }) +
        card("工種別(着工前)", bars(countBy(plan, "WorkType"), { label: "計画の工種別" }), { icon: "tool" }) +
        card("建物種別(着工前)", donut(countBy(plan, "BuildingType"), { label: "計画の建物種別" }), { icon: "building" }) +
        card("築年数別(着工前)", bars(fixed(plan.map(function (x) { return { b: x.Age == null ? "(不明)" : ageBucket(x.BuiltYear, refY) }; }), "b", AGE_ORDER), { label: "築年数別", left: 100 }), { icon: "property" }) +
        card("着工前工事一覧", table(["WorkId", "工事名", "顧客", "工種", "建物", "築年", "着工予定"],
          plan.map(function (x) { return [x.WorkId, x.Title, x.CustomerTitle, x.WorkType, x.BuildingType, x.Age == null ? "—" : x.Age + "年", x.StartDate]; })), { icon: "document", wide: true }) + '</div>'
    };
  };
  function addMonths(m, n) { var t = Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7)) - 1 + n; return Math.floor(t / 12) + "-" + ("0" + (t % 12 + 1)).slice(-2); }

  pages.monthly = function (d, c) {
    var months = monthList(c.month, 12), w = d.work_history;
    var start = monthSeries(w, "StartDate", months), done = monthSeries(w, "CompletedOn", months);
    var amt = monthSeries(counted(w), "ContractSignedOn", months, function (r) { return Number(r.Amount); });
    var cur = months.length - 1;
    return {
      title: "月次", lead: "直近12か月の着工・完成・契約金額の推移(基準月 " + c.month + ")。",
      chips: [{ icon: "calendar", label: "基準月", value: c.month }, { icon: "check", label: "12か月の完成", value: sum(done.map(function (p) { return p[1]; })) }],
      body: dummyWarn() + kpiRow([
        { icon: "construction", label: "今月の着工", value: start[cur][1], spark: start.map(function (p) { return p[1]; }) },
        { icon: "check", label: "今月の完成", value: done[cur][1], tone: "ok", spark: done.map(function (p) { return p[1]; }) },
        { icon: "money", label: "今月の契約金額", value: man(amt[cur][1]), sub: "ダミー(本契約/完了)" },
        { icon: "chart", label: "12か月の契約金額", value: oku(sum(amt.map(function (p) { return p[1]; }))), sub: "ダミー" }]) +
        '<div class="grid">' +
        card("着工と完成の推移", lines([{ name: "着工", tone: "s1", pairs: start }, { name: "完成", tone: "s2", pairs: done }], { label: "着工と完成の推移" }), { icon: "chart" }) +
        card("月次の契約金額", columns(amt.map(function (p) { return [p[0], Math.round(p[1] / 100000) / 10]; }), { label: "月次契約金額", tone: "s4", labelOf: function (m) { return m.slice(5) + "月"; } }),
          { icon: "money", note: "単位: 百万円(契約日の月ごと・本契約/完了のみ・ダミー)" }) +
        card("月別一覧", table(["月", "着工", "完成", "契約金額(ダミー)"], months.map(function (m, i) { return [m, start[i][1], done[i][1], man(amt[i][1])]; }), [1, 2, 3]), { icon: "calendar" }) + '</div>'
    };
  };

  pages.area = function (d, c) {
    var w = worksWithCustomer(d), areas = countBy(d.customers, "Area");
    var rows = areas.map(function (a) {
      var ws = w.filter(function (x) { return x.Area === a[0]; });
      var st = function (g) { return ws.filter(function (x) { return g.indexOf(x.WorkStatus) >= 0; }).length; };
      return [a[0], a[1], ws.length, st(PRE_PHASES), st(BUILD_PHASES), st([DONE_PHASE])];
    });
    var top = areas[0] || ["—", 0];
    var peak = Math.max.apply(null, [1].concat(rows.map(function (r) { return Math.max(r[3], r[4], r[5]); })));
    var heat = '<div class="tw"><table class="heat"><thead><tr><th>地域</th><th class="n">顧客</th><th class="n">工事</th><th>着工前</th><th>施工中</th><th>引き渡し</th></tr></thead><tbody>' +
      rows.map(function (r) {
        var cell = function (v) { return '<td class="h" style="background:color-mix(in srgb,var(--s1) ' + Math.round(70 * v / peak) + '%,transparent)">' + v + '</td>'; };
        return '<tr><td>' + esc(r[0]) + '</td><td class="n">' + r[1] + '</td><td class="n">' + r[2] + '</td>' + cell(r[3]) + cell(r[4]) + cell(r[5]) + '</tr>';
      }).join("") + '</tbody></table></div>';
    return {
      title: "地域", lead: "どの地域に顧客と工事が集まっているか。",
      chips: [{ icon: "map-pin", label: "地域数", value: areas.length }, { icon: "customer", label: "最多", value: top[0] }],
      body: kpiRow([
        { icon: "map-pin", label: "地域数", value: areas.length }, { icon: "customer", label: "最多の地域", value: top[0], sub: top[1] + "件" },
        { icon: "chart", label: "地域あたり顧客", value: areas.length ? (d.customers.length / areas.length).toFixed(1) : "—", sub: "平均" },
        { icon: "property", label: "物件の市区町村", value: countBy(d.properties, "City").length }]) +
        '<div class="grid">' +
        card("地域別 顧客数", bars(topN(areas, 8, "地域"), { label: "地域別顧客数", left: 100 }), { icon: "map-pin" }) +
        card("地域別 工事数", bars(topN(countBy(w, "Area"), 8, "地域"), { label: "地域別工事数", left: 100 }), { icon: "construction" }) +
        card("地域 × 工事状況(濃いほど多い)", heat, { icon: "chart", wide: true, note: "色の濃さに加えて数値も表示(色だけに頼らない)" }) + '</div>'
    };
  };

  pages.opportunity = function (d, c) {
    var w = d.work_history, open = w.filter(function (x) { return x.OpportunityPhase !== "7.契約" && x.ContractStatus !== "解約"; });
    var wr = winRate(w);
    return {
      title: "商談", lead: "商談フェーズの分布と、見込みから成約までの絞り込み。",
      chips: [{ icon: "deal", label: "商談中", value: open.length }, { icon: "check", label: "成約率", value: pct(wr) }],
      body: dummyWarn() + kpiRow([
        { icon: "deal", label: "進行中の商談", value: open.length, sub: "成約・失注を除く", tone: "warn" },
        { icon: "check", label: "成約", value: w.filter(function (x) { return x.OpportunityPhase === "7.契約" && x.ContractStatus !== "解約"; }).length, tone: "ok" },
        { icon: "warning", label: "失注", value: w.filter(function (x) { return x.ContractStatus === "解約"; }).length, tone: "danger" },
        { icon: "chart", label: "成約率", value: pct(wr), sub: "成約 /(成約+失注)" }]) +
        '<div class="grid">' +
        card("商談フェーズ別", bars(fixed(w, "OpportunityPhase", PHASES), { label: "商談フェーズ別" }), { icon: "deal" }) +
        card("ステージ移行ファネル", bars(funnel(w), { label: "ファネル" }), { icon: "filter", note: "失注は提案中まで到達した扱い(ダミー定義)" }) +
        card("進行中の商談", table(["WorkId", "案件", "フェーズ", "受注見込み日", "担当"],
          open.map(function (x) { return [x.WorkId, x.Title, x.OpportunityPhase, x.OpportunityExpectedCloseOn, x.SalesRep]; })), { icon: "deal", wide: true }) + '</div>'
    };
  };

  pages.contract = function (d, c) {
    var w = d.work_history, cn = counted(w), months = monthList(c.month, 12);
    var amt = monthSeries(cn, "ContractSignedOn", months, function (r) { return Number(r.Amount); });
    var total = sum(cn.map(function (r) { return Number(r.Amount); }));
    return {
      title: "契約", lead: "契約状況と、月ごとの成約金額。",
      chips: [{ icon: "contract", label: "契約件数", value: cn.length }, { icon: "money", label: "成約金額", value: oku(total) }],
      body: dummyWarn() + kpiRow([
        { icon: "money", label: "成約金額合計", value: oku(total), sub: "本契約/完了・ダミー" },
        { icon: "contract", label: "本契約・完了", value: cn.length, tone: "ok" },
        { icon: "document", label: "仮契約", value: w.filter(function (x) { return x.ContractStatus === "仮契約"; }).length, tone: "warn" },
        { icon: "chart", label: "平均単価", value: cn.length ? man(total / cn.length) : "—", sub: "ダミー" }]) +
        '<div class="grid">' +
        card("契約状況別", donut(fixed(w, "ContractStatus", CONTRACTS), { label: "契約状況別" }), { icon: "contract" }) +
        card("月次の成約金額", columns(amt.map(function (p) { return [p[0], Math.round(p[1] / 100000) / 10]; }), { label: "月次成約金額", tone: "s4", labelOf: function (m) { return m.slice(5) + "月"; } }),
          { icon: "money", note: "単位: 百万円(契約日の月ごと・直近12か月)" }) + '</div>'
    };
  };

  pages.after = function (d, c) {
    var w = d.work_history, open = openElapsed(w, c.ref), avg = avgResponse(w);
    return {
      title: "アフター", lead: "引渡し後の対応状況と、未完了案件の経過日数。",
      chips: [{ icon: "aftercare", label: "未完了", value: open.length }, { icon: "calendar", label: "平均対応日数", value: avg == null ? "—" : avg.toFixed(1) }],
      body: dummyWarn() + kpiRow([
        { icon: "aftercare", label: "未完了のアフター", value: open.length, sub: "対応中・再訪予定", tone: open.length ? "warn" : "ok" },
        { icon: "check", label: "完了", value: w.filter(function (x) { return x.AfterServiceStatus === "完了"; }).length, tone: "ok" },
        { icon: "calendar", label: "平均対応日数", value: avg == null ? "—" : avg.toFixed(1), unit: avg == null ? "" : "日", sub: "完成日→対応完了日" },
        { icon: "warning", label: "最長の経過", value: open.length ? open[0].days : "—", unit: open.length ? "日" : "", sub: "基準日 " + c.ref, tone: open.length ? "danger" : "" }]) +
        '<div class="grid">' +
        card("対応状況別", donut(fixed(w, "AfterServiceStatus", AFTERS), { label: "アフター対応状況別" }), { icon: "aftercare" }) +
        card("未完了の経過日数", bars(open.map(function (x) { return [x.WorkId, x.days]; }), { label: "未完了の経過日数", fmt: function (v) { return v + "日"; } }), { icon: "warning" }) +
        card("未完了一覧", table(["WorkId", "案件", "状況", "経過日数"], open.map(function (x) { return [x.WorkId, x.Title, x.status, x.days + "日"]; }), [3]), { icon: "aftercare", wide: true }) + '</div>'
    };
  };

  pages.activity = function (d, c) {
    var A = d.activity_logs, ref = c.ref, month = ym(ref), cust = {};
    d.customers.forEach(function (x) { cust[x.CustomerId] = x.Title; });
    var inMonth = A.filter(function (a) { return ym(a.ActivityDateTime) === month; });
    var nexts = A.filter(function (a) { return a.NextActionDate && a.NextActionDate >= ref; })
      .sort(function (a, b) { return a.NextActionDate < b.NextActionDate ? -1 : 1; });
    var perDay = {};
    A.forEach(function (a) { var k = a.ActivityDateTime.slice(0, 10); perDay[k] = (perDay[k] || 0) + 1; });
    var tl = []; for (var i = 29; i >= 0; i--) { var k = addDays(ref, -i); tl.push([k, perDay[k] || 0]); }
    var reps = countBy(A, "AssignedTo");
    var topCust = countBy(A, "CustomerId").slice(0, 8).map(function (p) { return [cust[p[0]] || p[0], p[1]]; });
    return {
      title: "活動", lead: "訪問・電話・商談など、営業活動の量と成果。基準日 " + ref + "。",
      chips: [{ icon: "task", label: "今月の活動", value: inMonth.length }, { icon: "calendar", label: "次アクション", value: nexts.length }],
      body: kpiRow([
        { icon: "task", label: "今月の活動", value: inMonth.length, sub: month, spark: tl.map(function (p) { return p[1]; }) },
        { icon: "chart", label: "全活動", value: A.length },
        { icon: "role", label: "担当者数", value: reps.length },
        { icon: "calendar", label: "今後の次アクション", value: nexts.length, sub: "基準日以降", tone: "warn" }]) +
        '<div class="grid">' +
        card("活動の種類別(全期間)", bars(fixed(A, "ActivityType", TYPES).concat(A.some(function (a) { return a.ActivityType === "その他"; }) ? [["その他", A.filter(function (a) { return a.ActivityType === "その他"; }).length]] : []), { label: "活動の種類別" }), { icon: "task" }) +
        card("成果の分布", donut(countBy(A, "Outcome"), { label: "成果の分布" }), { icon: "check" }) +
        card("担当者別の活動件数", bars(reps, { label: "担当者別活動", left: 80 }), { icon: "role" }) +
        card("顧客別の活動頻度 Top 8", bars(topCust, { label: "顧客別活動頻度", left: 150 }), { icon: "customer" }) +
        card("直近30日の活動", columns(tl, { label: "日別活動件数", w: 960, every: 3, labelOf: function (m) { return m.slice(5); }, values: true }), { icon: "calendar", wide: true, note: tl[0][0] + " 〜 " + ref }) +
        card("次アクション予定", table(["予定日", "顧客", "担当", "内容"],
          nexts.slice(0, 10).map(function (a) { return [a.NextActionDate, cust[a.CustomerId] || a.CustomerId, a.AssignedTo, a.NextActionNote]; })), { icon: "task", wide: true }) + '</div>'
    };
  };

  pages.properties = function (d, c) {
    var P = d.properties, refY = Number(c.ref.slice(0, 4)), cust = {}, worksBy = {};
    d.customers.forEach(function (x) { cust[x.CustomerId] = x.Title; });
    d.work_history.forEach(function (x) { worksBy[x.PropertyId] = (worksBy[x.PropertyId] || 0) + 1; });
    var ages = P.map(function (p) { return refY - Number(p.BuiltYear); });
    var withWork = P.filter(function (p) { return worksBy[p.PropertyId]; }).length;
    var old = ages.filter(function (a) { return a >= 40; }).length;
    return {
      title: "物件", lead: "管理している物件の用途・築年・工事履歴の有無。",
      chips: [{ icon: "property", label: "物件", value: P.length }, { icon: "warning", label: "築40年以上", value: old }],
      body: kpiRow([
        { icon: "property", label: "物件数", value: P.length },
        { icon: "calendar", label: "平均築年数", value: P.length ? Math.round(sum(ages) / P.length) : "—", unit: "年" },
        { icon: "warning", label: "築40年以上", value: old, tone: old ? "warn" : "" },
        { icon: "construction", label: "工事履歴のある物件", value: P.length ? pct(withWork / P.length) : "—", sub: withWork + " / " + P.length }]) +
        '<div class="grid">' +
        card("建物種別", donut(countBy(P, "BuildingType"), { label: "建物種別" }), { icon: "building" }) +
        card("築年数別", bars(fixed(P.map(function (p) { return { b: ageBucket(p.BuiltYear, refY) }; }), "b", AGE_ORDER), { label: "築年数別", left: 100 }), { icon: "calendar" }) +
        card("市区町村別", bars(topN(countBy(P, "City"), 8, "地域"), { label: "市区町村別", left: 100 }), { icon: "map-pin" }) +
        card("物件一覧", table(["PropertyId", "顧客", "市区町村", "建物", "築年", "工事"],
          P.map(function (p) { return [p.PropertyId, cust[p.CustomerId] || p.CustomerId, p.City, p.BuildingType, p.BuiltYear + "年(築" + (refY - Number(p.BuiltYear)) + ")", worksBy[p.PropertyId] || 0]; })), { icon: "property", wide: true }) + '</div>'
    };
  };

  function tabsHtml(tabs, key) {
    return tabs.map(function (t) {
      return '<a href="' + esc(t.href) + '"' + (t.key === key ? ' aria-current="page"' : "") + '>' + icon(t.icon) + esc(t.label) + '</a>';
    }).join("");
  }
  function heroHtml(p) {
    return '<h1>' + esc(p.title) + '</h1><p class="lead">' + esc(p.lead) + '</p><div class="chips">' + p.chips.map(function (x) {
      return '<div class="chip">' + icon(x.icon) + '<b>' + esc(x.value) + '</b><span>' + esc(x.label) + '</span></div>';
    }).join("") + '</div>';
  }
  // 画面全体(ヒーロー/タブ/本文)を HTML 文字列で返す。node からも呼べる
  function render(key, d, c, tabs) {
    var p = pages[key](d, c);
    return { hero: heroHtml(p), tabs: tabsHtml(tabs || [], key), body: p.body, title: p.title };
  }
  function ctxFor(d, search) { return { month: baseMonth(d.customers, search), ref: d.refDate, f: {} }; }

  function boot() {
    var d = JSON.parse(document.getElementById("v2-data").textContent), tabs = JSON.parse(document.getElementById("v2-tabs").textContent);
    var key = document.body.getAttribute("data-page"), c = ctxFor(d, location.search);
    function paint() {
      var r = render(key, d, c, tabs);
      document.getElementById("hero").innerHTML = r.hero;
      document.getElementById("tabs").innerHTML = r.tabs;
      document.getElementById("main").innerHTML = r.body;
    }
    document.getElementById("main").addEventListener("change", function (e) {
      var id = e.target.getAttribute && e.target.getAttribute("data-f");
      if (!id) return;
      c.f[id] = e.target.value; paint();
      var again = document.querySelector('[data-f="' + id + '"]'); if (again) again.focus();
    });
    function setTheme(t) { document.documentElement.setAttribute("data-theme", t); try { localStorage.setItem("v2-theme", t); } catch (e) { /* 保存できなくても動作に影響なし */ } }
    var q = /[?&]theme=(dark|light)/.exec(location.search); // 確認・スクリーンショット用の強制指定
    if (q) document.documentElement.setAttribute("data-theme", q[1]);
    else try { var saved = localStorage.getItem("v2-theme"); if (saved) document.documentElement.setAttribute("data-theme", saved); } catch (e) { /* 無視 */ }
    document.getElementById("theme").addEventListener("click", function () {
      var cur = document.documentElement.getAttribute("data-theme") || (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      setTheme(cur === "dark" ? "light" : "dark");
    });
    document.title = "野島建設CRM ダッシュボード v2 - " + render(key, d, c, tabs).title + "(ローカルモック・合成データ)";
    paint();
  }
  if (typeof document !== "undefined" && document.getElementById && document.getElementById("v2-data")) { boot(); }

  return { esc: esc, icon: icon, countBy: countBy, fixed: fixed, baseMonth: baseMonth, monthList: monthList, monthSeries: monthSeries,
           worksWithCustomer: worksWithCustomer, kpis: kpis, funnel: funnel, winRate: winRate, counted: counted, openElapsed: openElapsed,
           avgResponse: avgResponse, topN: topN, ageBucket: ageBucket, yen: yen, man: man, pct: pct, bars: bars, donut: donut, columns: columns, lines: lines,
           table: table, kpiTile: kpiTile, card: card, render: render, ctxFor: ctxFor, pages: pages, tabsHtml: tabsHtml, heroHtml: heroHtml,
           PHASES: PHASES, PRE_PHASES: PRE_PHASES, BUILD_PHASES: BUILD_PHASES, DONE_PHASE: DONE_PHASE, WORK_STATUSES: WORK_STATUSES, CONTRACTS: CONTRACTS, AFTERS: AFTERS };
})();
if (typeof module !== "undefined") { module.exports = V2; }
