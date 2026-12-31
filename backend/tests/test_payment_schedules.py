from copy import deepcopy
from decimal import Decimal

import pytest

from scripts.import_payment_schedules import DEFAULT_SOURCE, import_rows, load_source
from tests.test_catalogue_admin import management_db, create, api  # noqa: F401


def payload(code):
    return {'institution': 'IIT', 'academic_year': '2026-2027', 'year_of_study': 1,
            'student_category': 'international', 'variant': 'Cas de test synthétique', 'program_codes': [code],
            'registration': '800.000', 'tuition': '1234.567', 'annual_total': '2034.567',
            'currency': 'EUR', 'currency_verified': True, 'verification_status': 'verified', 'publication_status': 'published',
            'source_title': 'Source synthétique', 'source_url': 'https://iit.tn/test-financier/', 'source_sha256': 'a' * 64,
            'source_page': 1, 'review_note': 'Données purement synthétiques pour la recette.',
            'plans': [{'name': 'semester', 'installments': [
                {'number': 1, 'amount': '1000.001', 'due_date': '2026-10-31'},
                {'number': 2, 'amount': '234.566', 'due_event': 'Avant les examens S2'}]}]}


def test_verified_payment_roundtrip_precision_and_conflicts(management_db):
    client, conn, tag, _ = management_db
    program = create(client, tag, publication_status='published')
    body = payload(program['code'])
    result = client.post('/api/v1/admin/payment-schedules', json=body)
    assert result.status_code == 201, result.text
    schedule = result.json()
    assert schedule['tuition'] == '1234.567'
    public = client.get(f"/api/v1/programs/{program['code']}/tariffs").json()
    assert public['published'] and public['payment_schedules'][0]['plans'][0]['installments'][1]['amount'] == '234.566'
    path = f"/api/v1/admin/payment-schedules/{schedule['id']}"
    assert client.patch(path, json={**body, 'expected_revision': 99}).status_code == 409
    withdrawn = client.patch(path, json={**body, 'expected_revision': schedule['revision'], 'publication_status': 'withdrawn'})
    assert withdrawn.status_code == 200
    assert client.get(f"/api/v1/programs/{program['code']}/tariffs").json()['payment_schedules'] == []


@pytest.mark.parametrize('change', ['sum', 'dates', 'currency', 'mapping', 'evidence'])
def test_unverified_financial_data_cannot_be_published(management_db, change):
    client, _, tag, _ = management_db
    program = create(client, tag)
    body = payload(program['code'])
    if change == 'sum': body['plans'][0]['installments'][0]['amount'] = '999.999'
    if change == 'dates': body['plans'][0]['installments'][0]['due_date'] = '2025-10-31'
    if change == 'currency': body['currency_verified'] = False
    if change == 'mapping': body['program_codes'] = ['UNKNOWN-CODE']
    if change == 'evidence': body['source_url'] = None
    response = client.post('/api/v1/admin/payment-schedules', json=body)
    assert response.status_code == 422, response.text


def test_structured_import_is_review_only_idempotent_and_refuses_source_conflicts(management_db):
    _, conn, tag, actor = management_db
    digest, rows = load_source(DEFAULT_SOURCE)
    assert digest == 'b65f574e0cb936d7176aec47895ca1cfe4277d4f30df44c1a5c9ac426e984676'
    assert len(rows) == 67 and sum(len(r['plans']) for r in rows) == 138
    assert sum('currency_presumed' in r['review_issues'] for r in rows) == 41
    assert sum('amount_conflict' in r['review_issues'] for r in rows) == 1
    assert sum('dates_to_confirm' in r['review_issues'] for r in rows) == 3
    for row in rows:
        row['external_key'] = f'test-{tag}:' + row['external_key']
    with conn.transaction(force_rollback=True):
        report = import_rows(conn, rows, actor_id=actor['id'], apply=True)
        assert report['pending'] == 67
        again = import_rows(conn, rows, actor_id=actor['id'], apply=True)
        assert again['unchanged'] == 67 and again['pending'] == 0
        assert conn.execute("SELECT count(*) AS n FROM fee_schedule WHERE external_key LIKE %s AND (publication_status<>'draft' OR verification_status<>'review' OR currency_verified)", (f'test-{tag}:%',)).fetchone()['n'] == 0
        assert conn.execute("SELECT count(*) AS n FROM fee_schedule_program m JOIN fee_schedule f ON f.id=m.schedule_id WHERE f.external_key LIKE %s", (f'test-{tag}:%',)).fetchone()['n'] == 0
        changed = deepcopy(rows); changed[0]['import_sha256'] = 'b' * 64
        with pytest.raises(ValueError, match='Source conflicts'):
            import_rows(conn, changed, actor_id=actor['id'], apply=True)
        assert rows[0]['tuition'] == Decimal('2100')


def test_payment_admin_permissions_and_readonly_source_fields(api):
    client, auth, _ = api
    for role in ('candidate', 'interviewer'):
        _, headers = auth(role)
        assert client.get('/api/v1/admin/payment-schedules', headers=headers).status_code == 403
        assert client.post('/api/v1/admin/payment-schedules', headers=headers, json={}).status_code == 403
