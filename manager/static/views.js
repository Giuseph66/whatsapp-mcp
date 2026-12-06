// Acabamento de Conversas e Configurações (e tom das mensagens de status). Não altera a lógica de app.js:
// observa o DOM que ele monta e decora no padrão de um app de mensagens (avatar, hora, separador de dia,
// tocar na mensagem para abrir, segurar para selecionar, imagem em tela cheia).
(() => {
  const $ = id => document.getElementById(id);
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }
  const ICONS = {
    back: 'M20 11H7.8l5.6-5.6L12 4l-8 8 8 8 1.4-1.4L7.8 13H20z',
    search: 'M10 4a6 6 0 1 0 3.9 10.6l4.7 4.7 1.4-1.4-4.7-4.7A6 6 0 0 0 10 4zm0 2a4 4 0 1 1 0 8 4 4 0 0 1 0-8z',
    close: 'M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19l5.6-5.6 5.6 5.6 1.4-1.4-5.6-5.6L19 6.4 17.6 5 12 10.6z',
    copy: 'M9 3h11v13h-4v5H4V8h5zm2 2v3h5v6h2V5zM6 10v9h8v-9z',
    select: 'M9.5 16.2 5.3 12l-1.4 1.4 5.6 5.6L20.1 8.4 18.7 7z',
    download: 'M11 4h2v8.2l3.3-3.3 1.4 1.4L12 16l-5.7-5.7 1.4-1.4 3.3 3.3zM5 18h14v2H5z',
    image: 'M4 5h16v14H4zm2 2v8.6l3.5-3.5 3 3 2-2 3.5 3.5V7zm9 1.5a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3z',
    mic: 'M12 3a3 3 0 0 1 3 3v6a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zm-7 9h2a5 5 0 0 0 10 0h2a7 7 0 0 1-6 6.9V21h-2v-2.1A7 7 0 0 1 5 12z',
    send: 'M3 20.5 21 12 3 3.5v6.6l12 1.9-12 1.9z',
    stop: 'M7 7h10v10H7z',
    trash: 'M9 3h6l1 1h4v2H4V4h4zM6 8h12l-1 13H7zm3 2v9h2v-9zm4 0v9h2v-9z',
    filter: 'M4 6h16v2H4zm3 5h10v2H7zm3 5h4v2h-4z',
    more: 'M12 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4zm0 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4zm0 7a2 2 0 1 1 0-4 2 2 0 0 1 0 4z',
    user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm0 2c-3.3 0-8 1.7-8 5v1h16v-1c0-3.3-4.7-5-8-5z',
    refresh: 'M17.7 6.3A8 8 0 1 0 19.9 13h-2.1a6 6 0 1 1-1.5-6.2L13 10h7V3z',
    link: 'M8 11h8v2H8zm-1 5a4 4 0 0 1 0-8h3v2H7a2 2 0 0 0 0 4h3v2zm7 0v-2h3a2 2 0 0 0 0-4h-3V8h3a4 4 0 0 1 0 8z',
    agent: 'M12 2a2 2 0 0 1 1 3.7V7h4a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-7a3 3 0 0 1 3-3h4V5.7A2 2 0 0 1 12 2zM9 11.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zm6 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z',
  };
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', 'ico');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', ICONS[name]);
    svg.append(path);
    return svg;
  }
  function iconButton(name, label, className) {
    const b = el('button', 'icon-btn' + (className ? ' ' + className : ''));
    b.type = 'button';
    b.setAttribute('aria-label', label);
    b.title = label;
    b.append(icon(name));
    return b;
  }

  // ---------- util ----------
  function hue(text) { let n = 0; for (const ch of text) n = (n * 31 + ch.codePointAt(0)) % 360; return n; }
  function initials(name) {
    const words = (name || '').replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/).filter(Boolean);
    const big = words.filter(w => w.length > 2 && !/^\d+$/.test(w));
    if (!big.length) return '#';
    return (big[0][0] + (big[1] ? big[1][0] : big[0][1] || '')).toUpperCase();
  }
  function friendly(jid) {
    if (jid.endsWith('@g.us')) return 'Grupo';
    if (jid.endsWith('@newsletter')) return 'Canal';
    if (jid === 'status@broadcast') return 'Status';
    const phone = /^(\d+)@s\.whatsapp\.net$/.exec(jid);
    if (!phone) return jid.endsWith('@lid') ? 'Contato sem número visível' : jid;
    const br = /^55(\d{2})(\d{4,5})(\d{4})$/.exec(phone[1]);
    return br ? '+55 (' + br[1] + ') ' + br[2] + '-' + br[3] : '+' + phone[1];
  }
  function savedChat() { try { return JSON.parse(localStorage.getItem('selectedChat') || 'null'); } catch (_) { return null; } }
  const startOfDay = d => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const daysAgo = d => Math.round((startOfDay(new Date()) - startOfDay(d)) / 86400000);

  // ---------- tom das mensagens de status (erro em vermelho, sucesso em verde) ----------
  const BAD = /^(não|erro|confira|as senhas não|o anexo|áudios não|resultado incerto|nenhum modelo|senha atual)/i;
  function watchStatus(node) {
    const tone = () => { const text = node.textContent.trim(); node.dataset.tone = !text ? '' : BAD.test(text) ? 'bad' : 'ok'; };
    new MutationObserver(tone).observe(node, { childList: true, characterData: true, subtree: true });
    tone();
  }
  for (const node of document.querySelectorAll('#chats-view [role=status], #settings-view [role=status], #projects-view [role=status], #chats-view .message-feedback')) watchStatus(node);

  // ---------- conversas ----------
  function initChats() {
    const view = $('chats-view');
    if (!view || view.hidden) return;
    const list = $('chat-list'), messages = $('conversation-messages'), title = $('chat-title');
    const conversation = view.querySelector('.conversation'), head = conversation.querySelector('.viewer-title');
    const isGroup = () => { const c = savedChat(); return !!(c && c.jid && c.jid.endsWith('@g.us')); };

    // --- seletor Conversas | Grupos: só muda o que a lista exibe (app.js lê a escolha salva) ---
    const listKind = () => { try { return localStorage.getItem('chatListKind') === 'group' ? 'group' : 'direct'; } catch (_) { return 'direct'; } };
    const kindBar = el('div', 'list-kind');
    kindBar.setAttribute('role', 'radiogroup');
    kindBar.setAttribute('aria-label', 'Exibir na lista');
    for (const [value, label] of [['direct', 'Conversas'], ['group', 'Grupos']]) {
      const b = el('button', null, label);
      b.type = 'button';
      b.dataset.kind = value;
      b.setAttribute('role', 'radio');
      b.addEventListener('click', () => {
        if (listKind() === value) return;
        try { localStorage.setItem('chatListKind', value); } catch (_) {}
        syncKind();
        $('chat-search').dispatchEvent(new Event('input')); // app.js volta à 1ª página e recarrega
      });
      kindBar.append(b);
    }
    function syncKind() {
      const current = listKind();
      for (const b of kindBar.children) b.setAttribute('aria-checked', String(b.dataset.kind === current));
      $('chat-search').placeholder = current === 'group' ? 'Buscar grupo' : 'Buscar nome ou número';
    }
    view.querySelector('.conversation-list .viewer-title h2').after(kindBar);
    syncKind();

    // --- cabeçalho: voltar + avatar + nome/número | buscar e filtrar ---
    const back = iconButton('back', 'Voltar para as conversas', 'conv-back');
    const avatar = el('span', 'avatar');
    avatar.setAttribute('aria-hidden', 'true');
    const sub = el('small', 'conv-sub');
    const text = el('div', 'conv-text');
    const identity = el('div', 'conv-id');
    text.append(title, sub);
    identity.append(back, avatar, text);
    const tools = iconButton('search', 'Buscar, filtrar e exportar', 'conv-tools');
    tools.setAttribute('aria-expanded', 'false');
    tools.addEventListener('click', () => {
      const open = conversation.dataset.tools !== 'open';
      conversation.dataset.tools = open ? 'open' : '';
      tools.setAttribute('aria-expanded', String(open));
      if (open) $('message-search').focus();
    });

    // barra do modo de seleção (substitui o cabeçalho, como no app do celular)
    const selectBar = el('div', 'select-bar');
    const selectCancel = iconButton('close', 'Cancelar seleção');
    const selectCount = el('strong', 'select-count', '0');
    const selectCopy = iconButton('copy', 'Copiar mensagens selecionadas');
    selectCount.setAttribute('aria-live', 'polite');
    selectBar.append(selectCancel, selectCount, selectCopy);
    const more = iconButton('more', 'Mais opções', 'conv-more');
    more.setAttribute('aria-haspopup', 'dialog');
    const convActions = el('div', 'conv-actions');
    convActions.append(tools, more);
    head.prepend(identity, convActions, selectBar);

    // aviso rápido (copiado, salvo...)
    const toastBox = el('div', 'chat-toast');
    toastBox.setAttribute('role', 'status');
    conversation.append(toastBox);
    let toastTimer = 0;
    function toast(message) { toastBox.textContent = message; toastBox.classList.add('show'); clearTimeout(toastTimer); toastTimer = setTimeout(() => toastBox.classList.remove('show'), 2400); }
    async function copyText(value, done) { try { await navigator.clipboard.writeText(value); toast(done); } catch (_) { toast('Não foi possível copiar.'); } }

    // quem sou eu: a conta vinculada ao WhatsApp deste computador
    let me = null;
    const isSelf = jid => !!(me && jid && (jid === me.jid || jid === me.lid));

    // "Selecionar" também nas ações do desktop
    const selectStart = el('button', 'quiet', 'Selecionar');
    selectStart.type = 'button';
    $('copy-messages').before(selectStart);

    function syncHeader() {
      const name = title.textContent.trim(), chat = savedChat();
      const chosen = chat && chat.jid && name !== 'Selecione uma conversa';
      const self = chosen && isSelf(chat.jid);
      avatar.textContent = !chosen ? '▤' : self ? 'EU' : initials(name);
      avatar.style.setProperty('--h', chosen ? hue(chat.jid) : 150);
      sub.textContent = !chosen ? 'Escolha uma conversa na lista' : self ? 'Mensagens para você mesmo · ' + friendly(chat.jid) : friendly(chat.jid);
      conversation.dataset.kind = chosen && chat.jid.endsWith('@g.us') ? 'group' : 'contact';
      conversation.dataset.empty = chosen ? '' : 'yes';
    }
    new MutationObserver(syncHeader).observe(title, { childList: true, characterData: true, subtree: true });

    // --- lista de conversas: avatar, nome, hora ---
    const timeFmt = { hour: '2-digit', minute: '2-digit' };
    function listTime(value) {
      const date = value ? new Date(value) : null;
      if (!date || Number.isNaN(date.getTime())) return '';
      const ago = daysAgo(date);
      if (ago === 0) return date.toLocaleTimeString('pt-BR', timeFmt);
      if (ago === 1) return 'Ontem';
      if (ago < 7) return date.toLocaleDateString('pt-BR', { weekday: 'short' }).replace('.', '');
      return date.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit' });
    }
    function markActive() {
      const chat = savedChat();
      for (const row of list.querySelectorAll('.chat-row')) {
        if (chat && row.dataset.jid === chat.jid) row.setAttribute('aria-current', 'true'); else row.removeAttribute('aria-current');
      }
    }
    function decorateRows() {
      for (const row of list.querySelectorAll('.chat-row:not([data-ready])')) {
        const name = row.querySelector('strong'), small = row.querySelector('small');
        if (!name || !small) continue;
        row.dataset.ready = '1';
        const jid = small.textContent;
        row.dataset.jid = jid;
        row.dataset.kind = jid.endsWith('@g.us') ? 'group' : 'contact';
        small.title = jid;
        small.textContent = friendly(jid);
        const badge = el('span', 'avatar', initials(name.textContent));
        badge.setAttribute('aria-hidden', 'true');
        badge.style.setProperty('--h', hue(jid));
        const when = el('span', 'row-time', listTime(row.dataset.time));
        row.prepend(badge);
        name.after(when);
      }
      decorateSelf();
      markActive();
    }
    new MutationObserver(decorateRows).observe(list, { childList: true });

    // atalho fixo "Você" no topo da lista (sem precisar procurar o próprio número)
    function decorateSelf() {
      if (!me) return;
      for (const row of list.querySelectorAll('.chat-row[data-jid]:not(.self-pin)')) {
        if (!isSelf(row.dataset.jid) || row.dataset.self) continue;
        row.dataset.self = '1';
        row.classList.add('is-self');
        const nameNode = row.querySelector('strong');
        if (nameNode) nameNode.textContent += ' (você)';
      }
      const pin = list.querySelector(':scope > .self-pin');
      if ($('chat-search').value.trim() || listKind() !== 'direct') { if (pin) pin.remove(); return; } // "Você" só na aba Conversas
      if (pin && pin === list.firstElementChild) return; // evita laço com o observador
      if (pin) pin.remove();
      const row = el('button', 'chat-row self-pin');
      row.type = 'button';
      row.dataset.ready = '1';
      row.dataset.jid = me.jid || me.lid;
      const badge = el('span', 'avatar', 'EU');
      badge.setAttribute('aria-hidden', 'true');
      row.append(badge, el('strong', null, 'Você'), el('span', 'row-time', 'fixado'), el('small', null, 'Mensagens para mim · ' + friendly(me.jid || me.lid)));
      row.setAttribute('aria-label', 'Abrir sua própria conversa (mensagens para você mesmo)');
      row.addEventListener('click', openSelf);
      list.prepend(row);
    }
    function openSelf(event) {
      const real = [...list.querySelectorAll('.chat-row[data-jid]:not(.self-pin)')].find(r => isSelf(r.dataset.jid));
      if (real) { event.stopPropagation(); real.click(); return; }
      try { localStorage.setItem('selectedChat', JSON.stringify({ jid: me.jid || me.lid, name: 'Você' })); } catch (_) {}
      location.reload(); // a conversa própria não está nesta página da lista: app.js a abre ao recarregar
    }
    fetch('/api/me').then(r => (r.ok ? r.json() : null)).then(data => {
      me = data && (data.jid || data.lid) ? data : null;
      decorateSelf(); markActive(); syncHeader();
    }).catch(() => {});

    // --- mensagens: separador de dia, hora curta, remetente só quando ajuda, balões agrupados ---
    const dayFmt = new Intl.DateTimeFormat('pt-BR', { day: 'numeric', month: 'long' });
    const dayYearFmt = new Intl.DateTimeFormat('pt-BR', { day: 'numeric', month: 'long', year: 'numeric' });
    const fullFmt = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'full', timeStyle: 'short' });
    const parseStamp = value => { const m = /(\d{1,2})\/(\d{1,2})\/(\d{4})\D+(\d{1,2}):(\d{2})/.exec(value || ''); return m ? new Date(+m[3], +m[2] - 1, +m[1], +m[4], +m[5]) : null; };
    function dayLabel(date) {
      const ago = daysAgo(date);
      if (ago === 0) return 'Hoje';
      if (ago === 1) return 'Ontem';
      return (date.getFullYear() === new Date().getFullYear() ? dayFmt : dayYearFmt).format(date);
    }
    let renderedChatJid = '', messageScroll = null;
    function rememberMessageScroll() {
      const jid = savedChat()?.jid;
      if (!jid || jid !== renderedChatJid) return;
      const max = Math.max(0, messages.scrollHeight - messages.clientHeight);
      messageScroll = { jid, top: messages.scrollTop, atBottom: max - messages.scrollTop <= 48 };
    }
    messages.addEventListener('scroll', rememberMessageScroll, { passive: true });
    function restoreMessageScroll() {
      const jid = savedChat()?.jid;
      if (!jid) return;
      if (jid === renderedChatJid && messageScroll?.jid === jid && !messageScroll.atBottom) {
        messages.scrollTop = Math.min(messageScroll.top, Math.max(0, messages.scrollHeight - messages.clientHeight));
      } else if (jid !== renderedChatJid) messageScroll = null;
      renderedChatJid = jid;
      requestAnimationFrame(rememberMessageScroll);
    }
    const messageObserver = new MutationObserver(decorateMessages);
    function decorateMessages() {
      messageObserver.disconnect(); // nossas inserções não podem disparar o observador de novo
      const group = isGroup();
      let lastDay = '', lastWho = '';
      for (const item of messages.querySelectorAll(':scope > .message')) {
        const from = item.querySelector(':scope > strong');
        const who = (item.classList.contains('sent') ? 'me:' : 'them:') + (from ? from.textContent : '');
        if (item.dataset.ready) { lastWho = who; continue; }
        item.dataset.ready = '1';
        item.tabIndex = 0;
        const stamp = item.querySelector(':scope > small');
        const date = stamp && parseStamp(stamp.textContent);
        if (date) {
          const key = date.getFullYear() + '-' + date.getMonth() + '-' + date.getDate();
          if (key !== lastDay) {
            lastDay = key;
            lastWho = '';
            const sep = el('div', 'day-sep');
            sep.append(el('span', null, dayLabel(date)));
            item.before(sep);
          }
          item.dataset.full = fullFmt.format(date);
          stamp.title = item.dataset.full;
          stamp.textContent = date.toLocaleTimeString('pt-BR', timeFmt);
        }
        if (from) {
          const agent = from.textContent.startsWith('Agente');
          if (group && /^\d{8,}$/.test(from.textContent)) from.textContent = friendly(from.textContent + '@s.whatsapp.net');
          // numa conversa individual o remetente é óbvio pelo lado do balão; mostra só se for agente
          if (!agent && (!group || item.classList.contains('sent'))) from.classList.add('msg-from-quiet');
          if (agent) item.classList.add('by-agent');
        }
        if (who === lastWho) item.classList.add('msg-cont'); // mesma pessoa em sequência: sem "bico" e mais junto
        lastWho = who;
        const label = (item.classList.contains('sent') ? 'Você' : (from ? from.textContent : 'Mensagem')) + (date ? ', ' + stamp.textContent : '') + '. Toque para abrir.';
        item.setAttribute('aria-label', label);
      }
      updateSelection();
      restoreMessageScroll();
      messageObserver.observe(messages, { childList: true });
    }
    messageObserver.observe(messages, { childList: true });

    // --- histórico: "mensagens anteriores" no topo, onde elas ficam ---
    const history = el('div', 'history-bar');
    const older = $('messages-next'), newer = $('messages-prev');
    older.textContent = 'Carregar mensagens anteriores';
    newer.textContent = 'Voltar para as mais recentes';
    history.append(older, newer);
    messages.before(history);

    // --- composer: campo que cresce e botão de enviar redondo ---
    const input = $('message-input'), send = $('message-send');
    input.rows = 1;
    input.placeholder = 'Mensagem';
    const grow = () => { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 140) + 'px'; };
    input.addEventListener('input', grow);
    $('message-form').addEventListener('submit', () => setTimeout(grow, 50));
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && window.matchMedia('(hover: hover)').matches) { event.preventDefault(); $('message-form').requestSubmit(); }
    });
    send.setAttribute('aria-label', 'Enviar');
    send.textContent = '';
    send.append(icon('send'));

    // --- modo de seleção ---
    const boxes = () => [...messages.querySelectorAll('.message-select')];
    function updateSelection() {
      const n = boxes().filter(box => box.checked).length;
      selectCount.textContent = n === 1 ? '1 selecionada' : n + ' selecionadas';
      selectCopy.disabled = n === 0;
    }
    function setSelecting(on) {
      view.dataset.select = on ? 'on' : '';
      if (!on) for (const box of boxes()) if (box.checked) { box.checked = false; box.dispatchEvent(new Event('change', { bubbles: true })); }
      updateSelection();
    }
    function toggle(item) {
      const box = item.querySelector('.message-select');
      if (!box) return;
      box.checked = !box.checked;
      box.dispatchEvent(new Event('change', { bubbles: true })); // app.js guarda a seleção nesse evento
      updateSelection();
    }
    selectStart.addEventListener('click', () => setSelecting(view.dataset.select !== 'on'));
    selectCancel.addEventListener('click', () => setSelecting(false));
    selectCopy.addEventListener('click', () => { $('copy-messages').click(); setTimeout(() => setSelecting(false), 300); });
    messages.addEventListener('change', event => { if (event.target.classList.contains('message-select')) updateSelection(); });

    // --- menu ⋯ (mais opções da conversa) ---
    const menu = el('dialog', 'msg-sheet menu-sheet');
    menu.setAttribute('aria-label', 'Mais opções da conversa');
    const menuList = el('div', 'menu-list');
    menu.append(el('div', 'sheet-grip'), menuList);
    document.body.append(menu);
    menu.addEventListener('click', event => { if (event.target === menu) menu.close(); });
    function menuItem(iconName, label, handler, hint) {
      const b = el('button', 'menu-item');
      b.type = 'button';
      const words = el('span', 'menu-words');
      words.append(el('span', null, label));
      if (hint) words.append(el('small', null, hint));
      b.append(icon(iconName), words);
      b.addEventListener('click', () => { menu.close(); handler(); });
      menuList.append(b);
    }
    function openMenu() {
      const chat = savedChat(), chosen = !!(chat && chat.jid) && conversation.dataset.empty !== 'yes';
      menuList.replaceChildren();
      if (chosen) {
        const personal = /@(s\.whatsapp\.net|lid)$/.test(chat.jid);
        if (personal) menuItem('user', 'Dados do contato', () => openContact(chat), 'Categoria, etiquetas e observações');
        menuItem('search', 'Buscar e filtrar', () => { if (conversation.dataset.tools !== 'open') tools.click(); else $('message-search').focus(); }, 'Texto, período e tipo de mídia');
        menuItem('select', 'Selecionar mensagens', () => setSelecting(true), 'Para copiar várias de uma vez');
        menuItem('refresh', 'Atualizar mensagens', () => $('message-type').dispatchEvent(new Event('change')));
        menuItem('copy', personal ? 'Copiar número' : 'Copiar identificador', () => copyText(personal ? friendly(chat.jid) : chat.jid, personal ? 'Número copiado.' : 'Identificador copiado.'));
        menuItem('download', 'Exportar conversa', openExport, 'Texto, Markdown ou JSON');
      }
      if (me && !(chosen && isSelf(chat.jid))) menuItem('user', 'Abrir minha conversa', openSelf, 'Mensagens para você mesmo');
      menuItem('link', 'Associar a um projeto', () => { location.href = '/projects'; });
      menuItem('agent', 'Acesso de agentes', () => { location.href = '/agents'; }, 'Quais agentes leem ou pedem envio aqui');
      document.dispatchEvent(new CustomEvent('conversation-menu', {detail: {chat: chosen ? chat : null, addItem: menuItem}})); // outros módulos (takeover.js) acrescentam itens
      const desktop = window.matchMedia('(min-width: 651px)').matches;
      menu.classList.toggle('as-popover', desktop);
      if (desktop) { const r = more.getBoundingClientRect(); menu.style.top = (r.bottom + 6) + 'px'; menu.style.right = Math.max(8, innerWidth - r.right) + 'px'; }
      else { menu.style.top = ''; menu.style.right = ''; }
      menu.showModal();
    }
    function openExport() {
      menuList.replaceChildren();
      menuItem('back', 'Voltar', openMenu);
      for (const [format, label] of [['txt', 'Texto (.txt)'], ['md', 'Markdown (.md)'], ['json', 'JSON (.json)']]) menuItem('download', label, () => { $('export-format').value = format; $('export-chat').click(); toast('Exportando conversa…'); }, 'Respeita a busca e os filtros atuais');
      menu.showModal();
    }
    more.addEventListener('click', openMenu);

    // --- dados do contato (editar categoria, etiquetas, observações, transcrição automática) ---
    const contact = el('dialog', 'msg-sheet contact-sheet');
    contact.setAttribute('aria-labelledby', 'contact-sheet-title');
    const contactHead = el('div', 'sheet-head');
    const contactWho = el('div');
    const contactTitle = el('strong');
    contactTitle.id = 'contact-sheet-title';
    const contactNumber = el('small');
    contactWho.append(contactTitle, contactNumber);
    const contactClose = iconButton('close', 'Fechar');
    contactHead.append(contactWho, contactClose);
    const form = el('form', 'contact-edit');
    const field = (labelText, control, id) => { control.id = id; const label = el('label', null, labelText); label.htmlFor = id; form.append(label, control); return control; };
    const category = field('Categoria', el('select'), 'contact-category');
    for (const [value, label] of [['unclassified', 'Sem categoria'], ['personal', 'Pessoal'], ['professional', 'Profissional']]) { const o = el('option', null, label); o.value = value; category.append(o); }
    const tags = field('Etiquetas', el('input'), 'contact-tags');
    tags.placeholder = 'Separadas por vírgula (ex.: cliente, urgente)';
    tags.maxLength = 400;
    const notes = field('Observações', el('textarea'), 'contact-notes');
    notes.maxLength = 4000;
    notes.rows = 4;
    const autoLabel = el('label', 'contact-auto-row'), auto = el('input');
    auto.type = 'checkbox';
    autoLabel.append(auto, el('span', null, 'Transcrever automaticamente os novos áudios recebidos'));
    const save = el('button', null, 'Salvar');
    save.type = 'submit';
    const contactNote = el('p', 'sheet-note');
    contactNote.setAttribute('role', 'status');
    form.append(autoLabel, save, contactNote);
    contact.append(el('div', 'sheet-grip'), contactHead, form);
    document.body.append(contact);
    contactClose.addEventListener('click', () => contact.close());
    contact.addEventListener('click', event => { if (event.target === contact) contact.close(); });
    let editing = null, wasAuto = false;
    async function openContact(chat) {
      editing = chat;
      contactTitle.textContent = title.textContent.trim() || friendly(chat.jid);
      contactNumber.textContent = friendly(chat.jid);
      contactNote.textContent = 'Carregando…';
      category.value = 'unclassified'; tags.value = ''; notes.value = ''; auto.checked = false;
      contact.showModal();
      try {
        const response = await fetch('/api/contacts?' + new URLSearchParams({ q: chat.jid.split('@')[0], page: 0 }));
        if (!response.ok) throw new Error();
        const row = ((await response.json()).contacts || []).find(c => c.jid === chat.jid);
        if (row) { category.value = row.category || 'unclassified'; tags.value = row.tags || ''; notes.value = row.notes || ''; auto.checked = !!row.auto_transcribe; }
        wasAuto = auto.checked;
        contactNote.textContent = '';
      } catch (_) { contactNote.textContent = 'Não foi possível carregar os dados salvos. Você ainda pode editar.'; }
    }
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!editing) return;
      if (auto.checked && !wasAuto && !confirm('Ativar transcrição local automática para novos áudios deste contato?')) return;
      save.disabled = true;
      try {
        const response = await fetch('/api/contacts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ chat_jid: editing.jid, category: category.value, tags: tags.value, notes: notes.value, auto_transcribe: auto.checked }) });
        if (!response.ok) throw new Error();
        wasAuto = auto.checked;
        contact.close();
        toast('Dados do contato salvos.');
      } catch (_) { contactNote.textContent = 'Erro ao salvar. Tente de novo.'; }
      finally { save.disabled = false; }
    });

    // --- anexos: prévia com tipo, tamanho e limite; arrastar e soltar; colar imagem ---
    const attachment = $('attachment-input');
    const chip = el('div', 'attach-chip');
    chip.hidden = true;
    const chipKind = el('span', 'attach-kind');
    const chipText = el('div', 'attach-text');
    const chipName = el('strong'), chipMeta = el('small');
    chipText.append(chipName, chipMeta);
    const chipRemove = iconButton('close', 'Remover anexo');
    chip.append(chipKind, chipText, chipRemove);
    $('message-form').before(chip);
    const kindOf = f => /^image\//.test(f.type) || /\.(jpe?g|png|gif|webp)$/i.test(f.name) ? ['Foto', 'image']
      : /^video\//.test(f.type) || /\.(mp4|mov|avi)$/i.test(f.name) ? ['Vídeo', 'video']
      : /^audio\//.test(f.type) || /\.(ogg|mp3|wav|m4a|opus|aac|flac|weba)$/i.test(f.name) ? ['Áudio', 'audio'] : ['Arquivo', 'doc'];
    const sizeOf = n => n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' MB';
    const chipAudio = el('audio', 'attach-audio');
    chipAudio.controls = true;
    chipAudio.preload = 'metadata';
    chipAudio.hidden = true;
    chipText.append(chipAudio);
    let chipUrl = '';
    function renderChip() {
      const file = attachment.files && attachment.files[0];
      chip.hidden = !file;
      if (chipUrl) { chipAudio.pause(); chipAudio.removeAttribute('src'); URL.revokeObjectURL(chipUrl); chipUrl = ''; }
      chipAudio.hidden = true;
      if (typeof updateComposer === 'function') updateComposer();
      if (!file) { input.placeholder = 'Mensagem'; return; }
      const [label, kind] = kindOf(file), tooBig = file.size > 20 * 1024 * 1024;
      if (kind === 'audio' && !tooBig) { chipUrl = URL.createObjectURL(file); chipAudio.src = chipUrl; chipAudio.hidden = false; } // ouvir antes de enviar
      chip.dataset.kind = kind;
      chip.dataset.tone = tooBig ? 'bad' : '';
      chipKind.textContent = label;
      chipName.textContent = /^audio-\d{8}-\d{6}\.\w+$/.test(file.name) ? 'Áudio gravado' : file.name;
      chipMeta.textContent = sizeOf(file.size) + (tooBig ? ' · passa do limite de 20 MB' : kind === 'audio' ? ' · áudio vai sem legenda' : kind === 'doc' ? ' · enviado como documento' : ' · escreva uma legenda se quiser');
      input.placeholder = kind === 'audio' ? 'Áudio não leva legenda' : 'Legenda (opcional)';
    }
    attachment.addEventListener('change', renderChip);
    new MutationObserver(renderChip).observe($('attachment-name'), { childList: true, characterData: true, subtree: true }); // app.js limpa depois do envio
    chipRemove.addEventListener('click', () => { attachment.value = ''; attachment.dispatchEvent(new Event('change')); renderChip(); input.focus(); });
    function takeFile(file) {
      if (!file || attachment.disabled) return;
      const transfer = new DataTransfer();
      transfer.items.add(file);
      attachment.files = transfer.files;
      attachment.dispatchEvent(new Event('change'));
      input.focus();
    }
    conversation.addEventListener('dragover', event => { if (attachment.disabled || ![...(event.dataTransfer?.types || [])].includes('Files')) return; event.preventDefault(); conversation.dataset.drop = 'on'; });
    conversation.addEventListener('dragleave', event => { if (!conversation.contains(event.relatedTarget)) conversation.dataset.drop = ''; });
    conversation.addEventListener('drop', event => { if (attachment.disabled) return; event.preventDefault(); conversation.dataset.drop = ''; takeFile(event.dataTransfer.files[0]); });
    input.addEventListener('paste', event => { const file = [...(event.clipboardData?.files || [])][0]; if (file) { event.preventDefault(); takeFile(file); } });

    // --- gravar áudio: microfone no lugar do enviar quando não há texto nem anexo (como no WhatsApp) ---
    const composer = $('message-form');
    const canRecord = typeof window.MediaRecorder === 'function';
    const mic = iconButton('mic', 'Gravar áudio', 'mic-btn');
    mic.id = 'message-mic';
    send.after(mic);
    const recBar = el('div', 'rec-bar');
    recBar.setAttribute('role', 'group');
    recBar.setAttribute('aria-label', 'Gravando áudio');
    const recCancel = iconButton('trash', 'Descartar gravação', 'rec-cancel');
    const recLive = el('div', 'rec-live');
    const recDot = el('span', 'rec-dot');
    const recTime = el('span', 'rec-time', '0:00');
    recTime.setAttribute('aria-live', 'off');
    recLive.append(recDot, recTime, el('span', 'rec-label', 'Gravando…'));
    const recStop = iconButton('stop', 'Parar e ouvir antes de enviar', 'rec-stop');
    const recSend = iconButton('send', 'Enviar áudio', 'rec-send');
    recBar.append(recCancel, recLive, recStop, recSend);
    composer.append(recBar);
    function updateComposer() {
      const empty = !input.value.trim() && !(attachment.files && attachment.files[0]);
      composer.dataset.mode = canRecord && empty ? 'mic' : 'send';
      mic.disabled = input.disabled;
    }
    input.addEventListener('input', updateComposer);
    composer.addEventListener('submit', () => setTimeout(updateComposer, 0));
    new MutationObserver(updateComposer).observe(input, { attributes: true, attributeFilter: ['disabled'] });
    updateComposer();

    const MAX_REC_MS = 15 * 60 * 1000;
    let rec = null; // { recorder, stream, chunks, started, timer, then, jid }
    const clock = ms => { const s = Math.floor(ms / 1000); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
    function extensionOf(mime) { return /ogg/.test(mime) ? '.ogg' : /mp4|aac|m4a/.test(mime) ? '.m4a' : '.weba'; }
    function endRecording(then) {
      if (!rec) return;
      rec.then = then;
      clearInterval(rec.timer);
      if (rec.recorder.state !== 'inactive') rec.recorder.stop(); else finish();
    }
    function finish() {
      const current = rec;
      rec = null;
      for (const track of current.stream.getTracks()) track.stop();
      composer.dataset.rec = '';
      updateComposer();
      if (current.then === 'discard') { input.focus(); return; }
      if (savedChat()?.jid !== current.jid) { toast('Gravação descartada: você trocou de conversa.'); return; }
      const elapsed = Date.now() - current.started;
      const mime = current.recorder.mimeType || current.chunks[0]?.type || 'audio/webm';
      const blob = new Blob(current.chunks, { type: mime });
      if (elapsed < 1000 || !blob.size) { toast('Áudio muito curto. Segure um pouco mais.'); return; }
      const stamp = new Date().toISOString().slice(0, 19).replace(/[-:]/g, '').replace('T', '-');
      takeFile(new File([blob], 'audio-' + stamp + extensionOf(mime), { type: mime.split(';')[0] }));
      if (current.then === 'send') { input.value = ''; composer.requestSubmit(); } // app.js confirma o destinatário antes de enviar
    }
    async function startRecording() {
      if (rec || input.disabled) return;
      if (!navigator.mediaDevices?.getUserMedia) { toast('Gravar áudio exige conexão segura (HTTPS ou localhost).'); return; }
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
      catch (error) { toast(error?.name === 'NotAllowedError' ? 'Permita o microfone no navegador para gravar.' : 'Nenhum microfone disponível.'); return; }
      const type = ['audio/ogg;codecs=opus', 'audio/webm;codecs=opus', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported?.(t));
      let recorder;
      try { recorder = new MediaRecorder(stream, type ? { mimeType: type, audioBitsPerSecond: 48000 } : undefined); }
      catch (_) { for (const track of stream.getTracks()) track.stop(); toast('Este navegador não grava áudio.'); return; }
      const session = { recorder, stream, chunks: [], started: Date.now(), timer: 0, then: 'discard', jid: savedChat()?.jid };
      rec = session;
      recorder.addEventListener('dataavailable', event => { if (event.data?.size) session.chunks.push(event.data); });
      recorder.addEventListener('stop', () => { if (rec === session) finish(); });
      recorder.start(250);
      recTime.textContent = '0:00';
      composer.dataset.rec = 'on';
      session.timer = setInterval(() => {
        const elapsed = Date.now() - session.started;
        recTime.textContent = clock(elapsed);
        if (elapsed >= MAX_REC_MS) { endRecording('review'); toast('Limite de 15 minutos. Ouça e envie.'); }
      }, 250);
      recSend.focus();
    }
    mic.addEventListener('click', startRecording);
    recCancel.addEventListener('click', () => endRecording('discard'));
    recStop.addEventListener('click', () => endRecording('review'));
    recSend.addEventListener('click', () => endRecording('send'));
    document.addEventListener('keydown', event => { if (rec && event.key === 'Escape') endRecording('discard'); });
    new MutationObserver(() => { if (rec && savedChat()?.jid !== rec.jid) { endRecording('discard'); toast('Gravação descartada: você trocou de conversa.'); } }).observe(title, { childList: true, characterData: true, subtree: true });
    addEventListener('pagehide', () => endRecording('discard'));

    // --- folha da mensagem (tocar para abrir) ---
    const sheet = el('dialog', 'msg-sheet');
    sheet.setAttribute('aria-labelledby', 'msg-sheet-title');
    const sheetHead = el('div', 'sheet-head');
    const sheetWho = el('div');
    const sheetTitle = el('strong', null, '');
    sheetTitle.id = 'msg-sheet-title';
    const sheetWhen = el('small');
    sheetWho.append(sheetTitle, sheetWhen);
    const sheetClose = iconButton('close', 'Fechar');
    sheetHead.append(sheetWho, sheetClose);
    const sheetBody = el('div', 'sheet-body');
    const sheetActions = el('div', 'sheet-actions');
    const sheetNote = el('p', 'sheet-note');
    sheetNote.setAttribute('role', 'status');
    sheet.append(el('div', 'sheet-grip'), sheetHead, sheetBody, sheetActions, sheetNote);
    document.body.append(sheet);
    sheetClose.addEventListener('click', () => sheet.close());
    sheet.addEventListener('click', event => { if (event.target === sheet) sheet.close(); }); // toque fora fecha

    function action(name, label, handler) {
      const b = el('button', 'sheet-action');
      b.type = 'button';
      b.append(icon(name), el('span', null, label));
      b.addEventListener('click', handler);
      sheetActions.append(b);
    }
    function openSheet(item) {
      const from = item.querySelector(':scope > strong');
      const body = item.querySelector(':scope > p');
      const media = item.querySelector('.message-media');
      const img = media && media.querySelector('img');
      const link = media && (media.querySelector('a[href*="/api/media"]') || null);
      const mediaUrl = img ? img.src : media ? (media.querySelector('video, audio')?.currentSrc || link?.href || '') : '';
      sheetTitle.textContent = item.classList.contains('sent') ? (item.classList.contains('by-agent') && from ? from.textContent : 'Você') : (from ? from.textContent : 'Mensagem');
      sheetWhen.textContent = item.dataset.full || '';
      sheetBody.replaceChildren();
      sheetActions.replaceChildren();
      sheetNote.textContent = '';
      if (img && img.naturalWidth) {
        const preview = el('img', 'sheet-preview');
        preview.src = img.src;
        preview.alt = img.alt || 'Imagem';
        preview.addEventListener('click', () => { sheet.close(); openViewer(img, item); });
        sheetBody.append(preview);
      }
      const quote = item.querySelector(':scope > blockquote');
      if (quote) sheetBody.append(el('blockquote', 'sheet-quote', quote.textContent));
      const content = body ? body.textContent : '';
      if (content) sheetBody.append(el('p', 'sheet-text', content));
      const transcript = media && media.querySelector('.transcription p');
      if (transcript && transcript.textContent) sheetBody.append(el('p', 'sheet-transcript', transcript.textContent));
      if (!sheetBody.children.length) sheetBody.append(el('p', 'sheet-empty', media ? 'Mensagem de mídia.' : 'Mensagem sem texto.'));

      if (content) action('copy', 'Copiar texto', async () => {
        try { await navigator.clipboard.writeText(content); sheetNote.textContent = 'Texto copiado.'; }
        catch (_) { sheetNote.textContent = 'Não foi possível copiar. Selecione o texto acima.'; }
      });
      if (img && img.naturalWidth) action('image', 'Ver imagem', () => { sheet.close(); openViewer(img, item); });
      const transcribe = media && media.querySelector('.transcription button:not([hidden])');
      if (transcribe) action('mic', transcribe.textContent, () => { transcribe.click(); sheetNote.textContent = 'Transcrição solicitada. O texto aparece na conversa.'; });
      if (mediaUrl) action('download', 'Baixar arquivo', () => { const a = el('a'); a.href = mediaUrl.replace('&format=mp3', ''); a.download = ''; document.body.append(a); a.click(); a.remove(); });
      action('select', 'Selecionar', () => { sheet.close(); setSelecting(true); if (!item.querySelector('.message-select:checked')) toggle(item); });
      sheet.showModal();
    }

    // --- imagem em tela cheia ---
    const viewer = el('dialog', 'media-viewer');
    viewer.setAttribute('aria-label', 'Imagem em tela cheia');
    const viewerBar = el('div', 'viewer-bar');
    const viewerClose = iconButton('close', 'Fechar imagem');
    const viewerInfo = el('div', 'viewer-info');
    const viewerWho = el('strong'), viewerWhen = el('small');
    viewerInfo.append(viewerWho, viewerWhen);
    const viewerDownload = el('a', 'icon-btn');
    viewerDownload.setAttribute('aria-label', 'Baixar imagem');
    viewerDownload.title = 'Baixar imagem';
    viewerDownload.download = '';
    viewerDownload.append(icon('download'));
    viewerBar.append(viewerClose, viewerInfo, viewerDownload);
    const stage = el('div', 'viewer-stage');
    const big = el('img');
    big.alt = '';
    stage.append(big);
    viewer.append(viewerBar, stage);
    document.body.append(viewer);
    viewerClose.addEventListener('click', () => viewer.close());
    stage.addEventListener('click', event => { if (event.target === big) viewer.classList.toggle('zoomed'); else viewer.close(); });
    function openViewer(img, item) {
      const from = item.querySelector(':scope > strong');
      big.src = img.src;
      big.alt = img.alt || 'Imagem';
      viewerDownload.href = img.src;
      viewerWho.textContent = item.classList.contains('sent') ? 'Você' : (from ? from.textContent : 'Imagem');
      viewerWhen.textContent = item.dataset.full || '';
      viewer.classList.remove('zoomed');
      viewer.showModal();
    }

    // --- toques: tocar abre, segurar (ou botão direito) seleciona, imagem abre em tela cheia ---
    let pressTimer = 0, pressed = false;
    messages.addEventListener('click', event => {
      const item = event.target.closest('.message');
      if (!item) return;
      if (pressed) { pressed = false; return; }
      if (event.target.closest('a, button, audio, video, input, canvas, .transcription')) return;
      if (view.dataset.select === 'on') { toggle(item); return; }
      const img = event.target.closest('.message-media img');
      if (img && img.naturalWidth) { openViewer(img, item); return; }
      if (String(window.getSelection()).trim()) return; // estava selecionando texto
      openSheet(item);
    });
    messages.addEventListener('keydown', event => {
      const item = event.target;
      if (!item.classList || !item.classList.contains('message') || (event.key !== 'Enter' && event.key !== ' ')) return;
      event.preventDefault();
      if (view.dataset.select === 'on') toggle(item); else openSheet(item);
    });
    messages.addEventListener('contextmenu', event => {
      const item = event.target.closest('.message');
      if (!item || event.target.closest('a, img, video, audio')) return;
      event.preventDefault();
      setSelecting(true);
      toggle(item);
    });
    messages.addEventListener('touchstart', event => {
      const item = event.target.closest('.message');
      if (!item || event.touches.length !== 1) return;
      pressTimer = setTimeout(() => { pressed = true; setSelecting(true); toggle(item); if (navigator.vibrate) navigator.vibrate(15); }, 480);
    }, { passive: true });
    for (const type of ['touchend', 'touchmove', 'touchcancel']) messages.addEventListener(type, () => clearTimeout(pressTimer), { passive: true });

    // --- mobile: lista OU conversa ---
    const saved = savedChat();
    view.dataset.pane = saved && saved.jid ? 'chat' : 'list';
    list.addEventListener('click', event => {
      if (!event.target.closest('.chat-row')) return;
      view.dataset.pane = 'chat';
      setSelecting(false);
      markActive();
      syncHeader();
    });
    back.addEventListener('click', () => { view.dataset.pane = 'list'; setSelecting(false); });

    syncHeader();
    decorateRows();
    decorateMessages();
  }

  // ---------- configurações ----------
  function initSettings() {
    const view = $('settings-view');
    if (!view || view.hidden) return;
    for (const input of view.querySelectorAll('input[type=password]')) {
      const wrap = el('div', 'password-wrap');
      input.replaceWith(wrap);
      const toggle = el('button', 'reveal', 'Mostrar');
      toggle.type = 'button';
      toggle.setAttribute('aria-controls', input.id);
      toggle.addEventListener('click', () => {
        const reveal = input.type === 'password';
        input.type = reveal ? 'text' : 'password';
        toggle.textContent = reveal ? 'Ocultar' : 'Mostrar';
      });
      wrap.append(input, toggle);
    }
    const fresh = $('new-password'), confirmation = $('confirm-password');
    if (!fresh || !confirmation) return;
    const need = Number(fresh.minLength) > 0 ? Number(fresh.minLength) : 16;
    const lengthHint = el('p', 'field-hint'), matchHint = el('p', 'field-hint');
    lengthHint.id = 'new-password-hint';
    matchHint.id = 'confirm-password-hint';
    lengthHint.setAttribute('aria-live', 'polite');
    matchHint.setAttribute('aria-live', 'polite');
    fresh.setAttribute('aria-describedby', lengthHint.id);
    confirmation.setAttribute('aria-describedby', matchHint.id);
    fresh.closest('.password-wrap').after(lengthHint);
    confirmation.closest('.password-wrap').after(matchHint);
    function check() {
      const n = fresh.value.length;
      lengthHint.dataset.tone = !n ? '' : n >= need ? 'ok' : 'bad';
      lengthHint.textContent = !n ? 'Mínimo de ' + need + ' caracteres.' : n >= need ? 'Tamanho ok (' + n + ' caracteres).' : n + ' de ' + need + ' caracteres.';
      const c = confirmation.value;
      matchHint.dataset.tone = !c ? '' : c === fresh.value ? 'ok' : 'bad';
      matchHint.textContent = !c ? ' ' : c === fresh.value ? 'As senhas coincidem.' : 'As senhas ainda não coincidem.';
    }
    fresh.addEventListener('input', check);
    confirmation.addEventListener('input', check);
    $('password-form').addEventListener('reset', () => setTimeout(check));
    check();
  }

  window.managerUi = { initials, hue, friendly }; // usados também pelos cartões de projeto (catalog.js)
  initChats();
  initSettings();
})();
