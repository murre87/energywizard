// Minimal service worker: gör appen installerbar och visar skalet offline; data hämtas alltid färsk från nätet.
const SHELL = "ew-shell-v68", FILES = ["./", "style.css", "app.js", "i18n/i18n.js", "icons/icon-192.png"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.pathname.includes("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => { const cp = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, cp)); return r; }).catch(() => caches.match(e.request)));
});
// #957: månadsrapportens notis bär #/historik/manadsrapport/ÅÅÅÅ-MM och öppnar den månaden.
self.addEventListener("push", (e) => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch { data = {}; }
  const title = data.title || "EnergyWizard";
  const url = typeof data.url === "string" ? data.url : "";
  e.waitUntil(self.registration.showNotification(title, {
    body: data.message || "",
    tag: data.tag || "energywizard",
    data: { url: url }
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "";
  const month = (String(url).match(/manadsrapport\/(\d{4}-\d{2})/) || [])[1];
  const hash = month ? "#/historik/manadsrapport/" + month : "";
  e.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of all) {
      if (!("focus" in c)) continue;
      await c.focus();
      if (hash) c.postMessage({ url: hash });
      return;
    }
    if (self.clients.openWindow) await self.clients.openWindow(hash ? "./" + hash : "./");
  })());
});
