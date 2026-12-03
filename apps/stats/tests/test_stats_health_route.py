import allure
import pytest

from stats.routes.service import health


class TestStatsHealthRoute:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("Обработчик health возвращает 200 [UNIT]")
    async def test_health_handler_returns_200(self):
        with allure.step("Вызвать обработчик health"):
            result = await health()

        with allure.step("Проверить код ответа"):
            assert result == 200

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /health возвращает 200 через ASGI-приложение [INTEGRATION]")
    async def test_health_endpoint(self, client):
        with allure.step("Отправить GET /health через ASGI"):
            response = await client.get("/health")

        with allure.step("Проверить ответ"):
            assert response.status_code == 200
            assert response.json() == 200
