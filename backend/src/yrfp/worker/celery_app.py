"""Celery application. Start a worker with ``celery -A yrfp.worker.celery_app worker -l info``."""

from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from yrfp.core.config import get_settings

_settings = get_settings()

INTERACTIVE_TASKS = (
    "yrfp.worker.tasks.summarize_rfp",
    "yrfp.worker.tasks.draft_section",
    "yrfp.worker.tasks.bulk_draft",
    "yrfp.worker.tasks.render_export",
    "yrfp.worker.tasks.template_guidance",
)

celery_app = Celery("yrfp", broker=_settings.redis_url, backend=None, include=["yrfp.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="default",
    # Library indexing (bulk loads can run for hours on CPU embeddings) has its own queue and worker, so RFP work
    # (ingestion, extraction, drafting) is never stuck behind it. Order matters: the first matching route wins.
    # Short jobs a person is waiting for (summary, drafts, exports) go to "interactive": the "worker-fast" service
    # serves only that queue, so they never wait behind a long extraction or compliance run. The main "worker" also
    # serves it, so nothing is stuck if worker-fast is not running.
    task_routes=[
        {"yrfp.worker.tasks.index_library_item": {"queue": "library"}},
        {name: {"queue": "interactive"} for name in INTERACTIVE_TASKS},
        {"yrfp.worker.tasks.*": {"queue": "default"}},
    ],
    task_always_eager=_settings.celery_task_always_eager,
    task_eager_propagates=True,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    # Run by the "scheduler" service (celery beat, exactly one instance). D-072.
    beat_schedule={
        "due-reminders-daily": {
            "task": "yrfp.worker.tasks.send_due_reminders",
            "schedule": crontab(hour=_settings.due_reminder_hour_utc, minute=0),
        },
        "notification-emails-sweep": {
            # Picks up e-mails left "pending" when the broker was down at commit time.
            "task": "yrfp.worker.tasks.send_notification_emails",
            "schedule": crontab(minute="*/10"),
        },
    },
)
