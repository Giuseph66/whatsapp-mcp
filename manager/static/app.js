// A renderização da Visão geral vive em overview.js (window.refreshOverview).
async function refresh() {
  if (window.refreshOverview) return window.refreshOverview();
}

async function finishPageLoading(initialLoad) {
  try {
    await initialLoad;
  } finally {
    const skeleton = document.getElementById('page-skeleton');
    skeleton.hidden = true;
    skeleton.parentElement.setAttribute('aria-busy', 'false');
  }
}

if (location.pathname !== '/schedules') {
  const routes = new Map([
    ['/contacts', () => window.initCatalog('contacts')],
    ['/groups', () => window.initCatalog('groups')],
    ['/projects', () => window.initCatalog('projects')],
    ['/transcriptions', initTranscriptions],
    ['/settings', initSettings],
    ['/approvals', initApprovals],
    ['/activity', initActivity],
    ['/agents', initAgents],
    ['/chats', initChats],
  ]);
  const init = routes.get(location.pathname);
  const page = init ? location.pathname.slice(1) : 'overview';
  document.getElementById(init ? page + '-view' : page).hidden = false;
  document.getElementById('nav-' + page).setAttribute('aria-current', 'page');
  if (init) {
    finishPageLoading(init());
  } else {
    document.getElementById('chart-period').addEventListener('change', refresh);
    finishPageLoading(refresh());
    setInterval(refresh, 15000);
  }
}

document.getElementById('reconnect').addEventListener('click', async () => {
  const message = document.getElementById('pairing-message');
  try {
    const response = await fetch('/api/reconnect', {method: 'POST'});
    message.textContent = response.ok ? 'Solicitação enviada. Aguarde o código.' : 'Não foi possível iniciar a conexão.';
    setTimeout(refresh, 1500);
  } catch (_) { message.textContent = 'Bridge indisponível.'; }
});

function initChats() {
  document.title = 'Conversas · WhatsApp MCP Manager';
  let chatPage = 0, messagePage = 0, currentChat = null, chatTimer, messageTimer, messageRequest = 0, renderedChat = ''; const selected = new Map();
  const list = document.getElementById('chat-list'), messages = document.getElementById('conversation-messages');
  const chatSearch = document.getElementById('chat-search'), messageSearch = document.getElementById('message-search');
  async function fetchJson(url) {
    const response = await fetch(url);
    if (response.status === 401) { location.reload(); throw Error(); }
    if (!response.ok) throw Error();
    return response.json();
  }
  async function loadChats() {
    try {
      const data = await fetchJson('/api/chats?' + new URLSearchParams({q: chatSearch.value, page: chatPage, kind: (() => { try { return localStorage.getItem('chatListKind') || 'direct'; } catch (_) { return 'direct'; } })()})); // seletor Conversas/Grupos (views.js)
      list.replaceChildren();
      if (!data.chats.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhuma conversa encontrada.'; list.append(p); }
      for (const chat of data.chats) {
        const button = document.createElement('button'); button.className = 'chat-row'; button.dataset.time = chat.last_message_time || ''; // views.js mostra a hora
        const name = document.createElement('strong'), jid = document.createElement('small');
        name.textContent = chat.name || chat.jid; jid.textContent = chat.jid;
        button.append(name, jid); button.addEventListener('click', () => {
          currentChat = chat; selected.clear(); document.getElementById('copy-messages').disabled = true; for (const id of ['message-after','message-before','message-type']) { document.getElementById(id).value = ''; document.getElementById(id).disabled = false; } document.getElementById('export-chat').disabled = false; try { localStorage.setItem('selectedChat', JSON.stringify({jid: chat.jid, name: chat.name})); } catch (_) {} messagePage = 0; messageSearch.value = ''; messageSearch.disabled = false; document.getElementById('message-input').disabled = false; document.getElementById('message-send').disabled = false; document.getElementById('attachment-input').disabled = false; document.getElementById('attachment-input').value = ''; document.getElementById('attachment-name').textContent = '';  document.getElementById('message-feedback').textContent = ''; 
          document.getElementById('chat-title').textContent = chat.name || chat.jid; loadMessages();
        }); list.append(button);
      }
      document.getElementById('chats-prev').disabled = chatPage === 0;
      document.getElementById('chats-next').disabled = data.chats.length < 50;
    } catch (_) { list.textContent = 'Não foi possível carregar as conversas.'; }
  }
  async function loadMessages() {
    if (!currentChat) return;
    const requestedChat = currentChat.jid, requestNumber = ++messageRequest;
    try {
      const data = await fetchJson('/api/messages?' + messageParams(requestedChat, messagePage));
      if (!currentChat || currentChat.jid !== requestedChat || requestNumber !== messageRequest) return;
      const previousTop = messages.scrollTop, previousMax = Math.max(0, messages.scrollHeight - messages.clientHeight);
      const preserveScroll = renderedChat === requestedChat && previousMax - previousTop > 48;
      messages.replaceChildren();
      if (!data.messages.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhuma mensagem encontrada.'; messages.append(p); }
      for (const msg of data.messages.reverse()) {
        const item = document.createElement('article'); item.className = 'message' + (msg.is_from_me ? ' sent' : '');
        const from = document.createElement('strong'), body = document.createElement('p'), date = document.createElement('small');
        const choice = document.createElement('input'); choice.type = 'checkbox'; choice.className = 'message-select'; choice.setAttribute('aria-label', 'Selecionar mensagem'); choice.checked = selected.has(msg.id);
        choice.addEventListener('change', () => { if (choice.checked) selected.set(msg.id, `[${msg.timestamp}] ${msg.is_from_me ? 'Você' : (msg.sender || '')}: ${msg.content || '[' + (msg.media_type || 'conteúdo indisponível') + ']'}`); else selected.delete(msg.id); document.getElementById('copy-messages').disabled = selected.size === 0; });
        item.append(choice);
        from.textContent = msg.agent_name ? 'Agente · ' + msg.agent_name : msg.is_from_me ? 'Você' : (msg.sender || 'Remetente desconhecido');
        body.textContent = msg.content || (msg.media_type ? '' : '[Conteúdo indisponível]');
        if (msg.quoted_message_id) { const quote = document.createElement('blockquote'); quote.textContent = msg.quoted_content || 'Mensagem citada indisponível'; item.append(quote); }
        const time = new Date(msg.timestamp); date.textContent = Number.isNaN(time.getTime()) ? (msg.timestamp || '') : time.toLocaleString('pt-BR'); item.append(from, body, date); window.appendWhatsAppMedia(item, msg, requestedChat); messages.append(item);
      }
      document.getElementById('messages-prev').disabled = messagePage === 0;
      document.getElementById('messages-next').disabled = data.messages.length < 50;
      messages.scrollTop = preserveScroll
        ? Math.min(previousTop, Math.max(0, messages.scrollHeight - messages.clientHeight))
        : messages.scrollHeight;
      renderedChat = requestedChat;
    } catch (_) { messages.textContent = 'Não foi possível carregar as mensagens.'; }
  }
  function messageParams(jid, page) {
    return new URLSearchParams({chat_jid: jid, q: messageSearch.value, page, after: document.getElementById('message-after').value, before: document.getElementById('message-before').value, type: document.getElementById('message-type').value});
  }
  for (const id of ['message-after','message-before','message-type']) document.getElementById(id).addEventListener('change', () => {messagePage=0;loadMessages();});
  document.getElementById('copy-messages').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText([...selected.values()].join('\n')); document.getElementById('message-feedback').textContent='Mensagens copiadas.'; }
    catch (_) { document.getElementById('message-feedback').textContent='Não foi possível copiar as mensagens.'; }
  });
  document.getElementById('export-chat').addEventListener('click', async () => {
    if (!currentChat) return;
    const params=messageParams(currentChat.jid,0), format=document.getElementById('export-format').value; params.set('format',format);
    try { const response=await fetch('/api/chats/export?'+params); if (!response.ok) {const data=await response.json(); throw Error(data.error || 'Erro ao exportar.');} const url=URL.createObjectURL(await response.blob()), link=document.createElement('a');link.href=url;link.download='conversa.'+format;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000); }
    catch (error) { document.getElementById('message-feedback').textContent=error.message || 'Erro ao exportar.'; }
  });
  chatSearch.addEventListener('input', () => { clearTimeout(chatTimer); chatTimer = setTimeout(() => {chatPage = 0; loadChats();}, 250); });
  messageSearch.addEventListener('input', () => { clearTimeout(messageTimer); messageTimer = setTimeout(() => {messagePage = 0; loadMessages();}, 250); });
  document.getElementById('chats-prev').addEventListener('click', () => { if (chatPage > 0) { chatPage--; loadChats(); } });
  document.getElementById('chats-next').addEventListener('click', () => { chatPage++; loadChats(); });
  document.getElementById('messages-prev').addEventListener('click', () => { if (messagePage > 0) { messagePage--; loadMessages(); } });
  document.getElementById('messages-next').addEventListener('click', () => { messagePage++; loadMessages(); });
  const attachment = document.getElementById('attachment-input');
  attachment.addEventListener('change', () => { document.getElementById('attachment-name').textContent = attachment.files[0] ? 'Anexo: ' + attachment.files[0].name : ''; });
  document.getElementById('message-form').addEventListener('submit', async event => {
    event.preventDefault(); if (!currentChat) return;
    const input = document.getElementById('message-input'), button = document.getElementById('message-send'), feedback = document.getElementById('message-feedback');
    const content = input.value, file = attachment.files[0], target = currentChat;
    if (!content.trim() && !file) return;
    if (file && file.size > 20 * 1024 * 1024) { feedback.textContent = 'O anexo excede 20 MiB.'; return; }
    if (file && /\.(ogg|mp3|wav|m4a|opus|aac|flac|weba)$/i.test(file.name) && content.trim()) { feedback.textContent = 'Áudios não aceitam legenda; envie o texto separadamente.'; return; }
    if (!confirm('Enviar para ' + (target.name || target.jid) + '?')) return;
    button.disabled = true; feedback.textContent = 'Enviando…';
    try {
      let response;
      if (file) { const data = new FormData(); data.append('chat_jid', target.jid); data.append('message', content); data.append('file', file); response = await fetch('/api/attachments/send', {method: 'POST', body: data}); }
      else response = await fetch('/api/messages/send', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({chat_jid: target.jid, message: content})});
      if (!response.ok) { const data = await response.json().catch(() => ({})); feedback.textContent = data.error || 'Não foi possível iniciar o envio.'; return; }
      const data = await response.json();
      if (data.status === 'sent') { input.value = ''; attachment.value = ''; document.getElementById('attachment-name').textContent = ''; feedback.textContent = 'Mensagem enviada.'; if (currentChat?.jid === target.jid) loadMessages(); }
      else feedback.textContent = 'Resultado incerto. Verifique no WhatsApp antes de tentar novamente.';
    } catch (_) { feedback.textContent = 'Resultado incerto. Verifique no WhatsApp antes de tentar novamente.'; }
    finally { button.disabled = false; }
  });
  let initialMessages;
  try {
    const saved = JSON.parse(localStorage.getItem('selectedChat') || 'null');
    if (saved && typeof saved.jid === 'string' && saved.jid.length <= 120 && (!saved.name || typeof saved.name === 'string')) {
      currentChat = saved; messageSearch.disabled = false;
      document.getElementById('chat-title').textContent = saved.name && saved.name !== saved.jid ? saved.name : saved.jid.split('@')[0];
      document.getElementById('message-input').disabled = false; document.getElementById('message-send').disabled = false; attachment.disabled = false; document.getElementById('export-chat').disabled = false; for (const id of ['message-after','message-before','message-type']) document.getElementById(id).disabled = false;
      initialMessages = (async () => {
        try {
          const params = new URLSearchParams({q: saved.jid, kind: saved.jid.endsWith('@g.us') ? 'group' : 'direct'});
          const data = await fetchJson('/api/chats?' + params);
          const chat = data.chats.find(item => item.jid === saved.jid);
          if (chat) {
            currentChat = chat;
            document.getElementById('chat-title').textContent = chat.name || chat.jid.split('@')[0];
            localStorage.setItem('selectedChat', JSON.stringify({jid: chat.jid, name: chat.name}));
          }
        } catch (_) {}
        await loadMessages();
      })();
    }
  } catch (_) {}
  return Promise.all([loadChats(), initialMessages]);
}

function initAgents() {
  document.title = 'Agentes · WhatsApp MCP Manager';
  const list = document.getElementById('agent-list'), error = document.getElementById('agent-error');
  const result = document.getElementById('token-result'), token = document.getElementById('agent-token');
  function showError(message) { error.textContent = message; error.hidden = false; }
  function showToken(value) { token.textContent = value; result.hidden = false; window.scrollTo(0, 0); }
  async function request(url, body) {
    const response = await fetch(url, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    if (response.status === 401) { location.reload(); throw Error('Sessão expirada'); }
    if (!response.ok) throw Error('Não foi possível concluir a operação.');
    return response.status === 204 ? null : response.json();
  }
  const openAgents = new Set();
  async function load() {
    try {
      const data = await request('/api/agents'); list.replaceChildren();
      if (!data.agents.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhum agente cadastrado.'; list.append(p); }
      for (const agent of data.agents) {
        const item = document.createElement('section'); item.className = 'agent-item';
        const header = document.createElement('div'); header.className = 'agent-header';
        const title = document.createElement('div'), name = document.createElement('h2'), id = document.createElement('small');
        name.textContent = agent.name; id.textContent = agent.id + (!agent.active ? ' · Revogado' : agent.paused ? ' · Pausado' : ' · Ativo'); title.append(name, id); header.append(title);
        if (agent.active) {
          for (const [label, action] of [[agent.paused ? 'Reativar acesso' : 'Pausar acesso', agent.paused ? 'resume' : 'pause'], ['Renovar token', 'rotate'], ['Revogar agente', 'revoke']]) {
            const button = document.createElement('button'); button.className = action === 'resume' ? '' : 'quiet'; button.textContent = label;
            button.addEventListener('click', async () => {
              if (action !== 'pause' && action !== 'resume' && !confirm(action === 'revoke' ? 'Revogar o acesso deste agente?' : 'Renovar o token e invalidar o anterior?')) return;
              try { const data = await request('/api/agents/' + encodeURIComponent(agent.id) + '/' + action, {}); if (data?.token) showToken(data.token); await load(); } catch (e) { showError(e.message); }
            }); header.append(button);
          }
        }
        const grants = data.grants.filter(g => g.agent_id === agent.id);
        const toolsId = 'agent-tools-' + agent.id, toolsLabel = grants.length + (grants.length === 1 ? ' ferramenta' : ' ferramentas');
        const toggle = document.createElement('button'), body = document.createElement('div');
        toggle.className = 'quiet'; toggle.setAttribute('aria-controls', toolsId); body.id = toolsId;
        const setOpen = open => { if (open) openAgents.add(agent.id); else openAgents.delete(agent.id); body.hidden = !open; toggle.setAttribute('aria-expanded', String(open)); toggle.textContent = toolsLabel + (open ? ' ▴' : ' ▾'); };
        toggle.addEventListener('click', () => setOpen(body.hidden));
        setOpen(openAgents.has(agent.id));
        header.insertBefore(toggle, title.nextSibling);
        item.append(header, body);
        const grantList = document.createElement('div'); grantList.className = 'grant-list';
        if (!grants.length) { const p = document.createElement('p'); p.className = 'muted'; p.textContent = 'Nenhuma conversa autorizada.'; grantList.append(p); }
        for (const grant of grants) {
          const row = document.createElement('div'), label = document.createElement('span');
          label.textContent = grant.chat_jid + ' · ' + (grant.permission === 'read_contacts' ? 'Consultar contato' : grant.permission === 'read_groups' ? 'Consultar grupo' : grant.permission === 'read_chats' ? 'Ver conversa' : grant.permission === 'read_messages' ? 'Ler mensagens' : grant.permission === 'read_media' ? 'Acessar mídias' : grant.permission === 'transcribe_audio' ? 'Transcrever áudios' : ({send_text: 'Solicitar texto', send_image: 'Solicitar imagem', send_audio: 'Solicitar áudio', send_video: 'Solicitar vídeo', send_document: 'Solicitar documento'}[grant.permission] || grant.permission)); row.append(label);
          if (agent.active) { const remove = document.createElement('button'); remove.className = 'quiet'; remove.textContent = 'Remover'; remove.addEventListener('click', async () => { try { await request('/api/agents/' + encodeURIComponent(agent.id) + '/ungrant', grant); await load(); } catch (e) { showError(e.message); } }); row.append(remove); }
          grantList.append(row);
        }
        body.append(grantList);
        if (agent.active) {
          const form = document.createElement('form'); form.className = 'grant-form';
          const input = document.createElement('input'); input.placeholder = 'JID da conversa'; input.setAttribute('aria-label', 'JID da conversa'); input.required = true;
          const select = document.createElement('select'); select.setAttribute('aria-label', 'Permissão');
          for (const [value, label] of [['read_contacts', 'Consultar contato'], ['read_groups', 'Consultar grupo'], ['read_chats', 'Ver conversa'], ['read_messages', 'Ler mensagens'], ['read_media', 'Acessar mídias'], ['transcribe_audio', 'Transcrever áudios'], ['send_text', 'Solicitar texto'], ['send_image', 'Solicitar imagem'], ['send_audio', 'Solicitar áudio'], ['send_video', 'Solicitar vídeo'], ['send_document', 'Solicitar documento']]) { const option = document.createElement('option'); option.value = value; option.textContent = label; select.append(option); }
          const button = document.createElement('button'); button.textContent = 'Autorizar'; button.type = 'submit'; form.append(input, select, button);
          form.addEventListener('submit', async event => { event.preventDefault(); try { await request('/api/agents/' + encodeURIComponent(agent.id) + '/grant', {permission: select.value, chat_jid: input.value.trim()}); await load(); } catch (e) { showError(e.message); } });
          body.append(form);
        }
        list.append(item);
      }
    } catch (e) { showError(e.message); }
  }
  document.getElementById('hide-token').addEventListener('click', () => { token.textContent = ''; result.hidden = true; });
  document.getElementById('agent-form').addEventListener('submit', async event => {
    event.preventDefault(); error.hidden = true;
    try { const data = await request('/api/agents', {name: document.getElementById('agent-name').value}); document.getElementById('agent-name').value = ''; showToken(data.token); await load(); } catch (e) { showError(e.message); }
  });
  return load();
}

function initActivity() {
  document.title = 'Atividades · WhatsApp MCP Manager';
  const calls = document.getElementById('audit-calls'), admin = document.getElementById('audit-admin');
  function render(container, rows, text) {
    container.replaceChildren();
    if (!rows.length) { const empty = document.createElement('p'); empty.className = 'empty'; empty.textContent = 'Nenhuma atividade encontrada.'; container.append(empty); return; }
    for (const row of rows) { const item = document.createElement('article'), title = document.createElement('strong'), detail = document.createElement('p'); item.className = 'audit-row'; const parts = text(row); title.textContent = parts[0]; detail.textContent = parts[1]; item.append(title, detail); container.append(item); }
  }
  async function load() {
    const params = new URLSearchParams({agent_id: document.getElementById('audit-agent').value, tool: document.getElementById('audit-tool').value, status: document.getElementById('audit-status').value});
    try {
      const response = await fetch('/api/activity?' + params); if (response.status === 401) { location.reload(); return; } if (!response.ok) throw Error();
      const data = await response.json();
      render(calls, data.calls, r => [r.tool + ' · ' + r.status, [r.occurred_at, r.agent_id || 'Agente não autenticado', r.chat_jid || '', r.result_count + ' mensagens', r.new_unique_count + ' novas', r.duration_ms + ' ms'].filter(Boolean).join('  ·  ')]);
      render(admin, data.admin, r => [r.action + ' · ' + r.status, [r.occurred_at, r.target || '', r.permission || '', r.chat_jid || ''].filter(Boolean).join('  ·  ')]);
    } catch (_) { calls.textContent = 'Não foi possível carregar as atividades.'; }
  }
  document.getElementById('audit-search').addEventListener('click', load);
  return load();
}

function initApprovals() {
  document.title = 'Aprovações · WhatsApp MCP Manager';
  const pending = document.getElementById('approval-list');
  const tabs = document.createElement('div'); tabs.className = 'approval-tabs';
  tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', 'Aprovações');
  pending.before(tabs);
  const sections = [
    ['aguardando', 'Aguardando envio', 'Envios aguardando aprovação', pending],
    ['acesso', 'Pedidos de acesso', 'Pedidos de acesso por conversa'],
    ['enviados', 'Enviados', 'Mensagens enviadas'],
    ['outros', 'Outros', 'Outros resultados'],
  ].map(([id, label, title, list]) => {
    const tab = document.createElement('button'); tab.type = 'button'; tab.id = 'approval-tab-' + id;
    tab.setAttribute('role', 'tab'); tab.textContent = label;
    const panel = document.createElement('section'); panel.id = 'approval-panel-' + id;
    panel.setAttribute('role', 'tabpanel'); panel.setAttribute('aria-labelledby', tab.id);
    tab.setAttribute('aria-controls', panel.id); tabs.append(tab);
    const heading = document.createElement('h2'); heading.className = 'approval-heading'; heading.textContent = title;
    if (!list) {
      list = document.createElement('div'); list.className = 'agent-list';
      const loading = document.createElement('p'); loading.className = 'empty'; loading.textContent = 'Carregando…'; list.append(loading);
    }
    panel.append(heading, list); document.getElementById('approvals-view').append(panel);
    return {id, tab, panel, list};
  });
  function select(index, focus = false) {
    sections.forEach(({tab, panel}, i) => {
      tab.setAttribute('aria-selected', i === index); tab.tabIndex = i === index ? 0 : -1; panel.hidden = i !== index;
    });
    history.replaceState(history.state, '', '#' + sections[index].id);
    if (focus) sections[index].tab.focus();
  }
  sections.forEach(({tab}, index) => {
    tab.addEventListener('click', () => select(index));
    tab.addEventListener('keydown', event => {
      const total = sections.length;
      const next = {ArrowLeft: (index + total - 1) % total, ArrowRight: (index + 1) % total, Home: 0, End: total - 1}[event.key];
      if (next === undefined) return;
      event.preventDefault(); select(next, true);
    });
  });
  select(Math.max(0, sections.findIndex(({id}) => location.hash === '#' + id)));
  const sendSections = [sections[0], sections[2], sections[3]];
  const states = {pending: 'Aguardando aprovação', sent: 'Enviado', sending: 'Enviando…', rejected: 'Recusado', unknown: 'Resultado incerto'};
  let loading = false, busy = false, snapshot;
  async function load() {
    if (loading || busy) return;
    loading = true;
    try {
      const response = await fetch('/api/approvals'); if (response.status === 401) { location.reload(); return; } if (!response.ok) throw Error();
      const data = await response.json();
      const nextSnapshot = JSON.stringify(data.requests);
      if (nextSnapshot === snapshot) return;
      snapshot = nextSnapshot;
      const rows = {aguardando: [], enviados: [], outros: []};
      for (const req of data.requests) rows[req.status === 'pending' ? 'aguardando' : req.status === 'sent' ? 'enviados' : 'outros'].push(req);
      const pendingCount = rows.aguardando.length;
      sections[0].tab.textContent = pendingCount ? `Aguardando envio (${pendingCount})` : 'Aguardando envio';
      const empty = {aguardando: 'Nenhum envio aguardando aprovação.', enviados: 'Nenhuma mensagem enviada.', outros: 'Nenhum outro resultado de envio.'};
      for (const {id, list} of sendSections) {
        list.replaceChildren();
        if (!rows[id].length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = empty[id]; list.append(p); }
        for (const req of rows[id]) list.append(renderRequest(req));
      }
    } catch (_) {
      snapshot = undefined;
      for (const {list} of sendSections) list.textContent = 'Não foi possível carregar os envios.';
    } finally { loading = false; }
  }
  function renderRequest(req) {
    const tone = req.failure ? 'bad' : {pending: 'warn', sent: 'ok', sending: 'idle', rejected: 'bad', unknown: 'warn'}[req.status] || 'idle';
    const fields = [['Para', approvalChat(req.chat_name, req.chat_jid)], ['Mensagem', req.body || '(Sem legenda)', 'approval-body']];
    if (req.media_name) { const file = document.createElement('a'); file.href = '/api/approvals/' + encodeURIComponent(req.id) + '/attachment'; file.textContent = 'Ver anexo: ' + req.media_name; file.className = 'approval-file'; file.target = '_blank'; file.rel = 'noopener'; fields.push(['Anexo', file]); }
    const item = approvalCard({agent: req.agent_name || 'Envio manual', kicker: 'Envio de mensagem', status: req.failure ? 'Envio bloqueado' : states[req.status], tone, time: 'Pedido em ' + approvalWhen(req.created_at), rows: fields});
    if (req.failure || req.status === 'unknown') item.notice(req.failure || 'Verifique no WhatsApp antes de tentar novamente.');
    if (req.status === 'pending') for (const [label, action] of [['Aprovar envio', 'approve'], ['Rejeitar', 'reject']]) {
      const button = document.createElement('button'); button.textContent = label; if (action === 'reject') button.className = 'quiet'; button.classList.add('approval-button');
      button.addEventListener('click', async () => {
        if (busy) return;
        if (!confirm(action === 'approve' ? 'Enviar esta mensagem para ' + (req.chat_name ? req.chat_name + ' (' + req.chat_jid + ')' : req.chat_jid) + '?' : 'Rejeitar esta solicitação?')) return;
        busy = true; button.disabled = true;
        try {
          const response = await fetch('/api/approvals/' + encodeURIComponent(req.id) + '/' + action, {method: 'POST'});
          if (!response.ok) throw Error();
          const {status} = await response.json();
          select(status === 'sent' ? 2 : 3, true);
        }
        catch (_) { item.notice('Não foi possível concluir. Consulte o estado antes de tentar novamente.'); }
        finally { busy = false; button.disabled = false; await load(); }
      }); item.actions.append(button);
    }
    return item;
  }
  const initialLoad = load();
  setInterval(() => { if (!document.hidden) load(); }, 5000);
  return initialLoad;
}

function initSettings() {
  document.title = 'Configurações · WhatsApp MCP Manager';
  const form = document.getElementById('password-form'), feedback = document.getElementById('password-feedback');
  const model = document.getElementById('model-select'), modelFeedback = document.getElementById('model-feedback');
  async function loadModels() {
    try { const response = await fetch('/api/models'); if (!response.ok) throw Error(); const data = await response.json(); model.replaceChildren(); for (const name of data.models) { const option = document.createElement('option'); option.value = name; option.textContent = name; model.append(option); } model.value = data.selected || ''; if (!data.models.length) modelFeedback.textContent = 'Nenhum modelo local instalado.'; }
    catch (_) { modelFeedback.textContent = 'Não foi possível carregar os modelos.'; }
  }
  document.getElementById('model-form').addEventListener('submit', async event => { event.preventDefault(); try { const response = await fetch('/api/models', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({model:model.value})}); modelFeedback.textContent = response.ok ? 'Modelo atualizado.' : 'Não foi possível alterar o modelo.'; } catch (_) { modelFeedback.textContent = 'Não foi possível alterar o modelo.'; } });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const current = document.getElementById('current-password').value, password = document.getElementById('new-password').value;
    if (password !== document.getElementById('confirm-password').value) { feedback.textContent = 'As senhas não coincidem.'; return; }
    try {
      const response = await fetch('/api/password', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({current_password: current, new_password: password})});
      const data = await response.json();
      if (!response.ok) { feedback.textContent = data.error || 'Não foi possível alterar a senha.'; return; }
      form.reset(); feedback.textContent = 'Senha alterada. Outras sessões foram encerradas.';
    } catch (_) { feedback.textContent = 'Não foi possível alterar a senha.'; }
  });
  return loadModels();
}

function initTranscriptions() {
  document.title = 'Transcrições · WhatsApp MCP Manager';
  const list = document.getElementById('transcript-list');
  list.classList.remove('audit-list');
  list.classList.add('transcript-list');
  const controls = document.querySelector('#transcriptions-view .audit-filters');
  const search = document.getElementById('transcript-search');
  search.placeholder = 'Contato ou palavra transcrita';
  search.setAttribute('aria-label', 'Buscar contato ou texto transcrito');
  const refresh = document.createElement('button');
  refresh.id = 'transcript-refresh';
  refresh.type = 'button';
  refresh.setAttribute('aria-label', 'Atualizar transcrições recentes');
  refresh.innerHTML = '<span aria-hidden="true">↻</span> Atualizar';
  controls.append(refresh);
  const filter = document.getElementById('transcript-filter');
  async function load() {
    list.setAttribute('aria-busy', 'true');
    refresh.disabled = true;
    refresh.setAttribute('aria-label', 'Atualizando transcrições');
    try {
      const query = search.value.trim(), status = document.getElementById('transcript-status').value;
      const makeParams = q => new URLSearchParams({q, status});
      const fetchRows = async params => {
        const response = await fetch('/api/transcriptions/list?' + params);
        if (response.status === 401) { location.reload(); throw Error(); }
        if (!response.ok) throw Error();
        return (await response.json()).transcriptions;
      };
      const [recentRows, textMatches] = query
        ? await Promise.all([fetchRows(makeParams('')), fetchRows(makeParams(query))])
        : [await fetchRows(makeParams('')), []];
      const rowsById = new Map();
      for (const row of [...recentRows, ...textMatches]) rowsById.set(row.chat_jid + ':' + row.message_id, row);
      const normalized = query.toLocaleLowerCase('pt-BR');
      const rows = [...rowsById.values()]
        .filter(row => !query || (row.contact_name + ' ' + (row.text || '') + ' ' + row.chat_jid).toLocaleLowerCase('pt-BR').includes(normalized))
        .sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''))
        .slice(0, 50);
      list.replaceChildren();
      if (!rows.length) {
        const p = document.createElement('p'); p.className = 'empty';
        p.textContent = query ? 'Nenhum contato ou texto encontrado.' : 'Nenhuma transcrição encontrada.';
        list.append(p);
      }
      for (const row of rows) {
        const item = document.createElement('article'), head = document.createElement('div');
        const identity = document.createElement('div'), avatar = document.createElement('span'), details = document.createElement('div');
        const title = document.createElement('strong'), time = document.createElement('time'), badge = document.createElement('span');
        item.className = 'transcript-card';
        head.className = 'transcript-card-head';
        identity.className = 'transcript-identity';
        avatar.className = 'transcript-avatar';
        const name = row.contact_name || row.chat_jid.split('@')[0];
        avatar.textContent = name.trim().slice(0, 1).toLocaleUpperCase('pt-BR');
        avatar.setAttribute('aria-hidden', 'true');
        details.className = 'transcript-contact';
        title.className = 'transcript-name';
        title.textContent = name;
        time.className = 'transcript-time';
        time.dateTime = row.updated_at || '';
        const date = row.updated_at ? new Date(row.updated_at) : null;
        time.textContent = date && !Number.isNaN(date.getTime()) ? date.toLocaleString('pt-BR', {dateStyle: 'short', timeStyle: 'short'}) : '';
        details.append(title, time);
        identity.append(avatar, details);
        const labels = {pending: 'Na fila', processing: 'Processando', done: 'Concluída', error: 'Com erro'};
        badge.className = 'transcript-status';
        badge.dataset.state = row.status;
        badge.textContent = labels[row.status] || row.status;
        head.append(identity, badge);
        const text = document.createElement('p');
        text.className = 'transcript-text';
        const transcript = row.text || (row.status === 'error' ? 'Falha ao transcrever.' : 'Aguardando processamento.');
        text.textContent = transcript;
        let fullText = null;
        if (row.text && row.text.length > 420) {
          text.classList.add('is-long');
          fullText = document.createElement('details');
          fullText.className = 'transcript-full';
          const summary = document.createElement('summary'), complete = document.createElement('p');
          summary.textContent = 'Ler transcrição completa';
          complete.textContent = row.text;
          fullText.append(summary, complete);
        }
        const link = document.createElement('a');
        link.className = 'transcript-open';
        link.href = '/chats?c=' + encodeURIComponent(row.chat_jid);
        link.textContent = 'Abrir conversa';
        link.addEventListener('click', () => {
          try {
            localStorage.setItem('selectedChat', JSON.stringify({jid: row.chat_jid, name: name === row.chat_jid ? '' : name}));
          } catch (_) {}
        });
        item.append(head, text);
        if (fullText) item.append(fullText);
        item.append(link);
        list.append(item);
      }
    } catch (_) { list.textContent = 'Não foi possível carregar as transcrições.'; }
    finally {
      list.setAttribute('aria-busy', 'false');
      refresh.disabled = false;
      refresh.setAttribute('aria-label', 'Atualizar transcrições recentes');
    }
  }
  filter.addEventListener('click', load);
  search.addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); load(); } });
  refresh.addEventListener('click', load);
  return load();
}
