/* #95 列(ダミー値)の集計ロジック。Live(common.js)の描画部品を再利用。DOM 非依存の集計関数は node から検証できる */
var Live95 = (function () {
  var PHASES = ["1.資料請求/問い合わせ", "2.初回接客", "3.資金計画", "4.土地提案/決定", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"];
  var FUNNEL = ["1.資料請求/問い合わせ", "5.プラン申込/概算見積り", "6.プラン修正/本見積り", "7.契約"]; // ダミー4段階(SF 7段階のうち代表)
  var CONTRACTS = ["未契約", "仮契約", "本契約", "完了", "解約"];
  var AFTERS = ["対応不要", "対応中", "完了", "再訪予定"];
  var COUNTED = { "本契約": 1, "完了": 1 }; // 成約金額に含める契約状況(仮契約・解約は除く)
  var DAY = 86400000;

  function load() { return JSON.parse(document.getElementById("live-data").textContent); }

  function fixed(rows, key, order) {
    return order.map(function (k) { return [k, rows.filter(function (r) { return r[key] === k; }).length]; });
  }
  function days(a, b) { return Math.round((Date.parse(b) - Date.parse(a)) / DAY); }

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
  function monthlyAmount(rows) {
    var m = {};
    rows.forEach(function (r) {
      if (COUNTED[r.ContractStatus] && r.ContractSignedOn && r.Amount !== "") {
        var k = r.ContractSignedOn.slice(0, 7);
        m[k] = (m[k] || 0) + Number(r.Amount);
      }
    });
    return Object.keys(m).sort().map(function (k) { return [k, m[k]]; });
  }
  // 未完了アフター(対応中・再訪予定)の完成日からの経過日数
  function openElapsed(rows, ref) {
    return rows.filter(function (r) { return r.AfterServiceStatus === "対応中" || r.AfterServiceStatus === "再訪予定"; })
      .map(function (r) { return { WorkId: r.WorkId, status: r.AfterServiceStatus, days: days(r.CompletedOn, ref) }; })
      .sort(function (a, b) { return b.days - a.days || (a.WorkId < b.WorkId ? -1 : 1); });
  }
  // 平均対応時間(日)= アフター完了日 − 完成日 の平均。完了0件は null
  function avgResponse(rows) {
    var xs = rows.filter(function (r) { return r.AfterServiceStatus === "完了" && r.AfterCompletedOn && r.CompletedOn; })
      .map(function (r) { return days(r.CompletedOn, r.AfterCompletedOn); });
    return xs.length ? xs.reduce(function (a, b) { return a + b; }, 0) / xs.length : null;
  }
  function yen(n) { return "¥" + Number(n).toLocaleString("ja-JP"); }
  function pct(x) { return x == null ? "—" : Math.round(x * 1000) / 10 + "%"; }

  // 横棒(ゼロ件の区分も表示)。4桁の値でも欠けないよう右余白を広めに取る
  var PAL = ["#2563eb", "#0d9488", "#d97706", "#7c3aed", "#db2777", "#65a30d", "#0891b2", "#64748b"];
  function bars(pairs, label, unit, left) {
    var rowH = 28, lw = left || 84, w = 400, right = 48, h = pairs.length * rowH + 8;
    var max = Math.max.apply(null, pairs.map(function (p) { return p[1]; }).concat([1]));
    var s = '<svg viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + Live.esc(label) + '">';
    pairs.forEach(function (p, i) {
      var y = i * rowH + 4, bw = Math.round((w - lw - right) * p[1] / max);
      s += '<text x="' + (lw - 8) + '" y="' + (y + 15) + '" text-anchor="end" class="ax">' + Live.esc(p[0]) + '</text>' +
        '<rect x="' + lw + '" y="' + y + '" width="' + Math.max(bw, p[1] ? 2 : 0) + '" height="20" rx="3" fill="' + PAL[i % PAL.length] + '"></rect>' +
        '<text x="' + (lw + bw + 6) + '" y="' + (y + 15) + '" class="val">' + p[1] + '</text>';
    });
    return s + '</svg>' + (unit ? '<p class="note">単位: ' + Live.esc(unit) + '</p>' : '');
  }
  // 終端月(YYYY-MM)までの直近 n か月に並べ直す(月が無ければ0)。月次グラフの表示窓
  function monthWindow(pairs, endMonth, n) {
    var m = {}, out = [], y = Number(endMonth.slice(0, 4)), mo = Number(endMonth.slice(5, 7));
    pairs.forEach(function (p) { m[p[0]] = p[1]; });
    for (var i = n - 1; i >= 0; i--) {
      var t = y * 12 + (mo - 1) - i, k = Math.floor(t / 12) + "-" + ("0" + (t % 12 + 1)).slice(-2);
      out.push([k, m[k] || 0]);
    }
    return out;
  }
  // 縦棒(月次金額)。万円表示
  function columns(pairs, label) {
    var w = 400, h = 190, left = 10, base = 150, bw = 22, gap = (w - left * 2 - bw * pairs.length) / Math.max(pairs.length - 1, 1);
    var max = Math.max.apply(null, pairs.map(function (p) { return p[1]; }).concat([1]));
    var s = '<svg viewBox="0 0 ' + w + ' ' + h + '" role="img" aria-label="' + Live.esc(label) + '">';
    pairs.forEach(function (p, i) {
      var bh = Math.round(120 * p[1] / max), x = left + i * (bw + gap);
      s += '<rect x="' + x.toFixed(1) + '" y="' + (base - bh) + '" width="' + bw + '" height="' + bh + '" rx="3" fill="#2563eb"></rect>' +
        '<text x="' + (x + bw / 2).toFixed(1) + '" y="' + (base - bh - 5) + '" text-anchor="middle" class="val">' + Math.round(p[1] / 10000) + '</text>' +
        '<text x="' + (x + bw / 2).toFixed(1) + '" y="' + (base + 16) + '" text-anchor="middle" class="ax">' + Live.esc(p[0].slice(5)) + '月' + '</text>';
    });
    return s + '</svg><p class="note">単位: 万円(契約日の月ごと・本契約/完了のみ・直近12か月)</p>';
  }

  var DUMMY_WARN = '<p class="warn">⚠ #95列はダミー値(本プロト内のみ)。実データは Issue #11 承認後に実機から流れます。</p>';
  var DUMMY_NOTE = "ダミー値。実機 schema・実データとは独立";

  return { load: load, fixed: fixed, funnel: funnel, winRate: winRate, monthlyAmount: monthlyAmount, monthWindow: monthWindow, openElapsed: openElapsed,
           avgResponse: avgResponse, days: days, yen: yen, pct: pct, bars: bars, columns: columns,
           PHASES: PHASES, FUNNEL: FUNNEL, CONTRACTS: CONTRACTS, AFTERS: AFTERS, DUMMY_WARN: DUMMY_WARN, DUMMY_NOTE: DUMMY_NOTE };
})();
if (typeof module !== "undefined") { module.exports = Live95; }
