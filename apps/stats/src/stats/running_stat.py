class RunningStat:
    """Онлайн-статистика (среднее и дисперсия) методом Уэлфорда"""

    def __init__(self) -> None:
        self._count = 0
        self._mean = 0.0
        self._m2 = 0.0

    def add(self, value: float) -> None:
        """Добавляет очередное наблюдение"""
        self._count += 1
        delta = value - self._mean
        self._mean += delta / self._count
        self._m2 += delta * (value - self._mean)

    @property
    def count(self) -> int:
        return self._count

    @property
    def mean(self) -> float:
        return self._mean if self._count else 0.0

    @property
    def variance(self) -> float:
        """Дисперсия генеральной совокупности (делится на n)"""
        return self._m2 / self._count if self._count else 0.0

    def clear(self) -> None:
        self._count = 0
        self._mean = 0.0
        self._m2 = 0.0
