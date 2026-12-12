"""Reviewed catalogue maintenance. Offline by default; never loads dotenv or the app.

Only this module's fixed programme UPDATE can write to the database. Source files,
review notes and JSON field names never become executable SQL.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from uuid import uuid4

DEFAULT_DATASET = Path(__file__).resolve().parents[1] / "enrichment/catalogue_enrichment_2026-12-12.json"
FIELDS = frozenset({"description", "key_modules", "career_outcomes", "source_url"})
CATALOGUE_SCHEMA = "public"
TABLES = {
    "institutions": "institution", "programs": "program", "specializations": "specialization",
    "admission_requirements": "admission_requirement", "accepted_backgrounds": "accepted_background",
    "tariffs": "tariff", "fee_rules": "fee_rule", "pathways": "pathway",
    "campaigns_review_only": "admission_campaign",
}
SNAPSHOT_SQL = {
    "institutions": "SELECT to_jsonb(i) AS record FROM institution i ORDER BY i.id",
    "programs": """SELECT to_jsonb(p) || jsonb_build_object('institution_code', i.code) AS record
        FROM program p JOIN institution i ON i.id=p.institution_id ORDER BY p.id""",
    "specializations": "SELECT to_jsonb(s) AS record FROM specialization s ORDER BY s.id",
    "admission_requirements": """SELECT to_jsonb(a) || jsonb_build_object('program_code', p.code) AS record
        FROM admission_requirement a JOIN program p ON p.id=a.program_id ORDER BY a.id""",
    "accepted_backgrounds": """SELECT to_jsonb(b) || jsonb_build_object('program_code', p.code) AS record
        FROM accepted_background b JOIN admission_requirement a ON a.id=b.requirement_id
        JOIN program p ON p.id=a.program_id ORDER BY b.id""",
    "tariffs": """SELECT to_jsonb(t) || jsonb_build_object('program_code', p.code) AS record
        FROM tariff t JOIN program p ON p.id=t.program_id ORDER BY t.id""",
    "fee_rules": """SELECT to_jsonb(f) || jsonb_build_object('institution_code', i.code) AS record
        FROM fee_rule f JOIN institution i ON i.id=f.institution_id ORDER BY f.id""",
    "pathways": """SELECT to_jsonb(w) || jsonb_build_object('from_code', f.code, 'to_code', t.code) AS record
        FROM pathway w JOIN program f ON f.id=w.from_program_id
        JOIN program t ON t.id=w.to_program_id ORDER BY w.id""",
    "campaigns_review_only": """SELECT to_jsonb(c) || jsonb_build_object('institution_code', i.code) AS record
        FROM admission_campaign c JOIN institution i ON i.id=c.institution_id ORDER BY c.id""",
}
LOCK_SQL = "LOCK TABLE " + ", ".join(TABLES.values()) + " IN SHARE ROW EXCLUSIVE MODE"
UPDATE_SQL = """UPDATE program SET description=%s, key_modules=%s, career_outcomes=%s,
    source_url=%s, updated_at=transaction_timestamp()
    WHERE id=%s AND code=%s AND institution_id=%s AND updated_at=%s
    AND description IS NOT DISTINCT FROM %s AND key_modules IS NOT DISTINCT FROM %s
    AND career_outcomes IS NOT DISTINCT FROM %s AND source_url IS NOT DISTINCT FROM %s
    RETURNING id"""


class CatalogueError(ValueError):
    """Controlled message containing no connection credentials."""


def require(condition, message):
    if not condition:
        raise CatalogueError(message)


def exact_keys(value, keys, context):
    require(isinstance(value, dict) and set(value) == set(keys), f"Invalid keys: {context}")


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key")
        result[key] = value
    return result


def decode_json(raw):
    return json.loads(raw, object_pairs_hook=unique_pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(CatalogueError("Non-finite JSON number")))


def canonical(value):
    if isinstance(value, dict):
        return {k: canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [canonical(v) for v in value]
    if isinstance(value, datetime):
        require(value.tzinfo is not None, "Timestamp must have a timezone")
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, float):
        require(math.isfinite(value), "Non-finite number")
        return int(value) if value.is_integer() else value
    return value


def json_bytes(value):
    return json.dumps(canonical(value), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def normalized_snapshot(source):
    result = {}
    for key in TABLES:
        require(isinstance(source.get(key), list), f"Missing catalogue table: {key}")
        rows = deepcopy(source[key])
        for row in rows:
            require(isinstance(row, dict) and type(row.get("id")) is int, f"Invalid row: {key}")
            for field in ("created_at", "updated_at"):
                if row.get(field):
                    timestamp = datetime.fromisoformat(row[field])
                    require(timestamp.tzinfo is not None, "Timestamp must have a timezone")
                    row[field] = timestamp.astimezone(timezone.utc).isoformat()
        result[key] = sorted(canonical(rows), key=lambda row: row["id"])
    require(isinstance(source.get("alembic_revisions"), list), "Missing Alembic revision")
    require(all(isinstance(v, str) for v in source["alembic_revisions"]), "Invalid Alembic revision")
    result["alembic_revisions"] = sorted(source["alembic_revisions"])
    validate_relations(result)
    return result


def normalized_text(value):
    return "".join(c for c in unicodedata.normalize("NFKD", value.strip().casefold())
                   if not unicodedata.combining(c))


def validate_relations(snapshot):
    for table in TABLES:
        ids = [r["id"] for r in snapshot[table]]
        require(len(ids) == len(set(ids)), f"Duplicate row ID: {table}")
    institutions = {r["id"]: r for r in snapshot["institutions"]}
    programs = {r["id"]: r for r in snapshot["programs"]}
    requirements = {r["id"]: r for r in snapshot["admission_requirements"]}
    unique = {
        "institutions": lambda r: r["code"], "programs": lambda r: r["code"],
        "admission_requirements": lambda r: r["program_id"],
        "accepted_backgrounds": lambda r: (r["requirement_id"], r["kind"], normalized_text(r["value"])),
        "specializations": lambda r: (r["program_id"], normalized_text(r["name"])),
        "tariffs": lambda r: (r["program_id"], r["academic_year"], r["student_category"]),
        "pathways": lambda r: (r["from_program_id"], r["to_program_id"]),
        "campaigns_review_only": lambda r: (r["institution_id"], r["academic_year"]),
    }
    for table, key in unique.items():
        values = [key(r) for r in snapshot[table]]
        require(len(values) == len(set(values)), f"Duplicate natural key: {table}")
    for table in ("programs", "fee_rules", "campaigns_review_only"):
        for r in snapshot[table]:
            institution = institutions.get(r["institution_id"])
            require(institution is not None and institution["code"] == r["institution_code"],
                    f"Invalid institution relationship: {table}")
    for table in ("admission_requirements", "tariffs", "specializations"):
        for r in snapshot[table]:
            p = programs.get(r["program_id"])
            require(p is not None and ("program_code" not in r or p["code"] == r["program_code"]),
                    f"Invalid programme relationship: {table}")
    for r in snapshot["accepted_backgrounds"]:
        a = requirements.get(r["requirement_id"])
        require(a is not None and a["program_code"] == r["program_code"], "Invalid background relationship")
    for r in snapshot["pathways"]:
        require(r["from_program_id"] != r["to_program_id"], "Self-referencing pathway")
        for prefix in ("from", "to"):
            p = programs.get(r[prefix + "_program_id"])
            require(p is not None and p["code"] == r[prefix + "_code"], "Invalid pathway relationship")


def load_dataset(path=DEFAULT_DATASET):
    path = Path(path).resolve()
    raw = path.read_bytes()
    data = decode_json(raw)
    exact_keys(data, {"format_version", "sources", "baseline_source", "web_source", "caveat",
                      "changes", "review_only", "expected"}, "dataset")
    require(data["format_version"] == 1, "Unsupported dataset version")
    exact_keys(data["sources"], {"neon", "web", "fees", "passages", "discoveries"}, "sources")
    sources = {}
    for name, entry in data["sources"].items():
        exact_keys(entry, {"path", "sha256", "size_bytes"}, "source")
        require(isinstance(entry["path"], str), "Invalid source path")
        source_path = (path.parent / entry["path"]).resolve()
        require(source_path.is_relative_to(path.parent) and not Path(entry["path"]).is_absolute(),
                "Source path escapes dataset directory")
        content = source_path.read_bytes()
        require(len(content) == entry["size_bytes"] and hashlib.sha256(content).hexdigest() == entry["sha256"],
                f"Source fingerprint mismatch: {name}")
        sources[name] = ([decode_json(line) for line in content.decode("utf-8-sig").splitlines() if line.strip()]
                         if name == "passages" else decode_json(content))
    require(data["baseline_source"] == "neon" and data["web_source"] == "web", "Invalid source roles")
    baseline = normalized_snapshot(sources["neon"])
    require(isinstance(data["caveat"], str) and data["caveat"].strip(), "Missing publication caveat")
    web = {}
    for record in sources["web"]["records"]:
        code = record["existing_program_code"]
        if code:
            require(code not in web, "Ambiguous research programme code")
            web[code] = record
    passage_ids = [r["record_id"] for r in sources["passages"]]
    require(len(passage_ids) == len(set(passage_ids)), "Duplicate passage ID")
    programs = {r["code"]: r for r in baseline["programs"]}
    seen = set()
    counts = dict(programmes=len(programs), changed_programmes=0, changed_fields=0, descriptions=0,
                  module_arrays=0, outcome_arrays=0, source_urls=0,
                  held_programmes=len(data["review_only"]["held_programmes"]))
    for change in data["changes"]:
        exact_keys(change, {"program_code", "expected_id", "institution_code", "fields"}, "change")
        code = change["program_code"]
        require(code not in seen and code in programs and code in web, "Missing or ambiguous programme mapping")
        seen.add(code)
        require(code not in {"IIT-MAST", "ISB-LN-DROIT"}, "Unresolved programme cannot be enriched")
        p, research = programs[code], web[code]
        require(p["id"] == change["expected_id"] and p["institution_code"] == change["institution_code"]
                and research["institution"] == p["institution_code"], "Programme identity mismatch")
        require(research["academic_year"] is None, "Unexpected evidence academic year; review dataset")
        expected = {"description": research["description_fr"] + " " + data["caveat"]}
        for source, field in (("modules_indicatifs", "key_modules"), ("debouches_indicatifs", "career_outcomes")):
            if research[source]:
                expected[field] = research[source]
        if research["source_url"] != p["source_url"]:
            expected["source_url"] = research["source_url"]
        require(set(change["fields"]) <= FIELDS and set(change["fields"]) == set(expected), "Unapproved field set")
        for field, patch in change["fields"].items():
            exact_keys(patch, {"before", "after", "evidence"}, "field patch")
            require(patch["before"] == p[field] and patch["after"] == expected[field], "Patch differs from reviewed source")
            if field in {"key_modules", "career_outcomes"}:
                values = patch["after"]
                require(isinstance(values, list) and values and all(isinstance(v, str) and v.strip() for v in values),
                        "Invalid descriptive array")
                require(len({normalized_text(v) for v in values}) == len(values), "Duplicate descriptive array item")
            evidence = patch["evidence"]
            exact_keys(evidence, {"classification", "source", "record_code", "source_url", "passage_ids", "note"}, "evidence")
            expected_passages = [r["record_id"] for r in sources["passages"] if r.get("program_code") == code]
            require(evidence["classification"] == "official_undated" and evidence["source"] == "web"
                    and evidence["record_code"] == code and evidence["source_url"] == research["source_url"]
                    and evidence["passage_ids"] == expected_passages
                    and isinstance(evidence["note"], str) and evidence["note"].strip(), "Invalid field provenance")
            counts[{"description": "descriptions", "key_modules": "module_arrays",
                    "career_outcomes": "outcome_arrays", "source_url": "source_urls"}[field]] += 1
            counts["changed_fields"] += 1
        counts["changed_programmes"] += 1
    held = data["review_only"]["held_programmes"]
    require(len({r["program_code"] for r in held}) == len(held), "Duplicate held programme")
    require({r["program_code"] for r in held} == set(programs) - seen, "Incomplete held-programme inventory")
    require(all(r["expected_id"] == programs[r["program_code"]]["id"] and r["reason"].strip() for r in held),
            "Invalid held-programme identity or reason")
    require(counts == data["expected"], "Dataset counts differ from reviewed expectations")
    return {"data": data, "sources": sources, "baseline": baseline,
            "dataset_sha256": hashlib.sha256(raw).hexdigest(), "counts": counts}


def desired_program(baseline_row, change):
    row = deepcopy(baseline_row)
    row.update({field: patch["after"] for field, patch in change["fields"].items()})
    return row


def compare(loaded, observed):
    """Classify full rows. Partially applied rows are conflicts, never silently repaired."""
    observed = normalized_snapshot(observed)
    baseline = loaded["baseline"]
    changes = {c["expected_id"]: c for c in loaded["data"]["changes"]}
    conflicts, differences, pending, already = [], [], [], []
    if observed["alembic_revisions"] != baseline["alembic_revisions"]:
        conflicts.append({"table": "alembic_revisions", "reason": "revision_drift",
                          "before": baseline["alembic_revisions"], "observed": observed["alembic_revisions"]})
    for table in TABLES:
        before = {r["id"]: r for r in baseline[table]}
        current = {r["id"]: r for r in observed[table]}
        for row_id in sorted(set(before) | set(current)):
            old, actual = before.get(row_id), current.get(row_id)
            change = changes.get(row_id) if table == "programs" else None
            if old is None or actual is None:
                conflicts.append({"table": table, "id": row_id, "reason": "added_or_missing_record",
                                  "before": old, "observed": actual})
                continue
            wanted = desired_program(old, change) if change else old
            if actual == old:
                if change:
                    pending.append(change)
                continue
            delta = [{"field": f, "before": old.get(f), "observed": actual.get(f), "proposed": wanted.get(f)}
                     for f in sorted(set(old) | set(actual)) if f not in old or f not in actual or old[f] != actual[f]]
            differences.append({"table": table, "id": row_id, "fields": delta})
            if change and {k: v for k, v in actual.items() if k != "updated_at"} == {
                k: v for k, v in wanted.items() if k != "updated_at"
            }:
                already.append(change["program_code"])
            else:
                conflicts.append({"table": table, "id": row_id, "reason": "record_drift", "fields": delta})
    return {"conflicts": conflicts, "observed_differences": differences,
            "pending": sorted(pending, key=lambda c: c["expected_id"]), "already_desired": sorted(already),
            "observed_snapshot_sha256": digest(observed), "observed_revision": observed["alembic_revisions"]}


def build_report(loaded, observed, mode, target_sha256=None):
    result = compare(loaded, observed)
    report = {"run_id": str(uuid4()), "started_at": datetime.now(timezone.utc).isoformat(),
              "mode": mode, "outcome": "blocked" if result["conflicts"] else "review_ready",
              "dataset_sha256": loaded["dataset_sha256"], "source_fingerprints": loaded["data"]["sources"],
              "baseline_snapshot_sha256": digest(loaded["baseline"]), "target_sha256": target_sha256,
              "counts": loaded["counts"], **result}
    report["plan_sha256"] = digest({k: report[k] for k in (
        "dataset_sha256", "target_sha256", "observed_snapshot_sha256", "pending", "already_desired", "observed_revision"
    )})
    return report


def read_snapshot(conn):
    snapshot = {key: [r["record"] for r in conn.execute(query).fetchall()] for key, query in SNAPSHOT_SQL.items()}
    snapshot["alembic_revisions"] = [r["version_num"] for r in conn.execute(
        "SELECT version_num FROM alembic_version ORDER BY version_num").fetchall()]
    return normalized_snapshot(snapshot)


def update_parameters(row, change):
    wanted = desired_program(row, change)
    return (wanted["description"], wanted["key_modules"], wanted["career_outcomes"], wanted["source_url"],
            row["id"], row["code"], row["institution_id"], row["updated_at"], row["description"],
            row["key_modules"], row["career_outcomes"], row["source_url"])


APPROVAL_KEYS = {"plan_sha256", "dataset_sha256", "observed_snapshot_sha256", "target_sha256",
                 "approved_by", "approval_reference", "approved_at", "expires_at", "authorize_reads", "authorize_writes"}


def validate_approval(approval, loaded, report=None):
    exact_keys(approval, APPROVAL_KEYS, "approval")
    require(approval["authorize_reads"] is True and approval["authorize_writes"] is True, "Explicit read/write authorization required")
    for key in ("plan_sha256", "dataset_sha256", "observed_snapshot_sha256", "target_sha256"):
        require(isinstance(approval[key], str) and re.fullmatch(r"[0-9a-f]{64}", approval[key]), "Invalid approval digest")
    for key in ("approved_by", "approval_reference"):
        require(isinstance(approval[key], str) and approval[key].strip(), "Missing approval attribution")
    start, end = (datetime.fromisoformat(approval[k]) for k in ("approved_at", "expires_at"))
    require(start.tzinfo is not None and end.tzinfo is not None and start <= datetime.now(timezone.utc) < end,
            "Approval is not currently valid")
    require(approval["dataset_sha256"] == loaded["dataset_sha256"], "Approval dataset mismatch")
    if report:
        for key in ("plan_sha256", "dataset_sha256", "observed_snapshot_sha256", "target_sha256"):
            require(approval[key] == report[key], "Approval does not match the current dry-run plan")


def run_database(conn, loaded, *, dry_run, target_sha256, approval=None, emit=lambda report: None):
    """Connection must be idle/autocommit, with dict rows and an approved search path."""
    report = {"run_id": str(uuid4()), "mode": "dry_run" if dry_run else "apply", "outcome": "prepared",
              "dataset_sha256": loaded["dataset_sha256"], "target_sha256": target_sha256}
    commit_started = False
    try:
        if not dry_run:
            validate_approval(approval, loaded)
        emit(report)
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY" if dry_run
                         else "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE, READ WRITE")
            # Neon pooled endpoints reject search_path in startup options. Pin it
            # transaction-locally instead; values never become SQL identifiers.
            conn.execute("SELECT set_config('search_path', %s, true)", (CATALOGUE_SCHEMA,))
            conn.execute("SET LOCAL lock_timeout = '5s'")
            conn.execute("SET LOCAL statement_timeout = '30s'")
            if not dry_run:
                # Keep all nine catalogue tables stable until postconditions and commit.
                # This prevents concurrent phantom inserts and unversioned child-row changes.
                conn.execute(LOCK_SQL)
                conn.execute("SELECT id FROM program WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                             ([c["expected_id"] for c in loaded["data"]["changes"]],)).fetchall()
            observed = read_snapshot(conn)
            report = build_report(loaded, observed, "dry_run" if dry_run else "apply", target_sha256)
            emit(report)
            require(not report["conflicts"], "Unreviewed catalogue drift; no changes applied")
            if not dry_run:
                validate_approval(approval, loaded, report)
                report["approval"] = deepcopy(approval)
                report["outcome"] = "prepared"
                emit(report)  # Must be durable before the first UPDATE.
                programs = {r["id"]: r for r in observed["programs"]}
                for change in report["pending"]:
                    result = conn.execute(UPDATE_SQL, update_parameters(programs[change["expected_id"]], change)).fetchall()
                    require(result == [{"id": change["expected_id"]}], "Programme update precondition failed")
                post = read_snapshot(conn)
                check = compare(loaded, post)
                require(not check["conflicts"] and not check["pending"], "Post-import verification failed")
                report["post_snapshot_sha256"] = digest(post)
                report["post_programmes"] = [r for r in post["programs"] if r["code"] in check["already_desired"]]
                report["updated_programmes"] = len(report["pending"])
                report["outcome"] = "commit_pending"
                emit(report)
                commit_started = True
        report["outcome"] = "dry_run" if dry_run else "committed"
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        try:
            emit(report)
        except Exception:
            # Keep the last durable commit_pending record for read-only reconciliation.
            report["audit_publication_failed"] = True
            report["outcome"] = "committed_audit_failed" if not dry_run else "dry_run_audit_failed"
    except Exception as exc:
        # An exception during COMMIT or final audit publication is not proof of rollback.
        report["outcome"] = ("unknown_commit_outcome" if commit_started else
                             "blocked" if isinstance(exc, CatalogueError) else "rolled_back")
        report["error"] = str(exc) if isinstance(exc, CatalogueError) else "Database or audit operation failed"
        report["error_type"] = type(exc).__name__
        report["sqlstate"] = getattr(exc, "sqlstate", None)
        try:
            emit(report)
        except Exception:
            report["audit_publication_failed"] = True
    return report


def readable_report(report):
    lines = ["# Catalogue enrichment audit", "", f"Outcome: {report['outcome']}",
             f"Mode: {report['mode']}", f"Run: {report['run_id']}", ""]
    for key in ("dataset_sha256", "target_sha256", "plan_sha256", "observed_snapshot_sha256", "post_snapshot_sha256"):
        if key in report:
            lines.append(f"{key}: {report[key]}")
    lines += ["", "## Proposed field changes", ""]
    for change in report.get("pending", []):
        lines += [f"### {change['program_code']} (ID {change['expected_id']})", ""]
        for field, patch in change["fields"].items():
            lines += [f"- {field}: {json.dumps(patch['before'], ensure_ascii=False)} → "
                      f"{json.dumps(patch['after'], ensure_ascii=False)}",
                      f"  Source: {patch['evidence']['source_url']}"]
    lines += ["", "## Already desired", "", ", ".join(report.get("already_desired", [])) or "None",
              "", "## Conflicts", "", json.dumps(report.get("conflicts", []), ensure_ascii=False, indent=2)]
    if report.get("error"):
        lines += ["", "Error: " + report["error"]]
    return "\n".join(lines) + "\n"


class AuditFiles:
    """Own two new files; atomically replace and fsync each version, never an existing report."""
    def __init__(self, stem):
        self.paths = [Path(str(stem) + suffix).resolve() for suffix in (".json", ".md")]
        require(all(not p.exists() for p in self.paths), "Audit report already exists; choose a new report stem")
        for path in self.paths:
            with path.open("x", encoding="utf-8") as handle:
                handle.write("Prepared; no database operation started.\n")
                handle.flush()
                os.fsync(handle.fileno())

    def write(self, report):
        contents = [json.dumps(canonical(report), ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    readable_report(report)]
        for path, content in zip(self.paths, contents):
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                                 dir=path.parent, delete=False) as handle:
                    temporary = Path(handle.name)
                    handle.write(content)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, path)
            finally:
                if temporary and temporary.exists():
                    temporary.unlink()


def connection_parameters(url):
    # Imported only after an explicit DB mode and authorization; offline needs stdlib only.
    from psycopg.conninfo import conninfo_to_dict
    require(bool(url), "DATABASE_URL is required; dotenv is intentionally not loaded")
    params = conninfo_to_dict(url)
    require(not any(k.startswith("PG") for k in os.environ), "Remove inherited PG* overrides before database access")
    require(not {"service", "servicefile", "hostaddr", "options", "passfile"} & params.keys(), "Indirect database target is forbidden")
    require(all(params.get(k) for k in ("host", "dbname", "user")), "DATABASE_URL must identify host, database and user explicitly")
    require("," not in params["host"] and "/" not in params["host"], "Use one explicit database host")
    require(params["dbname"] == "neondb" and params["host"].endswith(".neon.tech"),
            "CLI supports only the approved default Neon database; local tests use an isolated connection fixture")
    target = digest({k: params.get(k, "5432" if k == "port" else "") for k in ("host", "port", "dbname", "user")})
    params.update(autocommit=True, connect_timeout=10)
    return params, target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--offline-check", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--apply", action="store_true")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--report", type=Path, help="New report stem; writes .json and .md; required for DB modes")
    parser.add_argument("--authorize-database-read", action="store_true", help="Operator confirms separate authorization for the read-only connection")
    parser.add_argument("--approval-file", type=Path, help="Operator-recorded write authorization bound to a reviewed dry run")
    args = parser.parse_args(argv)
    audit = None
    try:
        loaded = load_dataset(args.dataset)
        require(not args.approval_file or args.apply, "Approval files are only accepted with --apply")
        if not (args.dry_run or args.apply):
            report = build_report(loaded, loaded["baseline"], "offline")
            report["outcome"] = "offline_validated"
            if args.report:
                AuditFiles(args.report).write(report)
        else:
            require(args.report is not None, "Database modes require --report")
            require(not args.dry_run or args.authorize_database_read, "Dry run requires explicit read authorization")
            approval = decode_json(args.approval_file.read_bytes()) if args.apply and args.approval_file else None
            if args.apply:
                validate_approval(approval, loaded)
            params, target = connection_parameters(os.environ.get("DATABASE_URL", ""))
            if args.apply:
                require(approval["target_sha256"] == target, "Approval database target mismatch")
            audit = AuditFiles(args.report)
            report = {"run_id": str(uuid4()), "mode": "dry_run" if args.dry_run else "apply",
                      "outcome": "prepared", "dataset_sha256": loaded["dataset_sha256"], "target_sha256": target}
            audit.write(report)
            import psycopg
            from psycopg.rows import dict_row
            with psycopg.connect(**params, row_factory=dict_row) as conn:
                report = run_database(conn, loaded, dry_run=args.dry_run, target_sha256=target,
                                      approval=approval, emit=audit.write)
        print(json.dumps({k: report.get(k) for k in ("outcome", "mode", "counts", "plan_sha256", "error")}, ensure_ascii=True))
        return 0 if report["outcome"] in {"offline_validated", "dry_run", "committed"} else 2
    except Exception as exc:
        # Never print driver messages or tracebacks: either can contain DSNs/parameters.
        error = str(exc) if isinstance(exc, CatalogueError) else "Validation, connection or audit operation failed"
        if audit:
            report.update(outcome="blocked", error=error, error_type=type(exc).__name__)
            try:
                audit.write(report)
            except Exception:
                pass  # Preserve the last durable report; do not expose driver errors.
        print(json.dumps({"outcome": "blocked", "error": error}, ensure_ascii=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
