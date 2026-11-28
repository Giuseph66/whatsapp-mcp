async function refresh() {
  try {
    const response = await fetch('/api/status?days=' + encodeURIComponent(document.getElementById('chart-period').value));
    if (response.status === 401) { location.reload(); return; }
    if (!response.ok) throw new Error('status');
    const data = await response.json();
    const connected = data.connection.connected;
    document.querySelector('#connection').textContent = connected ? 'WhatsApp conectado' : 'WhatsApp desconectado';
    document.querySelector('#connection-detail').textContent = data.connection.state === 'unavailable' ? 'Bridge indisponível. Inicie o serviço local.' : `Estado: ${data.connection.state || 'desconhecido'}`;
    document.querySelector('#badge').textContent = connected ? '●  Conectado' : '●  Desconectado';
    document.querySelector('#badge').classList.toggle('online', !!connected);
    document.getElementById('pairing').hidden = !!connected;
    const qr = document.getElementById('qr');
    qr.hidden = !data.connection.qrAvailable;
    if (data.connection.qrAvailable) qr.src = '/api/qr?t=' + Date.now();
    for (const key of ['messages', 'received', 'sent', 'chats']) document.getElementById(key).textContent = data.metrics.available ? new Intl.NumberFormat('pt-BR').format(data.metrics[key]) : '—';
    const values = {'audio-count':'audio', 'transcribed-count':'transcribed', 'documents-count':'documents', 'groups-count':'groups', 'calls-count':'calls', 'consulted-count':'messages_consulted', 'unique-count':'messages_unique', 'agents-count':'agents_active'};
    for (const [id, key] of Object.entries(values)) document.getElementById(id).textContent = data.metrics.available && data.metrics[key] != null ? new Intl.NumberFormat('pt-BR').format(data.metrics[key]) : '—';
    document.getElementById('calls-detail').textContent = data.metrics.available ? `${data.metrics.calls_success} sucesso · ${data.metrics.calls_errors} erros ou bloqueios` : 'Sem dados';
    document.getElementById('agents-detail').textContent = data.metrics.available ? `${data.metrics.agents} cadastrados` : 'Sem dados';
    for (const [id, key] of Object.entries({'cpu-count':'cpu_percent', 'memory-count':'memory_percent', 'storage-count':'storage_percent'})) document.getElementById(id).textContent = data.system[key] == null ? '—' : data.system[key].toLocaleString('pt-BR') + '%';
    const minutes = Math.floor(data.system.uptime_seconds / 60); document.getElementById('uptime-count').textContent = minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
    const chart = document.getElementById('message-chart'); chart.replaceChildren();
    if (!data.metrics.available || !data.metrics.graph.length) { const empty = document.createElement('p'); empty.className = 'empty'; empty.textContent = 'Sem dados para este período.'; chart.append(empty); }
    else {
      const maximum = Math.max(1, ...data.metrics.graph.flatMap(day => [day.received, day.sent]));
      for (const day of data.metrics.graph) {
        const column = document.createElement('div'); column.className = 'chart-column'; column.title = `${day.date}: ${day.received} recebidas, ${day.sent} enviadas`;
        const bars = document.createElement('div'); bars.className = 'chart-bars';
        for (const [key, className] of [['received', 'inbound'], ['sent', 'outbound']]) { const bar = document.createElement('span'); bar.className = className; bar.style.height = (day[key] / maximum * 100) + '%'; bars.append(bar); }
        const label = document.createElement('small'); label.textContent = day.date ? day.date.slice(5).split('-').reverse().join('/') : '—'; column.append(bars, label); chart.append(column);
      }
    }
  } catch (_) {
    document.querySelector('#connection').textContent = 'Não foi possível consultar o estado';
  }
}
if (['/contacts', '/groups', '/projects'].includes(location.pathname)) {
  document.getElementById('overview').hidden = true;
  const page = location.pathname.slice(1);
  document.getElementById(page + '-view').hidden = false;
  document.getElementById('nav-' + page).setAttribute('aria-current', 'page');
  window.initCatalog(page);
} else if (location.pathname === '/transcriptions') {
  document.getElementById('overview').hidden = true;
  document.getElementById('transcriptions-view').hidden = false;
  document.getElementById('nav-transcriptions').setAttribute('aria-current', 'page');
  initTranscriptions();
} else if (location.pathname === '/settings') {
  document.getElementById('overview').hidden = true;
  document.getElementById('settings-view').hidden = false;
  document.getElementById('nav-settings').setAttribute('aria-current', 'page');
  initSettings();
} else if (location.pathname === '/approvals') {
  document.getElementById('overview').hidden = true;
  document.getElementById('approvals-view').hidden = false;
  document.getElementById('nav-approvals').setAttribute('aria-current', 'page');
  initApprovals();
} else if (location.pathname === '/activity') {
  document.getElementById('overview').hidden = true;
  document.getElementById('activity-view').hidden = false;
  document.getElementById('nav-activity').setAttribute('aria-current', 'page');
  initActivity();
} else if (location.pathname === '/agents') {
  document.getElementById('overview').hidden = true;
  document.getElementById('agents-view').hidden = false;
  document.getElementById('nav-agents').setAttribute('aria-current', 'page');
  initAgents();
} else if (location.pathname === '/chats') {
  document.getElementById('overview').hidden = true;
  document.getElementById('chats-view').hidden = false;
  document.getElementById('nav-chats').setAttribute('aria-current', 'page');
  initChats();
} else {
  document.getElementById('nav-overview').setAttribute('aria-current', 'page');
  document.getElementById('chart-period').addEventListener('change', refresh);
  refresh(); setInterval(refresh, 15000);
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
  let chatPage = 0, messagePage = 0, currentChat = null, chatTimer, messageTimer, messageRequest = 0; const selected = new Map();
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
      const data = await fetchJson('/api/chats?' + new URLSearchParams({q: chatSearch.value, page: chatPage}));
      list.replaceChildren();
      if (!data.chats.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhuma conversa encontrada.'; list.append(p); }
      for (const chat of data.chats) {
        const button = document.createElement('button'); button.className = 'chat-row';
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
      messages.scrollTop = messages.scrollHeight;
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
    if (file && /\.(ogg|mp3|wav|m4a|opus|aac|flac)$/i.test(file.name) && content.trim()) { feedback.textContent = 'Áudios não aceitam legenda; envie o texto separadamente.'; return; }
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
  try {
    const saved = JSON.parse(localStorage.getItem('selectedChat') || 'null');
    if (saved && typeof saved.jid === 'string' && saved.jid.length <= 120 && (!saved.name || typeof saved.name === 'string')) {
      currentChat = saved; messageSearch.disabled = false;
      document.getElementById('chat-title').textContent = saved.name || saved.jid;
      document.getElementById('message-input').disabled = false; document.getElementById('message-send').disabled = false; attachment.disabled = false; document.getElementById('export-chat').disabled = false; for (const id of ['message-after','message-before','message-type']) document.getElementById(id).disabled = false;
      loadMessages();
    }
  } catch (_) {}
  loadChats();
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
  async function load() {
    try {
      const data = await request('/api/agents'); list.replaceChildren();
      if (!data.agents.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhum agente cadastrado.'; list.append(p); }
      for (const agent of data.agents) {
        const item = document.createElement('section'); item.className = 'agent-item';
        const header = document.createElement('div'); header.className = 'agent-header';
        const title = document.createElement('div'), name = document.createElement('h2'), id = document.createElement('small');
        name.textContent = agent.name; id.textContent = agent.id + (agent.active ? ' · Ativo' : ' · Revogado'); title.append(name, id); header.append(title);
        if (agent.active) {
          for (const [label, action] of [['Renovar token', 'rotate'], ['Revogar agente', 'revoke']]) {
            const button = document.createElement('button'); button.className = 'quiet'; button.textContent = label;
            button.addEventListener('click', async () => {
              if (!confirm(action === 'revoke' ? 'Revogar o acesso deste agente?' : 'Renovar o token e invalidar o anterior?')) return;
              try { const data = await request('/api/agents/' + encodeURIComponent(agent.id) + '/' + action, {}); if (data?.token) showToken(data.token); await load(); } catch (e) { showError(e.message); }
            }); header.append(button);
          }
        }
        item.append(header);
        const grants = data.grants.filter(g => g.agent_id === agent.id);
        const grantList = document.createElement('div'); grantList.className = 'grant-list';
        if (!grants.length) { const p = document.createElement('p'); p.className = 'muted'; p.textContent = 'Nenhuma conversa autorizada.'; grantList.append(p); }
        for (const grant of grants) {
          const row = document.createElement('div'), label = document.createElement('span');
          label.textContent = grant.chat_jid + ' · ' + (grant.permission === 'read_contacts' ? 'Consultar contato' : grant.permission === 'read_groups' ? 'Consultar grupo' : grant.permission === 'read_chats' ? 'Ver conversa' : grant.permission === 'read_messages' ? 'Ler mensagens' : grant.permission === 'read_media' ? 'Acessar mídias' : grant.permission === 'transcribe_audio' ? 'Transcrever áudios' : ({send_text: 'Solicitar texto', send_image: 'Solicitar imagem', send_audio: 'Solicitar áudio', send_video: 'Solicitar vídeo', send_document: 'Solicitar documento'}[grant.permission] || grant.permission)); row.append(label);
          if (agent.active) { const remove = document.createElement('button'); remove.className = 'quiet'; remove.textContent = 'Remover'; remove.addEventListener('click', async () => { try { await request('/api/agents/' + encodeURIComponent(agent.id) + '/ungrant', grant); await load(); } catch (e) { showError(e.message); } }); row.append(remove); }
          grantList.append(row);
        }
        item.append(grantList);
        if (agent.active) {
          const form = document.createElement('form'); form.className = 'grant-form';
          const input = document.createElement('input'); input.placeholder = 'JID da conversa'; input.setAttribute('aria-label', 'JID da conversa'); input.required = true;
          const select = document.createElement('select'); select.setAttribute('aria-label', 'Permissão');
          for (const [value, label] of [['read_contacts', 'Consultar contato'], ['read_groups', 'Consultar grupo'], ['read_chats', 'Ver conversa'], ['read_messages', 'Ler mensagens'], ['read_media', 'Acessar mídias'], ['transcribe_audio', 'Transcrever áudios'], ['send_text', 'Solicitar texto'], ['send_image', 'Solicitar imagem'], ['send_audio', 'Solicitar áudio'], ['send_video', 'Solicitar vídeo'], ['send_document', 'Solicitar documento']]) { const option = document.createElement('option'); option.value = value; option.textContent = label; select.append(option); }
          const button = document.createElement('button'); button.textContent = 'Autorizar'; button.type = 'submit'; form.append(input, select, button);
          form.addEventListener('submit', async event => { event.preventDefault(); try { await request('/api/agents/' + encodeURIComponent(agent.id) + '/grant', {permission: select.value, chat_jid: input.value.trim()}); await load(); } catch (e) { showError(e.message); } });
          item.append(form);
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
  load();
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
  document.getElementById('audit-search').addEventListener('click', load); load();
}

function initApprovals() {
  document.title = 'Aprovações · WhatsApp MCP Manager';
  const list = document.getElementById('approval-list');
  async function load() {
    try {
      const response = await fetch('/api/approvals'); if (response.status === 401) { location.reload(); return; } if (!response.ok) throw Error();
      const data = await response.json(); list.replaceChildren();
      if (!data.requests.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhuma solicitação de envio.'; list.append(p); }
      for (const req of data.requests) {
        const item = document.createElement('section'); item.className = 'agent-item';
        const title = document.createElement('h2'), meta = document.createElement('p'), body = document.createElement('p');
        title.textContent = req.status === 'pending' ? 'Aguardando aprovação' : 'Estado: ' + req.status;
        meta.className = 'muted'; meta.textContent = (req.agent_name || 'Envio manual') + ' · ' + req.chat_jid + ' · ' + req.created_at;
        body.className = 'approval-body'; body.textContent = req.body || '(Sem legenda)'; item.append(title, meta, body);
        if (req.media_name) { const file = document.createElement('a'); file.href = '/api/approvals/' + encodeURIComponent(req.id) + '/attachment'; file.textContent = 'Ver anexo: ' + req.media_name; file.className = 'approval-file'; file.target = '_blank'; file.rel = 'noopener'; item.append(file); }
        if (req.status === 'sending' || req.status === 'unknown') { const warn = document.createElement('p'); warn.className = 'error'; warn.textContent = 'Resultado incerto. Verifique no WhatsApp antes de tentar novamente.'; item.append(warn); }
        if (req.status === 'pending') for (const [label, action] of [['Aprovar envio', 'approve'], ['Rejeitar', 'reject']]) {
          const button = document.createElement('button'); button.textContent = label; if (action === 'reject') button.className = 'quiet'; button.classList.add('approval-button');
          button.addEventListener('click', async () => {
            if (!confirm(action === 'approve' ? 'Enviar esta mensagem para ' + req.chat_jid + '?' : 'Rejeitar esta solicitação?')) return;
            button.disabled = true;
            try { const response = await fetch('/api/approvals/' + encodeURIComponent(req.id) + '/' + action, {method: 'POST'}); if (!response.ok) throw Error(); await load(); }
            catch (_) { const e = document.createElement('p'); e.className = 'error'; e.textContent = 'Não foi possível concluir. Consulte o estado antes de tentar novamente.'; item.append(e); }
          }); item.append(button);
        }
        list.append(item);
      }
    } catch (_) { list.textContent = 'Não foi possível carregar as solicitações.'; }
  }
  load();
}

function initSettings() {
  document.title = 'Configurações · WhatsApp MCP Manager';
  const form = document.getElementById('password-form'), feedback = document.getElementById('password-feedback');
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
}

function initTranscriptions() {
  document.title = 'Transcrições · WhatsApp MCP Manager';
  const list = document.getElementById('transcript-list');
  async function load() {
    try {
      const params = new URLSearchParams({q: document.getElementById('transcript-search').value, status: document.getElementById('transcript-status').value});
      const response = await fetch('/api/transcriptions/list?' + params); if (response.status === 401) {location.reload(); return;} if (!response.ok) throw Error();
      const data = await response.json(); list.replaceChildren();
      if (!data.transcriptions.length) { const p = document.createElement('p'); p.className = 'empty'; p.textContent = 'Nenhuma transcrição encontrada.'; list.append(p); }
      for (const row of data.transcriptions) {
        const item = document.createElement('article'), title = document.createElement('strong'), text = document.createElement('p'), link = document.createElement('a'); item.className = 'audit-row';
        title.textContent = row.chat_jid + ' · ' + row.status; text.textContent = row.text || (row.status === 'error' ? 'Falha ao transcrever.' : 'Aguardando processamento.');
        link.href = '/chats'; link.textContent = 'Abrir conversa'; link.addEventListener('click', () => { try {localStorage.setItem('selectedChat', JSON.stringify({jid: row.chat_jid, name: row.chat_jid}));} catch (_) {} });
        item.append(title, text, link); list.append(item);
      }
    } catch (_) { list.textContent = 'Não foi possível carregar as transcrições.'; }
  }
  document.getElementById('transcript-filter').addEventListener('click', load); load();
}
