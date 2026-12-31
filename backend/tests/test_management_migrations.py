from pathlib import Path

from tests.test_appointments import local_api, account, application  # noqa: F401


def test_upgrade_from_0024_preserves_legacy_ids_applications_and_tariffs(local_api):
    from alembic import command
    from alembic.config import Config
    api = local_api
    config = Config(str(Path(__file__).resolve().parents[2] / 'database/alembic.ini'))
    pid = api.db.execute("SELECT id FROM program WHERE code='IIT'").fetchone()['id']
    user, _ = account(api, 'candidate')
    aid = application(api, user, status='draft')
    tid = api.db.execute("INSERT INTO tariff(program_id,academic_year,student_category,amount,currency,period,is_confirmed) VALUES (%s,'2026-2027','national',12.34,'TND','year',false) RETURNING id", (pid,)).fetchone()['id']
    command.downgrade(config, '0024_agent_policy')
    assert api.db.execute('SELECT version_num FROM alembic_version').fetchone()['version_num'] == '0024_agent_policy'
    command.upgrade(config, 'head')
    assert api.db.execute('SELECT program_id FROM application WHERE id=%s', (aid,)).fetchone()['program_id'] == pid
    tariff = api.db.execute('SELECT id,is_confirmed,publication_status FROM tariff WHERE id=%s', (tid,)).fetchone()
    assert tariff['id'] == tid and not tariff['is_confirmed'] and tariff['publication_status'] == 'published'
    assert api.db.execute("SELECT count(*) AS n FROM information_schema.tables WHERE table_schema=current_schema() AND table_name IN ('fee_schedule','fee_schedule_program','fee_payment_plan','fee_installment')").fetchone()['n'] == 4
    command.upgrade(config, 'head')
    assert api.db.execute('SELECT version_num FROM alembic_version').fetchone()['version_num'] == '0026_payment_schedules'
