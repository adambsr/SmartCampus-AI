from app.core.errors import AppError
from app.services import accounts
from app.services.staff_scope import application_scope, candidate_scope


def scope(actor, alias='a'):
    return application_scope(actor['role'], alias, '%(staff_id)s')


def list_candidates(conn, *, actor, q=None, institution=None, program_code=None, application_status=None,
                    appointment_from=None, appointment_until=None, interview_status=None, limit=20, offset=0):
    clauses = ["u.role='candidate'", candidate_scope(actor['role'], owner_placeholder='%(staff_id)s')]
    params = {'staff_id': actor['id'], 'limit': limit, 'offset': offset}
    if q:
        clauses.append('(u.full_name ILIKE %(q)s OR u.email ILIKE %(q)s OR u.id::text=%(identifier)s)')
        params.update(q=f'%{q}%', identifier=q)
    conditions = [scope(actor)]
    for column, key, value in [('i.code', 'institution', institution), ('p.code', 'program_code', program_code), ('a.status::text', 'application_status', application_status)]:
        if value:
            conditions.append(f'{column}=%({key})s'); params[key] = value
    if appointment_from:
        conditions.append("(s.starts_at AT TIME ZONE 'Africa/Tunis')::date >= %(appointment_from)s"); params['appointment_from'] = appointment_from
    if appointment_until:
        conditions.append("(s.starts_at AT TIME ZONE 'Africa/Tunis')::date <= %(appointment_until)s"); params['appointment_until'] = appointment_until
    if interview_status:
        conditions.append('ia.id IS NULL' if interview_status == 'not_started' else 'ia.status=%(interview_status)s')
        params['interview_status'] = interview_status
    if any(v is not None for v in (institution, program_code, application_status, appointment_from, appointment_until, interview_status)):
        clauses.append('''EXISTS(SELECT 1 FROM application a JOIN program p ON p.id=a.program_id
            JOIN institution i ON i.id=p.institution_id LEFT JOIN appointment ap ON ap.application_id=a.id
            LEFT JOIN appointment_slot s ON s.id=ap.slot_id LEFT JOIN interview_attempt ia ON ia.application_id=a.id
            WHERE a.user_id=u.id AND ''' + ' AND '.join(conditions) + ')')
    base = ' FROM app_user u JOIN candidate_profile cp ON cp.user_id=u.id WHERE ' + ' AND '.join(clauses)
    total = conn.execute('SELECT count(*) AS n' + base, params).fetchone()['n']
    rows = conn.execute(f'''SELECT u.id,u.full_name,u.email,cp.current_level,
        (SELECT count(*) FROM application a WHERE a.user_id=u.id AND {scope(actor)}) AS application_count,
        (SELECT a.id FROM application a WHERE a.user_id=u.id AND {scope(actor)} ORDER BY a.created_at DESC,a.id DESC LIMIT 1) AS latest_application_id,
        (SELECT a.status::text FROM application a WHERE a.user_id=u.id AND {scope(actor)} ORDER BY a.created_at DESC,a.id DESC LIMIT 1) AS latest_application_status,
        (SELECT min(s.starts_at) FROM appointment ap JOIN appointment_slot s ON s.id=ap.slot_id JOIN application a ON a.id=ap.application_id
          WHERE a.user_id=u.id AND {scope(actor)} AND s.starts_at >= statement_timestamp()) AS next_appointment
        {base} ORDER BY lower(u.full_name),u.id LIMIT %(limit)s OFFSET %(offset)s''', params).fetchall()
    return {'total': total, 'items': rows}


def activity(conn, *, actor, candidate_id):
    # Same profile gate as direct lookup, then independently scope each child resource.
    accounts.get_candidate_profile(conn, candidate_id=candidate_id, actor=actor)
    params = {'candidate_id': candidate_id, 'staff_id': actor['id']}
    rows = conn.execute(f'''SELECT a.id,p.code AS program_code,p.name AS program_name,i.code AS institution,
        a.status::text AS status,a.submitted_at,
        CASE WHEN ap.id IS NOT NULL THEN json_build_object('id',ap.id,'starts_at',s.starts_at,'ends_at',s.ends_at,'confirmed_at',ap.confirmed_at) END AS appointment,
        ia.status AS interview_status,
        CASE WHEN %(is_admin)s OR s.interviewer_id=%(staff_id)s THEN ev.id END AS evaluation_id,
        CASE WHEN %(is_admin)s OR s.interviewer_id=%(staff_id)s THEN ev.status END AS evaluation_status
        FROM application a JOIN program p ON p.id=a.program_id JOIN institution i ON i.id=p.institution_id
        LEFT JOIN appointment ap ON ap.application_id=a.id LEFT JOIN appointment_slot s ON s.id=ap.slot_id
        LEFT JOIN interview_attempt ia ON ia.application_id=a.id
        LEFT JOIN LATERAL (SELECT id,status FROM interview_evaluation WHERE attempt_id=ia.id ORDER BY generation DESC LIMIT 1) ev ON true
        WHERE a.user_id=%(candidate_id)s AND {scope(actor)} ORDER BY a.created_at DESC,a.id DESC''',
        {**params, 'is_admin': actor['role'] == 'admin'}).fetchall()
    for row in rows:
        row['report_url'] = f"/staff/interview-evaluations/applications/{row['id']}" if row['evaluation_id'] else None
    return {'candidate_id': candidate_id, 'applications': rows}
