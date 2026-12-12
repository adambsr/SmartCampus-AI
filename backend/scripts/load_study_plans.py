"""SA-71: load the official study plans of database/curricula/ into program_study_plan.

From backend/:
    uv run python -m scripts.load_study_plans            # check the files only, no database
    uv run python -m scripts.load_study_plans --write    # load them into DATABASE_URL

Without --write nothing touches the database. With --write it uses DATABASE_URL from
backend/.env: run it on the shared Neon database only with the team's approval (and after
migration 0017 is deployed there). Loading the same file again refreshes it (idempotent).
It never prints the connection string.
"""
import argparse
from collections import Counter
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.core.config import get_settings
from app.services.study_plans import CURRICULA_DIR, load_study_plan, plan_files, read_plan_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Load official study plans (SA-71).")
    parser.add_argument("files", nargs="*", type=Path, help=f"plan files (default: all of {CURRICULA_DIR})")
    parser.add_argument("--write", action="store_true", help="write to DATABASE_URL (default: check only)")
    args = parser.parse_args()

    plans = [read_plan_file(path) for path in (args.files or plan_files())]
    if not plans:
        parser.error("no study plan file found")
    for plan in plans:
        semesters = Counter(s.semester for s in plan.subjects)
        print(f"{plan.program_code}: {len(plan.subjects)} matières, statut {plan.status}, "
              f"année {plan.academic_year or 'non indiquée'}, crédits {plan.credit_system or 'non précisés'}, "
              f"semestres {dict(sorted(semesters.items()))}")
    if not args.write:
        print("Fichiers valides. Rien n'a été écrit (ajoute --write pour charger).")
        return

    settings = get_settings()
    if not settings.database_url:
        parser.error("DATABASE_URL is required")
    with psycopg.connect(settings.database_url, row_factory=dict_row, autocommit=True) as conn:
        for plan in plans:
            result = load_study_plan(conn, plan)
            print(f"Chargé : {result['program_code']} (plan {result['study_plan_id']}, "
                  f"{result['subjects']} matières, {result['status']})")


if __name__ == "__main__":
    main()
