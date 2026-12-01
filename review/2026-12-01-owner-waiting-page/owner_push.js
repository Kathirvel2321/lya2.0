'use strict';
self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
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
