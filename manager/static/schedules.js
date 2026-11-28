// Envios programados: aba própria (/schedules), link no menu e atalho no ⋮ da conversa.
(() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const nav = document.getElementById('main-navigation');
  if (nav && !document.getElementById('nav-schedules')) {
    const link = el('a'); link.href = '/schedules'; link.id = 'nav-schedules';
    link.append(el('span', null, '◷'), document.createTextNode(' Programados'));
    const approvals = document.getElementById('nav-approvals');
    nav.insertBefore(link, approvals ? approvals.nextSibling : null);
  }

  // atalho no menu ⋮ da conversa
  document.addEventListener('conversation-menu', (event) => {
    const {chat, addItem} = event.detail || {};
    if (chat && addItem) addItem('send', 'Programar mensagem', () => { location.href = '/schedules?chat=' + encodeURIComponent(chat.jid) + '&name=' + encodeURIComponent(chat.name || ''); }, 'Uma vez ou recorrente');
  });

  if (location.pathname !== '/schedules') return;
  document.title = 'Programados · WhatsApp MCP Manager';
  const overview = document.getElementById('overview');
  if (overview) overview.hidden = true;
  for (const a of nav ? nav.querySelectorAll('a[aria-current]') : []) a.removeAttribute('aria-current');
  const navLink = document.getElementById('nav-schedules');
  if (navLink) navLink.setAttribute('aria-current', 'page');
  const main = document.querySelector('main.workspace');
  if (!main) return;

  const view = el('div'); view.id = 'schedules-view';
  const header = el('header');
  const titles = el('div');
  titles.append(el('p', 'eyebrow', 'ÁREA DE TRABALHO / PROGRAMADOS'), el('h1', '', 'Envios programados'), el('p', 'muted', 'Mensagens enviadas no horário escolhido, uma vez ou com repetição.'));
  const logout = el('form'); logout.method = 'post'; logout.action = '/logout';
  const logoutButton = el('button', 'quiet', 'Sair ↗'); logoutButton.type = 'submit'; logout.append(logoutButton);
  header.append(titles, logout);
  const layout = el('div', 'projects-layout');
  const formPanel = el('section', 'settings-panel new-project');
  const listPanel = el('div', 'projects-main');
  layout.append(formPanel, listPanel);
  view.append(header, layout);
  main.append(view);

  // ---------- formulário ----------
  formPanel.append(el('p', 'eyebrow', 'NOVO ENVIO'), el('h2', '', 'Programar mensagem'));
  const form = el('form');
  const label = (text, input) => { input.id = input.id || 'sch-' + Math.random().toString(36).slice(2, 8); const l = el('label', '', text); l.htmlFor = input.id; form.append(l, input); return input; };
  const search = label('Para', el('input')); search.type = 'search'; search.placeholder = 'Buscar nome ou número'; search.autocomplete = 'off';
  const suggestions = el('div', 'agent-list'); form.append(suggestions);
  const chosen = el('p', 'muted'); form.append(chosen);
  const message = label('Mensagem', el('textarea')); message.maxLength = 4096; message.required = true; message.placeholder = 'Ex.: bom dia , passando pra lembrar da entrega de amanha';
  const when = label('Primeiro envio', el('input')); when.type = 'datetime-local'; when.required = true;
  const recurrence = label('Repetir', el('select'));
  for (const [value, text] of [['once', 'Não repetir (uma vez)'], ['daily', 'Todo dia'], ['weekdays', 'Dias úteis (seg a sex)'], ['weekly', 'Toda semana'], ['monthly', 'Todo mês']]) { const o = el('option', '', text); o.value = value; recurrence.append(o); }
  const limit = label('Parar depois de (envios, opcional)', el('input')); limit.type = 'number'; limit.min = 1; limit.max = 1000; limit.placeholder = 'sem limite';
  const summary = el('p', 'muted'); form.append(summary);
  const submit = el('button', '', 'Programar'); submit.type = 'submit';
  const feedback = el('p'); feedback.setAttribute('role', 'status');
  form.append(submit, feedback);
  formPanel.append(form);

  const pad = (n) => String(n).padStart(2, '0');
  const localValue = (d) => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  when.value = localValue(new Date(Date.now() + 10 * 60000));
  when.min = localValue(new Date());
  let target = null;
  const params = new URLSearchParams(location.search);
  if (params.get('chat')) choose({jid: params.get('chat'), name: params.get('name') || ''});

  function choose(chat) {
    target = chat; suggestions.replaceChildren(); search.value = '';
    chosen.textContent = chat ? 'Para: ' + (chat.name || chat.jid.split('@')[0]) + ' (' + chat.jid.split('@')[0] + ')' : '';
    describe();
  }
  const days = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'];
  function describe() {
    const d = when.value ? new Date(when.value) : null;
    if (!d || isNaN(d)) { summary.textContent = ''; return; }
    const time = pad(d.getHours()) + ':' + pad(d.getMinutes());
    const first = d.toLocaleString('pt-BR', {weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
    const rest = {once: '', daily: ', depois todo dia às ' + time, weekdays: ', depois de segunda a sexta às ' + time, weekly: ', depois toda ' + days[d.getDay()] + ' às ' + time, monthly: ', depois todo dia ' + d.getDate() + ' às ' + time}[recurrence.value];
    summary.textContent = 'Primeiro envio ' + first + rest + (limit.value && recurrence.value !== 'once' ? ' (' + limit.value + ' envios no total)' : '') + '.';
  }
  for (const input of [when, recurrence, limit]) input.addEventListener('input', describe);
  describe();

  let searchTimer;
  search.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      const q = search.value.trim();
      suggestions.replaceChildren();
      if (!q) return;
      try {
        const r = await fetch('/api/chats?' + new URLSearchParams({q, page: 0}));
        if (!r.ok) return;
        for (const chat of (await r.json()).chats.slice(0, 8)) {
          const b = el('button', 'quiet', (chat.name || chat.jid.split('@')[0]) + ' · ' + chat.jid.split('@')[0]);
          b.type = 'button'; Object.assign(b.style, {display: 'block', width: '100%', textAlign: 'left', marginTop: '6px'});
          b.addEventListener('click', () => choose(chat));
          suggestions.append(b);
        }
      } catch (_) {}
    }, 250);
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!target) { feedback.textContent = 'Escolha para quem enviar.'; return; }
    const d = new Date(when.value);
    submit.disabled = true; feedback.textContent = 'Programando…';
    try {
      const body = {chat_jid: target.jid, message: message.value, first_run_at: d.toISOString(), recurrence: recurrence.value, tz_offset: -d.getTimezoneOffset()};
      if (limit.value && recurrence.value !== 'once') body.end_after = Number(limit.value);
      const r = await fetch('/api/schedules', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const data = await r.json(); if (!r.ok) throw Error(data.error || 'Não foi possível programar.');
      feedback.textContent = 'Programado.'; message.value = ''; load();
    } catch (error) { feedback.textContent = error.message; }
    submit.disabled = false;
  });

  // ---------- lista ----------
  const listHead = el('div', 'section-title');
  const listTitles = el('div'); listTitles.append(el('p', 'eyebrow', 'AGENDA'), el('h2', '', 'Programados'));
  listHead.append(listTitles);
  const list = el('div', 'agent-list');
  listPanel.append(listHead, list);
  const STATUS = {active: 'Ativo', paused: 'Pausado', finished: 'Concluído'};
  async function act(id, action, confirmText) {
    if (confirmText && !confirm(confirmText)) return;
    try {
      const r = await fetch('/api/schedules/' + encodeURIComponent(id) + '/' + action, {method: 'POST'});
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw Error(data.error || 'Não foi possível concluir.');
      if (action === 'run') alert('Resultado: ' + data.status);
    } catch (error) { alert(error.message); }
    load();
  }
  async function load() {
    try {
      const r = await fetch('/api/schedules'); if (r.status === 401) { location.reload(); return; } if (!r.ok) throw Error();
      const items = (await r.json()).schedules;
      list.replaceChildren();
      if (!items.length) list.append(el('p', 'empty', 'Nenhum envio programado.'));
      for (const s of items) {
        const item = el('section', 'agent-item');
        const who = s.chat_name || s.chat_jid.split('@')[0];
        item.append(el('h2', '', who + ' · ' + s.recurrence_label));
        item.append(el('p', 'approval-body', s.body));
        const next = s.next_run_at ? 'Próximo: ' + new Date(s.next_run_at).toLocaleString('pt-BR', {weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}) : 'Sem próximo envio';
        const by = s.agent_id ? ' · criado por ' + (s.agent_name || 'agente') : '';
        const last = s.last_run_at ? ' · último: ' + new Date(s.last_run_at).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'}) + ' (' + s.last_status + ')' : '';
        item.append(el('p', 'muted', STATUS[s.status] + ' · ' + next + ' · ' + s.run_count + (s.end_after ? '/' + s.end_after : '') + ' envio(s)' + by + last));
        const actions = el('div'); Object.assign(actions.style, {display: 'flex', gap: '8px', flexWrap: 'wrap'});
        const button = (text, action, quiet, confirmText) => { const b = el('button', quiet ? 'quiet' : '', text); b.type = 'button'; Object.assign(b.style, {width: 'auto'}); b.addEventListener('click', () => act(s.id, action, confirmText)); actions.append(b); };
        if (s.status === 'active') button('Pausar', 'pause', true);
        if (s.status === 'paused') button('Retomar', 'resume');
        button('Enviar agora', 'run', true, 'Enviar esta mensagem agora para ' + who + '?');
        button('Excluir', 'delete', true, 'Excluir este envio programado?');
        item.append(actions);
        list.append(item);
      }
    } catch (_) { list.replaceChildren(el('p', 'error', 'Não foi possível carregar os envios programados.')); }
  }
  load();
  setInterval(() => { if (!document.hidden) load(); }, 15000);
})();
