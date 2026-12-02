import uvicorn

from dispatcher.config import settings
from dispatcher.config.logger import logging_config


def main() -> None:
    """Запускает диспетчер под uvicorn с общим форматом логов"""
    uvicorn.run(
        'dispatcher.main:app',
        host=settings.uvicorn_host,
        port=settings.uvicorn_port,
        log_level=settings.log_level,
        log_config=logging_config,
    )


if __name__ == '__main__':
    main()
