import uvicorn

from worker.config import settings
from worker.config.logger import logging_config


def main() -> None:
    """Запускает воркер под uvicorn с общим форматом логов"""
    uvicorn.run(
        'worker.main:app',
        host=settings.uvicorn_host,
        port=settings.uvicorn_port,
        log_level=settings.log_level,
        log_config=logging_config,
    )


if __name__ == '__main__':
    main()
