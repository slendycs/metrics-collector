import allure
import pytest


class TestServiceUiRoutes:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", ["/", "/ui"])
    @allure.title("GET {path} отдаёт HTML-интерфейс сервиса [INTEGRATION]")
    async def test_ui_route_returns_html(self, client, path):
        with allure.step(f"Запросить GET {path} через ASGI"):
            response = await client.get(path)

        with allure.step("Проверить код ответа и тип содержимого"):
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/html")

        with allure.step("Проверить маркеры веб-интерфейса"):
            body = response.text
            assert "СМО" in body
            assert 'id="view-viz"' in body
            assert 'id="view-modes"' in body
            assert 'id="view-live"' in body
            assert 'id="n-buffer"' in body
            assert "d-arrow" in body

        with allure.step("Проверить маркеры подбора конфигурации и статуса"):
            assert 'id="target-p"' in body
            assert 'id="target-k"' in body
            assert 'id="demo-50"' in body
            assert 'id="search-config"' in body
            assert 'id="search-panel"' in body
            assert 'id="target-badges"' in body
            assert "status-chip" in body

        with allure.step("Проверить подписи и CSS-классы новых видов событий"):
            assert "генерация (источник → ДП)" in body
            assert "выборка из буфера (Д2Б4)" in body
            assert "отправка на прибор (Д2П1)" in body
            assert "k-generated" in body
            assert "k-pulled" in body

        with allure.step("Проверить адреса вкладки имитационной модели"):
            assert "/simulation/timeline" in body
            assert "/simulation/summary" in body
            assert "/simulation/precision" in body

        with allure.step("Проверить адреса вкладки реального прогона"):
            assert "/live/state" in body

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET / и GET /ui отдают один и тот же интерфейс [INTEGRATION]")
    async def test_ui_routes_return_same_content(self, client):
        with allure.step("Запросить оба адреса интерфейса"):
            root = await client.get("/")
            ui = await client.get("/ui")

        with allure.step("Проверить совпадение содержимого"):
            assert root.status_code == 200
            assert ui.status_code == 200
            assert root.text == ui.text
