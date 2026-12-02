from httpx import AsyncClient

from models import Bid, WorkerBidDTO

from worker.config.logger import logger


class TimeSeriesDbClient:
    """Клиент записи метрик во внешнюю БД временных рядов"""

    _WRITE_ENDPOINT: str = '/write'
    _REQUEST_TIMEOUT: float = 5.0

    def __init__(self, db_url: str) -> None:
        self._db_url = db_url.rstrip('/')

    async def write(self, bid: Bid) -> None:
        """
        Записывает пакет метрик в БД временных рядов

        Если `DB_URL` не задан, запись эмулируется и не выполняется по сети.

        Args:
            bid (Bid): Обработанная заявка

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе БД
        """
        if not self._db_url:
            logger.debug(f'DB_URL is empty, skipping write for bid {bid.id}')
            return

        payload = WorkerBidDTO.model_validate(bid).model_dump(mode='json')
        async with AsyncClient(timeout=self._REQUEST_TIMEOUT) as client:
            response = await client.post(
                self._db_url + self._WRITE_ENDPOINT,
                json=payload,
            )
            response.raise_for_status()
