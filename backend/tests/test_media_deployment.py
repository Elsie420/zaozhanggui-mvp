"""Media directories cannot take ownership of database directories."""
import importlib.util
from pathlib import Path

import pytest


def load_runtime():
    source = Path(__file__).parents[2] / 'deploy' / 'modelscope' / 'media_runtime.py'
    assert source.is_file(), 'media runtime directory setup is missing'
    spec = importlib.util.spec_from_file_location('media_runtime', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_media_worker_is_started_by_bootstrap_only_after_storage_is_ready():
    root = Path(__file__).parents[2]
    supervisor = (root / 'deploy' / 'modelscope' / 'supervisord.conf').read_text(encoding='utf8')
    bootstrap = (root / 'deploy' / 'modelscope' / 'bootstrap.py').read_text(encoding='utf8')
    bootstrap_program = supervisor.split('[program:bootstrap]', 1)[1].split('[program:', 1)[0]
    media_program = supervisor.split('[program:media-worker]', 1)[1]
    assert 'autostart=true' in bootstrap_program
    assert 'autostart=false' in media_program.split('[program:', 1)[0]
    assert 'if media_storage_ready:' in bootstrap
    assert 'SUPERVISOR + ["start", "media-worker"]' in bootstrap


def test_media_worker_storage_is_prepared_even_when_legacy_feature_flag_is_false(tmp_path):
    target = tmp_path / 'media'
    assert load_runtime().prepare_media_directory({'MEDIA_ENABLED': 'false', 'MEDIA_STORAGE_DIR': str(target)}) == target
    assert target.is_dir()


def test_media_directory_is_persistent_and_separate(tmp_path):
    target = tmp_path / 'media'
    environment = {'MEDIA_STORAGE_DIR': str(target), 'PGDATA': str(tmp_path / 'postgres' / 'data')}
    assert load_runtime().prepare_media_directory(environment) == target
    retained = target / 'retained.txt'
    retained.write_text('existing work', encoding='utf8')
    load_runtime().prepare_media_directory(environment)
    assert retained.read_text(encoding='utf8') == 'existing work'


@pytest.mark.parametrize('media_path', ['postgres/data', 'postgres/data/media', 'postgres', '.'])
def test_media_directory_rejects_database_and_its_ancestors(tmp_path, media_path):
    environment = {'MEDIA_STORAGE_DIR': str(tmp_path / media_path), 'PGDATA': str(tmp_path / 'postgres/data')}
    with pytest.raises(ValueError, match='PGDATA'):
        load_runtime().prepare_media_directory(environment)
    assert not (tmp_path / 'postgres').exists()
