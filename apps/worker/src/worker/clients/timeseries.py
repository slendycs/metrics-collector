from httpx import AsyncClient

from models import Bid

from worker.config.logger import logger


class TimeSeriesDbClient:
    """Клиент записи метрик в InfluxDB по HTTP API v2"""

    _WRITE_ENDPOINT: str = '/api/v2/write'
    _MEASUREMENT: str = 'server_metrics'
    _REQUEST_TIMEOUT: float = 5.0

    def __init__(
        self,
        db_url: str,
        token: str = '',
        org: str = '',
        bucket: str = 'metrics',
        timeout: float = _REQUEST_TIMEOUT,
    ) -> None:
        self._db_url = db_url.rstrip('/')
        self._token = token
        self._org = org
        self._bucket = bucket
        self._timeout = timeout

    async def write(self, bid: Bid) -> None:
        """
        Записывает пакет метрик в InfluxDB в формате line protocol

        Если `DB_URL` не задан, запись эмулируется и не выполняется по сети.

        Args:
            bid (Bid): Обработанная заявка

        Raises:
            HTTPError: При ошибках сети или не-2xx ответе InfluxDB
        """
        if not self._db_url:
            logger.debug(f'DB_URL is empty, skipping write for bid {bid.id}')
            return

        headers = {'Content-Type': 'text/plain; charset=utf-8'}
        if self._token:
            headers['Authorization'] = f'Token {self._token}'

        params = {
            'org': self._org,
            'bucket': self._bucket,
            'precision': 'ns',
        }
        async with AsyncClient(timeout=self._timeout) as client:
            response = await client.post(
                self._db_url + self._WRITE_ENDPOINT,
                params=params,
                headers=headers,
                content=self._to_line_protocol(bid),
            )
            response.raise_for_status()

    @classmethod
    def _to_line_protocol(cls, bid: Bid) -> str:
        """Собирает строку line protocol для InfluxDB"""
        tags = (
            f'source={cls._escape_tag(bid.source_name)},'
            f'source_type={cls._escape_tag(bid.source_type.value)}'
        )
        fields = [
            f'cpu_load={bid.stats.cpu_load}',
            f'ram_load={bid.stats.ram_load}',
            f'disk_read={int(bid.stats.disk_read)}i',
            f'disk_write={int(bid.stats.disk_write)}i',
        ]
        for index, value in enumerate(bid.stats.load_average, start=1):
            fields.append(f'load_average_{index}={value}')

        timestamp = int(bid.stats.timestamp.timestamp() * 1_000_000_000)
        return f'{cls._MEASUREMENT},{tags} ' + ','.join(fields) + f' {timestamp}'

    @staticmethod
    def _escape_tag(value: str) -> str:
        """Экранирует спецсимволы InfluxDB в значении тега"""
        result = value.replace('\\', '\\\\')
        for char in (',', '=', ' '):
            result = result.replace(char, '\\' + char)
        return result
