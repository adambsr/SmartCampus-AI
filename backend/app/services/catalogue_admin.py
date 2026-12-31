"""Administrator catalogue writes. Stable programme IDs and optimistic edit checks."""
import json
from typing import Any

from psycopg import Connection, sql
from psycopg.types.json import Jsonb

from app.core.errors import AppError
from app.schemas import catalogue_admin as models
from app.services import study_plans


def invalid(message='Les données ou leurs références sont invalides.'):
    return AppError('CATALOGUE_VALIDATION_FAILED', message, 422)


def audit(conn, entity, resource_id, actor_id, before, after):
    def plain(value):
        return Jsonb(json.loads(json.dumps(value, default=str)))
    conn.execute('INSERT INTO catalogue_change(entity, resource_id, actor_id, before_data, after_data) VALUES (%s,%s,%s,%s,%s)',
                 (entity, resource_id, actor_id, plain(before) if before else None, plain(after)))


def values(model, exclude=()):
    result = model.model_dump(exclude=set(exclude))
    for key in ('source_url',):
        if key in result and result[key] is not None:
            result[key] = str(result[key])
    return result


def insert(conn, table, data):
    # Table and column names originate only from the strict, server-owned models/call sites.
    return conn.execute(sql.SQL('INSERT INTO {} ({}) VALUES ({}) RETURNING *').format(
        sql.Identifier(table), sql.SQL(',').join(map(sql.Identifier, data)),
        sql.SQL(',').join(sql.Placeholder() for _ in data)), list(data.values())).fetchone()


def update(conn, table, resource_id, data):
    return conn.execute(sql.SQL('UPDATE {} SET {} WHERE id=%s RETURNING *').format(
        sql.Identifier(table), sql.SQL(',').join(sql.SQL('{}=%s').format(sql.Identifier(k)) for k in data)),
        [*data.values(), resource_id]).fetchone()


def institution_id(conn, code):
    row = conn.execute('SELECT id FROM institution WHERE code=%s', (code,)).fetchone()
    if not row:
        raise invalid('Établissement inconnu.')
    return row['id']


def require_source(data):
    if data.get('publication_status') == 'published' and not data.get('source_url'):
        raise invalid('Une source est requise avant publication.')


def locked_program(conn, code, revision):
    row = conn.execute('SELECT * FROM program WHERE code=upper(%s) FOR UPDATE', (code,)).fetchone()
    if not row:
        raise AppError('PROGRAM_NOT_FOUND', 'Formation introuvable.', 404)
    if row['revision'] != revision:
        raise AppError('CATALOGUE_CONFLICT', 'La fiche a changé. Rechargez-la.', 409)
    return row


def bump(conn, program, actor_id):
    conn.execute('UPDATE program SET revision=revision+1, updated_at=now(), updated_by=%s WHERE id=%s', (actor_id, program['id']))


def list_programs(conn, *, q=None, institution=None, publication_status=None, limit=20, offset=0):
    clauses, params = ['true'], []
    if q:
        clauses.append('(p.code ILIKE %s OR p.name ILIKE %s)'); params += [f'%{q}%'] * 2
    if institution:
        clauses.append('i.code=%s'); params.append(institution)
    if publication_status:
        clauses.append('p.publication_status=%s'); params.append(publication_status)
    base = ' FROM program p JOIN institution i ON i.id=p.institution_id WHERE ' + ' AND '.join(clauses)
    count = conn.execute('SELECT count(*) AS n' + base, params).fetchone()['n']
    rows = conn.execute('SELECT p.*, i.code AS institution' + base + ' ORDER BY p.code LIMIT %s OFFSET %s', [*params, limit, offset]).fetchall()
    return {'total': count, 'items': [normalize_program(row) for row in rows]}


def normalize_program(row):
    return {**row, **{key: row.get(key) or [] for key in ('career_outcomes', 'key_modules', 'labels')}}


def detail(conn, code):
    row = conn.execute('SELECT p.*, i.code AS institution FROM program p JOIN institution i ON i.id=p.institution_id WHERE p.code=upper(%s)', (code,)).fetchone()
    if not row:
        raise AppError('PROGRAM_NOT_FOUND', 'Formation introuvable.', 404)
    pid = row['id']
    admission = conn.execute('SELECT * FROM admission_requirement WHERE program_id=%s', (pid,)).fetchone()
    if admission:
        admission['accepted_backgrounds'] = conn.execute('SELECT kind::text, value FROM accepted_background WHERE requirement_id=%s ORDER BY kind,value', (admission['id'],)).fetchall()
    plans = conn.execute('SELECT * FROM program_study_plan WHERE program_id=%s ORDER BY id DESC', (pid,)).fetchall()
    for plan in plans:
        plan['subjects'] = conn.execute('SELECT * FROM program_subject WHERE study_plan_id=%s ORDER BY position', (plan['id'],)).fetchall()
    return {**normalize_program(row), 'admission': admission,
            'specializations': conn.execute('SELECT * FROM specialization WHERE program_id=%s ORDER BY id', (pid,)).fetchall(),
            'pathways': conn.execute('SELECT w.*, p.code AS to_program_code FROM pathway w JOIN program p ON p.id=w.to_program_id WHERE from_program_id=%s ORDER BY w.id', (pid,)).fetchall(),
            'tariffs': conn.execute('SELECT * FROM tariff WHERE program_id=%s ORDER BY academic_year DESC,student_category', (pid,)).fetchall(),
            'study_plans': plans}


def create_program(conn, actor_id, request: models.ProgramCreate):
    data = values(request, ('institution',)); require_source(data)
    data.update(institution_id=institution_id(conn, request.institution), updated_by=actor_id,
                is_active=request.publication_status != 'withdrawn')
    with conn.transaction():
        row = insert(conn, 'program', data)
        audit(conn, 'program', row['id'], actor_id, None, row)
    return detail(conn, row['code'])


def edit_program(conn, code, actor_id, request: models.ProgramEdit):
    data = values(request, ('expected_revision',)); require_source(data)
    with conn.transaction():
        before = locked_program(conn, code, request.expected_revision)
        data.update(revision=before['revision'] + 1, updated_by=actor_id, is_active=request.publication_status != 'withdrawn')
        row = update(conn, 'program', before['id'], data)
        conn.execute('UPDATE program SET updated_at=now() WHERE id=%s', (row['id'],))
        audit(conn, 'program', row['id'], actor_id, before, row)
    return detail(conn, code)


def edit_admission(conn, code, actor_id, request: models.AdmissionEdit):
    data = values(request, ('expected_revision', 'accepted_backgrounds')); require_source(data)
    with conn.transaction():
        program = locked_program(conn, code, request.expected_revision)
        old = conn.execute('SELECT * FROM admission_requirement WHERE program_id=%s FOR UPDATE', (program['id'],)).fetchone()
        data.update(updated_by=actor_id)
        if old:
            data['revision'] = old['revision'] + 1
            row = update(conn, 'admission_requirement', old['id'], data)
        else:
            row = insert(conn, 'admission_requirement', {**data, 'program_id': program['id']})
        conn.execute('DELETE FROM accepted_background WHERE requirement_id=%s', (row['id'],))
        for kind, value in sorted({(b.kind, b.value) for b in request.accepted_backgrounds}):
            conn.execute('INSERT INTO accepted_background(requirement_id,kind,value) VALUES (%s,%s,%s)', (row['id'], kind, value))
        bump(conn, program, actor_id)
        audit(conn, 'admission_requirement', row['id'], actor_id, old, {**row, 'accepted_backgrounds': [x.model_dump() for x in request.accepted_backgrounds]})
    return detail(conn, code)


def edit_specialization(conn, code, actor_id, request: models.SpecializationEdit):
    with conn.transaction():
        program = locked_program(conn, code, request.expected_revision)
        before = None
        if request.id:
            before = conn.execute('SELECT * FROM specialization WHERE id=%s AND program_id=%s', (request.id, program['id'])).fetchone()
            if not before:
                raise invalid()
        data = values(request, ('expected_revision', 'id'))
        row = update(conn, 'specialization', before['id'], data) if before else insert(conn, 'specialization', {**data, 'program_id': program['id']})
        bump(conn, program, actor_id); audit(conn, 'specialization', row['id'], actor_id, before, row)
    return detail(conn, code)


def edit_pathway(conn, code, actor_id, request: models.PathwayEdit):
    with conn.transaction():
        program = locked_program(conn, code, request.expected_revision)
        target = conn.execute('SELECT id FROM program WHERE code=%s', (request.to_program_code,)).fetchone()
        if not target or target['id'] == program['id']:
            raise invalid('Passerelle invalide.')
        before = conn.execute('SELECT * FROM pathway WHERE from_program_id=%s AND to_program_id=%s', (program['id'], target['id'])).fetchone()
        row = conn.execute('INSERT INTO pathway(from_program_id,to_program_id,condition) VALUES (%s,%s,%s) ON CONFLICT(from_program_id,to_program_id) DO UPDATE SET condition=EXCLUDED.condition RETURNING *', (program['id'], target['id'], request.condition)).fetchone()
        bump(conn, program, actor_id); audit(conn, 'pathway', row['id'], actor_id, before, row)
    return detail(conn, code)


def edit_tariff(conn, code, actor_id, request: models.TariffEdit):
    data = values(request, ('expected_revision',)); require_source(data)
    if int(request.academic_year[5:]) != int(request.academic_year[:4]) + 1:
        raise invalid('Année universitaire invalide.')
    with conn.transaction():
        program = locked_program(conn, code, request.expected_revision)
        before = conn.execute('SELECT * FROM tariff WHERE program_id=%s AND academic_year=%s AND student_category=%s', (program['id'], request.academic_year, request.student_category)).fetchone()
        data['updated_by'] = actor_id
        if before:
            data['revision'] = before['revision'] + 1
            row = update(conn, 'tariff', before['id'], data)
        else:
            row = insert(conn, 'tariff', {**data, 'program_id': program['id']})
        bump(conn, program, actor_id); audit(conn, 'tariff', row['id'], actor_id, before, row)
    return detail(conn, code)


def institution_detail(conn, code):
    iid = institution_id(conn, code)
    return {'institution': code, 'campaigns': conn.execute('SELECT * FROM admission_campaign WHERE institution_id=%s ORDER BY academic_year DESC', (iid,)).fetchall(),
            'fee_rules': conn.execute('SELECT * FROM fee_rule WHERE institution_id=%s ORDER BY id', (iid,)).fetchall()}


def edit_campaign(conn, institution, actor_id, request):
    with conn.transaction():
        iid = institution_id(conn, institution)
        conn.execute('SELECT id FROM institution WHERE id=%s FOR UPDATE', (iid,))
        old = conn.execute('SELECT * FROM admission_campaign WHERE institution_id=%s AND academic_year=%s', (iid, request.academic_year)).fetchone()
        if old and old['revision'] != request.expected_revision:
            raise AppError('CATALOGUE_CONFLICT', 'Cette campagne a changé.', 409)
        if request.status == 'open' and not request.source_url:
            raise invalid('Une source officielle est requise pour ouvrir une campagne.')
        data = values(request, ('expected_revision',))
        data.update(revision=old['revision'] + 1 if old else 1, updated_by=actor_id)
        row = update(conn, 'admission_campaign', old['id'], data) if old else insert(conn, 'admission_campaign', {**data, 'institution_id': iid})
        audit(conn, 'admission_campaign', row['id'], actor_id, old, row)
    return institution_detail(conn, institution)


def edit_fee_rule(conn, institution, rule_id, actor_id, request):
    data = values(request, ('expected_revision',)); require_source(data)
    with conn.transaction():
        iid = institution_id(conn, institution)
        old = conn.execute('SELECT * FROM fee_rule WHERE id=%s AND institution_id=%s FOR UPDATE', (rule_id, iid)).fetchone() if rule_id else None
        if rule_id and not old:
            raise invalid()
        if old and old['revision'] != request.expected_revision:
            raise AppError('CATALOGUE_CONFLICT', 'Cette règle a changé.', 409)
        data.update(updated_by=actor_id, revision=old['revision'] + 1 if old else 1)
        row = update(conn, 'fee_rule', old['id'], data) if old else insert(conn, 'fee_rule', {**data, 'institution_id': iid})
        audit(conn, 'fee_rule', row['id'], actor_id, old, row)
    return institution_detail(conn, institution)


def save_study_plan(conn, code, actor_id, revision, plan: study_plans.StudyPlanFile):
    if plan.program_code != code:
        raise invalid('Le plan ne correspond pas à la formation.')
    with conn.transaction():
        program = locked_program(conn, code, revision)
        old = conn.execute('SELECT * FROM program_study_plan WHERE program_id=%s AND source_sha256=%s', (program['id'], plan.source.sha256)).fetchone()
        if old and old['status'] != 'draft' and old['content_sha256'] != plan.content_sha256():
            raise AppError('CATALOGUE_CONFLICT', 'Un plan vérifié est immuable. Déposez une nouvelle version source.', 409)
        result = study_plans.load_study_plan(conn, plan)
        if result['action'] != 'unchanged':
            bump(conn, program, actor_id); audit(conn, 'program_study_plan', result['study_plan_id'], actor_id, old, plan.model_dump(mode='json'))
    return detail(conn, code)
