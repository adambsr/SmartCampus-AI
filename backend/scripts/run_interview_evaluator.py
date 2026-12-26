"""SA-80 worker for durable interview evaluation requests.

From backend/:
    uv run python -m scripts.run_interview_evaluator --once
    uv run python -m scripts.run_interview_evaluator

Uses DATABASE_URL and the separately configured local INTERVIEW_EVALUATION_OLLAMA_URL.
It never prints either connection endpoint or candidate content.
"""

import argparse
import logging
import time

import psycopg
from psycopg.rows import dict_row

from app.core.config import get_settings
from app.services.interview_evaluations import requeue_stale, run_pending

log = logging.getLogger("interview_evaluator")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate completed candidate interviews.")
    parser.add_argument("--once", action="store_true", help="process pending evaluations, then stop")
    parser.add_argument("--interval", type=float, default=10, help="seconds between checks")
    parser.add_argument("--max-evaluations", type=int, default=20, help="evaluations per round")
    parser.add_argument("--stale-minutes", type=float, default=30, help="requeue running evaluations older than this")
    args = parser.parse_args()
    if args.interval <= 0 or args.max_evaluations < 1 or args.stale_minutes <= 0:
        parser.error("interval, max-evaluations, and stale-minutes must be positive")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if not settings.database_url:
        parser.error("DATABASE_URL is required")
    if settings.interview_evaluation_ollama_url is None:
        parser.error("INTERVIEW_EVALUATION_OLLAMA_URL is required")
    with psycopg.connect(settings.database_url, row_factory=dict_row, autocommit=True) as conn:
        while True:
            stale = requeue_stale(conn, older_than_minutes=args.stale_minutes)
            if stale:
                log.warning("requeued %d stale interview evaluation(s)", len(stale))
            processed = run_pending(conn, settings, max_evaluations=args.max_evaluations)
            if processed:
                log.info("processed %d interview evaluation(s)", len(processed))
            if args.once:
                break
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
