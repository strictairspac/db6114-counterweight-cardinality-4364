import logging
import threading
import time

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.config.resources import cache, engine
from src.config.settings import SWEEP_SECONDS
from src.services.cases import purge_due
from src.services.execution import JobFailure, fail, service_one

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("worker")


def check():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    heartbeat = cache.get("workbench:heartbeat")
    return heartbeat is not None and time.time() - float(heartbeat) < 90


def sweep():
    """Erase expired source volumes on their own schedule.

    This runs on a separate thread from the execution loop and never waits on
    the queue, so cleanup proceeds even while long batches are still running.
    """
    while True:
        try:
            result = purge_due("librarian")
            if result["purged"]:
                logger.info("Purged expired volumes %s", result["purged"])
        except Exception:
            # A transient failure must not stop future sweeps; the next tick
            # retries the remaining expired volumes.
            logger.exception("Retention sweep unavailable")
        time.sleep(SWEEP_SECONDS)


def work():
    threading.Thread(target=sweep, name="retention-sweeper", daemon=True).start()
    while True:
        try:
            cache.set("workbench:heartbeat", time.time(), ex=90)
            try:
                if service_one():
                    continue
            except JobFailure as exc:
                logger.exception("Execution %s failed", exc.run_id)
                fail(exc)
                continue
            cache.blpop("workbench:wake", timeout=1)
        except (RedisError, SQLAlchemyError):
            logger.exception("Worker connection unavailable")
            time.sleep(2)


if __name__ == "__main__":
    work()
