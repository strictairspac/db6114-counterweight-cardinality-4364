import os

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
JWT_SECRET = os.environ["JWT_SECRET"]
DEMO_PASSWORD = os.environ["DEMO_PASSWORD"]
SEED_DEMO = os.environ.get("SEED_DEMO", "true").lower() == "true"
# Source volumes expire after this many seconds and become eligible for purge.
RETENTION_SECONDS = int(os.environ.get("RETENTION_SECONDS", 30 * 24 * 60 * 60))
# How often the background sweeper looks for expired volumes.
SWEEP_SECONDS = int(os.environ.get("SWEEP_SECONDS", 30))
