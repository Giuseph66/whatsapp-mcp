// Envios programados: aba /schedules (lista + botão ＋) e painel "Programar mensagem" reutilizado no ⋮ da conversa.
(() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const pad = (n) => String(n).padStart(2, '0');
  const localValue = (d) => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) + 'T' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  const days = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'];
  const nav = document.getElementById('main-navigation');
  if (nav && !document.getElementById('nav-schedules')) {
    const link = el('a'); link.href = '/schedules'; link.id = 'nav-schedules';
    link.append(el('span', null, '◷'), document.createTextNode(' Programados'));
    const approvals = document.getElementById('nav-approvals');
    nav.insertBefore(link, approvals ? approvals.nextSibling : null);
  }

  // ---------- painel "Programar mensagem" (bottom sheet no celular) ----------
  let sheet = null, onSaved = null;
  function buildSheet() {
    const dialog = el('dialog', 'msg-sheet schedule-sheet');
    dialog.setAttribute('aria-label', 'Programar mensagem');
    const head = el('div', 'sheet-head');
    const title = el('h2', '', 'Programar mensagem');
    head.append(title);
    const form = el('form');
    Object.assign(form.style, {padding: '0 16px 16px', display: 'grid', gap: '6px'});
    const field = (text, input) => { input.id = 'sch-' + Math.random().toString(36).slice(2, 8); const l = el('label', '', text); l.htmlFor = input.id; form.append(l, input); return input; };
    const chosen = el('p', 'muted'); form.append(chosen);
    const search = field('Para', el('input')); search.type = 'search'; search.placeholder = 'Buscar nome ou número'; search.autocomplete = 'off';
    const searchLabel = form.querySelector('label[for="' + search.id + '"]');
    const suggestions = el('div'); form.append(suggestions);
    const message = field('Mensagem', el('textarea')); message.maxLength = 4096; message.required = true; message.rows = 3; message.placeholder = 'Ex.: bom dia , passando pra lembrar da entrega de amanha';
    const when = field('Primeiro envio', el('input')); when.type = 'datetime-local'; when.required = true;
    const recurrence = field('Repetir', el('select'));
    for (const [value, text] of [['once', 'Não repetir (uma vez)'], ['daily', 'Todo dia'], ['weekdays', 'Dias úteis (seg a sex)'], ['weekly', 'Toda semana'], ['monthly', 'Todo mês']]) { const o = el('option', '', text); o.value = value; recurrence.append(o); }
    const limit = field('Parar depois de (envios, opcional)', el('input')); limit.type = 'number'; limit.min = 1; limit.max = 1000; limit.placeholder = 'sem limite';
    for (const control of [message, recurrence]) Object.assign(control.style, {font: 'inherit', padding: '12px', border: '1px solid #cad7cc', borderRadius: '7px', width: '100%', boxSizing: 'border-box', background: 'transparent', color: 'inherit'});
    const summary = el('p', 'muted'); form.append(summary);
    const actions = el('div'); Object.assign(actions.style, {display: 'flex', gap: '8px'});
    const submit = el('button', '', 'Programar'); submit.type = 'submit';
    const cancel = el('button', 'quiet', 'Cancelar'); cancel.type = 'button';
    actions.append(submit, cancel);
    const feedback = el('p'); feedback.setAttribute('role', 'status');
    form.append(actions, feedback);
    dialog.append(el('div', 'sheet-grip'), head, form);
    document.body.append(dialog);
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    cancel.addEventListener('click', () => dialog.close());

    let target = null, fixed = false;
    function choose(chat) {
      target = chat; suggestions.replaceChildren(); search.value = '';
      chosen.textContent = chat ? 'Para: ' + (chat.name || chat.jid.split('@')[0]) + ' (' + chat.jid.split('@')[0] + ')' : '';
      search.hidden = searchLabel.hidden = fixed && !!chat;
    }
    function describe() {
      const d = when.value ? new Date(when.value) : null;
      if (!d || isNaN(d)) { summary.textContent = ''; return; }
      const time = pad(d.getHours()) + ':' + pad(d.getMinutes());
      const first = d.toLocaleString('pt-BR', {weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
      const rest = {once: '', daily: ', depois todo dia às ' + time, weekdays: ', depois de segunda a sexta às ' + time, weekly: ', depois toda ' + days[d.getDay()] + ' às ' + time, monthly: ', depois todo dia ' + d.getDate() + ' às ' + time}[recurrence.value];
      summary.textContent = 'Primeiro envio ' + first + rest + (limit.value && recurrence.value !== 'once' ? ' (' + limit.value + ' envios no total)' : '') + '.';
    }
    for (const input of [when, recurrence, limit]) input.addEventListener('input', describe);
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
          for (const chat of (await r.json()).chats.slice(0, 6)) {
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
        dialog.close();
        if (onSaved) onSaved(data.schedule);
      } catch (error) { feedback.textContent = error.message; }
      submit.disabled = false;
    });
    return {dialog, open(chat) {
      fixed = !!chat; feedback.textContent = ''; message.value = ''; limit.value = ''; recurrence.value = 'once';
      when.value = localValue(new Date(Date.now() + 10 * 60000)); when.min = localValue(new Date());
      choose(chat || null); describe();
      dialog.showModal();
      (chat ? message : search).focus();
    }};
  }
  function openSchedule(chat) { sheet = sheet || buildSheet(); sheet.open(chat); }
  function toast(text) {
    const t = el('div', '', text); t.setAttribute('role', 'status');
    Object.assign(t.style, {position: 'fixed', left: '50%', bottom: '24px', transform: 'translateX(-50%)', background: '#1f2c27', color: '#fff', padding: '10px 16px', borderRadius: '10px', zIndex: '9999', fontSize: '14px'});
    document.body.append(t); setTimeout(() => t.remove(), 2600);
  }

  // atalho no ⋮ da conversa: abre o painel ali mesmo, sem sair da conversa
  document.addEventListener('conversation-menu', (event) => {
    const {chat, addItem} = event.detail || {};
    if (chat && addItem) addItem('send', 'Programar mensagem', () => { onSaved = () => toast('Mensagem programada.'); openSchedule(chat); }, 'Uma vez ou recorrente');
  });

  if (location.pathname !== '/schedules') return;
  // ---------- aba Programados: lista + botão ＋ ----------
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
  const add = el('button', '', '＋ Programar');
  add.type = 'button'; add.setAttribute('aria-label', 'Programar nova mensagem');
  Object.assign(add.style, {width: 'auto', marginTop: '0'});
  header.append(titles, add);
  const list = el('div', 'agent-list');
  view.append(header, list);
  main.append(view);
  const params = new URLSearchParams(location.search);
  add.addEventListener('click', () => { onSaved = () => load(); openSchedule(null); });
  if (params.get('chat')) { onSaved = () => load(); openSchedule({jid: params.get('chat'), name: params.get('name') || ''}); }

  const STATUS = {active: 'Ativo', paused: 'Pausado', finished: 'Concluído'};
  async function act(id, action, confirmText) {
    if (confirmText && !confirm(confirmText)) return;
    try {
      const r = await fetch('/api/schedules/' + encodeURIComponent(id) + '/' + action, {method: 'POST'});
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw Error(data.error || 'Não foi possível concluir.');
      if (action === 'run') toast('Resultado: ' + data.status);
    } catch (error) { toast(error.message); }
    load();
  }
  async function load() {
    try {
      const r = await fetch('/api/schedules'); if (r.status === 401) { location.reload(); return; } if (!r.ok) throw Error();
      const items = (await r.json()).schedules;
      list.replaceChildren();
      if (!items.length) {
        const empty = el('p', 'empty', 'Nenhum envio programado. Toque em ＋ Programar para criar o primeiro.');
        list.append(empty);
      }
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
