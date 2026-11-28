// The caller supplies a message from the selected, authenticated conversation.
window.appendWhatsAppMedia = function (container, message, chatJid) {
  const kind = message.media_type;
  if (!['audio', 'image', 'sticker', 'video', 'document'].includes(kind) || !message.id || !chatJid) return;
  const wrapper = document.createElement('div'); wrapper.className = 'message-media';
  const url = '/api/media?' + new URLSearchParams({chat_jid: chatJid, message_id: message.id});
  if (kind === 'document') {
    const link = document.createElement('a'); link.href = url; link.download = '';
    link.textContent = '📎 ' + (message.filename || 'Baixar documento'); wrapper.append(link);
  } else {
    if (kind === 'audio') {
      const label = document.createElement('strong'); label.className = 'audio-label';
      label.textContent = message.is_from_me ? 'Áudio enviado' : 'Áudio recebido'; wrapper.append(label);
    }
    const media = document.createElement(kind === 'audio' ? 'audio' : kind === 'video' ? 'video' : 'img');
    if (kind === 'audio' || kind === 'video') { media.controls = true; media.preload = 'metadata'; }
    else { media.alt = kind === 'sticker' ? 'Figurinha' : 'Imagem'; media.loading = 'lazy'; media.decoding = 'async'; }
    let compatibilityAttempted = false;
    media.addEventListener('error', () => {
      if (kind === 'audio' && !compatibilityAttempted) {
        compatibilityAttempted = true;
        media.src = url; media.load();
        return;
      }
      const text = document.createElement('p'); text.className = 'muted';
      text.textContent = 'Mídia indisponível ou formato não suportado neste navegador.';
      const download = document.createElement('a'); download.href = url; download.download = ''; download.textContent = 'Tentar baixar';
      media.replaceWith(text, download);
    });
    if (kind === 'audio') media.src = url + '&format=mp3';
    else media.src = url;
    wrapper.append(media);
    if (kind === 'audio') {
      const canvas = document.createElement('canvas'); canvas.className = 'audio-waveform'; canvas.width = 240; canvas.height = 30;
      canvas.setAttribute('aria-label', 'Forma de onda do áudio'); canvas.hidden = true; wrapper.insertBefore(canvas, media);
      let started = false;
      async function drawWaveform() {
        if (started || !Number.isFinite(media.duration) || media.duration > 180) return;
        started = true;
        try {
          const response = await fetch(media.currentSrc || url); if (!response.ok || Number(response.headers.get('Content-Length') || 0) > 8 * 1024 * 1024) return;
          const data = await response.arrayBuffer(); if (data.byteLength > 8 * 1024 * 1024) return;
          const AudioContextClass = window.AudioContext || window.webkitAudioContext; if (!AudioContextClass) return;
          const context = new AudioContextClass();
          try {
            const decoded = await context.decodeAudioData(data);
            const samples = decoded.getChannelData(0), drawing = canvas.getContext('2d');
            drawing.strokeStyle = '#69a785'; drawing.lineWidth = 2; drawing.lineCap = 'round';
            for (let i = 0; i < 48; i++) {
              const start = Math.floor(i * samples.length / 48), end = Math.floor((i + 1) * samples.length / 48), step = Math.max(1, Math.floor((end - start) / 128));
              let peak = 0; for (let j = start; j < end; j += step) peak = Math.max(peak, Math.abs(samples[j]));
              const height = Math.max(2, Math.min(26, peak * 26)); drawing.beginPath(); drawing.moveTo(i * 5 + 2, 15 - height / 2); drawing.lineTo(i * 5 + 2, 15 + height / 2); drawing.stroke();
            }
            canvas.hidden = false;
          } finally { await context.close(); }
        } catch (_) { canvas.hidden = true; }
      }
      media.addEventListener('loadedmetadata', drawWaveform, {once: true});
    }
  }
  if (kind === 'audio') {
    const section = document.createElement('div'); section.className = 'transcription';
    const button = document.createElement('button'); button.type = 'button'; button.className = 'quiet';
    const text = document.createElement('p');
    section.append(button, text); wrapper.append(section);
    let timer;
    function show(result) {
      if (result.status === 'done') { button.hidden = true; text.textContent = 'Transcrição: ' + result.text; }
      else if (result.status === 'pending' || result.status === 'processing') { button.hidden = true; text.textContent = result.status === 'pending' ? 'Na fila de transcrição…' : 'Transcrevendo localmente…'; timer = setTimeout(poll, 4000); }
      else { button.hidden = false; button.textContent = result.status === 'error' ? 'Tentar transcrever novamente' : 'Transcrever áudio'; text.textContent = result.status === 'error' ? 'Não foi possível transcrever.' : ''; }
    }
    async function poll() {
      if (!section.isConnected) { clearTimeout(timer); return; }
      try { const response = await fetch('/api/transcriptions?' + new URLSearchParams({chat_jid: chatJid, message_id: message.id})); if (!response.ok) throw Error(); show(await response.json()); }
      catch (_) { button.hidden = false; button.textContent = 'Verificar transcrição'; text.textContent = 'Não foi possível consultar a transcrição.'; }
    }
    button.addEventListener('click', async () => {
      button.disabled = true;
      try { const response = await fetch('/api/transcriptions', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({chat_jid: chatJid, message_id: message.id})}); if (!response.ok) throw Error(); show(await response.json()); }
      catch (_) { text.textContent = 'Não foi possível solicitar a transcrição.'; }
      finally { button.disabled = false; }
    });
    show(message.transcription || {status: 'none'});
  }
  container.append(wrapper);
};
