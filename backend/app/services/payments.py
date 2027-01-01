"""Detailed payments: exact decimals, explicit applicability and reviewed publication."""
from decimal import Decimal
from uuid import uuid4

from app.core.errors import AppError
from app.schemas.payment import PaymentEdit, PublicPayment
from app.services.catalogue_admin import audit, insert, institution_id, invalid, update, values
from app.services.catalogue_visibility import visible


def detail(conn, schedule_id):
    row = conn.execute('SELECT f.*, i.code AS institution FROM fee_schedule f JOIN institution i ON i.id=f.institution_id WHERE f.id=%s', (schedule_id,)).fetchone()
    if not row:
        raise AppError('PAYMENT_NOT_FOUND', 'Barème introuvable.', 404)
    row['program_codes'] = [r['code'] for r in conn.execute('SELECT p.code FROM fee_schedule_program m JOIN program p ON p.id=m.program_id WHERE m.schedule_id=%s ORDER BY p.code', (schedule_id,))]
    plans = conn.execute('SELECT id,name FROM fee_payment_plan WHERE schedule_id=%s ORDER BY position', (schedule_id,)).fetchall()
    row['plans'] = [{'name': p['name'], 'installments': conn.execute('SELECT number,amount,due_date,due_event,due_raw,note FROM fee_installment WHERE plan_id=%s ORDER BY number', (p['id'],)).fetchall()} for p in plans]
    return row


def list_schedules(conn, *, institution=None, publication_status=None, verification_status=None, program_code=None, q=None, limit=20, offset=0):
    conditions, params = ['true'], []
    for column, value in [('i.code', institution), ('f.publication_status', publication_status), ('f.verification_status', verification_status)]:
        if value:
            conditions.append(column + '=%s'); params.append(value)
    if program_code:
        conditions.append('EXISTS(SELECT 1 FROM fee_schedule_program m JOIN program p ON p.id=m.program_id WHERE m.schedule_id=f.id AND p.code=%s)'); params.append(program_code)
    if q:
        conditions.append('(f.variant ILIKE %s OR f.source_title ILIKE %s OR f.external_key ILIKE %s)'); params += [f'%{q}%'] * 3
    base = ' FROM fee_schedule f JOIN institution i ON i.id=f.institution_id WHERE ' + ' AND '.join(conditions)
    total = conn.execute('SELECT count(*) AS n' + base, params).fetchone()['n']
    rows = conn.execute('SELECT f.id' + base + ' ORDER BY f.id DESC LIMIT %s OFFSET %s', [*params, limit, offset]).fetchall()
    return {'total': total, 'items': [detail(conn, row['id']) for row in rows]}


def validate_publication(conn, request, iid):
    """Verification cannot bypass arithmetic, dates, evidence or explicit programme mapping."""
    if request.publication_status == 'withdrawn' or (request.verification_status != 'verified' and request.publication_status != 'published'):
        return
    if request.verification_status != 'verified' or not request.review_note or not request.currency_verified:
        raise invalid('La vérification exige une devise confirmée et une note de contrôle.')
    if not request.program_codes or not request.student_category or not request.currency or any(x is None for x in (request.registration, request.tuition, request.annual_total)):
        raise invalid('Confirmez les formations, la catégorie, la devise et les trois montants.')
    if request.registration + request.tuition != request.annual_total:
        raise invalid('Le total annuel ne correspond pas aux frais d’inscription et de scolarité.')
    if not request.source_url and not request.source_document_id:
        raise invalid('Une source officielle consultable ou un document enregistré est requis.')
    if not request.plans:
        raise invalid('Au moins un échéancier vérifié est requis.')
    for plan in request.plans:
        if sum((i.amount for i in plan.installments), Decimal('0')) != request.tuition:
            raise invalid('La somme des tranches ne correspond pas aux frais de scolarité hors inscription.')
        for installment in plan.installments:
            if not installment.due_date and not installment.due_event:
                raise invalid('Chaque tranche doit préciser sa date ou son événement d’échéance.')
            if installment.due_date and installment.due_date.year not in (int(request.academic_year[:4]), int(request.academic_year[5:])):
                raise invalid('Une date d’échéance ne correspond pas à l’année universitaire.')
    if request.source_document_id:
        doc = conn.execute("SELECT institution_id,checksum,publication_status::text,status::text FROM source_document WHERE id=%s FOR SHARE", (request.source_document_id,)).fetchone()
        if not doc or doc['institution_id'] != iid or doc['publication_status'] != 'published' or doc['status'] == 'archived' or doc['checksum'] != request.source_sha256:
            raise invalid('Le document source doit être publié, du même établissement et de la version vérifiée.')


def save(conn, actor_id, request: PaymentEdit, schedule_id=None):
    with conn.transaction():
        before = None
        if schedule_id:
            old = conn.execute('SELECT * FROM fee_schedule WHERE id=%s FOR UPDATE', (schedule_id,)).fetchone()
            if not old:
                raise AppError('PAYMENT_NOT_FOUND', 'Barème introuvable.', 404)
            if old['revision'] != request.expected_revision:
                raise AppError('CATALOGUE_CONFLICT', 'Le barème a changé.', 409)
            before = detail(conn, schedule_id)
        iid = institution_id(conn, request.institution)
        if before and before['institution_id'] != iid:
            raise invalid('L’établissement d’un barème existant ne peut pas être modifié.')
        codes = sorted(set(request.program_codes))
        programs = conn.execute('SELECT id,code,institution_id FROM program WHERE code=ANY(%s) ORDER BY id FOR SHARE', (codes,)).fetchall()
        if len(programs) != len(codes) or any(p['institution_id'] != iid for p in programs):
            raise invalid('Une association de formation est inconnue ou appartient à un autre établissement.')
        validate_publication(conn, request, iid)
        data = values(request, ('expected_revision', 'institution', 'program_codes', 'plans'))
        data.update(updated_by=actor_id, reviewed_by=actor_id if request.verification_status == 'verified' else None,
                    reviewed_at=conn.execute('SELECT now() AS value').fetchone()['value'] if request.verification_status == 'verified' else None)
        if schedule_id:
            data['revision'] = old['revision'] + 1
            row = update(conn, 'fee_schedule', schedule_id, data)
        else:
            row = insert(conn, 'fee_schedule', {**data, 'institution_id': iid, 'external_key': 'manual-' + uuid4().hex})
            schedule_id = row['id']
        conn.execute('UPDATE fee_schedule SET updated_at=now() WHERE id=%s', (schedule_id,))
        conn.execute('DELETE FROM fee_schedule_program WHERE schedule_id=%s', (schedule_id,))
        for program in programs:
            conn.execute('INSERT INTO fee_schedule_program(schedule_id,program_id) VALUES (%s,%s)', (schedule_id, program['id']))
        conn.execute('DELETE FROM fee_payment_plan WHERE schedule_id=%s', (schedule_id,))
        store_plans(conn, schedule_id, request.plans)
        result = detail(conn, schedule_id)
        audit(conn, 'fee_schedule', schedule_id, actor_id, before, result)
    return result


def store_plans(conn, schedule_id, plans):
    for position, plan in enumerate(plans, 1):
        pid = insert(conn, 'fee_payment_plan', {'schedule_id': schedule_id, 'position': position, 'name': plan.name})['id']
        for installment in plan.installments:
            insert(conn, 'fee_installment', {'plan_id': pid, **installment.model_dump()})


def public_condition(alias='f', *, for_agent=False):
    policy = ' AND d.agent_retrieval_enabled' if for_agent else ''
    return f"""{visible(alias)} AND {alias}.verification_status='verified'
        AND ({alias}.source_document_id IS NULL OR EXISTS(SELECT 1 FROM source_document d WHERE d.id={alias}.source_document_id
            AND d.publication_status='published' AND d.status<>'archived' AND d.checksum={alias}.source_sha256 {policy}))"""


def public_schedules(conn, program_id, academic_year=None, *, for_agent=False):
    params = [program_id]
    where = ''
    if academic_year:
        where = ' AND f.academic_year=%s'; params.append(academic_year)
    rows = conn.execute(f'''SELECT f.id FROM fee_schedule f JOIN fee_schedule_program m ON m.schedule_id=f.id
        WHERE m.program_id=%s AND {public_condition(for_agent=for_agent)}
        {where} ORDER BY f.academic_year DESC,f.year_of_study,f.student_category,f.id''', params).fetchall()
    return [PublicPayment.model_validate({k: v for k, v in detail(conn, row['id']).items() if k in PublicPayment.model_fields}) for row in rows]
