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
        const data = mode === 'start' ? await post('/api/assistant/chat', {chat_jid: jid, action: 'start'}) : await post('/api/assistant/chat', {chat_jid: jid, action: 'instructions', instructions: text.value});
        if (mode === 'start' && text.value.trim()) await post('/api/assistant/notes', {chat_jid: jid, text: text.value});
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
      } else {
        addItem('agent', 'Assistente assumir conversa', () => open('start'), 'Ele responde no seu estilo e te chama quando precisar');
      }
      addItem('agent', 'Instruções do contato', () => openNotes(chat), 'Texto ou áudio que o assistente lê como contexto');
    });
    refresh();

    // ---------------- instruções do contato (mini chat) ----------------
    const notes = el('dialog', 'msg-sheet notes-sheet');
    notes.setAttribute('aria-label', 'Instruções do contato');
    const notesHead = el('div', 'sheet-head');
    const notesTitle = el('h2', '', 'Instruções do contato');
    notesHead.append(notesTitle);
    const notesHelp = el('p', 'sheet-note', 'O assistente lê estas instruções como contexto ao responder este contato (não copia o texto). Valem também para atendimentos futuros.');
    const thread = el('div', 'notes-thread');
    Object.assign(thread.style, {display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '45vh', overflowY: 'auto', padding: '8px 16px'});
    const composer = el('form', 'notes-composer');
    Object.assign(composer.style, {display: 'flex', gap: '8px', alignItems: 'flex-end', padding: '8px 16px 16px'});
    const input = el('textarea');
    input.rows = 2; input.maxLength = 4000; input.placeholder = 'Ex.: cobramos 80 R$ a modelagem e 9 R$ por peça; entrega sexta';
    input.setAttribute('aria-label', 'Escrever instrução');
    Object.assign(input.style, {flex: '1', minHeight: '44px', boxSizing: 'border-box', resize: 'vertical', font: 'inherit', padding: '10px', border: '1px solid #cad7cc', borderRadius: '8px'});
    // botão redondo no estilo do WhatsApp: microfone branco sobre verde; gravando, quadrado sobre vermelho
    const MIC_PATH = 'M12 3a3 3 0 0 1 3 3v6a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3zm-7 9h2a5 5 0 0 0 10 0h2a7 7 0 0 1-6 6.9V21h-2v-2.1A7 7 0 0 1 5 12z';
    const STOP_PATH = 'M7 7h10v10H7z';
    const mic = el('button'); mic.type = 'button';
    const micSvg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    micSvg.setAttribute('viewBox', '0 0 24 24'); micSvg.setAttribute('aria-hidden', 'true'); micSvg.setAttribute('width', '22'); micSvg.setAttribute('height', '22');
    const micPath = document.createElementNS('http://www.w3.org/2000/svg', 'path'); micPath.setAttribute('fill', 'currentColor');
    micSvg.append(micPath); mic.append(micSvg);
    function micState(recording) {
      micPath.setAttribute('d', recording ? STOP_PATH : MIC_PATH);
      mic.setAttribute('aria-label', recording ? 'Parar e enviar áudio' : 'Gravar instrução por áudio');
      mic.title = mic.getAttribute('aria-label');
      Object.assign(mic.style, {background: recording ? '#d93025' : '#00a884', color: '#fff'});
    }
    const sendNote = el('button', '', 'Enviar'); sendNote.type = 'submit';
    Object.assign(sendNote.style, {width: 'auto', margin: '0', minHeight: '44px'});
    Object.assign(mic.style, {width: '44px', height: '44px', minWidth: '44px', margin: '0', padding: '0', border: '0', borderRadius: '50%', display: 'grid', placeItems: 'center', flexShrink: '0'});
    micState(false);
    composer.append(input, mic, sendNote);
    const notesStatus = el('p', 'sheet-note'); notesStatus.setAttribute('role', 'status');
    notes.append(el('div', 'sheet-grip'), notesHead, notesHelp, thread, composer, notesStatus);
    document.body.append(notes);
    notes.addEventListener('click', (event) => { if (event.target === notes) notes.close(); });
    let notesChat = null, notesTimer = null;

    function bubble(note) {
      const item = el('div', 'note-bubble');
      Object.assign(item.style, {alignSelf: 'flex-end', maxWidth: '85%', background: 'rgb(40 116 86 / .16)', borderRadius: '12px 12px 4px 12px', padding: '8px 10px'});
      if (note.kind === 'audio') {
        const audio = el('audio'); audio.controls = true; audio.preload = 'none'; audio.src = '/api/assistant/notes/' + encodeURIComponent(note.id) + '/audio';
        Object.assign(audio.style, {width: '100%', maxWidth: '260px', display: 'block'});
        item.append(audio);
        item.append(el('p', 'muted', note.status === 'transcribing' ? 'Transcrevendo…' : note.text));
      } else item.append(el('p', '', note.text));
      const meta = el('small', 'muted', new Date(note.created_at).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}) + ' · ');
      const remove = el('button', 'quiet', 'apagar'); remove.type = 'button';
      Object.assign(remove.style, {width: 'auto', margin: '0', padding: '0 4px', border: '0', fontSize: '12px'});
      remove.addEventListener('click', async () => {
        if (!confirm('Apagar esta instrução?')) return;
        await fetch('/api/assistant/notes/' + encodeURIComponent(note.id) + '/delete', {method: 'POST'}); loadNotes();
      });
      meta.append(remove);
      item.append(meta);
      return item;
    }
    async function loadNotes() {
      if (!notesChat) return;
      try {
        const r = await fetch('/api/assistant/notes?chat_jid=' + encodeURIComponent(notesChat.jid));
        if (!r.ok) throw Error();
        const items = (await r.json()).notes;
        thread.replaceChildren();
        if (!items.length) thread.append(el('p', 'empty', 'Nenhuma instrução ainda.'));
        for (const note of items) thread.append(bubble(note));
        thread.scrollTop = thread.scrollHeight;
        clearTimeout(notesTimer);
        if (items.some((n) => n.status === 'transcribing') && notes.open) notesTimer = setTimeout(loadNotes, 4000);
      } catch (_) { notesStatus.textContent = 'Não foi possível carregar as instruções.'; }
    }
    function openNotes(chat) {
      notesChat = chat; notesStatus.textContent = '';
      notesTitle.textContent = 'Instruções · ' + (chat.name || chat.jid.split('@')[0]);
      notes.showModal(); loadNotes();
    }
    composer.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!input.value.trim()) return;
      sendNote.disabled = true;
      try { await post('/api/assistant/notes', {chat_jid: notesChat.jid, text: input.value}); input.value = ''; notesStatus.textContent = ''; loadNotes(); }
      catch (error) { notesStatus.textContent = error.message; }
      sendNote.disabled = false;
    });

    // gravação: toque para começar, toque de novo para enviar
    let recorder = null, chunks = [];
    mic.addEventListener('click', async () => {
      if (recorder && recorder.state === 'recording') { recorder.stop(); return; }
      if (!navigator.mediaDevices || !window.MediaRecorder) { notesStatus.textContent = 'Gravação de áudio indisponível neste navegador.'; return; }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({audio: true});
        const type = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find((t) => MediaRecorder.isTypeSupported(t)) || '';
        recorder = new MediaRecorder(stream, type ? {mimeType: type} : undefined); chunks = [];
        recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
        recorder.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          micState(false); notesStatus.textContent = 'Enviando áudio…';
          const blob = new Blob(chunks, {type: (recorder.mimeType || 'audio/webm')});
          const form = new FormData(); form.append('chat_jid', notesChat.jid); form.append('file', blob, 'instrucao');
          try {
            const r = await fetch('/api/assistant/notes/audio', {method: 'POST', body: form});
            const data = await r.json().catch(() => ({})); if (!r.ok) throw Error(data.error || 'Falha ao enviar o áudio.');
            notesStatus.textContent = 'Áudio enviado; transcrevendo…'; loadNotes();
          } catch (error) { notesStatus.textContent = error.message; }
        };
        recorder.start(); micState(true); notesStatus.textContent = 'Gravando… toque no botão vermelho para enviar.';
      } catch (_) { notesStatus.textContent = 'Permita o uso do microfone para gravar.'; }
    });
    notes.addEventListener('close', () => { if (recorder && recorder.state === 'recording') recorder.stop(); clearTimeout(notesTimer); });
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
