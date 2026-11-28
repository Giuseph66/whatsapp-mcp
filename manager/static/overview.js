// Visão geral: estado da conexão, o que precisa do dono, números-chave, gráfico e sistema.
// app.js chama window.refreshOverview() a cada 15 s (e depois de "Reconectar"). Só textContent/createElement, nada de innerHTML.
(() => {
  const nf = new Intl.NumberFormat('pt-BR');
  const $ = id => document.getElementById(id);
  const fmt = n => (n == null || Number.isNaN(Number(n))) ? '—' : nf.format(n);
  const pad = n => String(n).padStart(2, '0');
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  // ---------- conexão ----------
  // tone: ok | warn | bad. action: 'pair' mostra QR/botão, 'reconnect' só o botão, 'hint' explica como iniciar o serviço.
  const STATES = {
    connected: { tone: 'ok', title: 'WhatsApp conectado', detail: 'Suas mensagens estão sendo sincronizadas.' },
    connecting: { tone: 'warn', title: 'Conectando ao WhatsApp…', detail: 'Costuma levar alguns segundos.' },
    pairing: { tone: 'warn', title: 'Vincule seu celular', detail: 'Escaneie o código abaixo para conectar este computador.', action: 'pair' },
    disconnected: { tone: 'bad', title: 'WhatsApp desconectado', detail: 'O painel tenta reconectar sozinho. Se demorar, use o botão.', action: 'reconnect' },
    logged_out: { tone: 'bad', title: 'Celular desvinculado', detail: 'O WhatsApp encerrou a sessão deste computador. Vincule de novo para voltar a receber mensagens.', action: 'pair' },
    outdated: { tone: 'bad', title: 'WhatsApp pede atualização', detail: 'A versão do cliente local ficou antiga. Vincular de novo não resolve: atualize o serviço local do WhatsApp (bridge).' },
    error: { tone: 'bad', title: 'Erro na conexão', detail: 'Algo falhou ao falar com o WhatsApp. O painel tenta de novo sozinho.', action: 'reconnect' },
    unavailable: { tone: 'bad', title: 'Serviço do WhatsApp parado', detail: 'O programa local que fala com o WhatsApp (bridge) não está respondendo. Inicie-o e esta página atualiza sozinha.', action: 'hint' },
  };
  const UNKNOWN = { tone: 'warn', title: 'Estado de conexão desconhecido', detail: 'O serviço local respondeu algo inesperado. Aguarde alguns segundos.' };
  const HINT = 'Se instalou com systemd: systemctl --user start whatsapp-mcp-bridge';

  let lastQrAt = 0, quickTimer = 0, inflight = false;

  function setDot(tone, label) {
    const dot = $('conn-dot');
    dot.dataset.tone = tone;
    dot.title = label;
    dot.setAttribute('aria-label', 'WhatsApp: ' + label);
  }

  function renderConnection(connection) {
    const state = STATES[connection && connection.state] || UNKNOWN;
    setDot(state.tone === 'ok' ? 'ok' : 'bad', state.title); // só verde ou vermelho
    $('status-hero').hidden = state.tone === 'ok'; // conectado: nada além do pontinho; com problema aparece o painel de ação
    $('status-hero').dataset.tone = state.tone;
    $('connection').textContent = state.title;
    $('connection-detail').textContent = state.detail;

    const pairing = $('pairing'), qr = $('qr'), steps = $('pairing-steps'), hint = $('pairing-hint'), button = $('reconnect');
    const wantsPair = state.action === 'pair', wantsReconnect = state.action === 'reconnect', wantsHint = state.action === 'hint';
    pairing.hidden = !(wantsPair || wantsReconnect || wantsHint);
    steps.hidden = !wantsPair;
    hint.hidden = !wantsHint;
    hint.textContent = wantsHint ? HINT : '';
    button.hidden = wantsHint;
    button.textContent = wantsReconnect ? 'Reconectar' : 'Gerar novo código';
    const showQr = wantsPair && !!(connection && connection.qrAvailable);
    qr.hidden = !showQr;
    if (showQr && Date.now() - lastQrAt > 15000) { qr.src = '/api/qr?t=' + Date.now(); lastQrAt = Date.now(); }
    if (!showQr) lastQrAt = 0;
    return state;
  }

  // ---------- precisa de você ----------
  function attentionItem(tone, title, detail, href, actionLabel) {
    const item = el('li', 'ov-item');
    item.dataset.tone = tone;
    const text = el('span', 'ov-item-text');
    text.append(el('strong', null, title), el('small', null, detail));
    item.append(text);
    if (href) { const a = el('a', 'ov-action', actionLabel); a.href = href; item.append(a); }
    return item;
  }

  function renderAttention(data, state) {
    const list = $('attention-list');
    list.replaceChildren();
    const approvals = data.approvals, system = data.system || {}, metrics = data.metrics || {};
    const pending = approvals ? Number(approvals.pending) || 0 : 0, uncertain = approvals ? Number(approvals.uncertain) || 0 : 0;
    if (pending) list.append(attentionItem('warn', plural(pending, 'envio aguardando', 'envios aguardando') + ' sua aprovação', 'Agentes pediram para enviar mensagens. Nada é enviado sem você.', '/approvals', 'Revisar'));
    if (uncertain) list.append(attentionItem('bad', plural(uncertain, 'envio com resultado incerto', 'envios com resultado incerto'), 'A conexão caiu durante o envio. Confira no WhatsApp antes de tentar de novo.', '/approvals', 'Conferir'));
    if (system.storage_percent != null && system.storage_percent >= 90) list.append(attentionItem('bad', 'Armazenamento quase cheio (' + system.storage_percent.toLocaleString('pt-BR') + '%)', 'Mídias e bancos de dados precisam de espaço para continuar sincronizando.', '#system-title', 'Ver sistema'));
    if (system.memory_percent != null && system.memory_percent >= 90) list.append(attentionItem('warn', 'Memória quase esgotada (' + system.memory_percent.toLocaleString('pt-BR') + '%)', 'O computador pode ficar lento ou encerrar programas.', '#system-title', 'Ver sistema'));
    if (metrics.available === false && state.tone === 'ok') list.append(attentionItem('warn', 'Ainda não há mensagens sincronizadas', 'O banco de mensagens não foi encontrado. Ele aparece depois que o WhatsApp sincroniza.'));
    if (!list.children.length) {
      const empty = el('li', 'ov-empty');
      empty.append(el('span', 'ov-check', '✓'), document.createTextNode(' Tudo em ordem. Nada esperando por você.'));
      list.append(empty);
    }
  }

  // ---------- números ----------
  function renderNumbers(data) {
    const m = data.metrics && data.metrics.available ? data.metrics : null;
    const approvals = data.approvals;
    const set = (id, value) => { $(id).textContent = value; };
    const val = key => m && m[key] != null ? fmt(m[key]) : '—';

    set('kpi-today', val('today'));
    set('kpi-today-note', m ? fmt(m.messages) + ' no total' : 'Sem dados ainda');
    set('chats', val('chats'));
    set('kpi-chats-note', m ? plural(Number(m.groups) || 0, 'grupo', 'grupos') : 'Sem dados ainda');
    set('agents-count', val('agents_active'));
    set('agents-detail', m ? 'de ' + fmt(m.agents) + ' cadastrados' : 'Sem dados ainda');

    const pending = approvals ? Number(approvals.pending) || 0 : null, uncertain = approvals ? Number(approvals.uncertain) || 0 : 0;
    set('kpi-approvals', pending == null ? '—' : fmt(pending));
    set('kpi-approvals-note', pending == null ? ' ' : pending ? 'aguardando sua revisão' : uncertain ? plural(uncertain, 'resultado incerto', 'resultados incertos') : 'Nada pendente');
    $('kpi-approvals-card').dataset.tone = pending || uncertain ? 'warn' : '';

    for (const [id, key] of [['messages', 'messages'], ['received', 'received'], ['sent', 'sent'], ['audio-count', 'audio'], ['transcribed-count', 'transcribed'], ['documents-count', 'documents'], ['groups-count', 'groups'], ['calls-count', 'calls'], ['calls-errors', 'calls_errors'], ['consulted-count', 'messages_consulted'], ['unique-count', 'messages_unique']]) set(id, val(key));

    // recebidas x enviadas
    const bar = $('split-bar');
    if (m && m.messages > 0) {
      const inbound = Math.round(m.received / m.messages * 100);
      bar.children[0].style.width = inbound + '%';
      bar.children[1].style.width = (100 - inbound) + '%';
      bar.setAttribute('aria-label', 'Recebidas ' + inbound + '%, enviadas ' + (100 - inbound) + '%');
      if ($('split-note')) set('split-note', inbound + '% recebidas · ' + (100 - inbound) + '% enviadas');
    } else {
      if ($('split-note')) set('split-note', 'Sem mensagens ainda'); bar.children[0].style.width = '0%'; bar.children[1].style.width = '0%'; bar.setAttribute('aria-label', 'Sem mensagens'); }

    // áudios transcritos
    const progress = $('transcribed-bar');
    if (m && m.audio > 0) {
      const pct = Math.min(100, Math.round(m.transcribed / m.audio * 100));
      progress.firstElementChild.style.width = pct + '%';
      progress.setAttribute('aria-valuenow', String(pct));
      progress.setAttribute('aria-valuetext', pct + '% dos áudios transcritos');
      set('transcribed-note', fmt(m.transcribed) + ' de ' + fmt(m.audio) + ' áudios transcritos (' + pct + '%)');
    } else { progress.firstElementChild.style.width = '0%'; progress.removeAttribute('aria-valuenow'); set('transcribed-note', m ? 'Nenhum áudio sincronizado' : 'Sem dados ainda'); }

    set('calls-detail', m ? (m.calls ? fmt(m.calls_success) + ' com sucesso · ' + fmt(m.sent_by_agents || 0) + ' mensagens enviadas por agentes' : 'Nenhum agente consultou seus dados ainda') : 'Sem dados ainda');
  }

  // ---------- sistema ----------
  function meter(id, valueId, percent, missing = '—') {
    const track = $(id), text = $(valueId);
    if (percent == null || Number.isNaN(Number(percent))) {
      text.textContent = missing; track.removeAttribute('aria-valuenow'); track.removeAttribute('aria-valuetext'); track.dataset.level = ''; track.firstElementChild.style.width = '0%';
      return;
    }
    const n = Math.max(0, Math.min(100, Number(percent)));
    text.textContent = n.toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + '%';
    track.setAttribute('aria-valuenow', String(n));
    track.setAttribute('aria-valuetext', text.textContent);
    track.dataset.level = n >= 90 ? 'bad' : n >= 70 ? 'warn' : 'ok';
    track.firstElementChild.style.width = n + '%';
  }

  function uptimeLabel(seconds) {
    const m = Math.floor((Number(seconds) || 0) / 60);
    if (m < 60) return m + ' min';
    const h = Math.floor(m / 60);
    return h < 24 ? h + ' h ' + (m % 60) + ' min' : Math.floor(h / 24) + ' d ' + (h % 24) + ' h';
  }

  function renderSystem(system) {
    system = system || {};
    meter('cpu-track', 'cpu-count', system.cpu_percent, 'medindo…'); // a 1ª leitura após iniciar o painel ainda não tem base de comparação
    meter('memory-track', 'memory-count', system.memory_percent);
    meter('storage-track', 'storage-count', system.storage_percent);
    $('uptime-count').textContent = uptimeLabel(system.uptime_seconds);
  }

  // ---------- gráfico ----------
  const dayKey = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());

  // O servidor só devolve períodos com mensagens; aqui o eixo fica contínuo, com zero nos vazios.
  function buckets(days, graph, unit) {
    const byKey = new Map(graph.map(row => [row.date, row]));
    const rows = [], now = new Date();
    if (unit === 'hour') {
      for (let i = 23; i >= 0; i--) {
        const d = new Date(now.getTime() - i * 3600000);
        const key = dayKey(d) + ' ' + pad(d.getHours()) + ':00', row = byKey.get(key);
        rows.push({ key, label: pad(d.getHours()) + 'h', full: pad(d.getDate()) + '/' + pad(d.getMonth() + 1) + ' ' + pad(d.getHours()) + 'h', received: row ? row.received : 0, sent: row ? row.sent : 0 });
      }
      return rows;
    }
    const count = days === 1 ? 2 : days; // servidor antigo sem graph_unit: 24 h = ontem + hoje
    for (let i = count - 1; i >= 0; i--) {
      const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i);
      const key = dayKey(d), row = byKey.get(key), label = pad(d.getDate()) + '/' + pad(d.getMonth() + 1);
      rows.push({ key, label, full: label, received: row ? row.received : 0, sent: row ? row.sent : 0 });
    }
    return rows;
  }

  function renderChart(data, days) {
    const chart = $('message-chart'), summary = $('chart-summary');
    chart.replaceChildren();
    const m = data.metrics;
    const empty = text => { const p = el('p', 'empty', text); chart.append(p); };
    if (!m || !m.available) { summary.textContent = ' '; empty('Ainda não há mensagens sincronizadas.'); return; }
    const rows = buckets(days, m.graph || [], m.graph_unit);
    const received = rows.reduce((sum, r) => sum + r.received, 0), sent = rows.reduce((sum, r) => sum + r.sent, 0);
    const scope = days === 1 ? 'nas últimas 24 horas' : 'nos últimos ' + days + ' dias';
    summary.textContent = fmt(received) + ' recebidas e ' + fmt(sent) + ' enviadas ' + scope;
    if (!received && !sent) { empty('Nenhuma mensagem ' + scope + '.'); return; }
    const maximum = Math.max(1, ...rows.flatMap(r => [r.received, r.sent]));
    const showValues = rows.length <= 8, every = rows.length > 24 ? 4 : rows.length > 12 ? 2 : 1;
    rows.forEach((row, index) => {
      const column = el('div', 'ov-col');
      column.setAttribute('role', 'img');
      const text = row.full + ': ' + plural(row.received, 'recebida', 'recebidas') + ', ' + plural(row.sent, 'enviada', 'enviadas');
      column.setAttribute('aria-label', text);
      column.title = text;
      const bars = el('div', 'ov-bars');
      for (const [key, className] of [['received', 'in'], ['sent', 'out']]) {
        const bar = el('i', className);
        bar.style.height = row[key] ? Math.max(2, row[key] / maximum * 100) + '%' : '0%';
        if (!row[key]) bar.style.visibility = 'hidden'; // sem isso a borda do "enviadas" desenha um fiapo
        bars.append(bar);
      }
      column.append(bars, el('small', 'ov-label', (rows.length - 1 - index) % every === 0 ? row.label : ' '));
      if (showValues) column.append(el('small', 'ov-val', row.received + ' · ' + row.sent));
      chart.append(column);
    });
  }

  // ---------- ciclo ----------
  window.refreshOverview = async function refreshOverview() {
    if (inflight) return;
    inflight = true;
    const days = Number($('chart-period').value) || 7;
    try {
      const response = await fetch('/api/status?days=' + encodeURIComponent(days));
      if (response.status === 401) { location.reload(); return; }
      if (!response.ok) throw new Error('status');
      const data = await response.json();
      const state = renderConnection(data.connection);
      renderAttention(data, state);
      renderNumbers(data);
      renderSystem(data.system);
      renderChart(data, days);
      $('ov-updated').textContent = 'Atualizado às ' + new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      clearTimeout(quickTimer);
      if (data.connection && data.connection.state === 'pairing') quickTimer = setTimeout(window.refreshOverview, 4000); // o QR expira em ~20 s
    } catch (_) {
      setDot('bad', 'sem resposta do painel');
      $('status-hero').hidden = false;
      $('pairing').hidden = true;
      $('status-hero').dataset.tone = 'bad';
      $('connection').textContent = 'Não foi possível consultar o painel';
      $('connection-detail').textContent = 'Tentando de novo em instantes.';
      $('ov-updated').textContent = '';
    } finally { inflight = false; }
  };
})();
