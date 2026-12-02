from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable

from models import Bid, PutResult, TakeResult


class Buffer(ABC):
    """Интерфейс для работы с буферами"""

    @abstractmethod
    async def put(self, bid: Bid, seq: int) -> PutResult:
        """
        Добавляет заявку в буфер задач

        Args:
            bid (Bid): Заявка
            seq (int): Порядковый номер заявки от конкретного агента

        Returns:
            PutResult: Данные о результате выполнения операции

        Raises:
            pydantic.ValidationError: Заявку не удалось привести к DTO
            BufferTimeoutError: Ответ не получен за заданное время
            BufferConnectionError: Соединение не установлено или потеряно: сервер недоступен, неверный хост/порт, обрыв, ошибка аутентификации
            BufferResponseError: Ошибка при выполнении запроса
        """

    @abstractmethod
    async def ping(self) -> None:
        """
        Проверяет доступность буфера

        Raises:
            BufferTimeoutError: Ответ не получен за заданное время
            BufferConnectionError: Соединение не установлено или потеряно: сервер недоступен, неверный хост/порт, обрыв, ошибка аутентификации
            BufferResponseError: Ошибка при выполнении запроса
        """

    @abstractmethod
    async def pull(self) -> TakeResult | None:
        """
        Извлекает следующую заявку из буфера (Д2Б4)

        Returns:
            TakeResult | None: заявка и её слот или None, если буфер пуст

        Raises:
            BufferTimeoutError: Ответ не получен за заданное время
            BufferConnectionError: Соединение не установлено или потеряно
            BufferResponseError: Ошибка при выполнении запроса
            pydantic.ValidationError: Заявку не удалось разобрать
        """

    @abstractmethod
    async def requeue(self, bid: Bid) -> bool:
        """
        Возвращает заявку в буфер без потери id и времени поступления

        Args:
            bid (Bid): Заявка, полученная из буфера

        Returns:
            bool: True, если заявка снова размещена; False, если буфер полон

        Raises:
            ValueError: У заявки нет id
            BufferTimeoutError: Ответ не получен за заданное время
            BufferConnectionError: Соединение не установлено или потеряно
            BufferResponseError: Ошибка при выполнении запроса
        """

    @abstractmethod
    async def subscribe(self, callback: Callable[[], Awaitable[None]]) -> None:
        """
        Подписывается на события буфера и вызывает callback при каждом обновлении

        Метод работает до отмены задачи. Отмена должна освобождать подписку.

        Args:
            callback: Асинхронная функция без аргументов

        Raises:
            BufferTimeoutError: Ответ не получен за заданное время
            BufferConnectionError: Соединение не установлено или потеряно
            BufferResponseError: Ошибка при выполнении запроса
        """

    @abstractmethod
    async def aclose(self) -> None:
        """Освобождает ресурсы буфера. По умолчанию ничего не делает."""
