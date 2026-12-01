'use strict';

const waitingPage = `<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#0c1119">
<title>LYA Owner</title>
<style>
:root{color-scheme:dark;font:16px system-ui,sans-serif;color:#e7e8ed;background:#0c1119}
body{margin:0;min-height:100svh;display:grid;place-items:center}
main{box-sizing:border-box;width:min(30rem,calc(100% - 2rem));padding:2rem 1.4rem;
background:linear-gradient(155deg,#21263a,#111925 52%,#10141e);border:1px solid #46516a;border-radius:1.6rem}
h1{margin:.5rem 0;letter-spacing:-.04em}p{color:#c1cce0;line-height:1.5}
a{display:inline-flex;padding:.7rem 1rem;border-radius:.7rem;background:#c4b6f7;color:#18142a;font-weight:650}
</style>
<main>
  <h1>LYA Owner</h1>
  <p>The laptop’s approval page is unavailable. Start a new request on your laptop, then open the approval from your iPhone notifications.</p>
  <a href="/">Refresh</a>
</main>
</html>`;

self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || request.mode !== 'navigate' ||
      url.origin !== self.location.origin || url.pathname !== '/') return;
  event.respondWith((async () => {
    try {
      const response = await fetch(request);
      if (response.status < 500) return response;
    } catch (_) {}
    return new Response(waitingPage, {headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': 'no-store',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
      'Referrer-Policy': 'no-referrer'
    }});
  })());
});

self.addEventListener('push', event => {
  let payload;
  try { payload = event.data.json(); } catch (_) { return; }
  if (payload?.event === 'laptop-unlock') {
    event.waitUntil(self.registration.showNotification('Laptop unlocked', {
      body: 'Your Windows session was unlocked.',
      tag: 'lya-laptop-unlock'
    }));
    return;
  }
  if (payload?.event === 'laptop-sign-in') {
    event.waitUntil(self.registration.showNotification('Laptop is on', {
      body: 'You signed in to Windows.',
      tag: 'lya-laptop-sign-in'
    }));
    return;
  }
  const ticket = payload?.ticket;
  if (typeof ticket !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(ticket)) return;
  event.waitUntil((async () => {
    const registration = self.registration;
    const tag = 'lya-owner';
    let previous = [];
    try { previous = await registration.getNotifications({tag}); } catch (_) {}
    for (const alert of previous) alert.close();
    await registration.showNotification('LYA needs your approval', {
      body: 'Tap to review the request from your laptop.',
      tag,
      renotify: true,
      data: {ticket}
    });
  })());
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  const ticket = event.notification.data?.ticket;
  if (typeof ticket !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(ticket)) return;
  event.waitUntil(self.clients.openWindow('/#'+ticket));
});
