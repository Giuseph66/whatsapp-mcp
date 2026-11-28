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
            const save=document.createElement('button');save.type='submit';save.textContent='Salvar';const feedback=document.createElement('span');feedback.setAttribute('role','status');form.append(category,tags,notes,save,feedback);
            form.addEventListener('submit',async e=>{e.preventDefault();try{await request('/api/contacts',{chat_jid:row.jid,category:category.value,tags:tags.value,notes:notes.value});feedback.textContent='Salvo.';}catch(_){feedback.textContent='Erro ao salvar.';}});item.append(form);
          }
          list.append(item);
        }
        document.getElementById(page+'-prev').disabled=number===0;document.getElementById(page+'-next').disabled=rows.length<50;
      } catch (_) {list.textContent='Não foi possível carregar os dados.';}
    }
    document.getElementById(page+'-filter').addEventListener('click',()=>{number=0;load();});
    document.getElementById(page+'-prev').addEventListener('click',()=>{if(number>0){number--;load();}});
    document.getElementById(page+'-next').addEventListener('click',()=>{number++;load();});load();return;
  }
  const list=document.getElementById('projects-list'), feedback=document.getElementById('project-feedback');
  async function loadProjects() {
    try {
      const data=await request('/api/projects');list.replaceChildren();
      if(!data.projects.length){const p=document.createElement('p');p.className='empty';p.textContent='Nenhum projeto cadastrado.';list.append(p);}
      for(const project of data.projects){
        const item=document.createElement('section'),title=document.createElement('h2'),details=document.createElement('p'),notes=document.createElement('p');item.className='agent-item';title.textContent=project.name;details.className='muted';details.textContent=project.id+(project.github_repo?' · '+project.github_repo:'');notes.textContent=project.notes;item.append(title,details,notes);
        for(const jid of project.contacts){const row=document.createElement('div'),label=document.createElement('span');row.className='project-row';label.textContent=jid;row.append(label,button('Remover',async()=>{try{await request('/api/projects/'+encodeURIComponent(project.id)+'/unassign',{chat_jid:jid});loadProjects();}catch(_){feedback.textContent='Erro ao remover associação.';}}));item.append(row);}
        for(const access of project.agents){const row=document.createElement('div'),label=document.createElement('span');row.className='project-row';label.textContent='Agente: '+access.name+' · '+access.agent_id;row.append(label,button('Revogar projeto',async()=>{try{await request('/api/projects/'+encodeURIComponent(project.id)+'/revoke',{agent_id:access.agent_id});loadProjects();}catch(_){feedback.textContent='Erro ao revogar projeto.';}}));item.append(row);}
        const form=document.createElement('form');form.className='grant-form';const input=document.createElement('input');input.placeholder='JID da conversa';input.setAttribute('aria-label','JID da conversa');input.required=true;const submit=document.createElement('button');submit.type='submit';submit.textContent='Associar';form.append(input,submit);form.addEventListener('submit',async e=>{e.preventDefault();try{await request('/api/projects/'+encodeURIComponent(project.id)+'/assign',{chat_jid:input.value.trim()});loadProjects();}catch(_){feedback.textContent='Erro ao associar conversa.';}});item.append(form);
        const agentForm=document.createElement('form');agentForm.className='grant-form';const agentInput=document.createElement('input');agentInput.placeholder='ID do agente';agentInput.setAttribute('aria-label','ID do agente');agentInput.required=true;const grant=document.createElement('button');grant.type='submit';grant.textContent='Autorizar projeto';agentForm.append(agentInput,grant);agentForm.addEventListener('submit',async e=>{e.preventDefault();try{await request('/api/projects/'+encodeURIComponent(project.id)+'/grant',{agent_id:agentInput.value.trim()});feedback.textContent='Projeto autorizado. Conceda também acesso às conversas no agente.';agentInput.value='';}catch(_){feedback.textContent='Erro ao autorizar projeto.';}});item.append(agentForm);list.append(item);
      }
    } catch (_){list.textContent='Não foi possível carregar os projetos.';}
  }
  document.getElementById('project-form').addEventListener('submit',async e=>{e.preventDefault();try{await request('/api/projects',{name:document.getElementById('project-name').value,github_repo:document.getElementById('project-repo').value,notes:document.getElementById('project-notes').value});e.target.reset();feedback.textContent='Projeto criado.';loadProjects();}catch(_){feedback.textContent='Confira nome e repositório (dono/nome).';}});loadProjects();
};
