from celery import Celery

from app.config import settings

celery = Celery("docintel", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    task_time_limit=60 * 60,
    task_soft_time_limit=55 * 60,
    task_routes={
        "app.workers.tasks.process_document": {"queue": "documents"},
        "app.workers.tasks.analyze_document": {"queue": "analysis"},
        "app.workers.tasks.run_document_workflows": {"queue": "workflows"},
        "app.workers.tasks.run_evaluation": {"queue": "evaluation"},
        "app.workers.tasks.requeue_stuck_documents": {"queue": "documents"},
        "app.workers.tasks.run_connector": {"queue": "documents"},
        "app.workers.tasks.poll_connectors": {"queue": "documents"},
        "app.workers.tasks.slack_answer": {"queue": "workflows"},
        "app.workers.tasks.remind_overdue_approvals": {"queue": "workflows"},
    },
    beat_schedule={
        "requeue-stuck-documents": {"task": "app.workers.tasks.requeue_stuck_documents", "schedule": 600.0},
        "poll-connectors": {"task": "app.workers.tasks.poll_connectors", "schedule": float(settings.connector_poll_seconds)},
        "remind-overdue-approvals": {"task": "app.workers.tasks.remind_overdue_approvals", "schedule": 1800.0},
    },
)

app = celery  # `celery -A app.workers.celery_app` discovers `app`
