"""SA-96 real PostgreSQL workflows; only explicit loopback disposable targets."""
import os
from urllib.parse import urlparse
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.api.v1.dependencies import require_admin
from app.db.session import get_db
from app.main import app
from app.services import orientation
from app.schemas.agent_tools import RecommendArgs
from tests.test_admin_documents import api  # noqa: F401


@pytest.fixture
def management_db():
    url = os.environ.get('DOCUMENTS_TEST_DATABASE_URL')
    if not url:
        pytest.skip('Explicit disposable PostgreSQL target required')
    assert urlparse(url).hostname in {'127.0.0.1', '::1'} and urlparse(url).path != '/neondb'
    conn = psycopg.connect(url, row_factory=dict_row)
    tag = uuid4().hex[:8].upper()
    for code in ('IIT', 'ISB'):
        conn.execute('INSERT INTO institution(code,name) VALUES (%s,%s) ON CONFLICT(code) DO NOTHING', (code, 'Établissement synthétique ' + code))
    actor = conn.execute("INSERT INTO app_user(email,full_name,role) VALUES (%s,'Admin test','admin') RETURNING id,role", (f'{tag}@example.test',)).fetchone()
    conn.commit()
    overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = lambda: conn
    app.dependency_overrides[require_admin] = lambda: actor
    try:
        with TestClient(app) as client:
            yield client, conn, tag, actor
    finally:
        app.dependency_overrides.clear(); app.dependency_overrides.update(overrides)
        conn.rollback()
        # All rows live in a disposable container; preserve them for cross-phase checks.
        conn.close()


def create(client, tag, **extra):
    response = client.post('/api/v1/admin/catalogue/programs', json={
        'code': f'IIT-TEST-{tag}', 'institution': 'IIT', 'name': 'Logiciel synthétique', 'level': 'licence',
        'source_url': 'https://iit.tn/test-pilote/', 'key_modules': ['logiciel'], **extra})
    assert response.status_code == 201, response.text
    return response.json()


def edit_body(program, **changes):
    keys = ('name', 'level', 'program_type', 'field', 'duration_years', 'credits', 'teaching_language', 'start_month', 'description', 'career_outcomes', 'key_modules', 'labels', 'source_url', 'publication_status', 'valid_from', 'valid_until')
    return {**{key: program[key] for key in keys}, 'expected_revision': program['revision'], **changes}


def test_catalogue_lifecycle_concurrency_admission_and_orientation(management_db):
    client, conn, tag, actor = management_db
    program = create(client, tag)
    code = program['code']; path = '/api/v1/admin/catalogue/programs/' + code
    assert client.get('/api/v1/programs/' + code).status_code == 404
    published = client.patch(path, json=edit_body(program, publication_status='published'))
    assert published.status_code == 200, published.text
    assert published.json()['id'] == program['id']
    assert client.patch(path, json=edit_body(program)).status_code == 409
    program = published.json()
    response = client.post(path + '/admission', json={'expected_revision': program['revision'], 'entry_level': 'bac', 'publication_status': 'published', 'source_url': 'https://iit.tn/test-admission/', 'accepted_backgrounds': [{'kind': 'bac_section', 'value': 'Math'}]})
    assert response.status_code == 200, response.text
    program = response.json()
    assert client.get(f'/api/v1/programs/{code}/eligibility?kind=bac_section&value=Math').json()['eligible'] is True
    result = orientation.recommend(conn, RecommendArgs(profile={'current_level': 'bac', 'bac_section': 'Math', 'field_of_interest': 'logiciel'}, max_results=10))
    assert code in [r['program_code'] for r in result.data['recommendations']]
    conn.commit()
    withdrawn = client.patch(path, json=edit_body(program, publication_status='withdrawn'))
    assert withdrawn.status_code == 200
    assert client.get('/api/v1/programs/' + code).status_code == 404
    assert conn.execute('SELECT count(*) AS n FROM catalogue_change WHERE actor_id=%s', (actor['id'],)).fetchone()['n'] >= 3


def test_catalogue_child_edits_preserve_program_and_validate_dates(management_db):
    client, conn, tag, _ = management_db
    program = create(client, tag); path = '/api/v1/admin/catalogue/programs/' + program['code']
    response = client.post(path + '/tariffs', json={'expected_revision': program['revision'], 'academic_year': '2026-2027', 'student_category': 'national', 'amount': '123.45', 'currency': 'TND', 'period': 'year', 'source_url': 'https://iit.tn/frais-test/', 'publication_status': 'published'})
    assert response.status_code == 200, response.text
    program = response.json()
    response = client.post(path + '/specializations', json={'expected_revision': program['revision'], 'name': 'Logiciel'})
    assert response.status_code == 200
    program = response.json(); sid = program['specializations'][0]['id']
    response = client.post(path + '/specializations', json={'expected_revision': program['revision'], 'id': sid, 'name': 'Logiciel avancé'})
    assert response.status_code == 200 and response.json()['specializations'][0]['id'] == sid
    assert client.patch(path, json=edit_body(response.json(), valid_from='2027-12-31', valid_until='2027-01-01')).status_code == 422


def test_catalogue_admin_boundaries(api):
    client, auth, _ = api
    for role in ('candidate', 'interviewer'):
        _, headers = auth(role)
        assert client.get('/api/v1/admin/catalogue/programs', headers=headers).status_code == 403
        assert client.post('/api/v1/admin/catalogue/programs', headers=headers, json={}).status_code == 403


def test_verified_curriculum_is_immutable_and_new_source_preserves_history(management_db):
    client, conn, tag, _ = management_db
    program = create(client, tag); path = '/api/v1/admin/catalogue/programs/' + program['code']
    plan = {'format': 'smartcampus-study-plan/1', 'program_code': program['code'], 'title': 'Plan synthétique',
            'verification': {'status': 'verified', 'checked_against_source_on': '2026-12-31'},
            'source': {'file': 'test.pdf', 'sha256': 'a' * 64, 'pages': 1},
            'subjects': [{'key': 'TEST', 'name': 'Logiciel', 'year': 1, 'semester': 1, 'page': 1}]}
    response = client.post(path + '/study-plans', json={'expected_revision': program['revision'], 'plan': plan})
    assert response.status_code == 200, response.text
    program = response.json(); original = program['study_plans'][0]
    plan['subjects'][0]['name'] = 'Correction'
    assert client.post(path + '/study-plans', json={'expected_revision': program['revision'], 'plan': plan}).status_code == 409
    plan['source']['sha256'] = 'b' * 64
    response = client.post(path + '/study-plans', json={'expected_revision': program['revision'], 'plan': plan})
    assert response.status_code == 200, response.text
    old = next(p for p in response.json()['study_plans'] if p['id'] == original['id'])
    assert old['status'] == 'superseded' and old['subjects'][0]['name'] == 'Logiciel'
