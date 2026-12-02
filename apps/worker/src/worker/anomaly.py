import random
from collections import deque
from statistics import fmean, pstdev
from typing import Optional

from models import Metrics

from worker.enums import AnomalyMode


class AnomalyDetector:
    """Обнаружение аномалий в метриках источника

    В режиме `PROBABILISTIC` аномалия выбирается случайно (для имитационной
    модели). В режиме `THRESHOLD` проверяются абсолютные пороги и z-score
    относительно истории последних значений по каждому источнику.
    """

    _CPU: str = 'cpu_load'
    _RAM: str = 'ram_load'

    def __init__(
        self,
        mode: AnomalyMode,
        probability: float,
        cpu_threshold: float,
        ram_threshold: float,
        sigma: float,
        window: int,
        min_samples: int,
    ) -> None:
        self._mode = mode
        self._probability = probability
        self._thresholds = {
            self._CPU: cpu_threshold,
            self._RAM: ram_threshold,
        }
        self._sigma = sigma
        self._window = window
        self._min_samples = min_samples
        self._history: dict[str, dict[str, deque[float]]] = {}

    def check(self, source_name: str, metrics: Metrics) -> Optional[str]:
        """Проверяет метрики и возвращает имя аномальной метрики

        Args:
            source_name: Имя источника (сервера)
            metrics: Пакет метрик

        Returns:
            Optional[str]: `cpu_load`, `ram_load` или None, если аномалии нет
        """
        if self._mode == AnomalyMode.PROBABILISTIC:
            if random.random() < self._probability:
                return self._max_metric(metrics)
            return None

        values = {
            self._CPU: metrics.cpu_load,
            self._RAM: metrics.ram_load,
        }
        history = self._history.setdefault(
            source_name,
            {
                self._CPU: deque(maxlen=self._window),
                self._RAM: deque(maxlen=self._window),
            },
        )

        triggered = [
            name
            for name, value in values.items()
            if self._is_anomaly(name, value, history[name])
        ]

        for name, value in values.items():
            history[name].append(value)

        if not triggered:
            return None
        return max(triggered, key=lambda name: values[name])

    def _is_anomaly(
        self,
        name: str,
        value: float,
        samples: deque[float],
    ) -> bool:
        if value >= self._thresholds[name]:
            return True
        if len(samples) < self._min_samples:
            return False

        mean = fmean(samples)
        deviation = pstdev(samples)
        return deviation > 0 and value > mean + self._sigma * deviation

    @staticmethod
    def _max_metric(metrics: Metrics) -> str:
        return max(
            (('cpu_load', metrics.cpu_load), ('ram_load', metrics.ram_load)),
            key=lambda item: item[1],
        )[0]
