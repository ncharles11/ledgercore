from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from ledgercore.config import get_settings

_settings = get_settings()

celery_app = Celery(
    "ledgercore",
    broker=_settings.redis_url,
    backend=_settings.redis_url,
    include=["ledgercore.infrastructure.tasks.jobs"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # Acknowledge only after the task finishes so a crashed worker re-queues it.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    beat_schedule={
        "mark-overdue-invoices": {
            "task": "ledgercore.infrastructure.tasks.jobs.run_overdue_check",
            "schedule": crontab(hour=7, minute=0),  # 07:00 UTC daily
        },
    },
)
