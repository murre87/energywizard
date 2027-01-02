// Minimal service worker: gör appen installerbar och visar skalet offline; data hämtas alltid färsk från nätet.
const SHELL = "ew-shell-v96", FILES = ["./", "style.css", "stram.css", "stram.js", "app.js", "i18n/i18n.js", "icons/icon-192.png"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.pathname.includes("/api/")) return;
  e.respondWith(fetch(e.request).then((r) => { const cp = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, cp)); return r; }).catch(() => caches.match(e.request, { ignoreSearch: true })));
});
// #957: pushnotisen bär en adress (månadsrapportens månad). Ett tryck öppnar den i appen.
self.addEventListener("push", (e) => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch (err) { data = {}; }
  const title = data.title || "EnergyWizard";
  const url = typeof data.url === "string" ? data.url : "";
  e.waitUntil(self.registration.showNotification(title, {
    body: data.message || "",
    tag: data.tag || "energywizard",
    data: { url },
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "";
  const base = new URL("./", self.location).href;
  const target = base + (url.charAt(0) === "#" ? url : "");
  e.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of open) {
      const here = c.url.split("#")[0];
      if (here === base || here + "/" === base || here.startsWith(base)) {
        await c.focus();
        c.postMessage({ type: "ew-open", url });
        return;
      }
    }
    await self.clients.openWindow(target);
  })());
});
