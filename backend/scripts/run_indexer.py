"""SA-49 background indexer: processes the document indexing queue.

From backend/:
    uv run python -m scripts.run_indexer --once      # empty the queue, then stop
    uv run python -m scripts.run_indexer             # keep running, check every 10 s

SA-50: each round first puts back jobs stuck in 'running' (worker stopped) and, unless
--no-retry, failed jobs with a temporary error (Ollama unavailable...) that have been
tried fewer than --max-attempts times. Unreadable files are only retried by an admin.

Uses DATABASE_URL, DOCUMENT_STORAGE_DIR and the SA-45 Ollama settings from backend/.env.
It writes to the database (document_chunk, document_index_job): run it against Neon only
with the team's approval. It never prints the connection string.
"""
import argparse
import logging
import time

import psycopg
from psycopg.rows import dict_row

from app.core.config import get_settings
from app.services.document_indexing import Pipeline, requeue_stale, retry_failed, run_pending

log = logging.getLogger("indexer")


def main() -> None:
    parser = argparse.ArgumentParser(description="Index official documents into the vector store.")
    parser.add_argument("--once", action="store_true", help="process the pending jobs, then stop")
    parser.add_argument("--interval", type=float, default=10, help="seconds between checks (default 10)")
    parser.add_argument("--max-documents", type=int, default=100, help="documents per round (default 100)")
    parser.add_argument("--no-retry", action="store_true", help="do not retry temporary failures")
    parser.add_argument("--max-attempts", type=int, default=3, help="automatic tries per job (default 3)")
    parser.add_argument("--stale-minutes", type=float, default=30,
                        help="requeue jobs running longer than this (default 30)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = get_settings()
    if not settings.database_url:
        parser.error("DATABASE_URL is required")
    pipeline = Pipeline(settings=settings)
    with psycopg.connect(settings.database_url, row_factory=dict_row, autocommit=True) as conn:
        while True:
            stuck = requeue_stale(conn, older_than_minutes=args.stale_minutes)
            retried = [] if args.no_retry else retry_failed(conn, transient_only=True,
                                                             max_attempts=args.max_attempts)
            if stuck or retried:
                log.info("requeued %d stuck and %d failed job(s)", len(stuck), len(retried))
            for summary in run_pending(conn, pipeline, max_documents=args.max_documents):
                log.info("document %(document_id)s: %(status)s %(details)s",
                         {**summary, "details": summary.get("result") or summary.get("error_code")})
            if args.once:
                break
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
