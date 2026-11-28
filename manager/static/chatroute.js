// Endereço por conversa: /chats?c=<jid> abre a conversa; /chats mostra a lista.
// Abrir uma conversa empilha uma entrada no histórico, então o "voltar" do celular volta para a lista.
// Carregado antes de app.js para que a conversa do endereço seja a que app.js restaura.
(() => {
  if (location.pathname !== '/chats') return;
  const JID = /^[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|lid|g\.us)$/;
  const read = () => { try { return JSON.parse(localStorage.getItem('selectedChat') || 'null'); } catch (_) { return null; } };
  const param = () => { const c = new URLSearchParams(location.search).get('c'); return c && JID.test(c) ? c : null; };
  const chatUrl = (jid) => '/chats?c=' + encodeURIComponent(jid);
  const initial = param();
  if (initial) {
    const saved = read();
    try { localStorage.setItem('selectedChat', JSON.stringify({jid: initial, name: saved && saved.jid === initial ? saved.name : ''})); } catch (_) {}
    // a lista fica "atrás" no histórico: o voltar cai nela em vez de sair do app
    history.replaceState({list: true}, '', '/chats');
    history.pushState({chat: initial}, '', chatUrl(initial));
  }

  document.addEventListener('DOMContentLoaded', () => {
    const view = document.getElementById('chats-view');
    if (!view) return;
    if (!initial) view.dataset.pane = 'list'; // /chats puro: a lista de conversas (no celular)

    // Acompanha a tela: abrir conversa -> empilha endereço; voltar pelo botão do app -> desempilha.
    setInterval(() => {
      const saved = read(), current = param();
      if (view.dataset.pane === 'chat' && saved && saved.jid && saved.jid !== current && JID.test(saved.jid)) {
        history.pushState({chat: saved.jid}, '', chatUrl(saved.jid));
      } else if (view.dataset.pane === 'list' && current) {
        if (history.state && history.state.chat) history.back();
        else history.replaceState({list: true}, '', '/chats');
      }
    }, 250);

    // Voltar/avançar do navegador.
    window.addEventListener('popstate', () => {
      const current = param();
      if (!current) {
        const back = view.querySelector('.conv-back');
        if (view.dataset.pane === 'chat' && back) back.click(); else view.dataset.pane = 'list';
        return;
      }
      const row = [...view.querySelectorAll('.chat-row[data-jid]')].find((r) => r.dataset.jid === current);
      if (row) row.click();
      else { try { localStorage.setItem('selectedChat', JSON.stringify({jid: current, name: ''})); } catch (_) {} location.reload(); }
    });
  });
})();
