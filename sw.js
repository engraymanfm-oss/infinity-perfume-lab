/* Infinity Perfume Lab — Aroma Laboratory · Service Worker
   · الصفحة والتنقل: شبكة-أولًا كما هي — كل طلب يمر على الشبكة أولًا فتصل التحديثات
     فورًا، ولا تُخدَّم نسخة قديمة أثناء الاتصال. الكاش احتياط للعمل دون اتصال فقط.
   · صور المختبر (img/): كاش دائم — تُعرض من الكاش فورًا بلا شبكة (فالبوسترات
     موجودة لحظة فتح القسم أو الرجوع إليه)، وكل صورة أقدم من أسبوع يُحدَّث كاشها
     في الخلفية من غير أن يُؤخِّر العرض. */
const CACHE = 'aroma-shell-v3';
const IMG_CACHE = 'aroma-img-v1';
const FRESH_MS = 7 * 24 * 60 * 60 * 1000; /* أسبوع: بعده تُحدَّث الصورة في الخلفية */
const SHELL = ['./', './manifest.webmanifest', './icons/icon-192.png', './icons/icon-512.png', './icons/favicon-64.png', './fonts/STCForward-Regular.woff2'];

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => c.addAll(SHELL).catch(() => {}))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== IMG_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

/* صورة من صور المختبر؟ (img/*.webp وجلد الـDNA) */
function isImage(url) {
  return /\/img\//.test(url.pathname) || /\.(webp|jpe?g|png|avif)$/i.test(url.pathname);
}

/* نسخة تُوسم بوقت التخزين كي نعرف متى تحتاج تحديثًا */
function stamped(res) {
  const h = new Headers(res.headers);
  h.set('x-aroma-cached', String(Date.now()));
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
}

function refresh(cache, req) {
  return fetch(req).then((res) => {
    if (res && res.ok) cache.put(req, stamped(res.clone())).catch(() => {});
    return res;
  }).catch(() => undefined);
}

let imgCachePromise = null;
function imgCache() {
  if (!imgCachePromise) imgCachePromise = caches.open(IMG_CACHE);
  return imgCachePromise;
}

function imageServe(req) {
  return imgCache().then((c) =>
    c.match(req, { ignoreSearch: true }).then((hit) => {
      if (!hit) return refresh(c, req).then((res) => res || Response.error());
      const at = +((hit.headers && hit.headers.get('x-aroma-cached')) || 0);
      /* الصورة حديثة: تُعرض من الكاش فورًا بلا أي طلب شبكة — لا تزاحم ولا انتظار */
      if (at && Date.now() - at < FRESH_MS) return hit;
      /* قديمة: تُعرض النسخة المحفوظة فورًا ويُحدَّث الكاش في الخلفية */
      refresh(c, req);
      return hit;
    })
  );
}

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (isImage(url)) {
    e.respondWith(imageServe(req));
    return;
  }

  e.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.ok && req.mode === 'navigate') {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put('./', copy)).catch(() => {});
        }
        return res;
      })
      .catch(() =>
        caches.match(req, { ignoreSearch: true })
          .then((hit) => hit || (req.mode === 'navigate' ? caches.match('./') : undefined))
          .then((hit) => hit || Response.error())
      )
  );
});
