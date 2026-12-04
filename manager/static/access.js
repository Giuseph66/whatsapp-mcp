// Pedidos de acesso por conversa (aprovações) e configuração das notificações (configurações).
(() => {
  const STATUS = {pending: 'Aguardando decisão', approved: 'Autorizado', rejected: 'Recusado', expired: 'Expirado'};
  const VIA = {admin: 'pelo painel', notification: 'pela notificação', timeout: 'por tempo', system: 'pelo sistema'};
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };

  function initRequests(view) {
    const list = view.querySelector('#approval-panel-acesso .agent-list');
    if (!list) return;
    let busy = false, loading = false, snapshot;
    async function load() {
      if (busy || loading) return;
      loading = true;
      try {
        const response = await fetch('/api/access-requests'); if (response.status === 401) { location.reload(); return; } if (!response.ok) throw Error();
        const data = await response.json();
        const rows = data.requests.filter((r) => r.status === 'pending').concat(data.requests.filter((r) => r.status !== 'pending').slice(0, 10));
        const nextSnapshot = JSON.stringify(rows);
        if (nextSnapshot === snapshot) return;
        snapshot = nextSnapshot; list.replaceChildren();
        const pendingCount = rows.filter((r) => r.status === 'pending').length;
        view.querySelector('#approval-tab-acesso').textContent = pendingCount ? `Pedidos de acesso (${pendingCount})` : 'Pedidos de acesso';
        if (!rows.length) list.append(el('p', 'empty', 'Nenhum pedido de acesso.'));
        for (const req of rows) {
          const item = el('section', 'agent-item');
          const chat = req.chat_name ? req.chat_name + ' (' + req.chat_jid + ')' : req.chat_jid;
          item.append(el('h2', '', (req.status === 'pending' ? '' : STATUS[req.status] + ' · ') + req.agent_name + ' → ' + chat));
          item.append(el('p', 'approval-body', req.label));
          if (req.reason) item.append(el('p', 'muted', 'Motivo segundo o agente: «' + req.reason + '»'));
          item.append(el('p', 'muted', req.created_at + (req.decided_via ? ' · decidido ' + (VIA[req.decided_via] || req.decided_via) : '') + ' · permissões: ' + req.permissions.join(', ')));
          if (req.status === 'pending') for (const [label, action] of [['Autorizar conversa', 'approve'], ['Recusar', 'reject']]) {
            const button = el('button', action === 'reject' ? 'quiet approval-button' : 'approval-button', label);
            button.addEventListener('click', async () => {
              if (busy) return;
              if (action === 'approve' && !confirm('Autorizar ' + req.agent_name + ' em ' + chat + '?\n\n' + req.label)) return;
              busy = true; button.disabled = true;
              try { const r = await fetch('/api/access-requests/' + encodeURIComponent(req.id) + '/' + action, {method: 'POST'}); if (!r.ok && r.status !== 409) throw Error(); }
              catch (_) { item.append(el('p', 'error', 'Não foi possível concluir.')); }
              finally { busy = false; button.disabled = false; await load(); }
            });
            item.append(button);
          }
          list.append(item);
        }
      } catch (_) { snapshot = undefined; list.replaceChildren(el('p', 'error', 'Não foi possível carregar os pedidos.')); }
      finally { loading = false; }
    }
    load();
    setInterval(() => { if (!document.hidden) load(); }, 5000);
  }

  function field(form, id, labelText, input) {
    input.id = id; const label = el('label', '', labelText); label.htmlFor = id; form.append(label, input); return input;
  }

  function check(form, id, labelText) {
    const input = el('input'); input.type = 'checkbox'; input.id = id;
    const label = el('label', 'access-check'); label.htmlFor = id; label.append(input, document.createTextNode(' ' + labelText)); form.append(label); return input;
  }

  function initSettings(view) {
    const panel = el('section', 'settings-panel access-panel');
    const form = el('form'); const feedback = el('p'); feedback.setAttribute('role', 'status');
    panel.append(el('h2', '', 'Notificações de aprovação'), el('p', 'muted', 'Pedidos de acesso dos agentes aparecem como notificação da área de trabalho com botões Sim/Não e também em Aprovações.'), form);
    const desktop = check(form, 'access-desktop', 'Notificar na área de trabalho (notify-send)');
    const urgency = field(form, 'access-urgency', 'Urgência da notificação', el('select'));
    for (const [value, text] of [['critical', 'Crítica: fica na tela até responder'], ['normal', 'Normal'], ['low', 'Baixa']]) { const o = el('option', '', text); o.value = value; urgency.append(o); }
    const auto = check(form, 'access-auto', 'Autorização de envio dispensa aprovar cada mensagem');
    const num = (id, text, min, max) => { const i = el('input'); i.type = 'number'; i.min = min; i.max = max; i.required = true; return field(form, id, text, i); };
    const expire = num('access-expire', 'Pedido expira após (minutos)', 1, 1440);
    const cooldown = num('access-cooldown', 'Espera após recusa (minutos)', 0, 1440);
    const max = num('access-max', 'Máximo de pedidos pendentes por agente', 1, 50);
    form.append(el('h3', '', 'Regras do envio automático'), el('p', 'muted', 'Fora destas regras o envio fica aguardando aprovação. Anexos sempre exigem aprovação.'));
    const chars = num('access-chars', 'Tamanho máximo do texto (caracteres)', 1, 4096);
    const perHour = num('access-hour', 'Máximo de envios automáticos por conversa por hora (0 = sem limite)', 0, 120);
    const links = check(form, 'access-links', 'Mensagens com link exigem aprovação');
    const groups = check(form, 'access-groups', 'Nunca enviar automaticamente em grupos');
    const suspicious = num('access-suspicious', 'Bloquear após mensagem suspeita recebida nas últimas (horas, 0 desativa)', 0, 720);
    const media = check(form, 'access-media', 'Anexos também saem sem aprovação (desligado: cada arquivo pede aprovação)');
    const activity = check(form, 'access-activity', 'Notificação de atividade por agente, com botão “Pausar agente”');
    const pushDetails = check(form, 'access-push-details', 'Notificação do celular mostra o pedido (agente, conversa, texto) e traz Aprovar/Recusar; desligado: só um resumo');
    const sendsNote = check(form, 'access-sends', 'Notificação Enviar/Recusar para envios pendentes (uma por vez, em fila)');
    const note = el('p', 'muted'); form.append(el('button', '', 'Salvar notificações'), feedback, note);
    const anchor = view.querySelector('.settings-panel'); (anchor ? anchor.parentNode : view).insertBefore(panel, anchor ? anchor.nextSibling : null);
    const fill = (s) => { desktop.checked = s.notify_desktop; urgency.value = s.urgency; auto.checked = s.auto_send; expire.value = s.expire_minutes; cooldown.value = s.cooldown_minutes; max.value = s.max_pending; chars.value = s.auto_max_chars; perHour.value = s.auto_max_per_hour; links.checked = s.auto_block_links; groups.checked = s.auto_block_groups; suspicious.value = s.auto_suspicious_hours; activity.checked = s.notify_activity; media.checked = s.auto_media; sendsNote.checked = s.notify_sends; pushDetails.checked = s.push_details; };
    fetch('/api/access-requests').then((r) => r.ok ? r.json() : Promise.reject()).then((data) => {
      fill(data.settings);
      note.textContent = data.desktop_available ? '' : 'notify-send não encontrado neste servidor: os pedidos aparecem somente no painel.';
    }).catch(() => { feedback.textContent = 'Não foi possível carregar.'; });
    form.addEventListener('submit', async (event) => {
      event.preventDefault(); feedback.textContent = 'Salvando…';
      const body = {notify_desktop: desktop.checked, urgency: urgency.value, auto_send: auto.checked, expire_minutes: Number(expire.value), cooldown_minutes: Number(cooldown.value), max_pending: Number(max.value), auto_max_chars: Number(chars.value), auto_max_per_hour: Number(perHour.value), auto_block_links: links.checked, auto_block_groups: groups.checked, auto_suspicious_hours: Number(suspicious.value), notify_activity: activity.checked, auto_media: media.checked, notify_sends: sendsNote.checked, push_details: pushDetails.checked};
      try {
        const r = await fetch('/api/access-requests/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
        const data = await r.json(); if (!r.ok) throw Error(data.error || '');
        fill(data.settings); feedback.textContent = 'Salvo.';
      } catch (error) { feedback.textContent = 'Erro ao salvar' + (error.message ? ': ' + error.message : '.'); }
    });
  }

  const start = () => {
    if (location.pathname === '/approvals') { const v = document.getElementById('approvals-view'); if (v) initRequests(v); }
    if (location.pathname === '/settings') { const v = document.getElementById('settings-view'); if (v) initSettings(v); }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
