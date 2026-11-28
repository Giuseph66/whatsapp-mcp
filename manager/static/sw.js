// Nunca armazene dados do painel ou conversas no cache do dispositivo.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('push', event => {
  let body = 'Há uma atualização no painel.';
  try { body = event.data.json().body || body; } catch (_) {}
  event.waitUntil(self.registration.showNotification('WhatsApp MCP Manager', {body, icon: '/static/icon-192.png', data: {url: '/approvals'}}));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow('/approvals'));
});
