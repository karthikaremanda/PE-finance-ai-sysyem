import json
import os
import urllib.error
import urllib.request
from typing import Any

from celery import Celery
from celery.schedules import crontab

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
API_URL = os.getenv("APEX_API_URL", "http://api:8000").rstrip("/")

celery_app = Celery("apex_close", broker=REDIS_URL, backend=REDIS_URL)
celery_app.conf.beat_schedule = {
    "refresh-dataset-every-five-minutes": {
        "task": "celery_app.refresh_dataset",
        "schedule": crontab(minute="*/5"),
    },
    "hourly-close-during-first-week": {
        "task": "celery_app.run_close_cycle",
        "schedule": crontab(minute=0, hour="*", day_of_month="1-7"),
    },
    "daily-close-summary-at-9": {
        "task": "celery_app.daily_close_summary",
        "schedule": crontab(hour=9, minute=0),
    },
}
celery_app.conf.timezone = "UTC"


def post_api(self: Any, path: str) -> dict[str, Any]:
    request = urllib.request.Request(
        API_URL + path,
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8")
            return {
                "status": response.status,
                "body": json.loads(body) if body else {},
            }
    except urllib.error.HTTPError as exc:
        if exc.code >= 500:
            raise self.retry(exc=exc, countdown=min(5 * (2 ** self.request.retries), 300))
        return {"status": exc.code, "error": exc.read().decode("utf-8", errors="replace")}
    except (urllib.error.URLError, TimeoutError) as exc:
        raise self.retry(exc=exc, countdown=min(5 * (2 ** self.request.retries), 300))


@celery_app.task(bind=True, name="celery_app.refresh_dataset", max_retries=5)
def refresh_dataset(self: Any) -> dict[str, Any]:
    return post_api(self, "/api/ingestion/refresh")


@celery_app.task(bind=True, name="celery_app.daily_close_summary", max_retries=5)
def daily_close_summary(self: Any) -> dict[str, Any]:
    return post_api(self, "/api/emails/send")


@celery_app.task(bind=True, name="celery_app.run_close_cycle", max_retries=5)
def run_close_cycle(self: Any) -> dict[str, Any]:
    return post_api(self, "/api/close-cycle")
