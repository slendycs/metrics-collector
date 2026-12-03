import math
from typing import Optional


class PrecisionChecker:
    """Оценка необходимого числа реализаций по заданной точности

    N = t^2 * (1 - p) / (p * delta^2)
    """

    def __init__(self, confidence: float = 1.643, delta: float = 0.1) -> None:
        self._confidence = confidence
        self._delta = delta

    @property
    def confidence(self) -> float:
        return self._confidence

    @property
    def delta(self) -> float:
        return self._delta

    def required_n(self, p: float) -> Optional[int]:
        """Возвращает необходимое число заявок или None, если p == 0"""
        if p <= 0.0:
            return None
        return math.ceil(
            self._confidence ** 2 * (1.0 - p) / (p * self._delta ** 2)
        )

    def is_precise(self, previous_p: float, current_p: float) -> bool:
        """Сошелся ли итерационный процесс (|p0-p1| < 10% от p0)"""
        if previous_p <= 0.0:
            return True
        return abs(previous_p - current_p) < 0.1 * previous_p
