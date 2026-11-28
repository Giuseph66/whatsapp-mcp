import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from access import AccessStore
from catalog import Catalog
from secure_mcp import SecureService


@pytest.fixture
def catalog(tmp_path):
    store = AccessStore(tmp_path / 'manager.db')
    messages, contacts = tmp_path / 'messages.db', tmp_path / 'whatsapp.db'
    with sqlite3.connect(messages) as db:
        db.execute('CREATE TABLE chats(jid TEXT,name TEXT,last_message_time TEXT)')
        db.executemany('INSERT INTO chats VALUES (?,?,?)', [('111@s.whatsapp.net','Ana','2026-01-01'),('222@s.whatsapp.net','Bia','2026-01-02'),('333@g.us','Grupo','2026-01-03')])
    with sqlite3.connect(contacts) as db:
        db.execute('CREATE TABLE whatsmeow_contacts(their_jid TEXT,full_name TEXT,push_name TEXT,first_name TEXT,business_name TEXT)')
        db.execute("INSERT INTO whatsmeow_contacts VALUES ('444@s.whatsapp.net','Carlos','','','')")
    return Catalog(store, messages, contacts)


def test_contacts_union_search_and_metadata(catalog):
    result = catalog.contacts_page()
    assert {row['name'] for row in result} == {'Ana', 'Bia', 'Carlos'}
    assert catalog.contacts_page('Carlos')[0]['jid'] == '444@s.whatsapp.net'
    catalog.update_contact('111@s.whatsapp.net', 'professional', 'Projeto solar', 'cliente, ativo')
    row = catalog.contacts_page('Ana')[0]
    assert row['category'] == 'professional' and row['notes'] == 'Projeto solar' and row['tags'] == 'cliente, ativo'
    with pytest.raises(ValueError): catalog.update_contact('333@g.us', 'personal', '', '')


def test_project_context_requires_both_project_and_contact_grants(catalog):
    agent, token = catalog.store.create_agent('Agent')
    svc = SecureService(catalog.store, token, catalog.messages)
    project = catalog.create_project('Solar', 'empresa/sistema', 'Observação')
    catalog.associate(project, '111@s.whatsapp.net')
    catalog.associate(project, '222@s.whatsapp.net')
    catalog.update_contact('111@s.whatsapp.net', 'professional', 'Requisitos', 'cliente')
    with pytest.raises(PermissionError): svc.project_conversations(project)
    assert svc.projects() == []
    catalog.grant_project(agent, project)
    assert svc.projects()[0]['id'] == project
    assert svc.project_conversations(project) == []
    catalog.store.grant(agent, 'read_chats', '111@s.whatsapp.net')
    assert [row['jid'] for row in svc.project_conversations(project)] == ['111@s.whatsapp.net']
    with pytest.raises(PermissionError): svc.client_context('111@s.whatsapp.net')
    catalog.store.grant(agent, 'read_contacts', '111@s.whatsapp.net')
    context = svc.client_context('111@s.whatsapp.net')
    assert context['notes'] == 'Requisitos' and context['projects'][0]['github_repo'] == 'empresa/sistema'
    with pytest.raises(PermissionError): svc.client_context('222@s.whatsapp.net')
    catalog.grant_project(agent, project, remove=True)
    assert svc.projects() == []
    assert svc.client_context('111@s.whatsapp.net')['projects'] == []
    with pytest.raises(PermissionError): svc.project_conversations(project)


def test_project_validation_and_injection(catalog):
    with pytest.raises(ValueError): catalog.create_project('Nome', 'https://host/foo', '')
    with pytest.raises(ValueError): catalog.create_project('', 'owner/repo', '')
    project = catalog.create_project('Nome', 'owner/repo', '')
    with pytest.raises(ValueError): catalog.associate(project, "111@s.whatsapp.net' OR 1=1")


def test_agent_contact_and_group_search_never_returns_ungranted(catalog):
    agent, token = catalog.store.create_agent('Agent')
    svc = SecureService(catalog.store, token, catalog.messages)
    assert svc.contacts() == [] and svc.groups() == []
    catalog.store.grant(agent, 'read_contacts', '111@s.whatsapp.net')
    catalog.store.grant(agent, 'read_groups', '333@g.us')
    assert [row['jid'] for row in svc.contacts()] == ['111@s.whatsapp.net']
    assert svc.contacts('Bia') == []
    assert [row['jid'] for row in svc.groups()] == ['333@g.us']
    catalog.store.revoke(agent)
    with pytest.raises(PermissionError): svc.contacts()
    with pytest.raises(PermissionError): svc.groups()


def test_project_agent_grant_is_visible_and_revocable(catalog):
    agent, _ = catalog.store.create_agent('Agent')
    project = catalog.create_project('Solar', 'empresa/sistema', '')
    catalog.grant_project(agent, project)
    assert catalog.projects()[0]['agents'][0]['agent_id'] == agent
    catalog.grant_project(agent, project, remove=True)
    assert catalog.projects()[0]['agents'] == []
