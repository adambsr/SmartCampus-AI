"""Guarded fee review import. Default is offline validation; no dotenv loading."""
import argparse
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.schemas.payment import PaymentPlan
from app.services.catalogue_admin import audit, insert
from app.services.payments import store_plans

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / 'database/enrichment/sources/frais_IIT_2026-2027.json'


def no_duplicates(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError('Duplicate source key')
        data[key] = value
    return data


def load_source(path):
    raw = path.read_bytes()
    records = json.loads(raw, object_pairs_hook=no_duplicates, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite value')))
    digest = hashlib.sha256(raw).hexdigest()
    prepared = []
    for index, record in enumerate(records):
        issues = ['programme_mapping_unverified', 'official_source_verification_required']
        if not record['currency_explicit_in_pdf']:
            issues.append('currency_presumed')
        plans = []
        for plan in record['payment_plans']:
            if plan['status'] != 'source_consistent':
                issues.append(plan['status'])
            installments = []
            for item in plan['installments']:
                due = item['due']; date = None
                try:
                    date = datetime.strptime(due, '%d/%m/%Y').date()
                except ValueError:
                    pass
                installments.append({'number': item['number'], 'amount': item['amount'], 'due_date': date,
                                     'due_event': None if date else due, 'due_raw': due, 'note': item.get('note')})
            plans.append(PaymentPlan(name=plan['plan'], installments=installments))
        amounts = {key: Decimal(record[key]) for key in ('registration', 'tuition', 'annual_total')}
        if any(not v.is_finite() or v < 0 or v.as_tuple().exponent < -3 for v in amounts.values()):
            raise ValueError('Invalid source amount')
        if amounts['registration'] + amounts['tuition'] != amounts['annual_total']:
            issues.append('annual_total_conflict')
        row_hash = hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        prepared.append({'external_key': f'iit-fees-2026-2027:{index:03}', 'academic_year': record['academic_year'],
                         'year_of_study': record['year_of_study'], 'variant': record['programme'] + ' — ' + record['variant'],
                         'student_category': 'international' if record['variant'] == 'Foreign students' else None,
                         'currency': record['currency'], 'currency_verified': False, **amounts,
                         'source_title': 'FRAIS_DE_SCOLARITE_2026-2027.pdf (transcription structurée à vérifier)',
                         'source_sha256': digest, 'source_page': record['source_page'], 'source_raw': record,
                         'import_sha256': row_hash, 'review_issues': sorted(set(issues)), 'plans': plans})
    return digest, prepared


def import_rows(conn, records, *, actor_id, apply=False):
    """One transaction; a changed source conflicts even after an administrator edits its copy."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('smartcampus-payment-import'))") if apply else None
    institution = conn.execute("SELECT id FROM institution WHERE code='IIT'").fetchone()
    if not institution:
        raise ValueError('IIT institution missing; import does not create institutions')
    if not conn.execute("SELECT id FROM app_user WHERE id=%s AND role='admin' AND is_active", (actor_id,)).fetchone():
        raise ValueError('An active administrator actor is required')
    report = {'pending': 0, 'unchanged': 0, 'conflicts': 0, 'records': len(records), 'plans': sum(len(r['plans']) for r in records)}
    pending = []
    for row in records:
        old = conn.execute('SELECT id,import_sha256 FROM fee_schedule WHERE external_key=%s', (row['external_key'],)).fetchone()
        if old:
            report['unchanged' if old['import_sha256'] == row['import_sha256'] else 'conflicts'] += 1
        else:
            report['pending'] += 1; pending.append(row)
    if report['conflicts']:
        raise ValueError('Source conflicts: import refused without modifying reviewed data')
    if apply:
        for row in pending:
            data = {k: v for k, v in row.items() if k != 'plans'}
            data.update(institution_id=institution['id'], updated_by=actor_id, source_raw=Jsonb(row['source_raw']))
            saved = insert(conn, 'fee_schedule', data)
            store_plans(conn, saved['id'], row['plans'])
            audit(conn, 'fee_schedule', saved['id'], actor_id, None, {'imported_for_review': row['external_key'], 'source_sha256': row['source_sha256']})
    return report


def validated_target(url):
    """Accept explicit direct targets with only secure TLS connection options."""
    parsed = urlsplit(url)
    if (parsed.scheme not in {'postgresql', 'postgres'} or not parsed.hostname
            or not parsed.username or not parsed.path.startswith('/') or parsed.path == '/'
            or parsed.fragment):
        raise ValueError('An explicit single PostgreSQL target is required')
    if ',' in parsed.hostname or '/' in parsed.path[1:]:
        raise ValueError('Multiple or ambiguous PostgreSQL targets are refused')
    port = parsed.port or 5432
    options = {}
    for key, value in parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True):
        if key in options or key not in {'sslmode', 'channel_binding'}:
            raise ValueError('Duplicate or unsupported PostgreSQL connection option')
        options[key] = value
    if options.get('sslmode', 'require') not in {'require', 'verify-ca', 'verify-full'}:
        raise ValueError('Insecure PostgreSQL SSL mode')
    if 'channel_binding' in options and (options['channel_binding'] != 'require' or 'sslmode' not in options):
        raise ValueError('Channel binding requires explicit secure SSL mode')
    # Check libpq's interpretation as well as the URL spelling: query options must
    # never change the connection target used for the reviewed digest.
    resolved = conninfo_to_dict(url)
    if (resolved.get('host', '').lower() != parsed.hostname.lower()
            or resolved.get('port', str(port)) != str(port)
            or resolved.get('dbname') != unquote(parsed.path[1:])
            or resolved.get('user') != unquote(parsed.username)):
        raise ValueError('PostgreSQL target differs from the explicit URL authority')
    return hashlib.sha256(f'{parsed.hostname}:{port}:{parsed.path}:{parsed.username}'.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--offline-check', action='store_true'); mode.add_argument('--dry-run', action='store_true'); mode.add_argument('--apply', action='store_true')
    parser.add_argument('--actor-id', type=int); parser.add_argument('--expected-source-sha256')
    parser.add_argument('--authorize-database-read', action='store_true'); parser.add_argument('--authorize-database-write', action='store_true')
    parser.add_argument('--expected-target-sha256')
    args = parser.parse_args()
    try:
        digest, rows = load_source(args.source)
        result = {'source_sha256': digest, 'records': len(rows), 'plans': sum(len(r['plans']) for r in rows)}
        if not args.dry_run and not args.apply:
            print(json.dumps(result)); return
        if not args.authorize_database_read or not args.actor_id:
            raise ValueError('Database read authorization and administrator actor ID required')
        url = os.environ.get('DATABASE_URL', '')
        if any(k.startswith('PG') for k in os.environ):
            raise ValueError('Remove inherited PG connection overrides')
        target = validated_target(url)
        result['target_sha256'] = target
        if args.apply and (not args.authorize_database_write or args.expected_source_sha256 != digest or args.expected_target_sha256 != target):
            raise ValueError('Apply requires write authorization and matching reviewed source/target digests')
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=5) as conn:
            if not args.apply:
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            conn.execute("SET LOCAL search_path TO public")
            conn.execute("SET LOCAL lock_timeout='5s'")
            conn.execute("SET LOCAL statement_timeout='30s'")
            revision = conn.execute('SELECT version_num FROM alembic_version').fetchone()['version_num']
            if revision != '0026_payment_schedules':
                raise ValueError('Expected migration 0026_payment_schedules')
            result.update(import_rows(conn, rows, actor_id=args.actor_id, apply=args.apply))
            result['mode'] = 'committed_review_only' if args.apply else 'read_only_dry_run'
        print(json.dumps(result))
    except (ValueError, KeyError, TypeError, OSError, psycopg.Error):
        parser.exit(2, 'Import refused: verify source data, explicit authorization, target, migration and source/target digests. No credentials are printed.\n')


if __name__ == '__main__':
    main()
