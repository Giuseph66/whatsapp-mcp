if ('serviceWorker' in navigator && 'PushManager' in window && window.isSecureContext) {
  const ready = navigator.serviceWorker.register('/sw.js');
  const grid = document.querySelector('#settings-view .settings-grid');
  if (grid) {
    const section = document.createElement('section');
    section.className = 'settings-panel';
    section.innerHTML = '<p class="eyebrow">ESTE DISPOSITIVO</p><h2>Notificações</h2><p class="muted">Receba avisos de solicitações e bloqueios, sem conteúdo de conversas.</p><button type="button">Ativar notificações</button><button type="button" class="quiet">Desativar</button><p role="status"></p>';
    grid.append(section);
    const [enable, disable] = section.querySelectorAll('button');
    const feedback = section.querySelector('[role=status]');
    enable.onclick = async () => {
      try {
        if (await Notification.requestPermission() !== 'granted') throw Error('Permissão não concedida no Android.');
        const registration = await ready;
        const response = await fetch('/api/push');
        if (!response.ok) throw Error('Entre no painel novamente.');
        const key = (await response.json()).public_key;
        const subscription = await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key});
        const saved = await fetch('/api/push', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(subscription)});
        if (!saved.ok) throw Error('Não foi possível ativar neste navegador.');
        feedback.textContent = 'Notificações ativadas neste dispositivo.';
      } catch (error) { feedback.textContent = error.message || 'Não foi possível ativar as notificações.'; }
    };
    disable.onclick = async () => {
      try {
        const registration = await ready;
        const subscription = await registration.pushManager.getSubscription();
        if (subscription) {
          const response = await fetch('/api/push', {method:'DELETE', headers:{'Content-Type':'application/json'}, body:JSON.stringify({endpoint:subscription.endpoint})});
          if (!response.ok) throw Error('Não foi possível desativar.');
          await subscription.unsubscribe();
        }
        feedback.textContent = 'Notificações desativadas neste dispositivo.';
      } catch (error) { feedback.textContent = error.message || 'Não foi possível desativar.'; }
    };
  }
  ready.catch(() => {});
}
