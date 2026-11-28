// Menu lateral (drawer) do mobile: barra superior, acesso rápido, navegação e rodapé (perfil, configurações, tema, sair).
// Reaproveita o <aside> existente; acima de 650px nada muda. Estilos em drawer.css.
(() => {
  const shell = document.querySelector('.shell');
  const aside = shell && shell.querySelector(':scope > aside');
  const nav = aside && aside.querySelector('nav');
  const main = document.querySelector('main.workspace');
  if (!shell || !aside || !nav || !main) return;

  const mobile = window.matchMedia('(max-width: 650px)');
  const nf = new Intl.NumberFormat('pt-BR');

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }
  function link(href, className) { const a = el('a', className); a.href = href; return a; }
  function glyph(text) { const s = el('span', null, text); s.setAttribute('aria-hidden', 'true'); return s; }

  // ---------- barra superior ----------
  const current = nav.querySelector('a[aria-current="page"]');
  const pageName = current ? [...current.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim() : document.title.split('·')[0].trim();

  const topbar = el('div', 'topbar');
  const menuButton = el('button', 'topbar-menu');
  menuButton.type = 'button';
  menuButton.setAttribute('aria-label', 'Abrir menu');
  menuButton.setAttribute('aria-expanded', 'false');
  menuButton.setAttribute('aria-controls', 'drawer');
  menuButton.append(el('span', 'burger'));
  const topPending = link('/approvals', 'topbar-pending');
  topPending.hidden = true;
  const topPendingCount = el('span');
  topPending.append(glyph('✓'), topPendingCount);
  const topConn = link('/', 'topbar-conn');
  const topDot = el('span', 'tone-dot');
  topDot.setAttribute('aria-hidden', 'true');
  topConn.append(topDot);
  topConn.setAttribute('aria-label', 'Conexão do WhatsApp: verificando');
  topbar.append(menuButton, el('span', 'topbar-title', pageName || 'Menu'), topPending, topConn);
  shell.prepend(topbar);

  const backdrop = el('div', 'drawer-backdrop');
  document.body.append(backdrop);

  // ---------- drawer ----------
  aside.id = 'drawer';
  aside.setAttribute('aria-label', 'Menu principal');

  const closeButton = el('button', 'drawer-close', '✕');
  closeButton.type = 'button';
  closeButton.setAttribute('aria-label', 'Fechar menu');

  // acesso rápido
  const quick = el('section', 'drawer-quick');
  quick.setAttribute('aria-label', 'Acesso rápido');
  quick.append(el('p', 'drawer-section-label', 'ACESSO RÁPIDO'));
  const grid = el('div', 'quick-grid');
  const tiles = {};
  for (const [key, href, icon, name] of [['chats', '/chats', '▤', 'Conversas'], ['approvals', '/approvals', '✓', 'Aprovações'], ['agents', '/agents', '♙', 'Agentes'], ['activity', '/activity', '≡', 'Atividades']]) {
    const tile = link(href, 'quick-tile');
    if (location.pathname === href) tile.setAttribute('aria-current', 'page');
    const badge = el('b', 'quick-badge');
    badge.hidden = true;
    const note = el('small', null, ' ');
    tile.append(glyph(icon), el('strong', null, name), note, badge);
    grid.append(tile);
    tiles[key] = { note, badge, tile };
  }
  quick.append(grid);

  // rodapé
  const foot = el('div', 'drawer-foot');
  const profile = el('p', 'drawer-profile');
  const who = el('span');
  who.append(el('strong', null, 'Administrador'), el('small', null, 'Ambiente local'));
  profile.append(el('span', 'avatar', 'A'), who);
  const settings = link('/settings', 'drawer-item');
  settings.append(glyph('⚙'), document.createTextNode('Configurações'));
  if (location.pathname === '/settings') settings.setAttribute('aria-current', 'page');
  const themeButton = el('button', 'drawer-item');
  themeButton.type = 'button';
  const themeGlyph = glyph('◐');
  const themeLabel = el('span');
  themeButton.append(themeGlyph, themeLabel);
  function syncTheme() {
    const dark = document.documentElement.dataset.theme === 'dark';
    themeGlyph.textContent = dark ? '☀' : '◐';
    themeLabel.textContent = dark ? 'Tema claro' : 'Tema escuro';
  }
  syncTheme();
  themeButton.addEventListener('click', () => {
    const original = document.getElementById('theme-toggle'); // theme.js guarda a escolha; reaproveita a lógica
    if (original) original.click();
    else {
      const value = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = value;
      try { localStorage.setItem('managerTheme', value); } catch (_) {}
    }
    syncTheme();
  });
  const logout = el('form');
  logout.method = 'post';
  logout.action = '/logout';
  const logoutButton = el('button', 'drawer-item drawer-logout');
  logoutButton.type = 'submit';
  logoutButton.append(glyph('⏻'), document.createTextNode('Sair'));
  logout.append(logoutButton);
  const row = el('div', 'drawer-foot-row');
  row.append(settings, themeButton);
  foot.append(profile, row, logout);

  aside.append(closeButton, quick, foot);

  // ---------- dados ----------
  const STATES = {
    connected: ['WhatsApp conectado', 'Sincronizando mensagens', 'ok'],
    connecting: ['Conectando…', 'WhatsApp', 'warn'],
    pairing: ['Aguardando vínculo', 'Escaneie o código na Visão geral', 'warn'],
    disconnected: ['WhatsApp desconectado', 'Tentando reconectar', 'bad'],
    logged_out: ['Sessão encerrada', 'Vincule o celular de novo', 'bad'],
    outdated: ['Cliente desatualizado', 'O serviço local precisa de atualização', 'bad'],
    error: ['Erro de conexão', 'Tentando de novo', 'bad'],
    unavailable: ['Serviço local parado', 'Inicie o serviço do WhatsApp', 'bad'],
  };
  const TONE_LABEL = { ok: 'ok', warn: 'atenção', bad: 'problema' };

  function render(data) {
    const [title, , tone] = STATES[data.connection && data.connection.state] || ['Estado desconhecido', 'WhatsApp', 'warn'];
    topDot.dataset.tone = tone;
    topConn.setAttribute('aria-label', 'Conexão do WhatsApp: ' + title + ' (' + TONE_LABEL[tone] + ')');

    const metrics = data.metrics && data.metrics.available ? data.metrics : null;
    tiles.chats.note.textContent = metrics ? nf.format(metrics.chats) + ' conversas' : 'Sem dados';
    tiles.agents.note.textContent = metrics ? nf.format(metrics.agents_active) + ' ativos' : 'Sem dados';
    tiles.activity.note.textContent = metrics ? nf.format(metrics.calls) + ' consultas' : 'Sem dados';

    const approvals = data.approvals;
    const pending = approvals ? Number(approvals.pending) || 0 : 0;
    const uncertain = approvals ? Number(approvals.uncertain) || 0 : 0;
    tiles.approvals.badge.hidden = pending === 0;
    tiles.approvals.badge.textContent = String(pending);
    const parts = [];
    if (pending) parts.push(pending === 1 ? '1 aguardando' : pending + ' aguardando');
    if (uncertain) parts.push(uncertain === 1 ? '1 incerto' : uncertain + ' incertos');
    tiles.approvals.note.textContent = !approvals ? ' ' : parts.length ? parts.join(', ') : 'Nada pendente';
    topPending.hidden = pending === 0;
    topPendingCount.textContent = String(pending);
    topPending.setAttribute('aria-label', pending === 1 ? '1 envio aguardando aprovação' : pending + ' envios aguardando aprovação');
  }

  function renderOffline() {
    topDot.dataset.tone = 'bad';
    topConn.setAttribute('aria-label', 'Conexão do WhatsApp: sem resposta do painel (problema)');
  }

  let open = false, loading = false, timer = 0;
  async function load() {
    if (loading || document.hidden || !mobile.matches) return;
    loading = true;
    try {
      const response = await fetch('/api/status?days=1');
      if (!response.ok) throw new Error('status');
      render(await response.json());
    } catch (_) { renderOffline(); }
    finally { loading = false; }
  }
  function schedule() {
    clearTimeout(timer);
    if (!mobile.matches) return;
    timer = setTimeout(async () => { await load(); schedule(); }, open ? 15000 : 60000);
  }

  // ---------- abrir / fechar ----------
  function setOpen(value, restoreFocus = true) {
    open = value && mobile.matches;
    document.body.classList.toggle('drawer-open', open);
    menuButton.setAttribute('aria-expanded', String(open));
    menuButton.setAttribute('aria-label', open ? 'Fechar menu' : 'Abrir menu');
    aside.inert = mobile.matches && !open;
    main.inert = open;
    topbar.inert = open;
    if (open) { closeButton.focus(); load(); }
    else if (restoreFocus && mobile.matches) menuButton.focus();
    schedule();
  }
  menuButton.addEventListener('click', () => setOpen(!open));
  closeButton.addEventListener('click', () => setOpen(false));
  backdrop.addEventListener('click', () => setOpen(false));
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && open) setOpen(false); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { load(); schedule(); } });

  // gesto: arrastar da borda esquerda abre, arrastar o drawer para a esquerda fecha
  let startX = null, startY = 0, gesture = null;
  document.addEventListener('touchstart', event => {
    if (!mobile.matches || event.touches.length !== 1) return;
    startX = event.touches[0].clientX; startY = event.touches[0].clientY;
    gesture = open ? 'close' : startX <= 24 ? 'open' : null;
  }, { passive: true });
  document.addEventListener('touchmove', event => {
    if (startX === null || !gesture) return;
    const dx = event.touches[0].clientX - startX, dy = event.touches[0].clientY - startY;
    if (Math.abs(dy) > Math.abs(dx)) return;
    if (gesture === 'open' && dx > 60) { startX = null; setOpen(true); }
    else if (gesture === 'close' && dx < -60) { startX = null; setOpen(false); }
  }, { passive: true });
  document.addEventListener('touchend', () => { startX = null; }, { passive: true });

  function onViewportChange() {
    if (!mobile.matches) {
      open = false;
      document.body.classList.remove('drawer-open');
      aside.inert = false; main.inert = false; topbar.inert = false;
      clearTimeout(timer);
    } else {
      aside.inert = !open;
      load(); schedule();
    }
  }
  mobile.addEventListener('change', onViewportChange);
  onViewportChange();
})();
