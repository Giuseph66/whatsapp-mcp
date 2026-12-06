"""Contatos e projetos locais, com permissões explícitas para agentes."""
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path

from access import AccessStore, JID

REPO = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')


class Catalog:
    def __init__(self, store: AccessStore, messages: Path, contacts: Path):
        self.store, self.messages, self.contacts = store, messages, contacts

    def contacts_page(self, query: str = '', page: int = 0, limit: int = 50, allowed_jids: list[str] | None = None) -> list[dict]:
        if not isinstance(query, str) or len(query) > 200 or type(page) is not int or not 0 <= page <= 10000 or type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError('Filtro inválido')
        if allowed_jids == []:
            return []
        if not self.messages.is_file():
            raise FileNotFoundError('Banco de mensagens indisponível')
        with closing(sqlite3.connect(':memory:', uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute('ATTACH DATABASE ? AS msg', (self.messages.resolve().as_uri() + '?mode=ro',))
            db.execute('ATTACH DATABASE ? AS ctl', (self.store.path.resolve().as_uri() + '?mode=ro',))
            sources = "SELECT jid, coalesce(name,'') AS name FROM msg.chats WHERE jid LIKE '%@s.whatsapp.net' OR jid LIKE '%@lid'"
            if self.contacts.is_file():
                db.execute('ATTACH DATABASE ? AS wa', (self.contacts.resolve().as_uri() + '?mode=ro',))
                sources += " UNION ALL SELECT their_jid AS jid, coalesce(nullif(full_name,''),nullif(push_name,''),nullif(first_name,''),nullif(business_name,''),'') AS name FROM wa.whatsmeow_contacts WHERE their_jid LIKE '%@s.whatsapp.net' OR their_jid LIKE '%@lid'"
            sql = """WITH all_contacts AS (""" + sources + """), contacts AS (SELECT jid, max(name) AS name FROM all_contacts GROUP BY jid)
                SELECT c.jid, c.name, coalesce(p.category, 'unclassified') AS category,
                       coalesce(p.notes, '') AS notes, coalesce(p.tags, '') AS tags, coalesce(p.auto_transcribe, 0) AS auto_transcribe
                FROM contacts c LEFT JOIN ctl.contact_profiles p ON p.chat_jid = c.jid
                WHERE (instr(lower(c.name), lower(?)) > 0 OR instr(c.name, ?) > 0 OR instr(c.jid, ?) > 0)"""
            params = [query, query, query]
            if allowed_jids is not None:
                sql += ' AND c.jid IN (' + ','.join('?' for _ in allowed_jids) + ')'
                params.extend(allowed_jids)
            sql += ' ORDER BY c.name, c.jid LIMIT ? OFFSET ?'
            params.extend([limit, page * limit])
            return [dict(row) for row in db.execute(sql, params).fetchall()]

    def display_names(self, jids: list[str], stored_names: dict[str, str] | None = None) -> dict[str, str]:
        unique = list(dict.fromkeys(jid for jid in jids if isinstance(jid, str) and jid))
        names: dict[str, str] = {}
        if not unique:
            return names
        with closing(sqlite3.connect(':memory:')) as db:
            messages_available = self.messages.is_file()
            contacts_available = self.contacts.is_file()
            if messages_available:
                db.execute('ATTACH DATABASE ? AS msg', (self.messages.resolve().as_uri() + '?mode=ro',))
            if contacts_available:
                db.execute('ATTACH DATABASE ? AS wa', (self.contacts.resolve().as_uri() + '?mode=ro',))
            for jid in unique:
                bare = jid.split('@', 1)[0]
                stored = (stored_names or {}).get(jid)
                if stored is None and messages_available:
                    try:
                        row = db.execute('SELECT name FROM msg.chats WHERE jid = ?', (jid,)).fetchone()
                        stored = row[0] if row else None
                    except sqlite3.Error:
                        pass
                stored = stored.strip() if isinstance(stored, str) else ''
                if stored and stored not in (jid, bare, 'Group ' + bare):
                    names[jid] = stored
                    continue

                candidates = [jid, bare, bare + '@s.whatsapp.net', bare + '@lid']
                phones = [bare]
                if bare.isdigit() and bare.startswith('55'):
                    if len(bare) == 12:
                        phones.append(bare[:4] + '9' + bare[4:])
                    elif len(bare) == 13 and bare[4] == '9':
                        phones.append(bare[:4] + bare[5:])
                candidates.extend(value for phone in phones for value in (phone, phone + '@s.whatsapp.net'))
                if contacts_available and not jid.endswith('@g.us'):
                    try:
                        for phone in phones:
                            mapping = db.execute(
                                'SELECT pn, lid FROM wa.whatsmeow_lid_map WHERE pn = ? OR lid = ? LIMIT 1',
                                (phone, phone),
                            ).fetchone()
                            if mapping:
                                pn, lid = mapping
                                candidates.extend((pn, pn + '@s.whatsapp.net', lid, lid + '@lid'))
                    except sqlite3.Error:
                        pass
                    candidates = list(dict.fromkeys(candidates))
                    try:
                        placeholders = ','.join('?' for _ in candidates)
                        rows = db.execute(
                            'SELECT their_jid, full_name, push_name, first_name, business_name '
                            'FROM wa.whatsmeow_contacts WHERE their_jid IN (' + placeholders + ')',
                            candidates,
                        ).fetchall()
                        contact_names = {row[0]: next((value.strip() for value in row[1:] if value and value.strip()), '') for row in rows}
                        resolved = next((contact_names.get(candidate) for candidate in candidates if contact_names.get(candidate)), '')
                    except sqlite3.Error:
                        resolved = ''
                else:
                    resolved = ''
                names[jid] = resolved or (stored if stored and stored != jid else bare)
        return names

    def update_contact(self, jid: str, category: str, notes: str, tags: str, auto_transcribe: bool | None = None) -> None:
        if not isinstance(jid, str) or len(jid) > 120 or not JID.fullmatch(jid) or jid.endswith('@g.us'):
            raise ValueError('Contato inválido')
        if category not in ('unclassified', 'personal', 'professional') or not isinstance(notes, str) or len(notes) > 4000 or not isinstance(tags, str) or len(tags) > 400:
            raise ValueError('Dados inválidos')
        if auto_transcribe is not None and type(auto_transcribe) is not bool:
            raise ValueError('Configuração inválida')
        latest = 0
        if auto_transcribe:
            with closing(sqlite3.connect(self.messages.resolve().as_uri() + '?mode=ro', uri=True)) as source:
                latest = source.execute('SELECT COALESCE(MAX(rowid),0) FROM messages WHERE chat_jid=?', (jid,)).fetchone()[0]
        with self.store.connect() as db:
            current = db.execute('SELECT auto_transcribe FROM contact_profiles WHERE chat_jid=?', (jid,)).fetchone()
            db.execute('INSERT INTO contact_profiles(chat_jid,category,notes,tags) VALUES (?,?,?,?) ON CONFLICT(chat_jid) DO UPDATE SET category=excluded.category,notes=excluded.notes,tags=excluded.tags', (jid, category, notes, tags))
            if auto_transcribe is not None:
                if auto_transcribe and not (current and current[0]):
                    db.execute('UPDATE contact_profiles SET auto_transcribe=1,auto_after_rowid=?,auto_since=? WHERE chat_jid=?', (latest, datetime.now(timezone.utc).isoformat(), jid))
                elif not auto_transcribe:
                    db.execute('UPDATE contact_profiles SET auto_transcribe=0 WHERE chat_jid=?', (jid,))
                    db.execute("DELETE FROM transcriptions WHERE chat_jid=? AND status='pending' AND origin='automatic'", (jid,))
            db.execute("INSERT INTO audit_events(actor,action,chat_jid,status) VALUES ('admin','contact.update',?,'success')", (jid,))

    def projects(self) -> list[dict]:
        with self.store.connect() as db:
            db.row_factory = sqlite3.Row
            projects = [dict(row) for row in db.execute('SELECT id,name,github_repo,notes,created_at FROM projects ORDER BY name LIMIT 200')]
            associations = [dict(row) for row in db.execute('SELECT project_id,chat_jid FROM project_contacts')]
            grants = [dict(row) for row in db.execute('SELECT ap.project_id,a.id AS agent_id,a.name FROM agent_projects ap JOIN agents a ON a.id=ap.agent_id WHERE a.active=1')]
        return [{'contacts': [a['chat_jid'] for a in associations if a['project_id'] == p['id']], 'agents': [a for a in grants if a['project_id'] == p['id']], **p} for p in projects]

    def create_project(self, name: str, github_repo: str, notes: str) -> str:
        if not all(isinstance(x, str) for x in (name, github_repo, notes)):
            raise ValueError('Dados inválidos')
        name, github_repo = name.strip(), github_repo.strip()
        if not 1 <= len(name) <= 100 or len(notes) > 4000 or len(github_repo) > 200 or (github_repo and not REPO.fullmatch(github_repo)):
            raise ValueError('Projeto inválido; repositório deve usar dono/nome')
        project_id = str(uuid.uuid4())
        with self.store.connect() as db:
            db.execute('INSERT INTO projects(id,name,github_repo,notes) VALUES (?,?,?,?)', (project_id, name, github_repo, notes))
            db.execute("INSERT INTO audit_events(actor,action,target,status) VALUES ('admin','project.create',?,'success')", (project_id,))
        return project_id

    def associate(self, project_id: str, jid: str, remove: bool = False) -> None:
        if not isinstance(jid, str) or len(jid) > 120 or not JID.fullmatch(jid):
            raise ValueError('Conversa inválida')
        with self.store.connect() as db:
            if not db.execute('SELECT 1 FROM projects WHERE id = ?', (project_id,)).fetchone():
                raise ValueError('Projeto inexistente')
            if remove:
                db.execute('DELETE FROM project_contacts WHERE project_id=? AND chat_jid=?', (project_id, jid))
            else:
                db.execute('INSERT OR IGNORE INTO project_contacts VALUES (?,?)', (project_id, jid))
            db.execute("INSERT INTO audit_events(actor,action,target,chat_jid,status) VALUES ('admin',?,?,?,'success')", ('project.unassign' if remove else 'project.assign', project_id, jid))

    def grant_project(self, agent_id: str, project_id: str, remove: bool = False) -> None:
        with self.store.connect() as db:
            if not db.execute('SELECT 1 FROM agents WHERE id=? AND active=1', (agent_id,)).fetchone() or not db.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone():
                raise ValueError('Agente ou projeto inválido')
            if remove:
                db.execute('DELETE FROM agent_projects WHERE agent_id=? AND project_id=?', (agent_id, project_id))
            else:
                db.execute('INSERT OR IGNORE INTO agent_projects VALUES (?,?)', (agent_id, project_id))
            db.execute("INSERT INTO audit_events(actor,action,target,status) VALUES ('admin',?,?, 'success')", ('agent.project_revoke' if remove else 'agent.project_grant', agent_id + ':' + project_id))
