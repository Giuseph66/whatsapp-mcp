// Nunca armazene dados do painel ou conversas no cache do dispositivo.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

const ICON = '/static/icon-192.png', BADGE = '/static/badge-96.png', TITLE = 'WhatsApp MCP Manager';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

self.addEventListener('push', event => {
  let data = {};
  try { data = event.data.json(); } catch (_) {}
  const quick = data.quick && UUID.test(data.quick.id || '') && ['access', 'send'].includes(data.quick.kind) ? data.quick : null;
  const url = typeof data.url === 'string' && data.url.startsWith('/') ? data.url : '/approvals';
  const options = {
    body: data.body || 'Há uma atualização no painel.',
    tag: data.tag || 'whatsapp-mcp-manager', // mesma tag: a notificação nova substitui a anterior
    renotify: true,
    icon: ICON,
    badge: BADGE,
    data: {url: url === '/approvals' && quick ? approvalUrl(quick) : url, quick},
  };
  if (quick) {
    options.actions = [{action: 'approve', title: 'Aprovar'}, {action: 'reject', title: 'Recusar'}];
    options.requireInteraction = true; // fica na tela até você decidir
  }
  event.waitUntil(self.registration.showNotification(typeof data.title === 'string' && data.title ? data.title.slice(0, 80) : TITLE, options));
});

// Aprovar/Recusar sem abrir o app: chama o painel com o cookie de sessão do aparelho.
// Sem sessão válida (ou Cloudflare Access expirado) a chamada falha e o app abre em Aprovações.
function approvalUrl(quick) {
  return quick.kind === 'access' ? '/approvals#acesso' : '/approvals#aguardando';
}

async function decide(quick, action, tag) {
  const base = quick.kind === 'access' ? '/api/access-requests/' : '/api/approvals/';
  let message = null;
  let url = approvalUrl(quick);
  try {
    const response = await fetch(base + encodeURIComponent(quick.id) + '/' + action, {method: 'POST', credentials: 'same-origin', redirect: 'manual'});
    if (response.type === 'opaqueredirect' || response.status === 401 || response.status === 403) message = null;
    else if (response.ok && action === 'approve' && quick.kind === 'send') {
      const {status} = await response.json();
      if (status === 'sent') { message = 'Enviado.'; url = '/approvals#enviados'; }
      else if (status === 'rejected') { message = 'Envio bloqueado. Abra o app para ver o motivo.'; url = '/approvals#outros'; }
      else { message = 'Resultado incerto. Verifique no WhatsApp antes de tentar novamente.'; url = '/approvals#outros'; }
    }
    else if (response.ok) message = action === 'approve' ? 'Aprovado.' : 'Recusado.';
    else if (response.status === 409) message = 'Esse pedido já foi decidido.';
    else message = 'Não consegui concluir. Abra o app para conferir.';
  } catch (_) { message = null; }
  if (message === null) return openApp(url);
  await self.registration.showNotification(TITLE, {body: message, tag, icon: ICON, badge: BADGE, renotify: true, data: {url}});
  await new Promise(resolve => setTimeout(resolve, 4000));
  for (const note of await self.registration.getNotifications({tag})) note.close();
}

async function openApp(url) {
  const windows = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
  for (const client of windows) {
    if (new URL(client.url).origin === self.location.origin) {
      await client.focus();
      return client.navigate ? client.navigate(url) : undefined;
    }
  }
  return self.clients.openWindow(url);
}

self.addEventListener('notificationclick', event => {
  const note = event.notification, data = note.data || {};
  note.close();
  if (data.quick && (event.action === 'approve' || event.action === 'reject')) {
    event.waitUntil(decide(data.quick, event.action, note.tag));
    return;
  }
  event.waitUntil(openApp(data.url || '/approvals'));
});
