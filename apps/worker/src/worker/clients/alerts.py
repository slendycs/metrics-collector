from httpx import AsyncClient

from models import Bid, WorkerBidDTO

from worker.config.logger import logger


class AlertClient:
    """Клиент создания инцидентов в PagerDuty"""

    _REQUEST_TIMEOUT: float = 5.0

    def __init__(self, pagerduty_url: str) -> None:
        self._pagerduty_url = pagerduty_url.rstrip('/')

    async def create_incident(self, bid: Bid, metric: str) -> str:
        """
        Создаёт инцидент по аномальной метрике

        Если `PAGERDUTY_URL` не задан, инцидент эмулируется и не отправляется.

        Args:
            bid (Bid): Заявка с аномальными метриками
            metric (str): Название метрики, вызвавшей аномалию

        Returns:
            str: Идентификатор инцидента (синтетический при пустом URL)

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе PagerDuty
        """
        if not self._pagerduty_url:
            return f'local-incident-{bid.id}'

        payload = {
            'bid': WorkerBidDTO.model_validate(bid).model_dump(mode='json'),
            'metric': metric,
        }
        async with AsyncClient(timeout=self._REQUEST_TIMEOUT) as client:
            response = await client.post(
                self._pagerduty_url + '/incidents',
                json=payload,
            )
            response.raise_for_status()

        data = response.json()
        return str(data.get('id', data.get('incident_id', '')))
