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
    filter: 'M4 6h16v2H4zm3 5h10v2H7zm3 5h4v2h-4z',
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
    head.prepend(identity, tools, selectBar);

    // "Selecionar" também nas ações do desktop
    const selectStart = el('button', 'quiet', 'Selecionar');
    selectStart.type = 'button';
    $('copy-messages').before(selectStart);

    function syncHeader() {
      const name = title.textContent.trim(), chat = savedChat();
      const chosen = chat && chat.jid && name !== 'Selecione uma conversa';
      avatar.textContent = chosen ? initials(name) : '▤';
      avatar.style.setProperty('--h', chosen ? hue(chat.jid) : 150);
      sub.textContent = chosen ? friendly(chat.jid) : 'Escolha uma conversa na lista';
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
      markActive();
    }
    new MutationObserver(decorateRows).observe(list, { childList: true });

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
