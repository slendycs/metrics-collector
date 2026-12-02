import asyncio
import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import allure
import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError, ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from buffer import (
    BufferConnectionError,
    BufferException,
    BufferResponseError,
    BufferTimeoutError,
    RedisBuffer,
)
from models import Bid, BidDTO, PutResult, TakeResult
from models.enums import ServerTypes


class TestRedisBuffer:
    @pytest.mark.unit
    @allure.title("Загрузка Lua-скрипта {script_name} возвращает код из пакета [UNIT]")
    @pytest.mark.parametrize(
        ("script_name", "expected"),
        [
            pytest.param("put_bid", "redis.error_reply", id="put-bid"),
            pytest.param("return_bid", "redis.call('HSET'", id="return-bid"),
            pytest.param("take_next", "redis.call('HGETALL'", id="take-next"),
        ],
    )
    def test_load_script_reads_packaged_lua(self, script_name, expected):
        with allure.step(f"Загрузить Lua-скрипт {script_name}"):
            source = RedisBuffer._load_script(script_name)

        with allure.step("Проверить содержимое скрипта"):
            assert expected in source

    @pytest.mark.unit
    @allure.title("Загрузка Lua-скрипта кэшируется [UNIT]")
    def test_load_script_is_cached(self):
        with allure.step("Загрузить один и тот же скрипт дважды"):
            first = RedisBuffer._load_script("put_bid")
            second = RedisBuffer._load_script("put_bid")

        with allure.step("Проверить, что вернулся один и тот же объект"):
            assert first is second

    @pytest.mark.unit
    @allure.title("Конструктор регистрирует три Lua-скрипта в Redis [UNIT]")
    def test_init_registers_scripts(self, fake_redis, scripts):
        with allure.step("Создать RedisBuffer"):
            buffer = RedisBuffer(fake_redis, capacity=3)

        with allure.step("Проверить количество вызовов register_script"):
            assert fake_redis.register_script.call_count == 3

        with allure.step("Проверить, что сохранены зарегистрированные скрипты"):
            assert buffer._put_script is scripts["put_bid"]
            assert buffer._return_script is scripts["return_bid"]
            assert buffer._take_next_script is scripts["take_next"]

    @pytest.mark.unit
    @allure.title("Конструктор сохраняет ёмкость буфера [UNIT]")
    def test_init_keeps_capacity(self, fake_redis):
        with allure.step("Создать RedisBuffer с ёмкостью 7"):
            buffer = RedisBuffer(fake_redis, capacity=7)

        with allure.step("Проверить сохранённую ёмкость"):
            assert buffer._capacity == 7

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("put передаёт в Redis capacity, приоритет и JSON-заявку [UNIT]")
    async def test_put_calls_lua_script_with_expected_arguments(
        self, redis_buffer, scripts, bid
    ):
        with allure.step("Настроить успешный ответ Lua-скрипта"):
            scripts["put_bid"].return_value = [1, 2, 42]

        with allure.step("Поставить заявку в буфер"):
            result = await redis_buffer.put(bid, 7)

        with allure.step("Проверить вызов скрипта с ключами и аргументами"):
            scripts["put_bid"].assert_awaited_once_with(
                keys=["buffer:slots", "buffer:bid_id"],
                args=[3, "test", BidDTO.model_validate(bid).model_dump_json()],
            )

        with allure.step("Проверить результат постановки"):
            assert result == PutResult(
                accepted=True,
                bid_id=42,
                seq=7,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                slot=2,
            )

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("put возвращает отказ, когда буфер заполнен [UNIT]")
    async def test_put_returns_rejection(self, redis_buffer, scripts, bid):
        with allure.step("Настроить ответ Lua-скрипта об отказе"):
            scripts["put_bid"].return_value = [0, -1, 17]

        with allure.step("Поставить заявку в заполненный буфер"):
            result = await redis_buffer.put(bid, 7)

        with allure.step("Проверить отказ и номер заявки"):
            assert result.accepted is False
            assert result.slot is None
            assert result.bid_id == 17
            assert result.seq == 7

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("put приводит числовой accepted из Redis к bool [UNIT]")
    async def test_put_coerces_accepted_to_bool(self, redis_buffer, scripts, bid):
        with allure.step("Настроить числовой ответ Lua-скрипта"):
            scripts["put_bid"].return_value = [1, "3", "8"]

        with allure.step("Поставить заявку в буфер"):
            result = await redis_buffer.put(bid, 7)

        with allure.step("Проверить приведённые значения"):
            assert result.accepted is True
            assert result.slot == 3
            assert result.bid_id == 8
            assert result.seq == 7

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("put отклоняет заявку с некорректными метриками [UNIT]")
    async def test_put_rejects_invalid_bid(
        self, redis_buffer, scripts, bid_factory
    ):
        with allure.step("Создать заявку с невалидными метриками"):
            bid = bid_factory(stats=None)

        with allure.step("Попытаться поставить заявку"):
            with pytest.raises(ValidationError):
                await redis_buffer.put(bid, 7)

        with allure.step("Проверить, что Lua-скрипт не вызывался"):
            scripts["put_bid"].assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("redis_error", "expected"),
        [
            pytest.param(RedisTimeoutError("slow"), BufferTimeoutError, id="timeout"),
            pytest.param(
                RedisConnectionError("down"), BufferConnectionError, id="connection"
            ),
            pytest.param(ResponseError("lua error"), BufferResponseError, id="response"),
            pytest.param(RedisError("other"), BufferException, id="generic"),
        ],
    )
    @allure.title("put переводит ошибку Redis в доменную {expected} [UNIT]")
    async def test_put_translates_redis_error(
        self, redis_buffer, scripts, bid, redis_error, expected
    ):
        with allure.step("Смоделировать ошибку Redis в Lua-скрипте"):
            scripts["put_bid"].side_effect = redis_error

        with allure.step("Поставить заявку и ожидать доменную ошибку"):
            with pytest.raises(expected) as exc_info:
                await redis_buffer.put(bid, 7)

        with allure.step("Проверить, что исходная ошибка сохранена как причина"):
            assert exc_info.value.__cause__ is redis_error

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("redis_error", "expected"),
        [
            pytest.param(RedisTimeoutError("slow"), BufferTimeoutError, id="timeout"),
            pytest.param(
                RedisConnectionError("down"), BufferConnectionError, id="connection"
            ),
            pytest.param(ResponseError("lua error"), BufferResponseError, id="response"),
            pytest.param(RedisError("other"), BufferException, id="generic"),
        ],
    )
    @allure.title("ping переводит ошибку Redis в доменную {expected} [UNIT]")
    async def test_ping_translates_redis_error(
        self, redis_buffer, fake_redis, redis_error, expected
    ):
        with allure.step("Смоделировать ошибку Redis на PING"):
            fake_redis.ping.side_effect = redis_error

        with allure.step("Вызвать ping и ожидать доменную ошибку"):
            with pytest.raises(expected) as exc_info:
                await redis_buffer.ping()

        with allure.step("Проверить, что исходная ошибка сохранена как причина"):
            assert exc_info.value.__cause__ is redis_error

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("ping проверяет соединение с Redis [UNIT]")
    async def test_ping_delegates_to_redis(self, redis_buffer, fake_redis):
        with allure.step("Вызвать ping буфера"):
            await redis_buffer.ping()

        with allure.step("Проверить вызов Redis"):
            fake_redis.ping.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("aclose закрывает соединение с Redis [UNIT]")
    async def test_aclose_closes_redis(self, redis_buffer, fake_redis):
        with allure.step("Вызвать aclose буфера"):
            await redis_buffer.aclose()

        with allure.step("Проверить закрытие Redis"):
            fake_redis.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("aclose не подменяет ошибку закрытия Redis доменной [UNIT]")
    async def test_aclose_propagates_redis_error(self, redis_buffer, fake_redis):
        with allure.step("Смоделировать ошибку при закрытии пула соединений"):
            fake_redis.aclose.side_effect = RedisError("close failed")

        with allure.step("Вызвать aclose и ожидать исходную ошибку Redis"):
            with pytest.raises(RedisError, match="close failed"):
                await redis_buffer.aclose()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("pull вызывает Lua-скрипт take_next с ключом слотов [UNIT]")
    async def test_pull_calls_take_next_script(self, redis_buffer, scripts, bid):
        with allure.step("Подготовить payload заявки и пустой ответ скрипта"):
            scripts["take_next"].return_value = None

        with allure.step("Извлечь заявку из пустого буфера"):
            result = await redis_buffer.pull()

        with allure.step("Проверить, что результата нет"):
            assert result is None

        with allure.step("Проверить вызов Lua-скрипта"):
            scripts["take_next"].assert_awaited_once_with(keys=["buffer:slots"])

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("pull собирает TakeResult из слота, id и payload [UNIT]")
    async def test_pull_builds_take_result(self, redis_buffer, scripts, bid):
        with allure.step("Подготовить ответ Lua-скрипта"):
            payload = BidDTO.model_validate(bid).model_dump_json()
            scripts["take_next"].return_value = ["2", "42", payload]

        with allure.step("Извлечь заявку из буфера"):
            result = await redis_buffer.pull()

        with allure.step("Проверить слот и восстановленную заявку"):
            assert result == TakeResult(bid=Bid(
                source_name=bid.source_name,
                source_type=bid.source_type,
                time_in=bid.time_in,
                stats=bid.stats,
                id=42,
            ), slot=2)
            assert result.bid.id == 42
            assert result.slot == 2

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("pull отклоняет повреждённый payload заявки [UNIT]")
    async def test_pull_rejects_broken_payload(self, redis_buffer, scripts):
        with allure.step("Подготовить повреждённый payload в ответе скрипта"):
            scripts["take_next"].return_value = ["1", "5", "{not-json}"]

        with allure.step("Попытаться извлечь заявку"):
            with pytest.raises(ValidationError):
                await redis_buffer.pull()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("redis_error", "expected"),
        [
            pytest.param(RedisTimeoutError("slow"), BufferTimeoutError, id="timeout"),
            pytest.param(
                RedisConnectionError("down"), BufferConnectionError, id="connection"
            ),
            pytest.param(ResponseError("lua error"), BufferResponseError, id="response"),
            pytest.param(RedisError("other"), BufferException, id="generic"),
        ],
    )
    @allure.title("pull переводит ошибку Redis в доменную {expected} [UNIT]")
    async def test_pull_translates_redis_error(
        self, redis_buffer, scripts, redis_error, expected
    ):
        with allure.step("Смоделировать ошибку Redis в Lua-скрипте"):
            scripts["take_next"].side_effect = redis_error

        with allure.step("Извлечь заявку и ожидать доменную ошибку"):
            with pytest.raises(expected) as exc_info:
                await redis_buffer.pull()

        with allure.step("Проверить исходную причину ошибки"):
            assert exc_info.value.__cause__ is redis_error

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("requeue отклоняет заявку без id без вызова Redis [UNIT]")
    async def test_requeue_rejects_bid_without_id(
        self, redis_buffer, scripts, bid_factory
    ):
        with allure.step("Подготовить заявку без id"):
            bid = bid_factory(id=None)

        with allure.step("Попытаться вернуть заявку в буфер"):
            with pytest.raises(ValueError, match="without id"):
                await redis_buffer.requeue(bid)

        with allure.step("Проверить, что Lua-скрипт не вызывался"):
            scripts["return_bid"].assert_not_awaited()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("requeue передаёт id, приоритет и payload и возвращает True [UNIT]")
    async def test_requeue_stores_bid(self, redis_buffer, scripts, bid_factory):
        with allure.step("Подготовить заявку с id и успешный ответ скрипта"):
            bid = bid_factory(id=5)
            scripts["return_bid"].return_value = 2

        with allure.step("Вернуть заявку в буфер"):
            stored = await redis_buffer.requeue(bid)

        with allure.step("Проверить, что заявка размещена"):
            assert stored is True

        with allure.step("Проверить аргументы Lua-скрипта"):
            scripts["return_bid"].assert_awaited_once_with(
                keys=["buffer:slots"],
                args=[3, 5, "test", BidDTO.model_validate(bid).model_dump_json()],
            )

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("requeue возвращает False, когда буфер полон [UNIT]")
    async def test_requeue_returns_false_when_full(
        self, redis_buffer, scripts, bid_factory
    ):
        with allure.step("Подготовить успешную заявку и ответ об отказе"):
            bid = bid_factory(id=5)
            scripts["return_bid"].return_value = "0"

        with allure.step("Попытаться вернуть заявку в полный буфер"):
            stored = await redis_buffer.requeue(bid)

        with allure.step("Проверить отказ"):
            assert stored is False

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("redis_error", "expected"),
        [
            pytest.param(RedisTimeoutError("slow"), BufferTimeoutError, id="timeout"),
            pytest.param(
                RedisConnectionError("down"), BufferConnectionError, id="connection"
            ),
            pytest.param(ResponseError("lua error"), BufferResponseError, id="response"),
            pytest.param(RedisError("other"), BufferException, id="generic"),
        ],
    )
    @allure.title("requeue переводит ошибку Redis в доменную {expected} [UNIT]")
    async def test_requeue_translates_redis_error(
        self, redis_buffer, scripts, bid_factory, redis_error, expected
    ):
        with allure.step("Подготовить заявку и ошибку Lua-скрипта"):
            bid = bid_factory(id=5)
            scripts["return_bid"].side_effect = redis_error

        with allure.step("Вернуть заявку и ожидать доменную ошибку"):
            with pytest.raises(expected) as exc_info:
                await redis_buffer.requeue(bid)

        with allure.step("Проверить исходную причину ошибки"):
            assert exc_info.value.__cause__ is redis_error

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("subscribe вызывает callback на каждое сообщение buffer_updated [UNIT]")
    async def test_subscribe_calls_callback_on_messages(
        self, redis_buffer, fake_redis, pubsub_factory
    ):
        with allure.step("Подготовить поток с подтверждением подписки и сообщениями"):
            pubsub = pubsub_factory(
                messages=[
                    {"type": "subscribe", "channel": "buffer_updated", "data": 1},
                    {"type": "message", "channel": "buffer_updated", "data": "{}"},
                    {"type": "pong", "data": ""},
                    {"type": "message", "channel": "buffer_updated", "data": "{}"},
                ]
            )
            fake_redis.pubsub = MagicMock(return_value=pubsub)
            callback = AsyncMock()

        with allure.step("Запустить подписку до конца потока сообщений"):
            await redis_buffer.subscribe(callback)

        with allure.step("Проверить подписку на канал"):
            pubsub.subscribe.assert_awaited_once_with("buffer_updated")

        with allure.step("Проверить, что callback вызван только на сообщения"):
            assert callback.await_count == 2

        with allure.step("Проверить освобождение подписки"):
            pubsub.unsubscribe.assert_awaited_once_with("buffer_updated")
            pubsub.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("subscribe освобождает подписку и пробрасывает отмену [UNIT]")
    async def test_subscribe_releases_subscription_on_cancel(
        self, redis_buffer, fake_redis, pubsub_factory
    ):
        with allure.step("Подготовить поток, прерываемый отменой"):
            pubsub = pubsub_factory(listen_error=asyncio.CancelledError())
            fake_redis.pubsub = MagicMock(return_value=pubsub)

        with allure.step("Запустить подписку и ожидать отмену"):
            with pytest.raises(asyncio.CancelledError):
                await redis_buffer.subscribe(AsyncMock())

        with allure.step("Проверить освобождение подписки при отмене"):
            pubsub.unsubscribe.assert_awaited_once_with("buffer_updated")
            pubsub.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("redis_error", "expected"),
        [
            pytest.param(RedisTimeoutError("slow"), BufferTimeoutError, id="timeout"),
            pytest.param(
                RedisConnectionError("down"), BufferConnectionError, id="connection"
            ),
            pytest.param(ResponseError("pubsub error"), BufferResponseError, id="response"),
            pytest.param(RedisError("other"), BufferException, id="generic"),
        ],
    )
    @allure.title("subscribe переводит ошибку Redis в доменную {expected} [UNIT]")
    async def test_subscribe_translates_redis_error(
        self, redis_buffer, fake_redis, pubsub_factory, redis_error, expected
    ):
        with allure.step("Подготовить ошибку при подписке"):
            pubsub = pubsub_factory(subscribe_error=redis_error)
            fake_redis.pubsub = MagicMock(return_value=pubsub)

        with allure.step("Запустить подписку и ожидать доменную ошибку"):
            with pytest.raises(expected) as exc_info:
                await redis_buffer.subscribe(AsyncMock())

        with allure.step("Проверить исходную причину ошибки"):
            assert exc_info.value.__cause__ is redis_error

        with allure.step("Проверить освобождение подписки в finally"):
            pubsub.aclose.assert_awaited_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("subscribe игнорирует ошибку Redis при отписке [UNIT]")
    async def test_subscribe_ignores_unsubscribe_error(
        self, redis_buffer, fake_redis, pubsub_factory
    ):
        with allure.step("Подготовить ошибку при unsubscribe"):
            pubsub = pubsub_factory(unsubscribe_error=RedisError("unsubscribe failed"))
            fake_redis.pubsub = MagicMock(return_value=pubsub)

        with allure.step("Запустить подписку без сообщений"):
            await redis_buffer.subscribe(AsyncMock())

        with allure.step("Проверить, что отписка была выполнена"):
            pubsub.unsubscribe.assert_awaited_once_with("buffer_updated")

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("subscribe игнорирует ошибку Redis при закрытии подписки [UNIT]")
    async def test_subscribe_ignores_close_error(
        self, redis_buffer, fake_redis, pubsub_factory
    ):
        with allure.step("Подготовить ошибку при aclose"):
            pubsub = pubsub_factory(close_error=RedisError("close failed"))
            fake_redis.pubsub = MagicMock(return_value=pubsub)

        with allure.step("Запустить подписку без сообщений"):
            await redis_buffer.subscribe(AsyncMock())

        with allure.step("Проверить, что подписка закрыта"):
            pubsub.unsubscribe.assert_awaited_once_with("buffer_updated")
            pubsub.aclose.assert_awaited_once_with()

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("pull возвращает заявку с id и временем поступления из Redis [INTEGRATION]")
    async def test_pull_returns_bid_from_real_redis(
        self, real_buffer_factory, bid_factory
    ):
        with allure.step("Поставить заявку в буфер"):
            buffer = real_buffer_factory(capacity=2)
            bid = bid_factory(
                source_name="agent-7",
                source_type=ServerTypes.STAGING,
                time_in=datetime(2026, 2, 3, 4, 5, 6),
            )
            await buffer.put(bid, 1)

        with allure.step("Извлечь заявку из буфера"):
            taken = await buffer.pull()

        with allure.step("Проверить заявку, id и слот"):
            assert taken is not None
            assert taken.slot == 1
            assert taken.bid.id == 1
            assert taken.bid.source_name == "agent-7"
            assert taken.bid.source_type is ServerTypes.STAGING
            assert taken.bid.time_in == bid.time_in

        with allure.step("Проверить, что повторный pull возвращает None"):
            assert await buffer.pull() is None

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("pull выбирает production, затем staging, затем test и max id [INTEGRATION]")
    async def test_pull_orders_by_priority_and_id(
        self, real_buffer_factory, bid_factory
    ):
        with allure.step("Поставить заявки test, staging и две production"):
            buffer = real_buffer_factory(capacity=4)
            await buffer.put(bid_factory(source_type=ServerTypes.TEST), 1)
            await buffer.put(bid_factory(source_type=ServerTypes.STAGING), 2)
            await buffer.put(bid_factory(source_type=ServerTypes.PRODUCTION), 3)
            await buffer.put(bid_factory(source_type=ServerTypes.PRODUCTION), 4)

        with allure.step("Извлечь все заявки"):
            taken = [await buffer.pull() for _ in range(4)]

        with allure.step("Проверить порядок приоритета и id"):
            assert [item.bid.id for item in taken] == [4, 3, 2, 1]
            assert [item.bid.source_type for item in taken] == [
                ServerTypes.PRODUCTION,
                ServerTypes.PRODUCTION,
                ServerTypes.STAGING,
                ServerTypes.TEST,
            ]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("requeue сохраняет id и время поступления и занимает первый слот [INTEGRATION]")
    async def test_requeue_keeps_bid_and_reuses_first_slot(
        self, real_buffer_factory, bid_factory
    ):
        with allure.step("Поставить две заявки и забрать обе"):
            buffer = real_buffer_factory(capacity=2)
            await buffer.put(bid_factory(source_name="first"), 1)
            await buffer.put(bid_factory(source_name="second"), 2)
            pulled_high = await buffer.pull()
            await buffer.pull()

        with allure.step("Вернуть извлечённую заявку в буфер"):
            stored = await buffer.requeue(pulled_high.bid)

        with allure.step("Проверить, что заявка размещена"):
            assert stored is True

        with allure.step("Извлечь заявку снова и проверить id, время и слот"):
            taken = await buffer.pull()
            assert taken is not None
            assert taken.slot == 1
            assert taken.bid.id == pulled_high.bid.id
            assert taken.bid.time_in == pulled_high.bid.time_in
            assert taken.bid.source_name == "second"

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("requeue возвращает False для полного буфера [INTEGRATION]")
    async def test_requeue_returns_false_for_full_buffer(
        self, real_buffer_factory, bid_factory
    ):
        with allure.step("Заполнить буфер двумя заявками"):
            buffer = real_buffer_factory(capacity=2)
            await buffer.put(bid_factory(), 1)
            await buffer.put(bid_factory(), 2)

        with allure.step("Вернуть третью заявку с id в полный буфер"):
            stored = await buffer.requeue(bid_factory(id=99))

        with allure.step("Проверить отказ"):
            assert stored is False

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("subscribe получает buffer_updated после put [INTEGRATION]")
    async def test_subscribe_receives_update_after_put(
        self, real_buffer_factory, real_redis, real_redis_client_factory, bid_factory
    ):
        with allure.step("Создать подписчика с отдельным Redis-клиентом"):
            subscriber_client = real_redis_client_factory()
            subscriber = RedisBuffer(subscriber_client, capacity=1)
            received = asyncio.Event()

            async def on_update() -> None:
                received.set()

        with allure.step("Запустить подписку и дождаться регистрации канала"):
            task = asyncio.create_task(subscriber.subscribe(on_update))
            for _ in range(100):
                subscriptions = await real_redis.pubsub_numsub("buffer_updated")
                if subscriptions and subscriptions[0][1] >= 1:
                    break
                await asyncio.sleep(0.01)
            else:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                pytest.fail("подписка на buffer_updated не зарегистрирована")

        try:
            with allure.step("Поставить заявку в буфер"):
                buffer = real_buffer_factory(capacity=1)
                await buffer.put(bid_factory(), 1)

            with allure.step("Дождаться события buffer_updated"):
                await asyncio.wait_for(received.wait(), timeout=2)
        finally:
            with allure.step("Остановить подписку"):
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("put сохраняет заявку в реальный Redis [INTEGRATION]")
    async def test_put_stores_bid_in_real_redis(
        self, real_redis, real_buffer_factory, bid
    ):
        with allure.step("Создать буфер с реальным Redis и поставить заявку"):
            buffer = real_buffer_factory(capacity=2)
            result = await buffer.put(bid, 7)

        with allure.step("Проверить результат постановки"):
            assert result == PutResult(
                accepted=True,
                bid_id=1,
                seq=7,
                source_name="agent-1",
                source_type=ServerTypes.TEST,
                slot=1,
            )

        with allure.step("Проверить слот и счётчик заявок в Redis"):
            raw_envelope = await real_redis.hget("buffer:slots", "1")
            assert raw_envelope is not None
            assert await real_redis.get("buffer:bid_id") == "1"

        with allure.step("Проверить сохранённый конверт заявки"):
            envelope = json.loads(raw_envelope)
            assert envelope["id"] == 1
            assert envelope["prio"] == 3
            assert json.loads(envelope["payload"]) == json.loads(
                BidDTO.model_validate(bid).model_dump_json()
            )

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "put заполняет буфер и отказывает заявке за пределами ёмкости [INTEGRATION]"
    )
    async def test_put_rejects_bid_when_buffer_is_full(
        self, real_redis, real_buffer_factory, bid_factory
    ):
        with allure.step("Заполнить буфер ёмкостью 2 двумя заявками"):
            buffer = real_buffer_factory(capacity=2)
            first = await buffer.put(bid_factory(), 1)
            second = await buffer.put(bid_factory(), 2)

        with allure.step("Поставить третью заявку в заполненный буфер"):
            rejected = await buffer.put(bid_factory(), 3)

        with allure.step("Проверить успешные постановки и отказ"):
            assert (first.accepted, first.slot, first.bid_id) == (True, 1, 1)
            assert (second.accepted, second.slot, second.bid_id) == (True, 2, 2)
            assert (rejected.accepted, rejected.slot, rejected.bid_id) == (
                False,
                None,
                3,
            )

        with allure.step("Проверить, что буфер не изменился после отказа"):
            assert await real_redis.hlen("buffer:slots") == 2
            assert await real_redis.get("buffer:bid_id") == "3"

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("put занимает первое освободившееся место [INTEGRATION]")
    async def test_put_reuses_first_free_slot(
        self, real_redis, real_buffer_factory, bid_factory
    ):
        with allure.step("Занять оба слота буфера"):
            buffer = real_buffer_factory(capacity=2)
            await buffer.put(bid_factory(), 1)
            await buffer.put(bid_factory(), 2)

        with allure.step("Освободить первый слот"):
            await real_redis.hdel("buffer:slots", "1")

        with allure.step("Поставить новую заявку"):
            result = await buffer.put(bid_factory(), 3)

        with allure.step("Проверить повторное использование первого слота"):
            assert (result.accepted, result.slot, result.bid_id) == (True, 1, 3)

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("put сохраняет приоритет источника {source_type} [INTEGRATION]")
    @pytest.mark.parametrize(
        ("source_type", "expected_priority"),
        [
            pytest.param(ServerTypes.PRODUCTION, 1, id="production"),
            pytest.param(ServerTypes.STAGING, 2, id="staging"),
            pytest.param(ServerTypes.TEST, 3, id="test"),
        ],
    )
    async def test_put_stores_source_priority(
        self, real_redis, real_buffer_factory, bid_factory, source_type, expected_priority
    ):
        with allure.step("Поставить заявку от источника с заданным типом"):
            buffer = real_buffer_factory(capacity=1)
            await buffer.put(bid_factory(source_type=source_type), 7)

        with allure.step("Прочитать приоритет из конверта в Redis"):
            raw_envelope = await real_redis.hget("buffer:slots", "1")
            assert raw_envelope is not None
            envelope = json.loads(raw_envelope)

        with allure.step("Проверить приоритет источника"):
            assert envelope["prio"] == expected_priority

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("return_bid занимает первый свободный слот и сообщает о полном буфере [INTEGRATION]")
    async def test_return_bid_stores_envelope(
        self, real_redis, real_buffer_factory
    ):
        with allure.step("Вернуть две заявки в буфер ёмкостью 2"):
            buffer = real_buffer_factory(capacity=2)
            first = await buffer._return_script(
                keys=["buffer:slots"],
                args=[2, "5", "production", '{"source": "production"}'],
            )
            second = await buffer._return_script(
                keys=["buffer:slots"],
                args=[2, "6", "staging", '{"source": "staging"}'],
            )

        with allure.step("Попытаться вернуть третью заявку"):
            rejected = await buffer._return_script(
                keys=["buffer:slots"],
                args=[2, "7", "test", '{"source": "test"}'],
            )

        with allure.step("Проверить номера слотов и отказ"):
            assert (first, second, rejected) == (1, 2, 0)

        with allure.step("Проверить сохранённый конверт первой заявки"):
            envelope = json.loads(await real_redis.hget("buffer:slots", "1"))
            assert envelope["id"] == 5
            assert envelope["prio"] == 1
            assert envelope["payload"] == '{"source": "production"}'

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("return_bid отклоняет неизвестный тип источника [INTEGRATION]")
    async def test_return_bid_rejects_unknown_source_type(
        self, real_buffer_factory
    ):
        with allure.step("Вернуть заявку с неизвестным source_type"):
            buffer = real_buffer_factory(capacity=1)

            with pytest.raises(ResponseError, match="unknown source_type"):
                await buffer._return_script(
                    keys=["buffer:slots"],
                    args=[1, "1", "unknown", "{}"],
                )

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("take_next возвращает None для пустого буфера [INTEGRATION]")
    async def test_take_next_returns_none_for_empty_buffer(
        self, real_buffer_factory
    ):
        with allure.step("Забрать заявку из пустого буфера"):
            buffer = real_buffer_factory(capacity=1)
            result = await buffer._take_next_script(keys=["buffer:slots"])

        with allure.step("Проверить пустой результат"):
            assert result is None

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "take_next выбирает заявки по приоритету источника, затем по id [INTEGRATION]"
    )
    async def test_take_next_orders_by_priority_and_id(
        self, real_redis, real_buffer_factory
    ):
        with allure.step("Вернуть заявки разных источников в обратном порядке приоритета"):
            buffer = real_buffer_factory(capacity=4)
            await buffer._return_script(
                keys=["buffer:slots"],
                args=[4, "10", "test", '"test"'],
            )
            await buffer._return_script(
                keys=["buffer:slots"],
                args=[4, "11", "staging", '"staging"'],
            )
            await buffer._return_script(
                keys=["buffer:slots"],
                args=[4, "12", "production", '"production-old"'],
            )
            await buffer._return_script(
                keys=["buffer:slots"],
                args=[4, "13", "production", '"production-new"'],
            )

        with allure.step("Забрать все заявки из буфера"):
            taken = [
                await buffer._take_next_script(keys=["buffer:slots"])
                for _ in range(4)
            ]

        with allure.step("Проверить порядок выбора заявок"):
            assert [item[1] for item in taken] == [13, 12, 11, 10]
            assert [json.loads(item[2]) for item in taken] == [
                "production-new",
                "production-old",
                "staging",
                "test",
            ]

        with allure.step("Проверить, что буфер опустел"):
            assert await real_redis.hlen("buffer:slots") == 0

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("ping и aclose работают с реальным Redis [INTEGRATION]")
    async def test_ping_and_aclose_with_real_redis(
        self, real_redis_client_factory
    ):
        with allure.step("Подключиться к реальному Redis"):
            client = real_redis_client_factory()
            buffer = RedisBuffer(client, capacity=1)

        with allure.step("Проверить доступность через ping"):
            await buffer.ping()

        with allure.step("Закрыть соединение через aclose"):
            await buffer.aclose()
