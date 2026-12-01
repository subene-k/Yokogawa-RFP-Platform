"""Celery application. Start a worker with ``celery -A yrfp.worker.celery_app worker -l info``."""

from __future__ import annotations

from celery import Celery

from yrfp.core.config import get_settings

_settings = get_settings()

celery_app = Celery("yrfp", broker=_settings.redis_url, backend=None, include=["yrfp.worker.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="default",
    task_routes={"yrfp.worker.tasks.*": {"queue": "default"}},
    task_always_eager=_settings.celery_task_always_eager,
    task_eager_propagates=True,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
)
