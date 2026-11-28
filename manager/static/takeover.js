// Assistente automático: assumir conversa (menu ⋮), faixa de status e configuração.
(() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const personal = (jid) => /@(s\.whatsapp\.net|lid)$/.test(jid || '');
  const post = async (url, body) => {
    const r = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(data.error || 'Não foi possível concluir.');
    return data;
  };

  // ---------------- conversa ----------------
  if (location.pathname === '/chats') {
    const state = {jid: null, takeover: null, configured: true};
    const savedChat = () => { try { return JSON.parse(localStorage.getItem('selectedChat') || 'null'); } catch (_) { return null; } };

    const banner = el('div', 'takeover-banner');
    banner.hidden = true;
    banner.setAttribute('role', 'status');
    Object.assign(banner.style, {display: 'flex', alignItems: 'center', gap: '10px', justifyContent: 'space-between', padding: '8px 12px', margin: '0 0 8px', borderRadius: '10px', background: 'rgb(40 116 86 / .14)', fontSize: '13px'});
    const bannerText = el('span');
    const bannerStop = el('button', 'quiet', 'Parar');
    Object.assign(bannerStop.style, {width: 'auto', margin: '0', padding: '6px 12px'});
    banner.append(bannerText, bannerStop);
    const messages = document.getElementById('conversation-messages');
    if (messages) messages.before(banner);

    function render() {
      const t = state.takeover;
      banner.hidden = !t;
      if (t) {
        bannerText.textContent = 'Assistente atendendo esta conversa' + (t.last_error ? ' · último erro: ' + t.last_error : '');
        banner.style.display = 'flex';
      } else banner.style.display = 'none';
    }
    async function refresh() {
      const chat = savedChat();
      const jid = chat && chat.jid;
      if (!personal(jid)) { state.jid = jid; state.takeover = null; render(); return; }
      try {
        const r = await fetch('/api/assistant/chat?chat_jid=' + encodeURIComponent(jid));
        if (!r.ok) return;
        const data = await r.json();
        if ((savedChat() || {}).jid !== jid) return;
        state.jid = jid; state.takeover = data.takeover; state.configured = data.configured; render();
      } catch (_) {}
    }
    let lastJid = null;
    setInterval(() => { const jid = (savedChat() || {}).jid || null; if (jid !== lastJid) { lastJid = jid; refresh(); } }, 1000);
    setInterval(() => { if (!document.hidden) refresh(); }, 15000);

    // diálogo de confirmação / instruções
    const dialog = el('dialog', 'msg-sheet');
    const head = el('div', 'sheet-head');
    const title = el('h2', '', 'Assistente');
    head.append(title);
    const note = el('p', 'sheet-note');
    const label = el('label', '', 'Instruções para o assistente (opcional)');
    const text = el('textarea');
    text.id = 'takeover-instructions'; label.htmlFor = text.id; text.maxLength = 4000;
    text.placeholder = 'Ex.: orçamento de 20 chaveiros já combinado em 8 R$ cada; entrega sexta; se pedir desconto, me chama.';
    Object.assign(text.style, {width: '100%', minHeight: '120px', boxSizing: 'border-box'});
    const feedback = el('p', 'sheet-note'); feedback.setAttribute('role', 'status');
    const confirm = el('button', '', 'Confirmar');
    const cancel = el('button', 'quiet', 'Cancelar');
    cancel.type = confirm.type = 'button';
    const form = el('div'); Object.assign(form.style, {padding: '0 16px 16px'});
    form.append(note, label, text, confirm, cancel, feedback);
    dialog.append(el('div', 'sheet-grip'), head, form);
    document.body.append(dialog);
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    cancel.addEventListener('click', () => dialog.close());
    let mode = 'start';

    function open(nextMode) {
      mode = nextMode;
      feedback.textContent = '';
      const chat = savedChat() || {};
      if (mode === 'start') {
        title.textContent = 'Assistente assumir conversa';
        note.textContent = 'O assistente vai responder ' + (chat.name || 'este contato') + ' no seu estilo (Configurações → Personalidade). Quando precisar de você, ele avisa no celular e no seu WhatsApp. Ele não inventa preço, prazo ou desconto.' + (state.configured ? '' : ' Atenção: configure a chave de API em Configurações → Assistente antes.');
        text.value = ''; confirm.textContent = 'Assumir conversa';
      } else {
        title.textContent = 'Instruções para o assistente';
        note.textContent = 'O assistente usa estas instruções a partir da próxima resposta.';
        text.value = (state.takeover && state.takeover.instructions) || ''; confirm.textContent = 'Salvar instruções';
      }
      dialog.showModal();
    }
    confirm.addEventListener('click', async () => {
      const jid = (savedChat() || {}).jid;
      confirm.disabled = true; feedback.textContent = 'Salvando…';
      try {
        const data = await post('/api/assistant/chat', {chat_jid: jid, action: mode === 'start' ? 'start' : 'instructions', instructions: text.value});
        state.takeover = data.takeover; render(); dialog.close();
      } catch (error) { feedback.textContent = error.message; }
      confirm.disabled = false;
    });
    async function stopTakeover() {
      const jid = (savedChat() || {}).jid;
      try { await post('/api/assistant/chat', {chat_jid: jid, action: 'stop'}); state.takeover = null; render(); }
      catch (error) { alert(error.message); }
    }
    bannerStop.addEventListener('click', stopTakeover);

    document.addEventListener('conversation-menu', (event) => {
      const {chat, addItem} = event.detail || {};
      if (!chat || !personal(chat.jid) || !addItem) return;
      if (state.jid === chat.jid && state.takeover) {
        addItem('agent', 'Parar o assistente', stopTakeover, 'Você volta a responder esta conversa');
        addItem('agent', 'Instruções para o assistente', () => open('instructions'), 'O que ele deve saber ou combinar');
      } else {
        addItem('agent', 'Assistente assumir conversa', () => open('start'), 'Ele responde no seu estilo e te chama quando precisar');
      }
    });
    refresh();
  }

  // ---------------- configurações ----------------
  if (location.pathname === '/settings') {
    const grid = document.querySelector('#settings-view .settings-grid');
    if (!grid) return;
    const panel = el('section', 'settings-panel assistant-panel');
    panel.append(el('p', 'eyebrow', 'ATENDIMENTO AUTOMÁTICO'), el('h2', '', 'Assistente'),
      el('p', 'muted', 'Quem responde quando você pede, no menu ⋮ de uma conversa, que o assistente assuma o atendimento. Com Claude Code ou Codex, o executor do servidor usa o login desses CLIs e o agente só acessa as ferramentas MCP do painel.'));
    const form = el('form');
    const field = (labelText, input) => { const id = 'assistant-' + Math.random().toString(36).slice(2, 8); input.id = id; const l = el('label', '', labelText); l.htmlFor = id; form.append(l, input); return input; };
    const select = (options) => { const s = el('select'); for (const [v, t] of options) { const o = el('option', '', t); o.value = v; s.append(o); } return s; };
    const provider = field('Quem responde', select([['claude_cli', 'Claude Code (CLI no servidor)'], ['codex_cli', 'Codex (CLI no servidor)'], ['anthropic', 'API Anthropic (chave)'], ['openai', 'API compatível com OpenAI (chave)']]));
    const runnerNote = el('p', 'muted'); form.append(runnerNote);
    const model = field('Modelo (vazio = padrão do CLI)', el('input')); model.placeholder = 'claude-sonnet-5-5';
    const effort = field('Esforço de raciocínio (Claude)', select([['low', 'Baixo (mais rápido e barato)'], ['medium', 'Médio'], ['high', 'Alto']]));
    const key = field('Chave de API', el('input')); key.type = 'password'; key.autocomplete = 'off';
    const clear = el('label', 'access-check'); const clearBox = el('input'); clearBox.type = 'checkbox'; clearBox.id = 'assistant-clear'; clear.htmlFor = clearBox.id; clear.append(clearBox, document.createTextNode(' Remover a chave salva'));
    form.append(clear);
    const base = field('URL da API (opcional, para provedor compatível)', el('input')); base.placeholder = 'https://…';
    const debounce = field('Esperar o contato parar de digitar (segundos)', el('input')); debounce.type = 'number'; debounce.min = 0; debounce.max = 600;
    const history = field('Mensagens de histórico enviadas ao modelo', el('input')); history.type = 'number'; history.min = 5; history.max = 200;
    const check = (id, labelText) => { const l = el('label', 'access-check'); const c = el('input'); c.type = 'checkbox'; c.id = id; l.htmlFor = id; l.append(c, document.createTextNode(' ' + labelText)); form.append(l); return c; };
    const notifyPush = check('assistant-push', 'Avisar no celular (notificação do app)');
    const notifyWa = check('assistant-wa', 'Avisar com mensagem no meu próprio WhatsApp');
    const save = el('button', '', 'Salvar assistente'); save.type = 'submit';
    const feedback = el('p'); feedback.setAttribute('role', 'status');
    const active = el('div', 'agent-list');
    form.append(save, feedback);
    panel.append(form, el('h3', '', 'Conversas com o assistente'), active);
    grid.append(panel);

    const apiOnly = [];
    function syncProvider(seen) {
      const cli = provider.value.endsWith('_cli');
      for (const node of apiOnly) node.hidden = cli;
      const when = seen && seen[provider.value];
      runnerNote.textContent = !cli ? 'A chave fica só neste servidor e nunca é exibida de novo.'
        : when ? 'Executor ' + (provider.value === 'claude_cli' ? 'Claude Code' : 'Codex') + ' ativo: visto em ' + new Date(when).toLocaleString('pt-BR') + '.'
        : 'Executor ainda não se conectou. Ele roda no servidor (manager/runner/assistant_runner.py) com o login do CLI.';
    }
    let lastSeen = null;
    function fill(s) {
      provider.value = s.provider; model.value = s.model; effort.value = s.effort; base.value = s.base_url;
      debounce.value = s.debounce_seconds; history.value = s.history_messages; notifyPush.checked = s.notify_push; notifyWa.checked = s.notify_whatsapp;
      key.value = ''; clearBox.checked = false;
      key.placeholder = s.api_key_set ? 'Configurada (' + s.api_key_hint + ', ' + s.api_key_source + ') — deixe vazio para manter' : 'Cole a chave aqui';
      lastSeen = s.runner_seen; syncProvider(lastSeen);
    }
    function list(items) {
      active.replaceChildren();
      if (!items.length) { active.append(el('p', 'empty', 'Nenhuma conversa com o assistente agora.')); return; }
      for (const t of items) {
        const row = el('section', 'agent-item');
        row.append(el('strong', '', t.chat_jid.split('@')[0]), el('p', 'muted', 'desde ' + new Date(t.started_at).toLocaleString('pt-BR') + (t.last_error ? ' · erro: ' + t.last_error : '')));
        const stop = el('button', 'quiet', 'Parar'); stop.type = 'button';
        stop.addEventListener('click', async () => { try { await post('/api/assistant/chat', {chat_jid: t.chat_jid, action: 'stop'}); load(); } catch (e) { feedback.textContent = e.message; } });
        row.append(stop); active.append(row);
      }
    }
    async function load() {
      try { const r = await fetch('/api/assistant'); if (!r.ok) throw Error(); const data = await r.json(); fill(data.settings); list(data.active); }
      catch (_) { feedback.textContent = 'Não foi possível carregar o assistente.'; }
    }
    for (const node of [effort, key, clear, base]) { apiOnly.push(node, form.querySelector('label[for="' + node.id + '"]') || node); }
    provider.addEventListener('change', () => { if (provider.value === 'claude_cli' && !model.value) model.value = 'claude-sonnet-5-5'; syncProvider(lastSeen); });
    form.addEventListener('submit', async (event) => {
      event.preventDefault(); feedback.textContent = 'Salvando…';
      const body = {provider: provider.value, model: model.value, effort: effort.value, base_url: base.value.trim(), debounce_seconds: Number(debounce.value), history_messages: Number(history.value), notify_push: notifyPush.checked, notify_whatsapp: notifyWa.checked};
      if (key.value.trim()) body.api_key = key.value.trim();
      if (clearBox.checked) body.clear_api_key = true;
      try { const data = await post('/api/assistant', body); fill(data.settings); feedback.textContent = 'Salvo.'; }
      catch (error) { feedback.textContent = error.message; }
    });
    load();
  }
})();
