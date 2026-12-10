const CACHE = 'go-tracker-ios-v3.0';
const ASSETS = ['./index.html', './events.js?v=300', './events.json', './manifest.webmanifest', './icon-180.png', './icon-192.png', './icon-512.png'];
self.addEventListener('install', event => { event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(ASSETS)).then(() => self.skipWaiting())); });
self.addEventListener('activate', event => { event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('go-tracker-ios-') && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', event => {
 if (event.request.method !== 'GET' || new URL(event.request.url).origin !== self.location.origin) return;
 if (new URL(event.request.url).pathname.endsWith('/events.json') || new URL(event.request.url).pathname.endsWith('/source-status.json')) { event.respondWith(fetch(event.request).then(async r => { if(r.ok){const c=await caches.open(CACHE);await c.put(event.request,r.clone());}if(!r.ok)throw Error("HTTP "+r.status);return r; }).catch(async()=>await caches.match(event.request)||new Response("Offline",{status:503}))); return; }
 if (event.request.mode === 'navigate') { event.respondWith(fetch(event.request).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r;}).catch(async()=>await caches.match('./index.html')||new Response('Offline',{status:503}))); return; }
 event.respondWith(caches.match(event.request).then(cached => cached || fetch(event.request)));
});
self.addEventListener('notificationclick',event=>{event.notification.close();event.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(list=>{const c=list.find(x=>x.url.startsWith(self.registration.scope));return c?c.focus():self.clients.openWindow('./');}));});
