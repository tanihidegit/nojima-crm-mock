/* テスト補助: stdin の {data, tabs, f} を受け取り、全画面を src/common.js でレンダリングして JSON で返す(DOM 不要・外部通信なし)。 */
var V2 = require("../src/common.js");
var chunks = [];
process.stdin.on("data", function (c) { chunks.push(c); });
process.stdin.on("end", function () {
  var req = JSON.parse(Buffer.concat(chunks).toString("utf-8")), out = {};
  Object.keys(V2.pages).forEach(function (key) {
    var c = V2.ctxFor(req.data, req.search || "");
    c.f = (req.f || {})[key] || {};
    out[key] = V2.render(key, req.data, c, req.tabs);
  });
  out.__agg = {
    funnel: V2.funnel(req.data.work_history), winRate: V2.winRate(req.data.work_history),
    month: V2.baseMonth(req.data.customers, req.search || ""), kpis: V2.kpis(req.data, V2.baseMonth(req.data.customers, req.search || ""))
  };
  process.stdout.write(JSON.stringify(out));
});
