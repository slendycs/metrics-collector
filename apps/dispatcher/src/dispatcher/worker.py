from datetime import datetime
from typing import Optional

from httpx import AsyncClient, HTTPError

from models import Bid, BidDTO

from dispatcher.config import logger
from dispatcher.models import WorkerStatus


class WorkerClient:
    """Клиент одного воркера: хранит состояние и отправляет заявку на обработку"""

    _PROCESS_ENDPOINT: str = '/process'
    _REQUEST_TIMEOUT: float = 5.0

    def __init__(self, worker_id: int, url: str, priority: int) -> None:
        self.id = worker_id
        self.priority = priority
        self.status = WorkerStatus.IDLE
        self.current_bid: Optional[Bid] = None
        self.current_slot: Optional[int] = None
        self.started_at: Optional[datetime] = None
        self._url = url.rstrip('/')

    async def push(self, bid: Bid) -> bool:
        """
        Отправляет заявку воркеру на обработку

        Args:
            bid (Bid): Заявка, извлечённая из буфера

        Returns:
            bool: True, если воркер ответил 202 Accepted; иначе False
        """
        payload = BidDTO.model_validate(bid).model_dump(mode='json')
        url = self._url + self._PROCESS_ENDPOINT

        try:
            async with AsyncClient(timeout=self._REQUEST_TIMEOUT) as client:
                response = await client.post(url, json=payload)
        except HTTPError as err:
            logger.warning(
                f'Worker {self.id} is unavailable at {url}: {str(err)}'
            )
            return False

        if response.status_code != 202:
            logger.warning(
                f'Worker {self.id} rejected bid {bid.id}: '
                f'HTTP {response.status_code}'
            )
            return False

        return True
