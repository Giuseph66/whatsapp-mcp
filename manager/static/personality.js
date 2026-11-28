// Configurações em abas: "Geral" (painéis existentes) e "Personalidade" (guia de estilo dos agentes).
(() => {
  if (location.pathname !== '/settings') return;
  const view = document.getElementById('settings-view');
  const grid = view && view.querySelector('.settings-grid');
  if (!grid) return;
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };

  // ---------- abas ----------
  const tabs = el('div', 'settings-tabs');
  tabs.setAttribute('role', 'tablist');
  Object.assign(tabs.style, {display: 'flex', gap: '8px', margin: '0 0 20px', flexWrap: 'wrap'});
  const pane = el('section', 'settings-panel personality-panel');
  pane.id = 'personality-pane';
  pane.hidden = true;
  const defs = [['geral', 'Geral', grid], ['personalidade', 'Personalidade', pane]];
  const buttons = {};
  for (const [key, label, target] of defs) {
    const button = el('button', '', label);
    button.type = 'button';
    button.setAttribute('role', 'tab');
    Object.assign(button.style, {width: 'auto', marginTop: '0'});
    button.addEventListener('click', () => select(key, true));
    target.setAttribute('role', 'tabpanel');
    buttons[key] = button;
    tabs.append(button);
  }
  grid.before(tabs);
  grid.after(pane);
  function select(key, push) {
    for (const [name, , target] of defs) {
      const active = name === key;
      target.hidden = !active;
      buttons[name].setAttribute('aria-selected', String(active));
      buttons[name].className = active ? '' : 'quiet';
    }
    if (push) history.replaceState(null, '', key === 'geral' ? '/settings' : '/settings#personalidade');
    if (key === 'personalidade') load();
  }

  // ---------- painel ----------
  pane.append(el('p', 'eyebrow', 'ESTILO DE ATENDIMENTO'), el('h2', '', 'Personalidade'),
    el('p', 'muted', 'Guia que os agentes consultam (ferramenta get_personality) antes de escrever para seus contatos, para responder do seu jeito e não parecer um robô. Não coloque senhas, chaves PIX ou dados de clientes aqui.'));
  const form = el('form');
  const enabledLabel = el('label', 'access-check');
  const enabled = el('input'); enabled.type = 'checkbox'; enabled.id = 'personality-enabled';
  enabledLabel.htmlFor = enabled.id; enabledLabel.append(enabled, document.createTextNode(' Agentes devem seguir esta personalidade'));
  const textLabel = el('label', '', 'Guia de estilo'); textLabel.htmlFor = 'personality-text';
  const text = el('textarea'); text.id = 'personality-text'; text.maxLength = 20000; text.spellcheck = false;
  Object.assign(text.style, {width: '100%', minHeight: '60vh', fontFamily: 'ui-monospace, monospace', fontSize: '13px', lineHeight: '1.5', padding: '12px', boxSizing: 'border-box'});
  const meta = el('p', 'muted');
  const save = el('button', '', 'Salvar personalidade'); save.type = 'submit';
  const feedback = el('p'); feedback.setAttribute('role', 'status');
  form.append(enabledLabel, textLabel, text, meta, save, feedback);
  pane.append(form);

  const count = () => { meta.textContent = text.value.length + ' / 20000 caracteres' + (loadedAt ? ' · atualizado em ' + new Date(loadedAt).toLocaleString('pt-BR') : ''); };
  let loaded = false, loadedAt = null;
  async function load() {
    if (loaded) return;
    try {
      const r = await fetch('/api/personality'); if (r.status === 401) { location.reload(); return; } if (!r.ok) throw Error();
      const data = await r.json();
      text.value = data.text; enabled.checked = data.enabled; loadedAt = data.updated_at; loaded = true; count();
    } catch (_) { feedback.textContent = 'Não foi possível carregar a personalidade.'; }
  }
  text.addEventListener('input', count);
  form.addEventListener('submit', async (event) => {
    event.preventDefault(); feedback.textContent = 'Salvando…'; save.disabled = true;
    try {
      const r = await fetch('/api/personality', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({text: text.value, enabled: enabled.checked})});
      const data = await r.json(); if (!r.ok) throw Error(data.error || '');
      loadedAt = data.updated_at; count(); feedback.textContent = 'Salvo. Os agentes já recebem a nova versão.';
    } catch (error) { feedback.textContent = 'Erro ao salvar' + (error.message ? ': ' + error.message : '.'); }
    save.disabled = false;
  });

  select(location.hash === '#personalidade' ? 'personalidade' : 'geral', false);
})();
