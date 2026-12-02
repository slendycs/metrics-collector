from datetime import datetime
from typing import Optional

from httpx import AsyncClient

from models import Bid, WorkerBidDTO


class DispatcherStatsClient:
    """Клиент отправки событий диспетчера в сервис статистики"""

    _TASK_STATUS_ENDPOINT: str = '/task-status'
    _REJECT_WEBHOOK_ENDPOINT: str = '/webhooks/reject'
    _REQUEST_TIMEOUT: float = 5.0

    def __init__(self, stats_server_url: str) -> None:
        self._stats_server_url = stats_server_url.rstrip('/')

    async def send_task_status(
        self,
        bid: Bid,
        status: str,
        worker_id: int,
        slot: Optional[int],
        duration: float,
        at: datetime,
    ) -> None:
        """
        Отправляет событие о постановке заявки на прибор или завершении обработки

        Args:
            bid (Bid): Заявка
            status (str): `taken` или `done`
            worker_id (int): Идентификатор воркера
            slot (Optional[int]): Слот, из которого взята заявка
            duration (float): Время ожидания для `taken` или обслуживания для `done`
            at (datetime): Время события

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе статистики
        """
        payload = {
            'bid': WorkerBidDTO.model_validate(bid).model_dump(mode='json'),
            'status': status,
            'worker_id': worker_id,
            'slot': slot,
            'duration': duration,
            'at': at.isoformat(),
        }
        await self._post(self._TASK_STATUS_ENDPOINT, payload)

    async def send_reject(self, bid: Bid) -> None:
        """
        Сообщает о технической потере заявки при повторной постановке в буфер

        Args:
            bid (Bid): Заявка, которую не удалось вернуть в буфер

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе статистики
        """
        payload = {
            'bid': WorkerBidDTO.model_validate(bid).model_dump(mode='json'),
        }
        await self._post(self._REJECT_WEBHOOK_ENDPOINT, payload)

    async def _post(self, endpoint: str, payload: dict) -> None:
        url = self._stats_server_url + endpoint
        async with AsyncClient(timeout=self._REQUEST_TIMEOUT) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
