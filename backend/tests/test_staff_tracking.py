from datetime import datetime, timedelta, timezone

from app.api.v1.dependencies import get_current_account
from app.main import app
from tests.test_catalogue_admin import management_db, api  # noqa: F401


def test_tracking_scopes_counts_filters_and_each_activity(management_db):
    client, conn, tag, admin = management_db
    def user(label, role='candidate'):
        row = conn.execute('INSERT INTO app_user(email,full_name,role) VALUES (%s,%s,%s) RETURNING id,role', (f'{label}-{tag}@example.test', f'{label} {tag}', role)).fetchone()
        if role == 'candidate':
            conn.execute("INSERT INTO candidate_profile(user_id,current_level) VALUES (%s,'Bac')", (row['id'],))
        return row
    one, two = user('Interviewer1', 'interviewer'), user('Interviewer2', 'interviewer')
    a, b, c, legacy = [user(label) for label in ('Alice', 'Bilel', 'Chiraz', 'Legacy')]
    iit = conn.execute("SELECT id FROM institution WHERE code='IIT'").fetchone()['id']
    isb = conn.execute("SELECT id FROM institution WHERE code='ISB'").fetchone()['id']
    programs = [conn.execute("INSERT INTO program(institution_id,code,name,level) VALUES (%s,%s,'Scope test','licence') RETURNING id", (iid, f'SCOPE-{tag}-{n}')).fetchone()['id'] for n, iid in enumerate((iit, isb, iit))]
    def application(candidate, pid, status='interview_scheduled', owner=None):
        aid = conn.execute('INSERT INTO application(user_id,program_id,status,consent_at,submitted_at) VALUES (%s,%s,%s,now(),now()) RETURNING id', (candidate['id'], pid, status)).fetchone()['id']
        if owner:
            start = datetime.now(timezone.utc) + timedelta(days=10, minutes=aid)
            iid = conn.execute('SELECT institution_id FROM program WHERE id=%s', (pid,)).fetchone()['institution_id']
            sid = conn.execute('INSERT INTO appointment_slot(interviewer_id,institution_id,starts_at,ends_at) VALUES (%s,%s,%s,%s) RETURNING id', (owner['id'], iid, start, start + timedelta(minutes=30))).fetchone()['id']
            conn.execute('INSERT INTO appointment(slot_id,application_id) VALUES (%s,%s)', (sid, aid))
        return aid
    owned = application(a, programs[0], owner=one)
    application(a, programs[1], owner=two)
    application(a, programs[2], 'draft')
    application(b, programs[0], owner=two)
    application(legacy, programs[0])
    conn.commit()
    prior = app.dependency_overrides.get(get_current_account)
    try:
        app.dependency_overrides[get_current_account] = lambda: one
        response = client.get('/api/v1/staff/candidates', params={'q': tag})
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'private, no-store'
        assert response.json()['total'] == 2
        assert {r['id'] for r in response.json()['items']} == {a['id'], legacy['id']}
        alice = next(r for r in response.json()['items'] if r['id'] == a['id'])
        assert alice['application_count'] == 1
        assert client.get('/api/v1/staff/candidates', params={'q': tag, 'institution': 'ISB'}).json()['total'] == 0
        assert client.get('/api/v1/staff/candidates', params={'q': f'Bilel {tag}'}).json()['total'] == 0
        assert len(client.get('/api/v1/staff/candidates', params={'q': tag, 'limit': 1}).json()['items']) == 1
        activity = client.get(f"/api/v1/staff/candidates/{a['id']}/activity")
        assert activity.status_code == 200, activity.text
        assert [row['id'] for row in activity.json()['applications']] == [owned]
        assert 'messages' not in activity.text and 'password' not in activity.text
        assert client.get(f"/api/v1/staff/candidates/{b['id']}/activity").status_code == 404
        app.dependency_overrides[get_current_account] = lambda: admin
        result = client.get('/api/v1/staff/candidates', params={'q': tag}).json()
        assert result['total'] == 4
        assert next(row for row in result['items'] if row['id'] == c['id'])['application_count'] == 0
        assert len(client.get(f"/api/v1/staff/candidates/{a['id']}/activity").json()['applications']) == 3
    finally:
        if prior is None: app.dependency_overrides.pop(get_current_account, None)
        else: app.dependency_overrides[get_current_account] = prior


def test_tracking_rejects_candidate_and_invalid_filters(api):
    client, auth, _ = api
    _, headers = auth('candidate')
    assert client.get('/api/v1/staff/candidates', headers=headers).status_code == 403
    assert client.get('/api/v1/staff/candidates/1/activity', headers=headers).status_code == 403
    _, headers = auth('admin')
    assert client.get('/api/v1/staff/candidates?limit=101', headers=headers).status_code == 422
    assert client.get('/api/v1/staff/candidates?appointment_from=2027-12-31&appointment_until=2027-01-01', headers=headers).status_code == 422
