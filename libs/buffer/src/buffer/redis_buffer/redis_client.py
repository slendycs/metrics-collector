import asyncio
import redis.asyncio as aioredis
from redis.exceptions import TimeoutError, ConnectionError, ResponseError, RedisError
from collections.abc import Awaitable, Callable
from functools import cache
from importlib.resources import files

from ..buffer_client import Buffer
from ..buffer_errors import BufferException, BufferTimeoutError, \
                             BufferConnectionError, BufferResponseError
from models import Bid, BidDTO, PutResult, TakeResult


class RedisBuffer(Buffer):
    _SLOTS_KEY = "buffer:slots"
    _ID_KEY = "buffer:bid_id"
    _CHANNEL = "buffer_updated"


    def __init__(self, redis_client: aioredis.Redis, capacity: int) -> None:
        """Создаёт буфер поверх готового Redis-клиента

        Args:
            redis_client: Асинхронный клиент Redis; владельцем пула остаётся вызывающая сторона (она же обязана вызвать :meth:`aclose`)
            capacity: Максимальное количество заявок в буфере.

        Raises:
            FileNotFoundError: Lua-скрипты не найдены в пакете
                (повреждённая установка `buffer`).
        """
        self._redis = redis_client
        self._capacity = capacity

        self._put_script, self._return_script, \
            self._take_next_script = self._register_scripts(self._redis)


    @staticmethod
    @cache
    def _load_script(name: str) -> str:
        return (files("buffer.redis_buffer") / "lua" / f"{name}.lua").read_text(encoding="utf-8")


    def _register_scripts(self, redis_client:aioredis.Redis) -> tuple:
        return (
            redis_client.register_script(self._load_script('put_bid')),
            redis_client.register_script(self._load_script('return_bid')),
            redis_client.register_script(self._load_script('take_next'))
        )


    async def ping(self) -> None:
        """
        Проверяет доступность Redis

        Raises:
            BufferConnectionError: Не удалось установить соединение: сервер недоступен, неверный хост/порт, обрыв или ошибка аутентификации
            BufferTimeoutError: Сервер не ответил за время, заданное `socket_timeout`/`socket_connect_timeout`
            BufferResponseError: Сервер вернул ошибку на `PING` (например, `LOADING` при загрузке данных)
            BufferException: Любая другая ошибка Redis, не попавшая в подклассы выше
        """
        try:
            await self._redis.ping()
        except TimeoutError as err:
            raise BufferTimeoutError(str(err)) from err
        except ConnectionError as err:
            raise BufferConnectionError(str(err)) from err
        except ResponseError as err:
            raise BufferResponseError(str(err)) from err
        except RedisError as err:
            raise BufferException(str(err)) from err


    async def aclose(self) -> None:
        """Закрывает пул соединений Redis"""
        await self._redis.aclose()


    async def pull(self) -> TakeResult | None:
        """
        Извлекает следующую заявку из буфера по правилу Д2Б4

        Returns:
            TakeResult | None: заявка, её id и слот или None, если буфер пуст

        Raises:
            BufferTimeoutError: Ответ не получен за время, заданное `socket_timeout`
            BufferConnectionError: Соединение не установлено или потеряно
            BufferResponseError: Lua-скрипт вернул ошибку или упал при выполнении
            BufferException: Любая другая ошибка Redis, не попавшая в подклассы выше
            pydantic.ValidationError: Сохранённую заявку не удалось разобрать
        """
        try:
            result = await self._take_next_script(keys=[self._SLOTS_KEY])
        except TimeoutError as err:
            raise BufferTimeoutError(str(err)) from err
        except ConnectionError as err:
            raise BufferConnectionError(str(err)) from err
        except ResponseError as err:
            raise BufferResponseError(str(err)) from err
        except RedisError as err:
            raise BufferException(str(err)) from err

        if result is None:
            return None

        slot, bid_id, payload = result
        bid = BidDTO.model_validate_json(payload).to_obj(bid_id=int(bid_id))
        return TakeResult(bid=bid, slot=int(slot))


    async def requeue(self, bid: Bid) -> bool:
        """
        Возвращает заявку в буфер на первое свободное место

        Args:
            bid (Bid): Заявка с заполненным id

        Returns:
            bool: True, если заявка снова размещена; False, если буфер полон

        Raises:
            ValueError: У заявки нет id
            BufferTimeoutError: Ответ не получен за время, заданное `socket_timeout`
            BufferConnectionError: Соединение не установлено или потеряно
            BufferResponseError: Lua-скрипт вернул ошибку или упал при выполнении
            BufferException: Любая другая ошибка Redis, не попавшая в подклассы выше
            pydantic.ValidationError: Заявку не удалось привести к BidDTO
        """
        if bid.id is None:
            raise ValueError('Cannot requeue a bid without id')

        payload = BidDTO.model_validate(bid).model_dump_json()
        try:
            slot = await self._return_script(
                keys=[self._SLOTS_KEY],
                args=[self._capacity, bid.id, bid.source_type.value, payload]
            )
        except TimeoutError as err:
            raise BufferTimeoutError(str(err)) from err
        except ConnectionError as err:
            raise BufferConnectionError(str(err)) from err
        except ResponseError as err:
            raise BufferResponseError(str(err)) from err
        except RedisError as err:
            raise BufferException(str(err)) from err

        return int(slot) > 0


    async def subscribe(self, callback: Callable[[], Awaitable[None]]) -> None:
        """
        Подписывается на Pub/Sub `buffer_updated` и вызывает callback

        Метод работает до отмены задачи и освобождает подписку при выходе.

        Args:
            callback: Асинхронная функция без аргументов

        Raises:
            BufferTimeoutError: Ответ не получен за время, заданное `socket_timeout`
            BufferConnectionError: Соединение не установлено или потеряно
            BufferResponseError: Redis вернул ошибку при подписке или чтении
            BufferException: Любая другая ошибка Redis, не попавшая в подклассы выше
        """
        pubsub = self._redis.pubsub()
        try:
            await pubsub.subscribe(self._CHANNEL)
            async for message in pubsub.listen():
                if message.get('type') == 'message':
                    await callback()
        except asyncio.CancelledError:
            raise
        except TimeoutError as err:
            raise BufferTimeoutError(str(err)) from err
        except ConnectionError as err:
            raise BufferConnectionError(str(err)) from err
        except ResponseError as err:
            raise BufferResponseError(str(err)) from err
        except RedisError as err:
            raise BufferException(str(err)) from err
        finally:
            try:
                await pubsub.unsubscribe(self._CHANNEL)
            except RedisError:
                pass
            try:
                await pubsub.aclose()
            except RedisError:
                pass
    

    async def put(self, bid:Bid, seq:int) -> PutResult:
        """
        Отправляет поступившую заявку в Redis

        Args:
            bid (Bid): Заявка
            seq (int): Порядковый номер заявки от конкретного агента

        Returns:
            PutResult: Данные о результате выполнения операции

        Raises:
            pydantic.ValidationError: Заявку не удалось привести к BidDTO (некорректные типы полей или ``stats``).
            BufferTimeoutError: Ответ не получен за время, заданное `socket_timeout`
            BufferConnectionError: Соединение не установлено или потеряно: сервер недоступен, неверный хост/порт, обрыв, ошибка аутентификации
            BufferResponseError: Lua-скрипт вернул `redis.error_reply` (например, неизвестный `source_type`) или упал при выполнении
            BufferException: Любая другая ошибка Redis, не попавшая в подклассы выше
        """
        payload = BidDTO.model_validate(bid).model_dump_json()
        try:
            accepted, slot, bid_id = await self._put_script(
                keys=[self._SLOTS_KEY, self._ID_KEY],
                args=[self._capacity, bid.source_type.value, payload]
            )
        except TimeoutError as err:
            raise BufferTimeoutError(str(err)) from err
        except ConnectionError as err:
            raise BufferConnectionError(str(err)) from err
        except ResponseError as err:
            raise BufferResponseError(str(err)) from err
        except RedisError as err:
            raise BufferException(str(err)) from err

        return PutResult(
            accepted=bool(accepted),
            slot=int(slot) if accepted else None,
            bid_id=int(bid_id),
            seq=seq,
            source_name=bid.source_name,
            source_type=bid.source_type
        )
