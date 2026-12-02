import os

# Dispatcher settings are read at import time, so defaults are provided before
# any `dispatcher` module is imported by the tests.
os.environ.setdefault("BUFFER_TYPE", "REDIS")
os.environ.setdefault("BUFFER_CAPACITY", "3")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6389/15")
os.environ.setdefault("STATS_SERVER_URL", "http://stats.test")
os.environ.setdefault("WATCHDOG_INTERVAL", "5")
os.environ.setdefault("TASK_TIMEOUT", "60")
os.environ.setdefault("LOG_LEVEL", "INFO")

# Fixtures are imported directly instead of via `pytest_plugins`: defining
# `pytest_plugins` in a non-top-level conftest is no longer supported by pytest.
from fixtures_dispatcher.dispatcher import (  # noqa: E402,F401
    bid_factory,
    fake_buffer,
    fake_stats_client,
    manager_factory,
    metrics_factory,
    take_result_factory,
    worker_factory,
)
