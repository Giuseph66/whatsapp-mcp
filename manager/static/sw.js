// Nunca armazene dados do painel ou conversas no cache do dispositivo.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('push', event => {
  let data = {};
  try { data = event.data.json(); } catch (_) {}
  // Mesma tag sempre: a notificação nova substitui a anterior em vez de empilhar.
  event.waitUntil(self.registration.showNotification('WhatsApp MCP Manager', {
    body: data.body || 'Há uma atualização no painel.',
    tag: data.tag || 'whatsapp-mcp-manager',
    renotify: true,
    icon: '/static/icon-192.png',
    badge: '/static/badge-96.png',
    data: {url: typeof data.url === 'string' && data.url.startsWith('/') ? data.url : '/approvals'},
  }));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || '/approvals';
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    for (const client of windows) {
      if (new URL(client.url).origin === self.location.origin) {
        await client.focus();
        return client.navigate ? client.navigate(url) : undefined;
      }
    }
    return self.clients.openWindow(url);
  })());
});
