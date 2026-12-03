import uvicorn

from stats.config import settings
from stats.config.logger import logging_config


def main() -> None:
    """Запускает сервис статистики под uvicorn с общим форматом логов"""
    uvicorn.run(
        'stats.main:app',
        host=settings.uvicorn_host,
        port=settings.uvicorn_port,
        log_level=settings.log_level,
        log_config=logging_config,
    )


if __name__ == '__main__':
    main()
