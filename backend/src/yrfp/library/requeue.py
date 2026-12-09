"""Move every queued library indexing job to the bulk queue: ``python -m yrfp.library.requeue [--purge]``.

``--purge`` first empties the interactive ``library`` queue (its messages are re-sent here, so nothing is lost; a
job that already ran is skipped by the task because only jobs in status ``queued`` are processed).

``--reset-running MINUTES`` puts jobs back to ``queued`` that have been "running" for longer than MINUTES - after a
worker was stopped or restarted mid-task. Use it only while no worker is processing those jobs.

``--retry-failed`` re-indexes (on the bulk queue) items that failed because the embedder was unavailable or on an
internal error. The bulk queue is always rebuilt with approved items first.
"""

from __future__ import annotations

import argparse
import uuid
from datetime import timedelta

from sqlalchemy import select

from yrfp.core.db import session_factory, utcnow
from yrfp.models import Job, LibraryItem
from yrfp.summary.processing import LIBRARY_BULK_QUEUE, LIBRARY_INDEX, schedule_library_index

# index_error texts written when the embedder could not be used (see ai.client / gateway embeddings).
TRANSIENT_ERRORS = (
    "The embedding service could not be reached.",
    "The embedding model is still loading. Try again shortly.",
    "The AI gateway could not be reached.",
    # A configuration state, not a property of the file: items indexed while YRFP_AI_ENABLED was false (e.g. a
    # restored backup on a new server) must be retried once AI is switched on.
    "AI features are switched off for this deployment.",
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--purge", action="store_true", help="empty the interactive library queue first")
    ap.add_argument("--reset-running", type=int, metavar="MINUTES", help="re-queue jobs running longer than this")
    ap.add_argument("--retry-failed", action="store_true", help="re-index items that failed on embedder outages")
    args = ap.parse_args()
    from yrfp.worker import tasks
    from yrfp.worker.celery_app import celery_app

    if args.purge:
        with celery_app.connection_for_write() as conn:
            purged = conn.default_channel.queue_purge("library")
        print(f"purged {purged or 0} message(s) from the library queue")
    db = session_factory()()
    try:
        if args.reset_running is not None:
            cutoff = utcnow() - timedelta(minutes=args.reset_running)
            stale = list(
                db.execute(
                    select(Job).where(Job.type == LIBRARY_INDEX, Job.status == "running", Job.started_at < cutoff)
                ).scalars()
            )
            for job in stale:
                job.status, job.started_at = "queued", None
                item = db.get(LibraryItem, uuid.UUID(str(job.payload.get("item_id"))))
                if item is not None and item.index_status == "processing":
                    item.index_status = "pending"
            db.commit()
            print(f"reset {len(stale)} stale running job(s)")
        if args.retry_failed:
            failed = list(
                db.execute(
                    select(LibraryItem).where(
                        LibraryItem.index_status == "failed",
                        LibraryItem.archived_at.is_(None),
                        LibraryItem.index_error.in_(TRANSIENT_ERRORS)
                        | LibraryItem.index_error.like("Indexing failed%"),
                    )
                ).scalars()
            )
            for item in failed:
                item.index_status, item.index_error = "pending", None
                db.commit()
                schedule_library_index(
                    db, tenant_id=item.tenant_id, item_id=item.id, user_id=item.created_by, retag=True, bulk=True
                )
            print(f"re-indexing {len(failed)} failed item(s)")
        queued = list(db.execute(select(Job).where(Job.type == LIBRARY_INDEX, Job.status == "queued")).scalars())
        approved = set(
            db.execute(
                select(LibraryItem.id).where(
                    LibraryItem.id.in_([uuid.UUID(str(j.payload.get("item_id"))) for j in queued]),
                    LibraryItem.approval == "approved",
                )
            ).scalars()
        )
        # Approved content first (the only content drafting uses), then the rest in upload order.
        queued.sort(key=lambda j: (uuid.UUID(str(j.payload.get("item_id"))) not in approved, j.created_at))
        ids = [j.id for j in queued]
    finally:
        db.close()
    # Re-sending replaces the bulk queue's messages, so they never pile up (a job that already ran is skipped).
    with celery_app.connection_for_write() as conn:
        conn.default_channel.queue_purge(LIBRARY_BULK_QUEUE)
    for job_id in ids:
        tasks.index_library_item.apply_async(args=[str(job_id)], queue=LIBRARY_BULK_QUEUE)
    print(f"re-queued {len(ids)} library job(s) on {LIBRARY_BULK_QUEUE}")


if __name__ == "__main__":
    main()
