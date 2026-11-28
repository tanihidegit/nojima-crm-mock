/*
 * service-worker.js — PWA サービスワーカーのサンプル（宣言的・提案のみ）
 *
 * ※ このファイルは登録も実行もされない。docs 用の設計見本であり、動作確認していない。
 * ※ 実配備は PoC（PWA_ROADMAP.md）で HTTPS 配信元・Entra ID 認証・方針確定後に行う。
 * ※ 個人情報の端末内保存は PO 承認が前提。顧客データのキャッシュ範囲は PWA_DESIGN.md §3 の案に従う。
 */

// 版を上げると古いキャッシュを破棄する。
const VERSION = "v0-sample";
const SHELL_CACHE = `shell-${VERSION}`;   // 画面の殻（HTML/CSS/JS）。静的で個人情報を含まない
const DATA_CACHE = `data-${VERSION}`;     // 直近閲覧した顧客の応答（最大 50 件・24 時間で破棄する案）

const SHELL_ASSETS = [
  "/crm/",
  "/crm/offline.html",
  "/crm/app.js",
  "/crm/app.css",
  "/manifest.json",
];

const POLICY = {
  maxCustomerEntries: 50,
  dataTtlMs: 24 * 60 * 60 * 1000,
  // 認証トークンを含むリクエスト・書込み（POST/PATCH）は絶対にキャッシュしない
  neverCache: ["/login", "/.auth", "https://login.microsoftonline.com"],
};

self.addEventListener("install", (event) => {
  // 殻を事前キャッシュする
  event.waitUntil(caches.open(SHELL_CACHE).then((c) => c.addAll(SHELL_ASSETS)));
});

self.addEventListener("activate", (event) => {
  // 旧版のキャッシュを削除する
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => !k.endsWith(VERSION)).map((k) => caches.delete(k)))
    )
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;                                  // 書込みは素通し（オフライン時は送信待ちキュー側で扱う）
  if (POLICY.neverCache.some((p) => req.url.includes(p))) return;    // 認証系は素通し

  const url = new URL(req.url);
  if (url.pathname.startsWith("/crm/api/customers")) {
    // 顧客データ: network-first → 失敗時にキャッシュ（古い場合は「キャッシュ表示」バナーを画面側で出す）
    event.respondWith(networkFirst(req, DATA_CACHE));
  } else {
    // 殻: cache-first → なければネットワーク → 失敗時はオフライン画面
    event.respondWith(cacheFirst(req, SHELL_CACHE).catch(() => caches.match("/crm/offline.html")));
  }
});

// 送信待ち（Background Sync）: iOS Safari は未対応のため、画面側の「オンライン復帰時に再送」を正とする。
self.addEventListener("sync", (event) => {
  if (event.tag === "flush-activity-queue") {
    event.waitUntil(flushQueue()); // ActivityLogs への POST を再送（冪等キー ActivityId で二重登録を防ぐ）
  }
});

// Web Push（PoC で検証。iOS 16.4 以降はホーム画面追加が前提）
self.addEventListener("push", (event) => {
  const data = event.data ? event.data.json() : {};
  event.waitUntil(
    self.registration.showNotification(data.title || "野島建設CRM", {
      body: data.body || "",                 // 個人名・金額は通知本文に含めない
      data: { url: data.url || "/crm/" },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(clients.openWindow(event.notification.data.url));
});

// ---- 以下は宣言のみ（本文は PoC で実装） ----
async function cacheFirst(req, name) { /* caches.match → fetch → cache.put */ }
async function networkFirst(req, name) { /* fetch → cache.put（件数・TTL 上限を適用）→ 失敗時 caches.match */ }
async function flushQueue() { /* IndexedDB の送信待ちを順に POST。失敗は残して次回に回す */ }
