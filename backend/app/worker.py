import json
import logging
import time

import redis

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Inspection
from app.services.pipeline_orchestrator import run_evaluation_pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [WORKER] %(levelname)s %(message)s")
logger = logging.getLogger("iris.worker")

QUEUE_KEY = "iris:inspection_queue"
DLQ_KEY = "iris:inspection_dlq"
MAX_RETRIES = 3


def enqueue_inspection(inspection_id: str, actor_id: str | None = None) -> None:
    client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    payload = json.dumps({"inspection_id": inspection_id, "actor_id": actor_id})
    client.rpush(QUEUE_KEY, payload)


def process_one_job(raw_payload: str) -> None:
    data = json.loads(raw_payload)
    inspection_id = data["inspection_id"]
    actor_id = data.get("actor_id")

    with SessionLocal() as db:
        insp = run_evaluation_pipeline(db, inspection_id, actor_id=actor_id)
        if insp.status == "PROCESSING_FAILED":
            insp.retry_count += 1
            db.commit()
            client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
            if insp.retry_count < MAX_RETRIES:
                logger.warning("Re-queueing failed inspection %s (attempt %d)", inspection_id, insp.retry_count)
                client.rpush(QUEUE_KEY, raw_payload)
            else:
                logger.error("Moving inspection %s to dead-letter queue", inspection_id)
                client.rpush(DLQ_KEY, raw_payload)


def main() -> None:
    logger.info("IRIS Redis worker started on %s", settings.REDIS_URL)
    client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    while True:
        try:
            item = client.blpop(QUEUE_KEY, timeout=5)
            if item is None:
                continue
            _, raw_payload = item
            logger.info("Processing job: %s", raw_payload)
            process_one_job(raw_payload)
        except Exception as exc:
            logger.exception("Worker loop error: %s", exc)
            time.sleep(2)


if __name__ == "__main__":
    main()
