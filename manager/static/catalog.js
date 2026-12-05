window.initCatalog = function (page) {
  const titles = {contacts: 'Contatos', groups: 'Grupos', projects: 'Projetos'};
  document.title = titles[page] + ' · WhatsApp MCP Manager';
  async function request(url, body) {
    const response = await fetch(url, body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    if (response.status === 401) { location.reload(); throw Error(); }
    if (!response.ok) throw Error('Não foi possível concluir a operação.');
    return response.status === 204 ? null : response.json();
  }
  function button(label, handler) { const b = document.createElement('button'); b.type='button'; b.className='quiet'; b.textContent=label; b.addEventListener('click',handler); return b; }
  function openChat(jid, name) { try {localStorage.setItem('selectedChat',JSON.stringify({jid,name}));} catch (_) {} location.href='/chats'; }
  if (page === 'contacts' || page === 'groups') {
    let number=0; const list=document.getElementById(page+'-list'), input=document.getElementById(page+'-search');
    async function load() {
      try {
        const params=new URLSearchParams({q:input.value,page:number});
        if (page==='groups') params.set('kind','group');
        const data=await request((page==='groups'?'/api/chats?':'/api/contacts?')+params), rows=page==='groups'?data.chats:data.contacts;
        list.replaceChildren();
        if (!rows.length) {const p=document.createElement('p');p.className='empty';p.textContent='Nenhum resultado.';list.append(p);}
        for (const row of rows) {
          const item=document.createElement('article'), title=document.createElement('strong'), id=document.createElement('p');item.className=page==='groups'?'audit-row':'agent-item';title.textContent=row.name||row.jid;id.className='muted';id.textContent=row.jid;item.append(title,id);
          item.append(button('Abrir conversa',()=>openChat(row.jid,row.name||row.jid)));
          if (page==='contacts') {
            const form=document.createElement('form');form.className='contact-form';
            const category=document.createElement('select');category.setAttribute('aria-label','Categoria');
            for(const [v,t] of [['unclassified','Sem categoria'],['personal','Pessoal'],['professional','Profissional']]){const o=document.createElement('option');o.value=v;o.textContent=t;category.append(o);}category.value=row.category;
            const tags=document.createElement('input');tags.placeholder='Etiquetas separadas por vírgula';tags.setAttribute('aria-label','Etiquetas');tags.value=row.tags;tags.maxLength=400;
            const notes=document.createElement('textarea');notes.placeholder='Observações';notes.setAttribute('aria-label','Observações');notes.value=row.notes;notes.maxLength=4000;
            const autoLabel=document.createElement('label'),auto=document.createElement('input');autoLabel.className='contact-auto';auto.type='checkbox';auto.checked=!!row.auto_transcribe;autoLabel.append(auto,document.createTextNode(' Transcrever automaticamente novos áudios recebidos'));
            const save=document.createElement('button');save.type='submit';save.textContent='Salvar';const feedback=document.createElement('span');feedback.setAttribute('role','status');form.append(category,tags,notes,autoLabel,save,feedback);
            form.addEventListener('submit',async e=>{e.preventDefault();if(auto.checked&&!row.auto_transcribe&&!confirm('Ativar transcrição local automática para novos áudios deste contato?'))return;try{await request('/api/contacts',{chat_jid:row.jid,category:category.value,tags:tags.value,notes:notes.value,auto_transcribe:auto.checked});row.auto_transcribe=auto.checked;feedback.textContent='Salvo.';}catch(_){feedback.textContent='Erro ao salvar.';}});item.append(form);
          }
          list.append(item);
        }
        document.getElementById(page+'-prev').disabled=number===0;document.getElementById(page+'-next').disabled=rows.length<50;
      } catch (_) {list.textContent='Não foi possível carregar os dados.';}
    }
    document.getElementById(page+'-filter').addEventListener('click',()=>{number=0;load();});
    document.getElementById(page+'-prev').addEventListener('click',()=>{if(number>0){number--;load();}});
    document.getElementById(page+'-next').addEventListener('click',()=>{number++;load();});
    return load();
  }
  const list=document.getElementById('projects-list'), feedback=document.getElementById('project-feedback');
  const choices = {agents: null, chats: null};
  const notes = new Map();
  function h(tag, className, text) { const node = document.createElement(tag); if (className) node.className = className; if (text != null) node.textContent = text; return node; }
  function avatar(label, key) {
    const ui = window.managerUi, node = h('span', 'avatar', ui ? ui.initials(label) : '#');
    node.setAttribute('aria-hidden', 'true'); node.style.setProperty('--h', ui ? ui.hue(key) : 150); return node;
  }
  async function loadChoices() {
    try { choices.agents = (await request('/api/agents')).agents.filter(a => a.active); } catch (_) { choices.agents = null; }
    try { choices.chats = (await request('/api/chats?' + new URLSearchParams({q: '', page: 0}))).chats; } catch (_) { choices.chats = null; }
    let options = document.getElementById('project-chat-options');
    if (!options) { options = h('datalist'); options.id = 'project-chat-options'; document.body.append(options); }
    options.replaceChildren();
    for (const chat of choices.chats || []) { const option = document.createElement('option'); option.value = chat.jid; option.label = chat.name || ''; options.append(option); }
  }
  function projectCard(project) {
    const names = new Map((choices.chats || []).map(chat => [chat.jid, chat.name]));
    const nice = jid => names.get(jid) || (window.managerUi ? window.managerUi.friendly(jid) : jid);
    const status = h('p', 'project-status'); status.setAttribute('role', 'status'); status.textContent = notes.get(project.id) || '';
    const say = text => { notes.set(project.id, text); status.textContent = text; };
    const card = h('section', 'project-card'), head = h('div', 'project-head'), meta = h('div', 'project-meta');
    head.append(h('h2', null, project.name));
    if (/^[\w.-]+\/[\w.-]+$/.test(project.github_repo || '')) { const repo = h('a', 'chip', project.github_repo); repo.href = 'https://github.com/' + project.github_repo; repo.target = '_blank'; repo.rel = 'noopener noreferrer'; meta.append(repo); }
    const code = h('code', 'project-id', 'ID ' + project.id.slice(0, 8)); code.title = project.id;
    meta.append(code, button('Copiar ID', async () => { try { await navigator.clipboard.writeText(project.id); say('ID copiado.'); } catch (_) { say('Não foi possível copiar o ID.'); } }));
    head.append(meta); card.append(head);
    if (project.notes) card.append(h('p', 'project-notes', project.notes));
    const columns = h('div', 'project-cols');

    const chatsBlock = h('div', 'project-block'), chatsTitle = h('h3', null, 'Conversas'); chatsTitle.append(h('span', 'count-pill', String(project.contacts.length))); chatsBlock.append(chatsTitle);
    if (!project.contacts.length) chatsBlock.append(h('p', 'none', 'Nenhuma conversa associada.'));
    for (const jid of project.contacts) {
      const row = h('div', 'project-item'), who = h('div', 'who');
      who.append(h('strong', null, nice(jid)), h('small', null, jid));
      const remove = button('Remover', async () => { try { await request('/api/projects/' + encodeURIComponent(project.id) + '/unassign', {chat_jid: jid}); loadProjects(); } catch (_) { say('Erro ao remover associação.'); } });
      remove.setAttribute('aria-label', 'Remover ' + nice(jid) + ' do projeto');
      row.append(avatar(nice(jid), jid), who, remove); chatsBlock.append(row);
    }
    const chatForm = h('form', 'project-add'), chatInput = h('input'); chatInput.placeholder = 'Buscar ou colar o JID'; chatInput.setAttribute('aria-label', 'JID da conversa'); chatInput.setAttribute('list', 'project-chat-options'); chatInput.required = true;
    const chatSubmit = h('button', null, 'Associar'); chatSubmit.type = 'submit'; chatForm.append(chatInput, chatSubmit);
    chatForm.addEventListener('submit', async e => { e.preventDefault(); try { await request('/api/projects/' + encodeURIComponent(project.id) + '/assign', {chat_jid: chatInput.value.trim()}); loadProjects(); } catch (_) { say('Erro ao associar conversa.'); } });
    chatsBlock.append(chatForm);

    const agentsBlock = h('div', 'project-block'), agentsTitle = h('h3', null, 'Agentes com acesso'); agentsTitle.append(h('span', 'count-pill', String(project.agents.length))); agentsBlock.append(agentsTitle);
    if (!project.agents.length) agentsBlock.append(h('p', 'none', 'Nenhum agente autorizado.'));
    for (const access of project.agents) {
      const row = h('div', 'project-item'), who = h('div', 'who');
      who.append(h('strong', null, access.name), h('small', null, access.agent_id));
      const revoke = button('Revogar', async () => { try { await request('/api/projects/' + encodeURIComponent(project.id) + '/revoke', {agent_id: access.agent_id}); loadProjects(); } catch (_) { say('Erro ao revogar projeto.'); } });
      revoke.setAttribute('aria-label', 'Revogar o acesso de ' + access.name + ' a este projeto');
      row.append(avatar(access.name, access.agent_id), who, revoke); agentsBlock.append(row);
    }
    const granted = new Set(project.agents.map(access => access.agent_id)), available = choices.agents ? choices.agents.filter(agent => !granted.has(agent.id)) : null;
    if (available && !available.length) agentsBlock.append(h('p', 'none', choices.agents.length ? 'Todos os agentes ativos já têm acesso.' : 'Crie um agente na página Agentes para autorizar.'));
    else {
      const agentForm = h('form', 'project-add'); let field;
      if (available) { field = h('select'); field.setAttribute('aria-label', 'Agente'); for (const agent of available) { const option = document.createElement('option'); option.value = agent.id; option.textContent = agent.name; field.append(option); } }
      else { field = h('input'); field.placeholder = 'ID do agente'; field.setAttribute('aria-label', 'ID do agente'); field.required = true; }
      const grant = h('button', null, 'Autorizar'); grant.type = 'submit'; agentForm.append(field, grant);
      agentForm.addEventListener('submit', async e => { e.preventDefault(); try { await request('/api/projects/' + encodeURIComponent(project.id) + '/grant', {agent_id: field.value.trim()}); say('Projeto autorizado. Conceda também acesso às conversas na página Agentes.'); loadProjects(); } catch (_) { say('Erro ao autorizar projeto.'); } });
      agentsBlock.append(agentForm);
    }
    columns.append(chatsBlock, agentsBlock); card.append(columns, status);
    return card;
  }
  async function loadProjects() {
    try {
      const [data] = await Promise.all([request('/api/projects'), loadChoices()]); list.replaceChildren();
      const count = document.getElementById('projects-count'); if (count) { count.hidden = !data.projects.length; count.textContent = String(data.projects.length); }
      if (!data.projects.length) { const empty = h('div', 'projects-empty'); empty.append(h('strong', null, 'Nenhum projeto ainda'), h('p', null, 'Use o formulário para criar o primeiro e associar conversas e agentes a ele.')); list.append(empty); }
      for (const project of data.projects) list.append(projectCard(project));
    } catch (_) { list.textContent = 'Não foi possível carregar os projetos.'; }
  }
  document.getElementById('project-form').addEventListener('submit',async e=>{e.preventDefault();try{await request('/api/projects',{name:document.getElementById('project-name').value,github_repo:document.getElementById('project-repo').value,notes:document.getElementById('project-notes').value});e.target.reset();feedback.textContent='Projeto criado.';loadProjects();}catch(_){feedback.textContent='Confira nome e repositório (dono/nome).';}});
  return loadProjects();
};
