// Atlas on the phone: keeps the app itself for offline use, and takes things shared from other apps
// (the share sheet) until the page can send them to Atlas with this device's key.
const SHELL = "atlas-shell-v1";
const FILES = ["/", "/phone.js", "/style.css", "/icon.png", "/icon-192.png", "/icon-512.png", "/manifest.webmanifest"];

self.addEventListener("install", (e) => { e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES))); self.skipWaiting(); });
self.addEventListener("activate", (e) => { e.waitUntil(self.clients.claim()); });

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;
  if (e.request.method === "POST" && url.pathname === "/share") {
    e.respondWith((async () => {
      const form = await e.request.formData();
      const box = await caches.open("atlas-share");
      const files = form.getAll("file").filter((f) => f && f.size);
      await box.put("/shared/meta", new Response(JSON.stringify({
        title: form.get("title") || "", text: form.get("text") || "", url: form.get("url") || "",
        files: files.map((f, i) => ({ name: f.name || `shared-${i}`, key: `/shared/file-${i}` })) })));
      await Promise.all(files.map((f, i) => box.put(`/shared/file-${i}`, new Response(f))));
      return Response.redirect("/?shared=1", 303);
    })());
    return;
  }
  if (e.request.method === "GET" && !url.pathname.startsWith("/api/")) {
    e.respondWith(fetch(e.request).then((r) => {
      const copy = r.clone();
      if (r.ok && FILES.includes(url.pathname)) caches.open(SHELL).then((c) => c.put(e.request, copy));
      return r;
    }).catch(() => caches.match(e.request, { ignoreSearch: true })));
  }
});
