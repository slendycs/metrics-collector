import os

# Stats settings are read at import time, so defaults are provided before any
# `stats` module is imported by the tests. Real `.env` values are overridden by
# these environment variables, which keeps the test run deterministic.
os.environ.setdefault("STATS_PORT", "7000")
os.environ.setdefault("PRECISION_CONFIDENCE", "1.643")
os.environ.setdefault("PRECISION_DELTA", "0.1")
os.environ.setdefault("DEFAULT_BUFFER_CAPACITY", "15")
os.environ.setdefault("LOG_LEVEL", "INFO")

# Fixtures are imported directly instead of via `pytest_plugins`: defining
# `pytest_plugins` in a non-top-level conftest is no longer supported by pytest.
from fixtures_stats.stats import (  # noqa: E402,F401
    app,
    client,
    collector,
    intake_payload,
    metrics_payload,
    simulation,
    simulation_config,
    task_status_payload_factory,
    worker_bid_payload,
)
