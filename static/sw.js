// Service worker do GranaSimples.
// Guarda só arquivos públicos (ícones e a página sem conexão).
// Páginas com dados financeiros nunca ficam no cache do aparelho.
const CACHE = "granasimples-v6";
const ARQUIVOS = [
  "/offline",
  "/static/css/style.css",
  "/static/css/refino.css",
  "/static/icons/icones.svg",
  "/static/icons/icon-192.png",
  "/static/js/theme.js"
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(ARQUIVOS)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((nomes) =>
      Promise.all(nomes.filter((nome) => nome !== CACHE).map((nome) => caches.delete(nome)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match("/offline")));
    return;
  }

  const url = new URL(req.url);
  if (url.origin === self.location.origin && url.pathname.startsWith("/static/")) {
    event.respondWith(
      fetch(req).catch(() => caches.match(req))
    );
  }
});
