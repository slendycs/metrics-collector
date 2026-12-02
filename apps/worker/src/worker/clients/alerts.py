from httpx import AsyncClient

from models import Bid

from worker.config.logger import logger


class AlertClient:
    """Клиент создания инцидентов через PagerDuty Events API v2"""

    _REQUEST_TIMEOUT: float = 5.0
    _SEVERITY: str = 'warning'

    def __init__(
        self,
        pagerduty_url: str,
        routing_key: str = '',
        source: str = 'metrics-collector',
        timeout: float = _REQUEST_TIMEOUT,
    ) -> None:
        self._pagerduty_url = pagerduty_url.strip()
        self._routing_key = routing_key
        self._source = source
        self._timeout = timeout

    async def create_incident(self, bid: Bid, metric: str) -> str:
        """
        Создаёт инцидент по аномальной метрике

        Если `PAGERDUTY_URL` не задан, инцидент эмулируется и не отправляется.
        `PAGERDUTY_URL` должен указывать на полный endpoint Events API v2,
        например `https://events.pagerduty.com/v2/enqueue`.

        Args:
            bid (Bid): Заявка с аномальными метриками
            metric (str): Название метрики, вызвавшей аномалию

        Returns:
            str: `dedup_key` инцидента (синтетический при пустом URL)

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе PagerDuty
        """
        dedup_key = f'metrics-{bid.id}'
        if not self._pagerduty_url:
            logger.debug(f'PAGERDUTY_URL is empty, emulating incident for bid {bid.id}')
            return dedup_key

        payload = {
            'routing_key': self._routing_key,
            'event_action': 'trigger',
            'dedup_key': dedup_key,
            'payload': {
                'summary': f'Anomaly on {bid.source_name}: {metric}',
                'source': self._source,
                'severity': self._SEVERITY,
                'custom_details': {
                    'bid_id': bid.id,
                    'source_name': bid.source_name,
                    'source_type': bid.source_type.value,
                    'metric': metric,
                    'cpu_load': bid.stats.cpu_load,
                    'ram_load': bid.stats.ram_load,
                    'disk_read': bid.stats.disk_read,
                    'disk_write': bid.stats.disk_write,
                    'load_average': bid.stats.load_average,
                    'timestamp': bid.stats.timestamp.isoformat(),
                },
            },
        }
        async with AsyncClient(timeout=self._timeout) as client:
            response = await client.post(self._pagerduty_url, json=payload)
            response.raise_for_status()

        data = response.json()
        return str(data.get('dedup_key', dedup_key))
