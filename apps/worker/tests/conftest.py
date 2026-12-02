import os

# Worker settings are read at import time, so defaults are provided before any
# `worker` module is imported by the tests.
os.environ.setdefault("WORKER_ID", "1")
os.environ.setdefault("PRIORITY", "1")
os.environ.setdefault("MEAN_SERVICE_TIME", "1.0")
os.environ.setdefault("SERVICE_MODE", "emulated")
os.environ.setdefault("ANOMALY_MODE", "probabilistic")
os.environ.setdefault("ANOMALY_PROB", "0.05")
os.environ.setdefault("DISPATCHER_URL", "http://dispatcher.test")
os.environ.setdefault("WORKER_URL", "http://worker.test")
os.environ.setdefault("DB_URL", "")
os.environ.setdefault("PAGERDUTY_URL", "")
os.environ.setdefault("LOG_LEVEL", "INFO")

# Fixtures are imported directly instead of via `pytest_plugins`: defining
# `pytest_plugins` in a non-top-level conftest is no longer supported by pytest.
from fixtures_worker.worker import (  # noqa: E402,F401
    bid_factory,
    detector_factory,
    fake_alert_client,
    fake_db_client,
    fake_detector,
    http_server,
    metrics_factory,
    worker_factory,
)
