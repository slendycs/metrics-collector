from unittest.mock import MagicMock, patch

import allure
import pytest

from buffer import RedisBuffer, create_buffer
from models import BufferTypes


class TestBufferFactory:
    @pytest.mark.unit
    @allure.title("create_buffer создаёт RedisBuffer и подключается к Redis [UNIT]")
    def test_creates_redis_buffer(self):
        with allure.step("Подготовить мок Redis-клиента"):
            redis_client = MagicMock()

        with allure.step("Создать Redis-буфер через фабрику"):
            with patch(
                "buffer.factory.aioredis.from_url",
                return_value=redis_client,
            ) as from_url:
                buffer = create_buffer(
                    BufferTypes.REDIS,
                    capacity=7,
                    redis_url="redis://redis.test:6379/0",
                )

        with allure.step("Проверить тип и ёмкость буфера"):
            assert isinstance(buffer, RedisBuffer)
            assert buffer._capacity == 7

        with allure.step("Проверить параметры подключения к Redis"):
            from_url.assert_called_once_with(
                "redis://redis.test:6379/0",
                decode_responses=True,
                socket_timeout=5,
                socket_connect_timeout=5,
                health_check_interval=30,
            )

        with allure.step("Проверить регистрацию Lua-скриптов"):
            assert redis_client.register_script.call_count == 3

    @pytest.mark.unit
    @allure.title("create_buffer требует redis_url для Redis [UNIT]")
    def test_requires_redis_url(self):
        with allure.step("Попытаться создать Redis-буфер без redis_url"):
            with (
                patch("buffer.factory.aioredis.from_url") as from_url,
                pytest.raises(ValueError, match="redis_url is required"),
            ):
                create_buffer(BufferTypes.REDIS, capacity=3, redis_url=None)

        with allure.step("Проверить, что подключение не создавалось"):
            from_url.assert_not_called()

    @pytest.mark.unit
    @allure.title("create_buffer отклоняет неизвестный тип буфера [UNIT]")
    def test_rejects_unsupported_buffer_type(self):
        with allure.step("Попытаться создать буфер неизвестного типа"):
            with (
                patch("buffer.factory.aioredis.from_url") as from_url,
                pytest.raises(ValueError, match="Unsupported buffer type"),
            ):
                create_buffer("memcached", capacity=3, redis_url="redis://redis.test")

        with allure.step("Проверить, что подключение не создавалось"):
            from_url.assert_not_called()
