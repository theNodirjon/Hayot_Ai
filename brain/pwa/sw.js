/* HAYOT AI — service worker.
   Vazifasi: ilova o'rnatiladigan bo'lishi va internet yo'q paytda chiroyli "oflayn" sahifa ko'rsatish.
   Suhbat, fayl, ovoz va boshqa shaxsiy ma'lumotlar HECH QACHON keshlanmaydi. */
const VERSION = "__VERSION__";
const CACHE = "hayot-" + VERSION;
const PRECACHE = ["/offline/", "/icon-192.png", "/icon-512.png", "/logo.svg", "/favicon.ico"];
const STATIC_OK = new Set(PRECACHE.concat(["/mark.svg", "/logo-light.svg", "/mark-light.svg", "/apple-touch-icon.png"]));

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE)
            .then((c) => c.addAll(PRECACHE))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys()
            .then((keys) => Promise.all(keys.filter((k) => k.startsWith("hayot-") && k !== CACHE).map((k) => caches.delete(k))))
            .then(() => self.clients.claim())
    );
});

self.addEventListener("fetch", (event) => {
    const req = event.request;
    if (req.method !== "GET") return;
    const url = new URL(req.url);
    if (url.origin !== self.location.origin) return;

    // Sahifalar: har doim internetdan; internet yo'q bo'lsa oflayn sahifa.
    if (req.mode === "navigate") {
        event.respondWith(
            fetch(req).catch(() => caches.match("/offline/").then((r) => r || Response.error()))
        );
        return;
    }

    // Faqat logotip va ikonkalar keshdan beriladi. Boshqa hamma narsa (ask, files, media, agent...) tegilmaydi.
    if (STATIC_OK.has(url.pathname)) {
        event.respondWith(
            caches.match(req).then((hit) => {
                const net = fetch(req).then((res) => {
                    if (res && res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
                    return res;
                }).catch(() => hit);
                return hit || net;
            })
        );
    }
});
