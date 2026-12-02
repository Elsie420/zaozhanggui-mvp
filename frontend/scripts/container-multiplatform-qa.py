"""Inspect and restart an explicitly named disposable QA container.

Does not delete containers or volumes, and never prints database credentials.
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DATABASE_CODE = '''
import os, json
from sqlalchemy import create_engine, select, func, text, URL
from sqlalchemy.orm import Session
from app.models import PlatformConnection, PlatformProduct, DailyReport, SourceScope
url = URL.create('postgresql+psycopg', username=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'], host='127.0.0.1', database=os.environ['POSTGRES_DB'])
with Session(create_engine(url)) as s:
    result = {'revision': s.scalar(text('SELECT version_num FROM alembic_version')), 'platforms': {}}
    for c in s.scalars(select(PlatformConnection).order_by(PlatformConnection.platform)):
        products = list(s.scalars(select(PlatformProduct).where(PlatformProduct.source_scope_id==c.active_source_scope_id)))
        reports = list(s.scalars(select(DailyReport).where(DailyReport.source_scope_id==c.active_source_scope_id)))
        result['platforms'][c.platform] = {'source': str(c.active_source_scope_id), 'products': len(products), 'reports': len(reports), 'names': [p.name for p in products]}
        if c.platform == 'TAOBAO_SHANGOU_INSTORE' and reports:
            result['bills'] = len(reports[-1].evidence.get('bills', []))
        if MUTATE and c.platform == 'MEITUAN_CATERING' and products:
            products[0].name = 'QA-runtime-edited-product'
    result['source_count'] = s.scalar(select(func.count()).select_from(SourceScope))
    s.commit()
print(json.dumps(result, ensure_ascii=False))
'''


def inspect(container, mutate=False):
    code = DATABASE_CODE.replace('MUTATE', repr(mutate))
    result = subprocess.run(['docker', 'exec', '-i', container, 'python', '-'], input=code,
                            encoding='utf-8', capture_output=True)
    if result.returncode:
        raise RuntimeError('Container database probe failed; credentials suppressed')
    return json.loads(result.stdout)


def ready(container, origin):
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(origin + '/health/ready', timeout=3) as response:
                if response.status == 200:
                    data = inspect(container)
                    if len(data['platforms']) == 3 and all(p['products'] > 0 and p['reports'] > 0 for p in data['platforms'].values()):
                        return data
        except (OSError, RuntimeError):
            pass
        time.sleep(1)
    raise RuntimeError('Container did not become ready with three persisted reports')


def main():
    container = sys.argv[1]
    if not container.startswith('zaozhanggui-multiplatform-empty-qa-'):
        raise ValueError('Only explicitly named disposable acceptance containers can be restarted')
    origin = 'http://localhost:7862'
    before = ready(container, origin)
    assert before['bills'] == 3
    inspect(container, mutate=True)
    changed = inspect(container)
    assert 'QA-runtime-edited-product' in changed['platforms']['MEITUAN_CATERING']['names']
    subprocess.run(['docker', 'restart', container], check=True, capture_output=True)
    after = ready(container, origin)
    assert all(after['platforms'][p]['source'] != before['platforms'][p]['source'] for p in before['platforms'])
    assert 'QA-runtime-edited-product' not in after['platforms']['MEITUAN_CATERING']['names']
    assert after['source_count'] == before['source_count'] + 3
    assert after['bills'] == 3
    result = {'result': 'passed', 'container': container, 'before': before, 'after': after,
              'checks': ['empty-volume startup', 'three persisted platform products/reports', 'three sanitized bills',
                         'runtime edit persisted', 'restart restores current mock', 'old sources retained']}
    output = Path(__file__).resolve().parents[2] / 'docs/qa/container-multiplatform-report.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print('PASS empty-volume startup, three-platform persistence and Mock restart restoration')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'FAIL container acceptance ({type(error).__name__}); no credentials printed', file=sys.stderr)
        sys.exit(1)
