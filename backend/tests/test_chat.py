"""Chat contracts against a real isolated PostgreSQL schema."""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select, text, func
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.main import create_app
from app.models import TaskRow
from app.runtime.executor import process_one
from app.services.bootstrap import initialize
from app.platforms.registry import PLATFORMS
from test_business_flow import owner, admin


@pytest.fixture
def system():
    url = os.environ.get('TEST_DATABASE_URL')
    if not url:
        pytest.skip('TEST_DATABASE_URL required')
    base = create_engine(url)
    schema = 'chat_test_' + uuid4().hex
    engine = client = None
    try:
        with base.begin() as conn:
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_engine(url, connect_args={'options': f'-csearch_path={schema}'})
        sessions = sessionmaker(engine, expire_on_commit=False, autoflush=False)
        config = Config(str(Path(__file__).parents[1] / 'alembic.ini'))
        config.set_main_option('script_location', str(Path(__file__).parents[1] / 'alembic'))
        with engine.connect() as conn:
            config.attributes['connection'] = conn
            command.upgrade(config, 'head')
        settings = Settings(_env_file=None, database_url=url, app_env='test', app_public_origin='http://testserver',
                            fixtures_dir=Path(__file__).parents[2] / 'docs/contracts/douyin',
                            session_secret='isolated-test-session-secret-32-chars', bootstrap_owner_login='owner',
                            bootstrap_owner_password='owner123', bootstrap_admin_login='admin', bootstrap_admin_password='admin123', demo_only=True)
        initialize(sessions, settings)
        client = TestClient(create_app(session_factory=sessions, settings=settings))
        yield sessions, settings, client
    finally:
        if client: client.close()
        if engine: engine.dispose()
        with base.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base.dispose()


def drain(sessions, settings):
    for _ in range(30):
        if not process_one(sessions, settings, raise_errors=True): break


def conversation(client, headers):
    r = client.post('/api/v1/chat/conversations', json={}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()['id']


def send(client, headers, cid, message):
    return client.post(f'/api/v1/chat/conversations/{cid}/messages',
                       json={'text': message, 'platform': 'ALL', 'mode': 'MOCK'}, headers=headers)


def test_auth_and_admin_owner_separation(system):
    _, _, client = system
    assert client.get('/api/v1/chat/conversations').status_code == 401
    headers = admin(client)
    assert client.get('/api/v1/chat/conversations').status_code == 403
    assert client.get('/api/v1/admin/model-config').status_code == 200
    headers = owner(client)
    assert client.get('/api/v1/admin/model-config').status_code == 403
    assert client.post('/api/v1/chat/conversations', json={}).status_code == 403


def test_admin_can_configure_separate_media_models_without_exposing_key(system, monkeypatch):
    from cryptography.fernet import Fernet
    from app.chat.provider import decrypt_key
    from app.media.models import MediaModelConfig

    sessions, settings, client = system
    monkeypatch.setattr('app.media.configuration.validate_base_url', lambda _: True)
    settings.model_config_encryption_key = SecretStr(Fernet.generate_key().decode())
    assert client.get('/api/v1/admin/media-model-config').status_code == 401
    assert client.get('/api/v1/admin/media-model-config', headers=owner(client)).status_code == 403
    headers = admin(client)

    initial = client.get('/api/v1/admin/media-model-config', headers=headers)
    assert initial.status_code == 200
    assert initial.json() == {
        'version': 0, 'enabled': False, 'base_url': 'https://api.openai-next.com/v1',
        'image_model': 'gpt-image-2', 'video_model': 'MiniMax-H3',
        'has_api_key': False, 'runtime_override': False,
    }
    saved = client.put('/api/v1/admin/media-model-config', headers=headers, json={
        'expected_version': 0, 'enabled': True, 'base_url': 'https://api.openai-next.com/v1',
        'image_model': 'image-model-custom', 'video_model': 'video-model-custom', 'api_key': 'secret-media-key',
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()['enabled'] is True
    assert saved.json()['image_model'] == 'image-model-custom'
    assert saved.json()['video_model'] == 'video-model-custom'
    assert saved.json()['has_api_key'] is True
    assert 'secret-media-key' not in saved.text
    with sessions() as session:
        config = session.get(MediaModelConfig, 1)
        assert config.api_key_ciphertext != 'secret-media-key'
        assert decrypt_key(settings, config.api_key_ciphertext) == 'secret-media-key'

    assert client.get('/api/v1/media/status', headers=headers).status_code == 403
    headers = owner(client)
    status = client.get('/api/v1/media/status', headers=headers)
    assert status.status_code == 200
    assert status.json()['enabled'] is True


def test_admin_can_enable_local_media_without_provider_key(system, monkeypatch, tmp_path):
    from app.media.health import write_heartbeat
    from app.media.models import MediaModelConfig

    sessions, settings, client = system
    settings.media_storage_dir = tmp_path
    settings.media_api_key = None
    settings.model_config_encryption_key = None
    monkeypatch.setattr('app.media.configuration.validate_base_url', lambda _: True)
    monkeypatch.setattr('app.media.health.shutil.which', lambda name: f'/usr/bin/{name}')
    monkeypatch.setattr('app.media.render.find_font', lambda: '/fonts/test-font.ttf')
    write_heartbeat(tmp_path)
    headers = admin(client)
    saved = client.put('/api/v1/admin/media-model-config', headers=headers, json={
        'expected_version': 0, 'enabled': True, 'base_url': 'https://api.openai-next.com/v1',
        'image_model': 'gpt-image-2', 'video_model': 'MiniMax-H3',
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()['enabled'] is True
    assert saved.json()['has_api_key'] is False
    with sessions() as session:
        assert session.get(MediaModelConfig, 1).api_key_ciphertext is None

    status = client.get('/api/v1/media/status', headers=owner(client))
    assert status.status_code == 200, status.text
    health = status.json()
    assert health['enabled'] is True
    assert health['configured'] is False
    assert health['worker_ready'] is True
    assert health['video_ready'] is True
    assert health['image_ready'] is False


def test_media_config_uses_version_conflict_and_preserves_key_when_omitted(system, monkeypatch):
    from cryptography.fernet import Fernet
    from app.chat.provider import decrypt_key
    from app.media.models import MediaModelConfig

    sessions, settings, client = system
    monkeypatch.setattr('app.media.configuration.validate_base_url', lambda _: True)
    settings.model_config_encryption_key = SecretStr(Fernet.generate_key().decode())
    headers = admin(client)
    version = client.get('/api/v1/admin/media-model-config', headers=headers).json()['version']
    payload = {'expected_version': version, 'enabled': False, 'base_url': 'https://api.openai-next.com/v1',
               'image_model': 'gpt-image-2', 'video_model': 'MiniMax-H3', 'api_key': 'secret'}
    assert client.put('/api/v1/admin/media-model-config', headers=headers, json=payload).status_code == 200
    stale = client.put('/api/v1/admin/media-model-config', headers=headers, json=payload)
    assert stale.status_code == 409
    updated = client.put('/api/v1/admin/media-model-config', headers=headers, json={
        **{key: value for key, value in payload.items() if key not in {'api_key', 'expected_version'}}, 'expected_version': version + 1,
        'enabled': True,
    })
    assert updated.status_code == 200 and updated.json()['has_api_key'] is True
    with sessions() as session:
        assert decrypt_key(settings, session.get(MediaModelConfig, 1).api_key_ciphertext) == 'secret'


def test_admin_can_test_saved_media_provider_connection_without_generating(system, monkeypatch):
    from cryptography.fernet import Fernet
    from app.media.models import MediaModelConfig

    sessions, settings, client = system
    monkeypatch.setattr('app.media.configuration.validate_base_url', lambda _: True)
    settings.model_config_encryption_key = SecretStr(Fernet.generate_key().decode())
    headers = admin(client)
    assert client.post('/api/v1/admin/media-model-config/test', headers=headers, json={'version': 1}).status_code == 409
    assert client.post('/api/v1/admin/media-model-config/test', headers=owner(client), json={'version': 1}).status_code == 403

    headers = admin(client)
    saved = client.put('/api/v1/admin/media-model-config', headers=headers, json={
        'expected_version': 0, 'enabled': True, 'base_url': 'https://api.openai-next.com/v1',
        'image_model': 'image-test', 'video_model': 'video-test', 'api_key': 'secret-media-key',
    })
    assert saved.status_code == 200
    calls = []
    def check(base_url, api_key):
        calls.append((base_url, api_key))
        return True
    monkeypatch.setattr('app.media.routes.MediaProvider.check_connection', lambda self: check(self.base, self.key))

    tested = client.post('/api/v1/admin/media-model-config/test', headers=headers, json={'version': 1})
    assert tested.status_code == 200, tested.text
    assert tested.json() == {'ok': True, 'message': '连接成功'}
    assert calls == [('https://api.openai-next.com/v1', 'secret-media-key')]
    assert 'secret-media-key' not in tested.text
    with sessions() as session:
        assert session.get(MediaModelConfig, 1).version == 1


def test_messages_persist_idempotently_and_serialize_turns(system):
    sessions, settings, client = system
    headers = owner(client)
    cid = conversation(client, headers)
    response = send(client, headers, cid, '看看经营情况')
    assert response.status_code == 202, response.text
    with sessions() as session:
        task = session.get(TaskRow, response.json()['task_id'])
        assert len(task.input_snapshot['source_scope_ids']) == len(PLATFORMS)
        assert task.input_snapshot['source_scope_id'] in task.input_snapshot['source_scope_ids']
    retry = send(client, headers, cid, '看看经营情况').json()
    assert retry['task_id'] == response.json()['task_id']
    assert {key: value for key, value in retry.items() if key != 'updated_at'} == {
        key: value for key, value in response.json().items() if key != 'updated_at'
    }
    busy_headers = {**headers, 'Idempotency-Key': str(uuid4())}
    assert send(client, busy_headers, cid, '查询套餐').status_code == 409
    drain(sessions, settings)
    detail = client.get(f'/api/v1/chat/conversations/{cid}').json()
    assert [m['role'] for m in detail['messages']] == ['user', 'assistant']
    assert detail['messages'][-1]['status'] == 'succeeded'
    assert detail['messages'][-1]['execution_mode'] == 'rules'
    assert client.get('/api/v1/chat/conversations').json()[0]['id'] == cid


@pytest.mark.parametrize('message', ['不要同步', '怎么同步', '同步失败了吗', '解释一下草稿'])
def test_questions_and_negation_do_not_write(system, message):
    sessions, settings, client = system
    headers = owner(client)
    cid = conversation(client, headers)
    with sessions() as session:
        before = session.scalar(select(func.count()).select_from(TaskRow).where(TaskRow.task_type.in_(['sync_store', 'propose_package'])))
    assert send(client, headers, cid, message).status_code == 202
    drain(sessions, settings)
    with sessions() as session:
        after = session.scalar(select(func.count()).select_from(TaskRow).where(TaskRow.task_type.in_(['sync_store', 'propose_package'])))
        assert after == before


def test_today_is_not_demo_latest(system):
    sessions, settings, client = system
    headers = owner(client)
    cid = conversation(client, headers)
    send(client, headers, cid, '看看今天经营情况')
    drain(sessions, settings)
    reply = client.get(f'/api/v1/chat/conversations/{cid}').json()['messages'][-1]
    assert '今天' in reply['text']
    assert not any(c['type'] == 'report' for c in reply['cards'])


def test_explicit_sync_yields_worker_and_resumes_existing_children(system):
    sessions, settings, client = system
    headers = owner(client)
    cid = conversation(client, headers)
    send(client, headers, cid, '同步全部平台')
    assistant_id = client.get(f'/api/v1/chat/conversations/{cid}').json()['messages'][-1]['task_id']
    assert process_one(sessions, settings, task_id=assistant_id, raise_errors=True)
    with sessions() as session:
        parent = session.get(TaskRow, assistant_id)
        assert parent.status == 'queued'
        child_ids = parent.checkpoint['child_task_ids']
        children = list(session.scalars(select(TaskRow).where(TaskRow.id.in_(child_ids))))
        assert len(children) == len(PLATFORMS)
        assert all(child.task_type == 'sync_store' for child in children)
    drain(sessions, settings)
    with sessions() as session:
        children = list(session.scalars(select(TaskRow).where(TaskRow.id.in_(child_ids))))
        assert len(children) == len(PLATFORMS)
        assert all(child.task_type == 'sync_store' and child.status in {'succeeded', 'partial', 'failed'} for child in children)
    reply = client.get(f'/api/v1/chat/conversations/{cid}').json()['messages'][-1]
    assert reply['status'] in {'succeeded', 'partial'}
    assert any(c['type'] == 'tasks' for c in reply['cards'])
    tasks_card = next(c for c in reply['cards'] if c['type'] == 'tasks')
    assert len(tasks_card['data']['tasks']) == len(PLATFORMS)
    assert all(task['status'] in {'succeeded', 'partial', 'failed'} for task in tasks_card['data']['tasks'])


def test_model_config_denies_private_url_and_requires_encryption(system):
    _, _, client = system
    headers = admin(client)
    data = {'base_url': 'https://127.0.0.1/v1', 'model': 'gpt-4o-mini', 'api_key': 'secret', 'enabled': False,
            'thinking_mode': 'non_reasoning'}
    assert client.put('/api/v1/admin/model-config', json=data, headers=headers).status_code == 422
    data['base_url'] = 'https://api.openai.com/v1'
    response = client.put('/api/v1/admin/model-config', json=data, headers=headers)
    assert response.status_code == 409
    assert 'ENCRYPTION' in response.json()['detail']['code']
