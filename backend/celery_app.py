import os
# pyrefly: ignore [missing-import]
from celery import Celery

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

celery_app = Celery(
    "interview_worker",
    broker=REDIS_URL,
    backend=REDIS_URL,
)

# Auto-discover tasks from tasks.py
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)
