import allure
import httpx
import pytest
from fastapi import HTTPException

from buffer import BufferException
from dispatcher.config import get_buffer
from dispatcher.main import app
from dispatcher.routes.service import health


async def _get_health(buffer) -> httpx.Response:
    """Шлёт GET /health в ASGI-приложение с подменённым буфером."""
    app.dependency_overrides[get_buffer] = lambda: buffer
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://dispatcher.test"
        ) as client:
            return await client.get("/health")
    finally:
        app.dependency_overrides.pop(get_buffer, None)


class TestServiceRoute:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("health возвращает 200 при доступном буфере [UNIT]")
    async def test_health_returns_200(self, fake_buffer):
        with allure.step("Вызвать обработчик health с доступным буфером"):
            result = await health(buffer=fake_buffer)

        with allure.step("Проверить код ответа"):
            assert result == 200
            assert fake_buffer.ping_calls == 1

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("health превращает ошибку ping в HTTP 503 [UNIT]")
    async def test_health_maps_ping_error_to_503(self, fake_buffer):
        with allure.step("Подготовить буфер, падающий при ping"):
            fake_buffer.ping_error = BufferException("redis down")

        with allure.step("Вызвать обработчик health и ожидать HTTPException"):
            with pytest.raises(HTTPException) as exc_info:
                await health(buffer=fake_buffer)

        with allure.step("Проверить код 503 и сообщение"):
            assert exc_info.value.status_code == 503
            assert exc_info.value.detail == "Failed connect to buffer"

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /health возвращает 200 через ASGI-приложение [INTEGRATION]")
    async def test_health_endpoint(self, fake_buffer):
        with allure.step("Выполнить запрос к ASGI-приложению"):
            response = await _get_health(fake_buffer)

        with allure.step("Проверить ответ"):
            assert response.status_code == 200
            assert response.json() == 200

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /health отдаёт HTTP 503 при недоступном буфере [INTEGRATION]")
    async def test_health_endpoint_returns_503(self, fake_buffer):
        with allure.step("Подготовить буфер, падающий при ping"):
            fake_buffer.ping_error = BufferException("redis down")

        with allure.step("Выполнить запрос к ASGI-приложению"):
            response = await _get_health(fake_buffer)

        with allure.step("Проверить код и detail"):
            assert response.status_code == 503
            assert response.json() == {"detail": "Failed connect to buffer"}
